"""The points of a fast reel, with no person: where each clip's rally starts and ends, its title, its replay.

usage: fast_points.py <clean video> <request.json> <out points.json>        (HL_HOME is the work folder)

In:  match/clips.json (who.py: each clip of the phone, its match and its near pair), match/tracks/c<n>.json (track.py),
     match/match-<m>.json. Out: points.json for reel_points.py, with one opening per match after the first.

The phone's cut keeps one point in each clip, and its reaction (src/lib/reel/fastPlan.ts). So in each clip:
- the hits are the sharp clicks of the sound (above 2 kHz), 6 dB over the half second around them, 0.25 s apart;
- the rally is the run of hits with the most strong ones (`rally`); the serve is its first hit, the last shot its
  last strong one; the serve moves past a pause with no ball in flight (`after_idle`), and to a serve that the pose of
  the near pair shows well after it (`pose_serve`: a still server deep in the near half, an underhand swing, a step
  away), because players who wait, juggle or fetch a ball make the sounds of hits;
- the ball is dead 0.75 s after the last shot (the person who made the eighth reel set 0.7 to 0.8 s by eye);
- the clip starts 1.5 s before the serve (or at the start of the phone's clip), and not before two players are on the
  court or the near pair is held, and runs to its end, 5 s after the dead ball at most: the reaction is in it;
- every clip is a point: a player in each half for most of the rally and the ball in the air (`not_a_point`, from
  the detector's boxes of everyone on the court, `court_counts`); a clip whose near pair the tracker holds too little
  stays when three whole players are on the court (the tracker can name a near pair wrongly);
- the title never says a length the sound cannot prove (`rally_title`): the seconds only when every hit is heard,
  else "Long rally" or "Marathon rally" from the part of the rally that is surely in it, and nothing for a short point;
- a replay is the last shot of a point, and only when it is proven that it is the last one and which near player hit it (last_shot.py), and
  when a window shows that shot whole (closeup.fit_shot); at most four in a reel; a far player is a blur in a close look (README).
  Until 29 December 2026 it was the hit of the rally with the fastest wrist: a defence was shown as the shot of the point;
- a close look (the reaction, a replay) is chosen only where its window shows its player (closeup.py, README).
- each clip gets its own cheer (cheers.py: a file is used once).
"""
import sys, os, json, subprocess, numpy as np
from scipy.signal import butter, sosfilt
import last_shot, ways_out

SR = 16000; HOP = 160            # 10 ms
WORDS = ['one', 'two', 'three', 'four', 'five', 'six']


def hits_of(x, a, b):
    """The times of the sharp clicks in [a, b): the band over 2 kHz, 6 dB over its own median of the half second
    around, 0.25 s apart at least. A phone behind the glass hears half of the hits at best (checked on the eight
    clips of 24 November 2026: the first and the last hit of seven rallies within 0.6 s of a person's times)."""
    from scipy.ndimage import median_filter
    seg = x[int(a * SR):int(b * SR)]
    if len(seg) < SR: return []
    y = sosfilt(butter(4, 2000, 'highpass', fs=SR, output='sos'), seg)
    e = 10 * np.log10(np.add.reduceat(y ** 2, np.arange(0, len(y), HOP)) / HOP + 1e-12)
    c = e - median_filter(e, 51)
    cand = [i for i in range(1, len(e) - 1) if c[i] >= 6 and e[i] >= e[i - 1] and e[i] >= e[i + 1]]
    out = []
    for i in sorted(cand, key=lambda i: -c[i]):
        if all(abs(i - j) >= 25 for j in out): out.append(i)
    return [(round(a + i * HOP / SR, 2), round(float(c[i]), 1)) for i in sorted(out)]


def rally_title(times):
    """The title of a rally from the times of its hits, and never a wrong one. A phone behind the glass hears half of
    the hits, and a ball bounced before the serve sounds like one: on 24 November 2026 the length from the first to the
    last hit said 27, 18 and 35 seconds for rallies of 12.6, 15.4 and 32.7 (a person's times). So:
    - the seconds, when no gap is over 2.5 s and the first gap is 1.6 s at most (no lone bounce before the serve);
    - else "Marathon rally" or "Long rally" when the longest run with no gap over 3 s, which is inside the rally for
      sure, is 20 s or 8 s long;
    - else nothing. Pure."""
    if len(times) < 2: return ''
    gaps = [b - a for a, b in zip(times, times[1:])]
    best, s = 0.0, times[0]
    for a, b in zip(times, times[1:]):
        if b - a > 3.0: s = b
        best = max(best, b - s)
    span = times[-1] - times[0]
    if max(gaps) <= 2.5 and gaps[0] <= 1.6 and span >= 8: return f'{int(round(span))}-second rally'
    return 'Marathon rally' if best >= 20 else 'Long rally' if best >= 8 else ''


def rally(hits, gap=6.0, strong=9.0):
    """The rally of a clip, as (serve, last shot), from the hits. A phone behind the glass misses hits, so a rally
    may have 6 s with none; after the point come softer sounds (a ball picked up, a ball into the fence). So: the run
    with no gap over 6 s that has the most strong hits (9 dB or more); its first hit is the serve; its last strong
    hit is the last shot (with fewer than two strong hits: the last hit before a quiet 2 s)."""
    runs, cur = [], []
    for h in hits:
        if cur and h[0] - cur[-1][0] > gap: runs.append(cur); cur = []
        cur.append(h)
    if cur: runs.append(cur)
    if not runs: return None
    r = max(runs, key=lambda r: (sum(x[1] >= strong for x in r), r[-1][0] - r[0][0], r[0][0]))
    st = [x for x in r if x[1] >= strong]
    if len(st) >= 2: last = st[-1][0]
    else: last = next((r[i][0] for i in range(len(r) - 1) if r[i + 1][0] - r[i][0] >= 2.0), r[-1][0])
    return (r[0][0], last) if last > r[0][0] else None


def wrist_speed(tr, who, t):
    """How fast the faster wrist of a player moves around t (pixels a frame, over his height), or 0."""
    p = tr['players'].get(str(who))
    if not p: return 0.0
    f = np.array(p['f']); fr = (t - tr['t0']) * tr['fps']; m = np.abs(f - fr) <= 6
    if m.sum() < 3: return 0.0
    kp = np.array(p['kp'])[m]; bx = np.array(p['box'])[m]; ff = f[m]
    hgt = np.median(bx[:, 3] - bx[:, 1]); sp = 0.0
    for w in (9, 10):
        ok = kp[:, w, 2] > 0.3
        if ok.sum() >= 3:
            d = np.linalg.norm(np.diff(kp[ok][:, w, :2], axis=0), axis=1) / np.maximum(np.diff(ff[ok]), 1)
            sp = max(sp, float(d.max() / max(hgt, 1)))
    return sp


def held_from(tr, who, a, b):
    p = tr['players'].get(str(who))
    if not p: return None
    f = np.array(p['f']) / tr['fps'] + tr['t0']; m = (f >= a) & (f <= b)
    return float(f[m][0]) if m.any() else None


def ball_spans(path, t0, fps=30000 / 1001, travel=100):
    """The flights of the ball (balllink.py) that travel `travel` px or more, as (start, end) on the clip's clock."""
    if not os.path.exists(path): return None
    d = np.load(path, allow_pickle=True); fl = d['flights']
    fl = fl.item() if fl.ndim == 0 else list(fl)
    if isinstance(fl, str): fl = json.loads(fl)
    fl = [f if isinstance(f, dict) else f.item() for f in fl]
    fps_f = float(d['fps']) if 'fps' in d and float(d['fps']) > 0 else float(fps)
    return sorted((t0 + f['f0'] / fps_f, t0 + f['f1'] / fps_f) for f in fl if f.get('travel', 0) >= travel)


def effective_net_y(court_net_y, flight_ys=None, near_feet_ys=None, far_top_y=None):
    """Refine `court.json` `NET_FOOT_Y` when genuine cross-court ball flights prove it sits too low.

    Filters to pairs spanning both halves (`min(y) <= cny - 100` and `max(y) >= cny - 35`, rejecting far-only
    flights such as `(481, 365)` or `(427, 564)` that biased AH62 to 542), takes the median midpoint `0.5 * (yf + yn)`,
    and clamps above `max(far_top_y + 30, cny - 72, p02_near_feet - 72)` so `v8d` (`cny=632, p02=637`) lands cleanly
    in `[565, 576]` while accurate courts (`570`, `452`) stay untouched. Pure."""
    cny = float(court_net_y)
    lo_bound = max(350.0, (float(far_top_y) + 30.0) if far_top_y is not None else 380.0)
    p02_lo = 0.0
    if near_feet_ys and len(near_feet_ys) >= 40:
        p02_lo = float(np.percentile(near_feet_ys, 2)) - 62.0
    min_allowed = max(lo_bound, cny - 60.0, p02_lo)
    est = None
    mids = []
    for y0, y1 in (flight_ys or []):
        yf, yn = (float(y0), float(y1)) if float(y0) <= float(y1) else (float(y1), float(y0))
        if (yn - yf) >= 60.0 and yf >= 200.0 and yf <= cny - 100.0 and yn >= cny - 35.0 and yn <= 950.0:
            mids.append(0.50 * (yf + yn))
    if len(mids) >= 5:
        med = float(np.median(mids))
        if med < cny - 18.0:
            est = med
    if est is None and near_feet_ys and len(near_feet_ys) >= 40:
        p02 = float(np.percentile(near_feet_ys, 2))
        cand = p02 - 22.0
        if cand < cny - 18.0:
            est = cand
    if est is None:
        return cny
    return round(float(max(min_allowed, min(cny, est))), 1)


def _ball_vertical_pairs(path, travel=140.0):
    """Clean cross-court `(y_start, y_end)` flight endpoint pairs from one `ball/cN.npz` for `effective_net_y`."""
    if not os.path.exists(path):
        return []
    try:
        d = np.load(path, allow_pickle=True)
        fl = d['flights']
        fl = fl.item() if fl.ndim == 0 else list(fl)
        if isinstance(fl, str):
            fl = json.loads(fl)
        fl = [f if isinstance(f, dict) else f.item() for f in fl]
        fps_f = float(d['fps']) if 'fps' in d and float(d['fps']) > 0 else (30000.0 / 1001.0)
    except Exception as e:
        ways_out.say('ball', 'the net line and the rallies without the ball of this clip', f'{os.path.basename(path)}: {type(e).__name__}: {str(e)[:200]}')
        return []
    pairs = []
    for f in fl:
        trv = float(f.get('travel', 0) or 0)
        body = float(f.get('body', 0.0) or 0.0)
        dur = (float(f.get('f1', 0)) - float(f.get('f0', 0))) / fps_f
        if trv < float(travel) or body > 0.70 or dur < 0.19:
            continue
        pts = f.get('pts') or []
        ys = [float(p[2]) for p in pts if len(p) >= 3]
        if len(ys) >= 2 and abs(ys[-1] - ys[0]) >= 60.0:
            pairs.append((ys[0], ys[-1]))
    return pairs


def ball_flight_records(path, t0, fps=30000 / 1001, travel=100, net_y=None):
    """Ball flights with court-shot & net-crossing geometry:
    `[(start_s, end_s, crosses_net, is_shot, is_serve_shot, travel_px), ...]`.

    - `crosses_net`: endpoints on opposite sides of `net_y` (5 px hysteresis, allows real `body=1.0` crossings),
      `travel >= 120 px`, `dur >= 0.19 s`.
    - `is_serve_shot`: high-body serve shot (`body > 0.70`, `dur >= 0.19 s`, `travel >= 200 px`, `|dx| >= 175 px`
      or `y_end <= y_start - 80 px`).
    - `is_shot`: `crosses_net`, clean court flight (`body <= 0.70`, `dur >= 0.19 s`, `travel >= 140 px`), or
      `is_serve_shot`. Excludes stationary pre-serve bounces (`body ~ 1.0`, `|dx| <= 165 px`, `travel < 200 px`)."""
    if not os.path.exists(path):
        return None
    d = np.load(path, allow_pickle=True)
    fl = d['flights']
    fl = fl.item() if fl.ndim == 0 else list(fl)
    if isinstance(fl, str):
        fl = json.loads(fl)
    fl = [f if isinstance(f, dict) else f.item() for f in fl]
    fps_f = float(d['fps']) if 'fps' in d and float(d['fps']) > 0 else float(fps)
    out = []
    for f in fl:
        trv = float(f.get('travel', 0) or 0)
        if trv < float(travel):
            continue
        s0 = float(t0) + float(f['f0']) / fps_f
        s1 = float(t0) + float(f['f1']) / fps_f
        dur = s1 - s0
        pts = f.get('pts') or []
        xs = [float(p[1]) for p in pts if len(p) >= 3]
        ys = [float(p[2]) for p in pts if len(p) >= 3]
        body = float(f.get('body', 0.0) or 0.0)
        crosses = False
        if net_y is not None and len(ys) >= 2 and dur >= 0.19 and trv >= 120.0:
            ny = float(net_y)
            y_start, y_end = ys[0], ys[-1]
            crosses = (y_start > ny and y_end < ny - 5.0) or (y_start < ny - 5.0 and y_end > ny)
        dx = abs(xs[-1] - xs[0]) if len(xs) >= 2 else 0.0
        toward_net = (len(ys) >= 2 and (ys[-1] <= ys[0] - 80.0))
        clean_court_shot = (body <= 0.70 and dur >= 0.19 and trv >= 140.0)
        is_serve_shot = bool(body > 0.70 and dur >= 0.19 and trv >= 200.0 and (dx >= 175.0 or toward_net))
        is_shot = bool(crosses or clean_court_shot or is_serve_shot)
        out.append((s0, s1, crosses, is_shot, is_serve_shot, trv))
    out.sort(key=lambda r: (r[0], r[1]))
    return out


def after_idle(spans, serve, last, gap=6.0):
    """The serve, moved past a pause with no ball in the air. Players who wait, talk or tie a shoe make sounds that the
    phone hears as hits; on 25 November 2026 a clip's "rally" began 14 s before the first ball flew (the frames show the
    wait; ball.py saw no flight from 13.9 s to 27.4 s). So when a pause of `gap` s with no flight ends after the
    sound's serve and before its last shot, the serve is the first flight after it. Pure."""
    if not spans: return serve
    for (_, a), (b, _) in zip(spans, spans[1:]):
        if b - a >= gap and a < last and b > serve - 1.5: serve = max(serve, b)
    return serve


def _has_pre_serve_pause(shot_spans, base_serve, chain_start, pause_s=1.5):
    """True when a real >= `pause_s` gap with NO court-shot flights separates `base_serve` from `chain_start`. Pure."""
    if base_serve is None or float(chain_start) <= float(base_serve) + 1.0:
        return True
    lo = float(base_serve)
    hi = float(chain_start)
    cur = lo
    for s0, s1 in sorted((float(a), float(b)) for a, b in shot_spans if float(b) > lo and float(a) < hi):
        if s0 - cur >= float(pause_s):
            return True
        if s1 > cur:
            cur = s1
    return (hi - cur) >= float(pause_s)


def first_rally_chain_start(
    spans,
    a,
    last,
    max_gap=1.2,
    min_dur=3.0,
    cross_gap=2.2,
    require_net_cross=True,
    base_serve=None,
):
    """Start time of the first real rally ball-flight chain inside `[a, last]`.

    Accepts:
      - 6-tuples `(s0, s1, crosses_net, is_shot, is_serve_shot, travel)` (or legacy 3/4/5-tuples):
          1. Anchors on the first net-crossing rally chain (`>= min_dur`, `>= 2` net-crossing or `>= 3` flights,
             gaps `<= cross_gap` = 2.2 s) so pure pre-serve bounce clusters never start a rally.
          2. Walks BACKWARD from that anchor through earlier `is_shot` flights within `cross_gap` (2.2 s) of the
             chain start, and STOPS at the first high-body serve shot (`is_serve_shot=True`, allowing overlapping
             duplicate serve tracks within `0.25 s`) because the serve is the first shot of the point (AH40 Option 1:
             stops at c3 109.94 and c4 139.77 without walking back to pre-serve ball passes 108.38 / 137.70!).
          3. When `base_serve` is given and walk-back did NOT stop on a serve shot, refuses to push `serve` more than
             `+1.0 s` later than `base_serve` unless a `>= 1.5 s` shot-free pause separates them (AH38 Clip 6).
      - plain 2-tuples `(s0, s1)`: legacy continuous flight chain with `max_gap` and `min_dur`.
    Returns `round(chain_start, 2)` or `None`. Pure."""
    if not spans:
        return None
    n_cols = len(spans[0])
    if n_cols >= 3 and require_net_cross:
        ordered = []
        for r in spans:
            s0, s1 = float(r[0]), float(r[1])
            if s1 <= s0 or s1 <= float(a) or s0 >= float(last) + 1.5:
                continue
            cr = bool(r[2])
            shot = bool(r[3]) if n_cols >= 5 else cr
            srv_shot = bool(r[4]) if n_cols >= 6 else False
            ordered.append((s0, s1, cr, shot, srv_shot))
        ordered.sort(key=lambda x: (x[0], x[1]))
        if not ordered:
            return None
        anchor = None
        for gap_try in (float(cross_gap), max(float(cross_gap), 3.6)):
            ch_a = ch_b = None
            n_fl = n_cross = 0
            for s0, s1, cr, _, _ in ordered:
                if ch_a is None:
                    if not cr:
                        continue
                    ch_a, ch_b, n_fl, n_cross = s0, s1, 1, 1
                elif s0 - ch_b <= gap_try:
                    if s1 > ch_b:
                        ch_b = s1
                    n_fl += 1
                    if cr:
                        n_cross += 1
                else:
                    if (ch_b - ch_a) >= float(min_dur) and (n_cross >= 2 or n_fl >= 3):
                        anchor = ch_a
                        break
                    if cr:
                        ch_a, ch_b, n_fl, n_cross = s0, s1, 1, 1
                    else:
                        ch_a = ch_b = None
                        n_fl = n_cross = 0
            if anchor is None and ch_a is not None and (ch_b - ch_a) >= float(min_dur) and (n_cross >= 2 or n_fl >= 3):
                anchor = ch_a
            if anchor is not None:
                break
        late_chain_fallback = False
        if anchor is None:
            # AH49 c2 fix: when court.json NET_FOOT_Y is slightly low so the first net-crossing flight occurs late
            # in a continuous rally (e.g. c2 99.80 at the end of 80.05..100.70), anchor on that crossing inside any
            # continuous all-flight chain (>= min_dur, >= 1 net cross, >= 3 shots) and walk back to its serve shot.
            chains = []
            c_cur = [ordered[0]]
            c_end = ordered[0][1]
            for r in ordered[1:]:
                if r[0] - c_end <= float(cross_gap):
                    c_cur.append(r)
                    if r[1] > c_end:
                        c_end = r[1]
                else:
                    chains.append((c_cur, c_end))
                    c_cur = [r]
                    c_end = r[1]
            chains.append((c_cur, c_end))
            for ch, ch_end in chains:
                if (ch_end - ch[0][0]) >= float(min_dur) and any(x[2] for x in ch) and sum(1 for x in ch if x[3]) >= 3:
                    anchor = next(x[0] for x in ch if x[2])
                    ordered = ch
                    late_chain_fallback = True
                    break
        if anchor is None:
            return None
        # Walk BACKWARD from the net-crossing anchor through continuous ball flights (<= cross_gap),
        # bridging across intermediate non-shot return flights while committing `cur_start` ONLY onto
        # `is_shot` / `is_serve_shot` flights, and stopping immediately at the first high-body serve shot.
        shot_flights = [(s0, s1, srv_shot) for s0, s1, _, shot, srv_shot in ordered if shot]
        cur_start = anchor
        walk_t = anchor
        non_shot_hops = 0
        max_non_shot_hops = 8 if late_chain_fallback else 2
        stopped_at_serve_shot = False
        while True:
            prev = None
            # Prefer an is_shot flight within cross_gap first; otherwise bridge across non-shot flights.
            for s0, s1, _, shot, srv_shot in reversed(ordered):
                if shot and s0 < walk_t and s1 >= walk_t - float(cross_gap):
                    prev = (s0, s1, True, srv_shot)
                    break
            if prev is None and non_shot_hops < max_non_shot_hops:
                for s0, s1, _, shot, srv_shot in reversed(ordered):
                    if not shot and s0 < walk_t and s1 >= walk_t - float(cross_gap):
                        prev = (s0, s1, False, False)
                        break
            if prev is None:
                break
            walk_t = prev[0]
            if prev[2]:
                cur_start = prev[0]
                non_shot_hops = 0
                if prev[3]:
                    # AH52/AH55/AH58: a mid-rally high-body shot (e.g. c0 23.92) can trip `is_serve_shot=True` while
                    # an earlier continuous clean rally (>= 3 is_shot flights including >= 2 non-serve shots spanning
                    # >= 3.0 s with direct is_shot gaps <= 2.0 s, no non-shot clutter hops) precedes it.
                    # Prevents walking back across a 2.14 s pre-serve walk-back pause (AH57 c1 52.35->54.49)!
                    wt_chk = cur_start
                    earl_shots = 0
                    earl_clean = 0
                    earl_min = cur_start
                    last_counted = cur_start
                    while True:
                        ep = None
                        for es0, es1, _, eshot, esrv in reversed(ordered):
                            if eshot and es0 < wt_chk - 0.25 and es1 >= wt_chk - 2.0:
                                ep = (es0, esrv)
                                break
                        if ep is None:
                            break
                        wt_chk = ep[0]
                        if last_counted - ep[0] >= 0.40:
                            earl_shots += 1
                            if not ep[1]:
                                earl_clean += 1
                            last_counted = ep[0]
                        earl_min = ep[0]
                    if earl_shots >= 3 and earl_clean >= 2 and (cur_start - earl_min) >= 3.0:
                        continue
                    # Absorb any simultaneous duplicate serve track within 0.25 s (e.g. c0 14.38 & 14.41) or an
                    # overlapping serve-launch flight starting within 0.60 s (e.g. c1 54.49..55.22 & 54.95..55.76).
                    orig_start = cur_start
                    for s0, s1, srv_shot in shot_flights:
                        if srv_shot and cur_start - 0.25 <= s0 < cur_start:
                            cur_start = s0
                        elif not srv_shot and cur_start - 0.60 <= s0 < cur_start and s1 >= cur_start:
                            cur_start = s0
                    # AH64 c5 fix: when the stopped srv_shot sits right on the first net-crossing return
                    # (`anchor - orig_start <= 0.50 s`, e.g. c5 175.01 before 175.14) and a real near-court serve
                    # (`srv_shot=True`) immediately precedes it within a 1.25 s gap (`173.31..174.07`, lost before
                    # reaching net_y=574.6), step once back to that serve (never crosses c1's 2.14 s walk-back gap!).
                    if anchor - orig_start <= 0.50:
                        prec_srvs = [
                            s0 for s0, s1, srv_shot in shot_flights
                            if srv_shot and orig_start - 2.00 <= s0 < cur_start and s1 >= orig_start - 1.25
                        ]
                        if prec_srvs:
                            cur_start = min(prec_srvs)
                    stopped_at_serve_shot = True
                    break
            else:
                non_shot_hops += 1
        if late_chain_fallback and not stopped_at_serve_shot:
            return None
        # Never push serve > 1.0 s later than base_serve unless we landed on a serve shot or a >= 1.5 s pause exists.
        if not stopped_at_serve_shot and base_serve is not None and cur_start > float(base_serve) + 1.0:
            if not _has_pre_serve_pause([(s0, s1) for s0, s1, _ in shot_flights], base_serve, cur_start, pause_s=1.5):
                return round(float(base_serve), 2)
        return round(cur_start, 2)

    ordered2 = sorted(
        (float(r[0]), float(r[1]))
        for r in spans
        if float(r[1]) > float(r[0]) and float(r[1]) > float(a) and float(r[0]) < float(last) + 1.5
    )
    if not ordered2:
        return None
    ch_a, ch_b = ordered2[0]
    for s0, s1 in ordered2[1:]:
        if s0 - ch_b <= float(max_gap):
            if s1 > ch_b:
                ch_b = s1
        else:
            if ch_b - ch_a >= float(min_dur):
                return round(ch_a, 2)
            ch_a, ch_b = s0, s1
    if ch_b - ch_a >= float(min_dur):
        return round(ch_a, 2)
    return None


def first_rally_chain_end(spans, serve_t, max_end, dead_gap=4.2, post_gap_min_shots=2):
    """Detect when a clip holds TWO points merged by audio and return Point 1's exact dead-ball time (`round(t, 2)`),
    or `None` when the clip is already a single continuous rally.

    Walks forward from `serve_t` through `is_shot` flights (6-tuples `(s0, s1, crosses, is_shot, is_serve_shot, trv)`
    or 2-tuples `(s0, s1)`). When a shot-free gap `>= dead_gap` (4.2 s) occurs after at least 2 shots (or >= 2.0 s of
    play) AND is followed by a second active rally (`>= post_gap_min_shots` shots or `>= 1` net-crossing shot),
    Point 1 ended at the last shot before that gap (`cur_end + 0.5 s`). Pure."""
    if not spans or serve_t is None or max_end is None:
        return None
    n_cols = len(spans[0])
    shots = []
    for r in spans:
        s0, s1 = float(r[0]), float(r[1])
        if s1 <= s0 or s1 < float(serve_t) - 0.25 or s0 > float(max_end) + 0.5:
            continue
        cr = bool(r[2]) if n_cols >= 3 else False
        is_sh = bool(r[3]) if n_cols >= 5 else (cr if n_cols >= 3 else True)
        if not is_sh:
            continue
        shots.append((s0, s1, cr))
    shots.sort(key=lambda x: (x[0], x[1]))
    if len(shots) < 3:
        return None

    cur_end = shots[0][1]
    cnt = 1
    for i in range(1, len(shots)):
        s0, s1, _ = shots[i]
        gap = s0 - cur_end
        if gap >= float(dead_gap) and (cnt >= 2 or (cur_end - float(serve_t)) >= 2.0):
            tail = shots[i:]
            tail_cross = sum(1 for _, _, cr in tail if cr)
            if len(tail) >= int(post_gap_min_shots) or tail_cross >= 1:
                return round(min(float(max_end), cur_end + 0.5), 2)
        if s1 > cur_end:
            cur_end = s1
        cnt += 1
    return None


def best_single_rally_bounds(
    spans,
    a,
    b,
    dead_gap=4.2,
    min_dur=3.0,
    cross_gap=2.2,
    base_serve=None,
    prefer_first=False,
):
    """Split a clip's `ball_flight_records` ONLY at `>= dead_gap` (4.2 s) pauses with NO ball flight of ANY kind,
    reject pre-serve bounce clusters (0 net crosses when a real net-crossing rally exists, or < min_dur), refine
    each surviving segment's serve via `first_rally_chain_start` on ALL flights of that segment (preserving exact
    AH41 walk-back), and return `(serve_t, dead_t, is_split)` for the best single-point rally in `[a, b]` (or `None`).

    Fixes all AH43 findings:
      - Keeps ALL flights (`travel >= 100`, matching `ball_spans`) instead of filtering to `is_shot`, so normal
        rally flights bridge gaps and never cause false splits on continuous rallies (`c0`, `c3`, `c4`, `c5`).
      - Splits ONLY on true ball-free breaks (`c0` `9.91->14.38`, `c1` `44.84->49.98`).
      - Accepts real rallies with `>= 1` net cross and `>= 3` flights (`c0` has 1 net cross + 40+ flights),
        while picking the longest single-point rally on two-point merges (`c1` Point 2 `~50.0..72.71`).
    Pure."""
    if not spans or a is None or b is None or float(b) <= float(a) + float(min_dur):
        return None
    n_cols = len(spans[0])
    if n_cols < 3:
        return None

    ordered = []
    for r in spans:
        s0, s1 = float(r[0]), float(r[1])
        if s1 <= s0 or s1 < float(a) - 0.25 or s0 > float(b) + 0.5:
            continue
        cr = bool(r[2])
        shot = bool(r[3]) if n_cols >= 5 else cr
        srv_shot = bool(r[4]) if n_cols >= 6 else False
        trv = float(r[5]) if n_cols >= 6 else 0.0
        ordered.append((s0, s1, cr, shot, srv_shot, trv))
    ordered.sort(key=lambda x: (x[0], x[1]))
    if not ordered:
        return None

    # Split ONLY where NO ball flight of ANY kind occurs for >= dead_gap (4.2 s).
    segs = []
    cur = [ordered[0]]
    cur_end = ordered[0][1]
    for rec in ordered[1:]:
        if rec[0] - cur_end >= float(dead_gap):
            segs.append((cur, cur_end))
            cur = [rec]
            cur_end = rec[1]
        else:
            cur.append(rec)
            if rec[1] > cur_end:
                cur_end = rec[1]
    segs.append((cur, cur_end))

    # Single continuous ball sequence (zero >= 4.2 s ball-free gaps): defer directly to AH41 first_rally_chain_start
    # on ALL flights so c2/c3/c4/c5 never split and keep exact AH41 serve walk-back!
    if len(segs) == 1:
        srv = first_rally_chain_start(
            ordered,
            float(a),
            float(b),
            min_dur=min_dur,
            cross_gap=cross_gap,
            require_net_cross=True,
            base_serve=base_serve,
        )
        if srv is None:
            return None
        return (srv, round(float(b), 2), False)

    # Multiple ball-free segments (e.g. c0 pre-serve bounce break, c1 two-point merge):
    # keep genuine rally segments (>= min_dur, >= 1 net cross with >= 3 flights or >= 2 net crosses).
    real_segs = []
    for idx, (seg, seg_end) in enumerate(segs):
        n_cross = sum(1 for r in seg if r[2])
        seg_a = seg[0][0]
        if (seg_end - seg_a) < float(min_dur):
            continue
        if not (n_cross >= 2 or (n_cross >= 1 and len(seg) >= 3)):
            continue
        seg_base = base_serve if (base_serve is not None and seg_a - 2.0 <= float(base_serve) <= seg_end) else None
        srv = first_rally_chain_start(
            seg,
            max(float(a), seg_a - 0.5),
            min(float(b), seg_end + 0.5),
            min_dur=min_dur,
            cross_gap=cross_gap,
            require_net_cross=True,
            base_serve=seg_base,
        )
        if srv is None:
            srv = round(seg_a, 2)
        has_later = any(
            (sum(1 for r in s_next if r[2]) >= 1 and len(s_next) >= 3 and (s_end - s_next[0][0]) >= float(min_dur))
            for s_next, s_end in segs[idx + 1:]
        )
        dead_t = round(min(float(b), seg_end + 0.5), 2) if has_later else round(float(b), 2)
        if dead_t - srv >= float(min_dur):
            real_segs.append((srv, dead_t, has_later))

    if not real_segs:
        return None
    if len(real_segs) == 1:
        srv, dt, has_later = real_segs[0]
        return (srv, dt, bool(has_later))

    # Multiple real rallies inside one clip: pick the longest single-point rally (unless prefer_first on a real set point).
    if prefer_first and (real_segs[0][1] - real_segs[0][0]) >= 6.0:
        pick = real_segs[0]
    else:
        pick = max(real_segs, key=lambda x: (x[1] - x[0], x[0]))
    return (pick[0], pick[1], True)




SERVE_DEEP = 0.55       # a server's feet: this share of the way from the net's foot to the bottom of the picture, or lower
SERVE_STILL = 0.15      # still: the feet move less than this many of the player's heights in the 1.0 s before the hit
SERVE_SWING = 2.0       # the hit: a wrist under the shoulders at this many heights a second or more
SERVE_GO = 0.3          # then the server leaves the spot: the feet move this many heights within 1.2 s
SERVE_MATE = 0.25       # the partner, where the tracker holds him, keeps still too


def pose_serve(tr, near, a, b, net_y, height=1080):
    """The last serve from the camera end in [a, b], from the pose of the near pair (tracks at 15 a second), or None.
    A serve in padel is an underhand hit after a bounce, from behind the service line, while the others wait. So at the
    hit: the server's feet deep in the near half and still for the second before, a wrist fast and under the shoulders,
    the partner still where the tracker holds him, and then the server's feet move (to the net, or to the ready place).
    On the eight clips of 25 November 2026 it fired in one clip only, at its serve (the clip that opened with a ball
    fetched from the back glass: 113.34 at the bounce, 113.88 at the hit; the frames show the contact at 113.8), with
    the feet still to 0.03 and the wrist at 2.9. Looser limits (still 0.25, swing 1.5) fired inside the rallies of two
    clips of the reel too (8 s and 19 s after their serves), and without the step away it fired at two players who stood
    and waited. A serve from the far end is not seen here: its server is small, and a near player only waits. Pure."""
    deep = net_y + SERVE_DEEP * (height - net_y); S = {}
    for who in near:
        p = tr['players'].get(str(who))
        if not p: continue
        f = np.array(p['f']); t = f / tr['fps'] + tr['t0']; kp = np.array(p['kp']); bx = np.array(p['box'])
        ok = (kp[:, 15, 2] > 0.3) & (kp[:, 16, 2] > 0.3)
        foot = np.where(ok[:, None], kp[:, [15, 16], :2].mean(1), np.stack([(bx[:, 0] + bx[:, 2]) / 2, bx[:, 3]], 1))
        S[who] = (t, kp, bx[:, 3] - bx[:, 1], foot)

    def still(s, a_, b_):
        t, _, h, foot = s; m = (t >= a_) & (t <= b_)
        if m.sum() < 0.6 * (b_ - a_) * tr['fps'] / 2: return None          # held for 60% of the pose frames at least
        return float(np.ptp(foot[m], 0).max() / np.median(h[m])), float(np.median(foot[m][:, 1]))
    best = None
    for who, s in S.items():
        t, kp, h, foot = s
        for i in range(1, len(t)):
            dt = t[i] - t[i - 1]
            if not a <= t[i] <= b or dt <= 0 or dt > 0.1: continue
            sh = kp[i, [5, 6], 1].mean()
            fast = [np.linalg.norm(kp[i, w, :2] - kp[i - 1, w, :2]) / dt / h[i] for w in (9, 10)
                    if min(kp[i, w, 2], kp[i - 1, w, 2]) >= 0.3 and kp[i, w, 1] >= sh]
            if not fast or max(fast) < SERVE_SWING: continue
            st = still(s, t[i] - 1.2, t[i] - 0.2)
            if not st or st[0] > SERVE_STILL or st[1] < deep: continue
            b4 = (t >= t[i] - 0.5) & (t <= t[i] - 0.1); af = (t >= t[i] + 0.5) & (t <= t[i] + 1.2)
            if b4.sum() < 3 or af.sum() < 3: continue
            if np.linalg.norm(np.median(foot[af], 0) - np.median(foot[b4], 0)) / np.median(h[b4]) < SERVE_GO: continue
            mate = [still(S[o], t[i] - 1.2, t[i] - 0.2) for o in S if o != who]
            if any(m is not None and m[0] > SERVE_MATE for m in mate): continue
            if best is None or t[i] > best: best = float(t[i])
    return round(best, 2) if best is not None else None


def first_seen(tr, near, a, b):
    """The first moment in [a, b] at which the tracker holds a near player: a clip that opens on an empty court starts
    there (25 November 2026: three seconds of empty court before a rally)."""
    ts = []
    for who in near:
        p = tr['players'].get(str(who))
        if not p: continue
        f = np.array(p['f']) / tr['fps'] + tr['t0']
        # held: 15 frames or more in the next second (one stray frame on an empty court is not a player)
        for t in f[(f >= a) & (f <= b)]:
            if ((f >= t) & (f < t + 1.0)).sum() >= 15: ts.append(float(t)); break
    return min(ts) if ts else a


def held_share(tr, near, a, b):
    """How much of [a, b] the tracker holds the near pair: frames held over two players' frames. Pure."""
    n = max(int((b - a) * tr['fps']), 1) * 2; held = 0
    for who in near:
        p = tr['players'].get(str(who))
        if p:
            f = np.array(p['f']) / tr['fps'] + tr['t0']; held += int(((f >= a) & (f <= b)).sum())
    return held / n


# Everyone on the court, from the detector's boxes (27 November 2026, the whole film of that morning): the tracker
# keeps a far player only when it is sure of the name, and it can name a near pair wrongly, so it cannot say that a
# half of the court is empty. The boxes of match/kf (3 a second) and court.zone can. Measured on that film: the six
# points had a player in each half for 87 to 100% of the rally and 8 to 22 ball flights in each 10 s; a break that the
# sound called "Long rally" (the far half empty, two players who walk back and talk) had 44% and 3.0.
BOTH_HALVES = 0.7       # a point: a player in each half for this share of the rally, or more
FLIGHTS_10S = 5.0       # and this many ball flights in each 10 s, or more (when the ball step ran)
ON_COURT_KEEP = 0.8     # three whole players or more on the court for this share: the players are in the picture
EDGE = 8                # px: a box this close to the left, right or bottom edge is a player cut off by the picture
WHOLE_KEEP = 6          # the full reel: its longest points, at most (a reel of three to four minutes)


def court_counts(M):
    """[(t, players in the far half, players in the near half, near players not cut off by the picture's edge)] for
    each frame of match/kf, or None without the files (dets.jsonl of the detector, kf_times.txt). A box counts when the
    detector is 0.45 sure or more (as cands.py). A near player cut off at the edge plays, but is not in the picture
    (25 November 2026: legs at the bottom edge, an arm and a racket at the side, and the far pair small)."""
    if not (os.path.exists(f'{M}/dets.jsonl') and os.path.exists(f'{M}/kf_times.txt')): return None
    from court import zone
    times = [float(x) for x in open(f'{M}/kf_times.txt') if x.strip()]
    out = []
    for line, t in zip(open(f'{M}/dets.jsonl'), times):
        bs = [b for b in json.loads(line)['d'] if b[4] >= 0.45]; z = [zone(b, t=t) for b in bs]
        whole = sum(1 for b, k in zip(bs, z) if k == 'near' and b[0] > EDGE and b[2] < 1920 - EDGE and b[3] < 1080 - EDGE)
        out.append((t, z.count('far'), z.count('near'), whole))
    return out


def on_court(cc, a, b):
    """The share of the frames in [a, b] with a player in each half, and with three whole players or more. Pure."""
    w = [x[1:] for x in (cc or []) if a <= x[0] <= b]
    if not w: return None
    return {'both': sum(f >= 1 and n >= 1 for f, n, _ in w) / len(w), 'three': sum(f + k >= 3 for f, _, k in w) / len(w), 'frames': len(w)}


def first_on_court(cc, a, b, k=2):
    """The first frame in [a, b] with k players or more on the court, or None. Pure."""
    return next((x[0] for x in (cc or []) if a <= x[0] <= b and x[1] + x[2] >= k), None)


def not_a_point(oc, flights, a, b):
    """Why [a, b] is not a point, or None: the far or the near half empty for much of it, or too few ball flights
    (`flights`: the flight starts, or None when the ball step did not run). Pure."""
    if oc and oc['frames'] >= 3 and oc['both'] < BOTH_HALVES: return 'half_empty'
    if flights is not None and b - a >= 3.0 and 10 * len(flights) / (b - a) < FLIGHTS_10S: return 'few_flights'
    return None


REACTION_MIN_UP = 0.35      # wrists above shoulders in >=35% of frames (excludes walking, looking around, picking up a ball)
REACTION_MIN_MOVE = 0.035   # clear energetic arm motion relative to body height


def reaction(tr, near, dead, end, misses=None):
    """The near player who celebrates most in the seconds after the ball is dead (fist pump, arms up): the close look
    of the editor's reel. Requires hands raised above shoulder height (`up >= REACTION_MIN_UP`) and energetic motion
    (`move >= REACTION_MIN_MOVE`) so walking forward, looking around, or bending over to pick up a ball never become
    slow-motion clips. None when nobody genuinely celebrates or is cleanly framed."""
    import closeup
    ranked = []
    for who in near:
        p = tr['players'].get(str(who))
        if not p: continue
        f = np.array(p['f']); t = f / tr['fps'] + tr['t0']; m = (t >= dead + 0.2) & (t <= min(end, dead + 3.0))
        if m.sum() < 15: continue
        kp = np.array(p['kp'])[m]; bx = np.array(p['box'])[m]; h = max(float(np.median(bx[:, 3] - bx[:, 1])), 1.0)
        ok = (kp[:, 9, 2] > 0.3) & (kp[:, 10, 2] > 0.3) & (kp[:, 5, 2] > 0.3) & (kp[:, 6, 2] > 0.3)
        if ok.sum() < 8: continue
        w = kp[ok][:, [9, 10], :2]; move = float(np.abs(np.diff(w, axis=0)).sum(axis=(1, 2)).mean() / h)
        up = float(((kp[ok][:, [9, 10], 1] < kp[ok][:, [5, 6], 1]).any(axis=1)).mean())
        if up < REACTION_MIN_UP or move < REACTION_MIN_MOVE:
            continue
        score = move * (1 + up)
        if score > 0: ranked.append((score, int(who), float(t[m][0])))
    for score, who, first in sorted(ranked, reverse=True):
        t0 = round(first, 2)
        while t0 <= dead + 3.0:
            t1 = round(min(t0 + 2.4, end), 2)
            if t0 > first and t1 - t0 < 1.2: break      # a later start keeps 1.2 s at least; the first one is as it was
            if closeup.framed(tr, who, t0, t1)['ok']: return {'who': who, 't0': t0, 't1': t1}
            t0 = round(t0 + 0.2, 2)
        print(f'reaction: player {who} is not in the window of a close look after {dead}')
        if misses is not None: misses.append(who)
    return None


def replay_framed(tr, who, t_, before=1.5, after=1.0, min_share=None, min_tail=None, tall_zoom_cap=None):
    """Whether the replay of the hit at t_ shows its player (closeup.framed), from the moment the tracker holds him, as
    reel_points.py cuts it. When `min_share`/`min_tail` are given (auto replays), rejects clips where the player leaves
    the visible tall crop in the final frames (AH37 Clips 1 & 5). Pure."""
    import closeup
    first = held_from(tr, who, t_ - before, t_ + after)
    if first is None:
        return False
    a_w, b_w = max(t_ - before, first), t_ + after
    z = closeup.zoom_for(tr, who, a_w, b_w)
    if tall_zoom_cap is not None:
        z = min(z, float(tall_zoom_cap))
    q = closeup.framed(tr, who, a_w, b_w, zoom=z)
    if not q['ok']:
        return False
    if min_share is not None and q['share'] < float(min_share):
        return False
    if min_tail is not None and q.get('tail', 1.0) < float(min_tail):
        return False
    return True


def replay_of(tr, c, ball, hits, serve, dead, start, end, net_y=None):
    """The replay of a clip: its last shot, when it is proven (last_shot.py) and a window shows it whole (closeup.fit_shot). c: the clip of clips.json;
    ball: (flights, t0, fps); hits: hits_of of the clip. -> ({'who', 't', 'before', 'after', 'zoom', 'wrist'}, '') or (None, why). It ends when the ball
    has landed, not with the ball in the air. Pure but for closeup."""
    import closeup
    fl, bt0, bfps = ball
    if not c.get('names_sure', True) or not tr.get('ends_sure', True): return None, 'it is not proven who is who in this clip'
    shot, why = last_shot.last_shot(tr, fl, bfps, bt0, lambda t: ball_hit_player(tr, fl, bfps, bt0, c['near'], t, net_y=net_y, return_time=True), [h[0] for h in hits], serve, dead, end, net_y)
    if not shot: return None, why
    who, t = shot['who'], shot['t']; ws = wrist_speed(tr, who, t)
    if ws < MIN_REPLAY_WRIST_SPEED: return None, 'the pose shows no swing at the last shot'       # standing still, or the back to the camera
    a, b = max(start, t - 1.05), min(end, max(t + 1.15, shot['until'])); first = held_from(tr, who, a, b)
    if first is None or b - first < 1.5: return None, 'the tracker holds the player for too short a time'
    before, after = round(t - max(a, first), 2), round(b - t, 2)
    if not replay_framed(tr, who, t, before=before, after=after, min_share=0.80, min_tail=0.80, tall_zoom_cap=1.0): return None, 'the player does not stay in the window'
    zoom, why = closeup.fit_shot(tr, who, t - before, t + after, t)
    if why: return None, why
    return {'who': int(who), 't': t, 'before': before, 'after': after, 'zoom': zoom, 'wrist': ws * (1 + max((h[1] for h in hits if abs(h[0] - t) <= 0.2), default=0) / 20)}, ''


def ball_replay_of(tr, ball, serve, dead, start, end, hits=None):
    """A ball-following slow replay, for a rally without a replay with a name. Names nobody and never falls back to a player.
    -> ({'on': 'ball', 't0', 't1', 't', 'before', 'after', 'seen', 'hit', 'ends', 'start_room'}, '') or (None, why). Pure."""
    fl, bt0, bfps = ball
    sounds = [h[0] for h in hits] if hits else None
    got, why = last_shot.ball_replay(tr, fl, bfps, bt0, serve, dead, start, end, sounds=sounds)
    if not got: return None, why
    a, b = got['t0'], got['t1']; mid = round(0.5 * (a + b), 2)
    out = {'on': 'ball', 't0': a, 't1': b, 't': mid, 'before': round(mid - a, 2), 'after': round(b - mid, 2), 'seen': got['seen'], 'hit': got['hit'], 'ends': got['ends'], 'start_room': got['start_room']}
    return out, ''


def replay_or_ball(tr, c, ball, hits, serve, dead, start, end, net_y=None, cut_ball=None):
    """The one replay that a rally can have: its last shot with the name, or, when nobody can prove the hitter or that replay cannot be made (the window, the pose), the end of the rally on
    the ball, without a name. ball: the flights as everything reads them (tallfollow.flights_of). cut_ball: those with the ways that were cut (`ball_for_replay`), for the replay on the ball
    alone: a cut must never choose a name. Without it that one reads `ball` too. -> (the replay with a name or None, the ball replay or None, why there is none)."""
    got, why = replay_of(tr, c, ball, hits, serve, dead, start, end, net_y)
    if got: return got, None, ''
    bgot, bwhy = ball_replay_of(tr, ball if cut_ball is None else cut_ball, serve, dead, start, end, hits=hits)
    return None, bgot, '' if bgot else bwhy if bwhy == why else f'{why}; no ball replay: {bwhy}'


def ball_for_replay(path):
    """(flights, t0, fps) of a ball file for the slow replay on the ball, for its choice and for its window (render.py): with the long ways of the ball that balllink.py keeps for it beside the flights (`flights_for_replay`).
    The clock is that of the same file. An older file has none, and what is empty or no list of flights is none: then `tallfollow.flights_of`, as everything else reads the file, also where that stops."""
    import tallfollow
    number = lambda v: isinstance(v, (int, float)) and np.isfinite(v)
    flight = lambda f: (len(f['pts']) > 0 and all(len(q) >= 3 and all(map(number, q)) for q in f['pts'])
                        and all(f.get(k) is None or number(f[k]) for k in ('travel', 'body')) and f.get('cut') in (None, 'start', 'end'))
    try:
        with np.load(path) as d: fl, t0, fps = json.loads(str(d['flights_for_replay'])), float(d['t0']), float(d['fps'])
        if fl and all(map(flight, fl)) and np.isfinite(t0) and np.isfinite(fps) and fps > 0: return fl, t0, fps
    except Exception: pass      # whatever is wrong with it, also another kind of thing where a list, a flight or a place should be: the old read decides
    return tallfollow.flights_of(path)


def ball_replay_after(M, p):
    """The ball replay of a planned point, measured again in the times that its clip has now (score_bridge.refine_fastreel_points trims the clips). -> as `ball_replay_of`."""
    if not os.path.exists(p.get('track') or ''): return None, 'the ball is not seen'
    with open(p['track']) as f: tr = json.load(f)
    return ball_replay_of(tr, ball_for_replay(f"{M}/ball/{p['id']}.npz"), p['serve_t'], p['dead_t'], p.get('start_t', p['serve_t'] - 1.5), p['end'], hits=[(t,) for t in p.get('hits') or []])


def choose_replays(cands, ball_cands, kept, pair_of, cap):
    """Which rallies get their replay: [(n, who or None, replay)], `cap` at most. cands: [(wrist, n, who, replay)], the fastest wrists first and the two pairs in turn, a player without a replay
    first; then ball_cands: [(seen, seconds, n, replay)], the best seen ball first. One in a rally. kept(n): the clip stays in the reel; pair_of(n, who): 0 or 1. Pure."""
    used = set(); chosen = []; by_team = {0: [], 1: []}; seen_who = set()
    for sp, n, who, t_ in sorted(cands, key=lambda c: (-c[0], c[1])):
        if sp > 0 and kept(n): by_team[pair_of(n, who)].append((n, who, t_))
    for k in range(64):
        if len(chosen) >= cap or not (by_team[0] or by_team[1]): break
        q = by_team[k % 2] or by_team[(k + 1) % 2]
        # a player who has no replay yet goes first in the pair's turn
        q.sort(key=lambda c: c[1] in seen_who)
        n, who, t_ = q.pop(0)
        if n in used: continue
        used.add(n); chosen.append((n, who, t_)); seen_who.add(who)
    for _, _, n, rep in sorted(ball_cands, key=lambda c: (-c[0], -c[1], c[2])):
        if len(chosen) >= cap: break
        if n in used or not kept(n): continue
        used.add(n); chosen.append((n, None, rep))
    return chosen


MIN_REPLAY_WRIST_SPEED = 0.08  # player-heights per frame (~2.4 heights/s at 30 fps): real swing, never standing still


def ball_hit_player(
    tr,
    flights,
    bfps,
    bt0,
    near_ids,
    t_,
    max_dist=210.0,
    time_tol=0.18,
    endpoint_tol=0.22,
    min_travel=80.0,
    net_y=None,
    min_near_h=190.0,
    max_body=0.55,
    min_far_end_dist=150.0,
    return_time=False,
):
    """Return the near player id who actually struck the ball at time `t_`, or:
      - `None` if no real ball flight exists within `time_tol` seconds of `t_` (no ball evidence),
      - `-1` if a ball flight IS present near `t_` but no near player made contact (e.g. far-court shot, ball flying
        overhead mid-flight, body-clutter blob, or a player standing/running without hitting — AH36/AH37/AH38).

    `balllink.py` breaks flights at direction changes (racket hits, bounces, glass), so real contacts occur near a
    flight start/end (`endpoint_tol`), on a clean non-body flight (`body <= max_body`) whose opposite end travels
    `>= min_far_end_dist` away from the player, and within `max_dist` (and `0.95 * box_h`) of a real near-court
    player's wrists or upper body at the ball sample's own timestamp `tb`. Pure."""
    if not flights or not tr or not near_ids or not bfps or float(bfps) <= 0:
        return (None, None) if return_time else None
    bfps_f = float(bfps)
    bt0_f = float(bt0)
    t_f = float(t_)
    best_b = None
    any_near_time = False
    for fl in flights:
        trv = fl.get('travel')
        if trv is not None and float(trv) < float(min_travel):
            continue
        body_v = fl.get('body')
        if body_v is not None and float(body_v) > float(max_body):
            continue
        pts = fl.get('pts') or []
        if not pts:
            continue
        f_first = float(fl['f0']) if fl.get('f0') is not None else float(pts[0][0])
        f_last = float(fl['f1']) if fl.get('f1') is not None else float(pts[-1][0])
        t_first = bt0_f + f_first / bfps_f
        t_last = bt0_f + f_last / bfps_f
        multi_pt = len(pts) >= 4
        p_first = (float(pts[0][1]), float(pts[0][2])) if len(pts[0]) >= 3 else None
        p_last = (float(pts[-1][1]), float(pts[-1][2])) if len(pts[-1]) >= 3 else None
        for pt in pts:
            if len(pt) < 3:
                continue
            tb = bt0_f + float(pt[0]) / bfps_f
            dt = abs(tb - t_f)
            if dt <= float(time_tol):
                any_near_time = True
                if multi_pt and min(abs(tb - t_first), abs(t_last - tb)) > float(endpoint_tol):
                    continue
                if best_b is None or dt < best_b[0]:
                    far_end = None
                    if multi_pt and p_first is not None and p_last is not None:
                        far_end = p_last if abs(tb - t_first) <= abs(t_last - tb) else p_first
                    best_b = (dt, tb, float(pt[1]), float(pt[2]), far_end)
    if best_b is None:
        r_miss = -1 if any_near_time else None
        return (r_miss, None) if return_time else r_miss
    _, tb, bx, by, far_end = best_b
    if net_y is not None and by < float(net_y) - 140.0:
        return (-1, None) if return_time else -1
    fps_tr = float(tr.get('fps') or 30.0)
    t0_tr = float(tr.get('t0') or 0.0)
    best_who = None
    best_dist = float('inf')
    best_cap = float(max_dist)
    for who in near_ids:
        p = (tr.get('players') or {}).get(str(who))
        if not p or not p.get('f') or not p.get('box'):
            continue
        fs = p['f']
        bxs = p['box']
        kps = p.get('kp')
        closest = None
        for idx_f, (f_i, box) in enumerate(zip(fs, bxs)):
            tf = t0_tr + float(f_i) / fps_tr
            dt = abs(tf - tb)
            if dt <= 0.15 and (closest is None or dt < closest[0]):
                closest = (dt, box, kps[idx_f] if (kps and idx_f < len(kps)) else None)
        if closest is None:
            continue
        x0, y0, x1, y1 = [float(v) for v in closest[1][:4]]
        box_h = max(1.0, y1 - y0)
        if net_y is not None and (y1 < float(net_y) - 10.0 or box_h < float(min_near_h)):
            continue
        px = 0.5 * (x0 + x1)
        py = y0 + 0.35 * box_h
        if far_end is not None:
            far_d = ((far_end[0] - px) ** 2 + (far_end[1] - py) ** 2) ** 0.5
            if far_d < float(min_far_end_dist):
                continue
        dist = ((bx - px) ** 2 + (by - py) ** 2) ** 0.5
        kp_i = closest[2]
        if kp_i is not None and len(kp_i) > 10:
            for w_idx in (9, 10):
                if len(kp_i[w_idx]) >= 3 and float(kp_i[w_idx][2]) > 0.3:
                    wd = ((bx - float(kp_i[w_idx][0])) ** 2 + (by - float(kp_i[w_idx][1])) ** 2) ** 0.5
                    if wd < dist:
                        dist = wd
        cap_i = min(float(max_dist), max(120.0, 0.95 * box_h))
        if dist < best_dist:
            best_dist = dist
            best_who = int(who)
            best_cap = cap_i
    if best_who is not None and best_dist <= best_cap:
        return (best_who, round(float(tb), 2)) if return_time else best_who
    return (-1, None) if return_time else -1


def has_continuous_early_play(spans, eng_serve_t, serve_t, max_gap_s=1.2):
    """Return True ONLY when a ball flight before `serve_t` represents continuous rally play rather than
    isolated pre-serve ball bounces while walking to the baseline (Step AH34/AH36: isolated bounces with
    >1.2 s pauses before real serve). Pure."""
    if not spans:
        return False
    ordered = sorted((float(a), float(b)) for a, b in spans if float(b) > float(a))
    early = [(a, b) for a, b in ordered if float(eng_serve_t) - 0.3 <= a <= float(serve_t) - 0.6]
    if not early:
        return False
    # Check whether any early flight is either long (>= 1.8 s) or chains continuously (gaps <= max_gap_s) into serve_t.
    for a, b in early:
        if (b - a) >= 1.8:
            return True
    # Walk backward from serve_t: a chain of flights with <= max_gap_s pauses reaches back into [eng_serve_t, serve_t - 0.6].
    reach = float(serve_t)
    for a, b in reversed(ordered):
        if a > reach + 0.3:
            continue
        if b >= reach - float(max_gap_s):
            reach = min(reach, a)
            if reach <= float(serve_t) - 0.6 and reach >= float(eng_serve_t) - 0.3:
                return True
    return False


def meter_of(clips, times, hr):
    """A player's heart rate on the reel's clock: the phone sends where each clip sits in the film and when the film
    began (meta.json "times"), the watch gives one value a minute (hr.json). Pure."""
    import datetime as dt
    if not hr or not times or len(times.get('clips', [])) != len(clips) or not times.get('recordedAt'): return None
    zone = dt.timezone(dt.timedelta(hours=7)) if hr.get('zone') == 'Asia/Bangkok' else dt.timezone.utc
    start = dt.datetime.fromisoformat(times['recordedAt'].replace('Z', '+00:00')).astimezone(zone)
    rows = {r['t']: r['bpm'] for r in hr.get('rows', [])}
    series = []
    for c, (fa, fb) in zip(clips, times['clips']):
        t = c['a']
        while t <= c['b']:
            w = start + dt.timedelta(seconds=fa + (t - c['a']))
            v = rows.get(w.strftime('%H:%M'))
            if v is not None: series.append([round(t, 2), v])
            t += 5.0
    return {'label': f"{hr.get('player', '').upper()} BPM", 'series': series} if series else None


WIDE_ZOOM = 1.5          # the slow look of a far player's winner: half as close as a close look


def plain_names(names):
    """{track: name} in one normal form (honest.name_words). A name that two players share is '': it says nobody. Pure."""
    import honest
    out = {k: ' '.join(honest.name_words(v)) for k, v in (names or {}).items()}
    return {k: v if list(out.values()).count(v) == 1 else '' for k, v in out.items()}


def key_shot(tr, names, shot):
    """The slow look of a key point: the shot the key names, and no other (the owner, 6 December 2026: the slow looks
    showed a serve, a player who walks back, a return in the middle of the rally; it must be the shot that wins the
    point or the last save). `shot`: {"t": the contact (clip time), "who": the player's name in this match};
    `names`: {track: name} (match-<m>.json). None when the key names no shot, the name is not a player of the match,
    or the tracker does not hold the player. A far player is a small figure, so the look is wider ("wide", "zoom":
    WIDE_ZOOM) and not a close look: no slow look is better than a wrong one. Pure but for closeup."""
    if not shot or shot.get('t') is None: return None
    names, shot = plain_names(names), dict(shot, who=plain_names({0: shot.get('who')})[0])
    who = next((int(k) for k, v in (names or {}).items() if v and v == shot.get('who')), None)
    if who is None: return None
    out = {'who': who, 't': round(float(shot['t']), 2), 'before': 1.5, 'after': 1.0, 'from': 'key'}
    if replay_framed(tr, who, shot['t']): return out
    # A winner at the far end: the player is small, so no close look. A wider slow look (WIDE_ZOOM, which shows the
    # player, the ball and the half of the court) when the tracker holds the player for the whole of it and the player
    # is in the window but small. A near player whom the edge of the picture cuts gets none: on 6 December 2026 the
    # wider look of such a player showed an empty court and a shoulder in the corner.
    import closeup
    first = held_from(tr, who, shot['t'] - 1.5, shot['t'] + 1.0)
    if first is None or first > shot['t'] - 1.0: return None
    q = closeup.framed(tr, who, max(shot['t'] - 1.5, first), shot['t'] + 1.0)
    if q['share'] >= closeup.SHARE and q['tall'] < closeup.TALL: return dict(out, wide=True, zoom=WIDE_ZOOM)
    return None


def key_title(length, hits):
    """The title of a point from a 4K key: '' when it is not a long rally. Long: 10 s or more from the played serve to
    the dead ball (the key), and the sound hears a rally in it (rally_title's rules, or 6 hits; 10 hits for 20 s or
    more). The seconds come from the key, not from the hits: the phone hears about half of them, and on 3 December
    2026 a point of 12.0 s by the key was called a "9-second rally" from its first to its last heard hit. Pure."""
    if length < 10: return ''
    if rally_title(hits) or len(hits) >= (10 if length >= 20 else 6): return f'{int(round(length))}-second rally'
    return ''


def cheer_of(pts, cheers):
    """Each kept point its own cheer, in the order of the reel: {index into pts: file}. cheers.py refuses a cheer used
    twice. The 3 December 2026 reel kept 14 points and there are 12 cheers: the list wrapped, and the job stopped. When
    there are more points than cheers, the shortest rallies get none (the owner, 5 December 2026: a sound only where it
    fits; none is better than a wrong one). Pure."""
    kept = [n for n, p in enumerate(pts) if p is not None]
    if not cheers: return {}
    if len(kept) > len(cheers):
        kept = sorted(sorted(kept, key=lambda n: -(pts[n]['dead_t'] - pts[n]['serve_t']))[:len(cheers)])
    return {n: cheers[k] for k, n in enumerate(kept)}


def note_place(what):
    """Where a key's note puts its player: ('near' | 'far' | None, 'left' | 'right' | None). Pure."""
    w = (what or '').lower()
    end = 'near' if 'near' in w else 'far' if 'far' in w else None
    side = 'left' if 'left' in w else 'right' if 'right' in w else None
    return end, side


def near_on_side(tr, near, t, side):
    """The near player on `side` ('left' or 'right' of the picture) at time t: the one whose box is more to that
    side, from the boxes within 0.3 s of t. None when the tracker holds fewer than two of them there. Pure."""
    xs = {}
    for who in near:
        p = tr['players'].get(str(who))
        if not p: continue
        f = np.array(p['f']) / tr['fps'] + tr['t0']; m = np.abs(f - t) <= 0.3
        if m.any(): bx = np.array(p['box'])[m]; xs[int(who)] = float(np.median((bx[:, 0] + bx[:, 2]) / 2))
    if len(xs) < 2 or side not in ('left', 'right'): return None
    return (min if side == 'left' else max)(xs, key=xs.get)


def key_reaction(tr, near, notes, end, names=None):
    """The close look from the 4K key (the owner, 5 December 2026: a close look only shows a face with an emotion,
    never a back or a walk). `notes`: the key's notes of a player's emotion after the point ({"t", "what"}, clip times).
    Only a near player (a far one is a blur), the one the note names, from 0.4 s before the note for 2.4 s, and only
    when the window shows the player (closeup.framed). None when no note gives one. Pure but for closeup."""
    import closeup
    names = plain_names(names)
    for n in notes or []:
        if n.get('who') is not None:        # the note names the player (a recheck of the key): a near player only
            n = dict(n, who=plain_names({0: n['who']})[0])
            who = next((int(k) for k, v in (names or {}).items() if v and v == n['who'] and int(k) in [int(x) for x in near]), None)
        else:
            e, side = note_place(n.get('what'))
            if e != 'near': continue
            who = near_on_side(tr, near, n['t'], side)
        if who is None: continue
        t0 = round(max(n['t'] - 0.4, 0.0), 2); t1 = round(min(t0 + 2.4, end), 2)
        if t1 - t0 >= 1.2 and closeup.framed(tr, who, t0, t1)['ok']: return {'who': who, 't0': t0, 't1': t1, 'from': 'key'}
    return None


def engine_timing_fallback(a, b, hs, eng_pt):
    """Clip-time `(serve, last, dead, hits)` anchored to a proven score-engine point inside `[a, b]`. Pure."""
    serve = round(max(a + 0.05, float(eng_pt['serve_t'])), 2)
    dead = round(min(b - 0.3, float(eng_pt['dead_t'])), 2)
    if dead <= serve + 0.15:
        dead = round(min(b - 0.1, serve + 0.5), 2)
    last = round(max(serve + 0.5, min(float(eng_pt.get('last_t') or (dead - 0.75)), dead - 0.25)), 2)
    if last > dead:
        last = dead
    r = [h for h in (hs or []) if serve - 0.3 <= h[0] <= dead + 0.01]
    return serve, last, dead, r


def planned_times(plan, a, b, hs):
    """Clip-time `(serve, last, dead, hits)` of a clip whose rally the point finder found (match/plan-points.json). The
    sound does not move them: it hears half of the hits, and the finder read the picture too. Whatever the plan
    says, they are in order and in the clip: the serve, 0.5 s or more to the dead ball (a shorter clip: its end), and the last hit between them. Pure."""
    serve = round(max(a, min(max(a + 0.05, float(plan['serve_t'])), b - 0.8)), 2)
    dead = round(max(min(b - 0.3, float(plan['dead_t'])), min(serve + 0.5, b)), 2)
    last = round(min(max(serve + 0.5, dead - 0.75), dead), 2)
    return serve, last, dead, [h for h in (hs or []) if serve - 0.3 <= h[0] <= dead + 0.01]


TITLE_FROM = 20.0      # s between the found serve and the found dead ball


def planned_title(length):
    """The title of a clip that the point finder planned, from the seconds between its serve and its dead ball. It never says a number: on a film
    that the finder did not know, an end that it called 0.79 sure was about 5 s late, so "16-second rally" was a rally of about 11 s. From 20 s on it is
    "Long rally": that is a rally of about 15 s or more even then. The honest rule of rally_rank.py checks it once more. Pure."""
    return 'Long rally' if length >= TITLE_FROM else ''


def main():
    video, reqf, outf = sys.argv[1:4]
    Z = os.environ['HL_HOME']; M = f'{Z}/match'
    REQ = json.load(open(reqf)); C = json.load(open(f'{M}/clips.json'))['clips']
    raw = f'{M}/sound16k.raw'
    if not os.path.exists(raw):
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', video, '-vn', '-ac', '1', '-ar', str(SR), '-f', 's16le', raw], check=True)
    x = np.fromfile(raw, np.int16).astype(np.float32) / 32768
    multi = len(REQ['matches']) > 1
    # the 4K key of a person or a model (5 December 2026): each clip's played serve, dead ball, end and reactions, on the
    # clip clock; it decides the clip's limits, its title and its close look (ROADMAP item 5, the owner's review)
    KEY = json.load(open(f'{M}/key-points.json')) if os.path.exists(f'{M}/key-points.json') else None
    # the rally of each clip from the point finder (fastreel.py, "plan": "points"): its serve and its end hold, and no check of the sound drops it
    PLAN = json.load(open(f'{M}/plan-points.json')) if os.path.exists(f'{M}/plan-points.json') else {}
    SC_ENG = json.load(open(f'{M}/score-engine.json')) if os.path.exists(f'{M}/score-engine.json') else None
    SC_SETS = json.load(open(f'{M}/score-sets.json')) if os.path.exists(f'{M}/score-sets.json') else None
    ST_LIST = (json.load(open(f'{M}/stretches.json')).get('stretches') or []) if os.path.exists(f'{M}/stretches.json') else []
    FLM_PATH = os.environ.get('FILM') or f'{Z}/film.json'
    FLM_LIST = (json.load(open(FLM_PATH)).get('clips') or []) if os.path.exists(FLM_PATH) else []
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sb = None
    if ST_LIST and FLM_LIST and (SC_ENG or SC_SETS):
        import score_bridge as sb
    score_of = sb.own_match_score(REQ, SC_ENG or SC_SETS)[0] if sb else None      # an upload with more matches: which one the score is of
    net_y = 570.0
    far_top_y = None
    if os.path.exists(f'{M}/court.json'):
        try:
            import court_file
            _cj = court_file.load_court(f'{M}/court.json')
            net_y = float(_cj.get('NET_FOOT_Y', 570))
            far_top_y = float(_cj['FAR_TOP_Y']) if _cj.get('FAR_TOP_Y') is not None else None
        except Exception as e:
            net_y = 570.0
            ways_out.say('net line', 'the net of an average court', f'court.json: {type(e).__name__}: {str(e)[:200]}')
    else:
        try:
            from court import NET_FOOT_Y as net_y, FAR_TOP_Y as far_top_y
        except Exception:
            net_y = 570.0
    _vpairs, _nfeet = [], []
    for _ci, _cc in enumerate(C):
        _vpairs.extend(_ball_vertical_pairs(f'{M}/ball/c{_ci}.npz'))
        _trf = f'{M}/tracks/c{_ci}.json'
        if os.path.exists(_trf):
            try:
                _tr = json.load(open(_trf))
                for _w in (_cc.get('near') or []):
                    _pl = (_tr.get('players') or {}).get(str(_w)) or {}
                    for _bx in (_pl.get('box') or []):
                        if len(_bx) >= 4 and (float(_bx[3]) - float(_bx[1])) >= 120.0:
                            _nfeet.append(float(_bx[3]))
            except Exception as e:
                ways_out.say('tracks', 'the net line without the feet in this clip', f'c{_ci}.json: {type(e).__name__}: {str(e)[:200]}')
    _raw_net_y = net_y
    net_y = effective_net_y(net_y, flight_ys=_vpairs, near_feet_ys=_nfeet, far_top_y=far_top_y)
    if abs(net_y - _raw_net_y) >= 1.0:
        print(f'net_y refined from court.json {_raw_net_y:.1f} -> {net_y:.1f} ({len(_vpairs)} cross-court flights, {len(_nfeet)} near feet)')
    cc = court_counts(M)       # everyone on the court, each frame of match/kf (None without the detector's files)
    pts, cands, ball_cands, no_replay = [], [], [], {}      # no_replay: clip -> why its last shot is not shown again
    left = []       # what was left out and why (points.json "left_out"; missing.py says it on the match page)
    for n, c in enumerate(C):
        a, b = c['a'], c['b']; trf = f'{M}/tracks/c{n}.json'
        eng_pt = sb.engine_point_for_clip(n, ST_LIST, FLM_LIST, SC_ENG, SC_SETS) if sb else None
        if eng_pt and multi and not (c.get('match_sure', True) and c['match'] == score_of): eng_pt['set_point'] = False      # the score is not known to be of this clip's match
        hs = hits_of(x, a + 0.05, b - 0.05); sl = rally(hs)
        used_eng = False
        ball_verified_serve = False
        f_recs = ball_flight_records(f'{M}/ball/c{n}.npz', a, net_y=net_y)
        spans = [(r[0], r[1]) for r in f_recs] if f_recs is not None else None
        plan = PLAN.get(f'c{n}')
        if plan:
            serve, last, dead, r = planned_times(plan, a, b, hs)
        elif not sl:      # no rally in the sound: fall back to a proven engine point if one lives in this clip
            if eng_pt:
                serve, last, dead, r = engine_timing_fallback(a, b, hs, eng_pt); used_eng = True
                chain_s = first_rally_chain_start(f_recs, a, dead, base_serve=serve)
                if chain_s is not None and ((chain_s > serve + 0.8 and chain_s <= dead - 2.0) or (serve > chain_s + 1.5 and chain_s >= a + 0.3)):
                    print(f'c{n}: serve from first net-crossing rally chain at {chain_s} (engine said {serve})')
                    serve = chain_s; ball_verified_serve = True
                    last = round(max(serve + 0.5, last), 2)
                    r = [h for h in hs if serve - 0.3 <= h[0] <= dead + 0.01]
                print(f'c{n}: short/quiet proven point anchored to engine ({serve}-{dead}, set_point={eng_pt.get("set_point")})')
            else:
                print(f'c{n} has no rally: left out'); pts.append(None); left.append({'id': f'c{n}', 'why': 'no_rally'}); continue
        else:
            serve, last = sl
            serve = after_idle(spans, serve, last)
            rally_hi = max(last, float(eng_pt['dead_t']) if eng_pt else last)
            base_s = float(eng_pt['serve_t']) if (eng_pt and abs(float(eng_pt['serve_t']) - serve) <= 2.5) else serve
            chain_s = first_rally_chain_start(f_recs, a, rally_hi, base_serve=base_s)
            if chain_s is not None and ((chain_s > serve + 0.8 and chain_s <= rally_hi - 2.0) or (serve > chain_s + 1.5 and chain_s >= a + 0.3)):
                print(f'c{n}: serve from first net-crossing rally chain at {chain_s} (sound said {serve})')
                serve = chain_s
                ball_verified_serve = True
            if not ball_verified_serve and os.path.exists(trf):
                # a serve from the camera end well after the sound's first hit: what came before it was not play (25 November
                # 2026: 10 s of a ball fetched from the back glass and juggled, which the phone hears as hits and the ball
                # finder sees as flights). Within 2.5 s of the sound's serve it is the same serve, or the return.
                ps = pose_serve(json.load(open(trf)), c['near'], serve + 2.5, min(last - 4.0, serve + 15.0), net_y)
                if ps:
                    print(f'c{n}: the serve from the pose at {ps} (the sound said {serve})'); serve = ps
            r = [h for h in hs if serve - 0.01 <= h[0] <= last + 0.01]
            if len(r) < 2 or last - serve < 2.0:
                if eng_pt:
                    serve, last, dead, r = engine_timing_fallback(a, b, hs, eng_pt); used_eng = True
                    chain_s2 = first_rally_chain_start(f_recs, a, dead, base_serve=serve)
                    if chain_s2 is not None and ((chain_s2 > serve + 0.8 and chain_s2 <= dead - 2.0) or (serve > chain_s2 + 1.5 and chain_s2 >= a + 0.3)):
                        print(f'c{n}: serve from first net-crossing rally chain at {chain_s2} (engine said {serve})')
                        serve = chain_s2; ball_verified_serve = True
                        last = round(max(serve + 0.5, last), 2)
                        r = [h for h in hs if serve - 0.3 <= h[0] <= dead + 0.01]
                    print(f'c{n}: short proven point anchored to engine ({serve}-{dead}, set_point={eng_pt.get("set_point")})')
                else:
                    print(f'c{n} has no rally after the wait: left out'); pts.append(None); left.append({'id': f'c{n}', 'why': 'no_rally'}); continue
            elif eng_pt and eng_pt.get('set_point') and not ball_verified_serve and abs(serve - eng_pt['serve_t']) > 2.5:
                serve, last, dead, r = engine_timing_fallback(a, b, hs, eng_pt); used_eng = True
                print(f'c{n}: set-winning point anchored to engine ({serve}-{dead})')
            else:
                dead = round(min(last + 0.75, b - 0.3), 2)
                if eng_pt and (ball_verified_serve or eng_pt['dead_t'] > dead + 0.5 or abs(serve - eng_pt['serve_t']) > 2.5):
                    # AH33/AH34/AH36/AH37: when net-crossing serve chain / after_idle / pose_serve anchored serve past
                    # pre-serve walk-up or bounces, never drag serve backward into dead time; only extend dead_t!
                    early_ball = False if ball_verified_serve else has_continuous_early_play(spans, eng_pt['serve_t'], serve)
                    if (ball_verified_serve or (serve > eng_pt['serve_t'] + 0.8 and spans is not None)) and not early_ball:
                        ball_verified_serve = True
                        if eng_pt['dead_t'] > dead + 0.5:
                            dead = round(min(b - 0.3, float(eng_pt['dead_t'])), 2)
                            last = round(max(last, dead - 0.75), 2)
                            r = [h for h in hs if serve - 0.3 <= h[0] <= dead + 0.01]
                        print(f'c{n}: kept ball-verified serve {serve} (engine audio was {eng_pt["serve_t"]}, no continuous early play)')
                    else:
                        serve, last, dead, r = engine_timing_fallback(a, b, hs, eng_pt); used_eng = True
                        print(f'c{n}: anchored clip timing to 4K engine ({serve}-{dead}) so clip never cuts early')
        ball_verified_dead = False
        prefer_first = bool(eng_pt and eng_pt.get('set_point'))
        best_bounds = None if plan else best_single_rally_bounds(
            f_recs,
            a,
            dead,
            base_serve=serve,
            prefer_first=prefer_first,
        )
        if best_bounds is not None:
            b_srv, b_dead, is_split = best_bounds
            if is_split or b_srv > serve + 0.8 or b_srv < serve - 1.5 or b_dead < dead - 2.0 or (used_eng and abs(b_srv - serve) > 0.5):
                print(f'c{n}: ball-verified single rally bounds {b_srv}-{b_dead} (was {serve}-{dead}, split={is_split})')
                serve = b_srv
                dead = b_dead
                last = round(max(serve + 0.5, dead - (0.5 if is_split else 0.75)), 2)
                r = [h for h in hs if serve - 0.3 <= h[0] <= dead + 0.01]
                ball_verified_serve = True
                if is_split:
                    ball_verified_dead = True
        start = max(a + 0.05, serve - (0.9 if ball_verified_serve else 2.0 if plan else 1.2))
        oc = on_court(cc, serve, dead)
        why = not_a_point(oc, None if spans is None else [x for x, _ in spans if serve - 0.5 <= x <= dead], serve, dead)
        if why and plan: print(f'c{n}: kept, the point finder found it ({why}, {oc})')
        elif why:
            if eng_pt and not (why == 'half_empty' and oc and oc.get('both', 1.0) < 0.25):
                if ball_verified_serve or ball_verified_dead:
                    # Never undo a ball-verified serve anchor or two-point split when keeping a proven engine point!
                    print(f'c{n}: kept ball-verified proven point despite {why} ({serve}-{dead}, set_point={eng_pt.get("set_point")})')
                else:
                    serve, last, dead, r = engine_timing_fallback(a, b, hs, eng_pt); used_eng = True
                    start = max(a + 0.05, serve - 1.5)
                    oc = on_court(cc, serve, dead)
                    print(f'c{n}: kept proven point despite {why} ({serve}-{dead}, set_point={eng_pt.get("set_point")})')
            else:
                # every clip is a point (the v8 table): not a break that the sound heard as hits
                print(f'c{n} is not a point ({why}, {oc}): left out'); pts.append(None); left.append({'id': f'c{n}', 'why': 'no_rally'}); continue
        if os.path.exists(trf):
            tr_ = json.load(open(trf))
            # the boxes see everyone on the court, the tracker only the players it could name (27 November 2026: a
            # 40 s rally with all four players left out, because the tracker had named the near pair wrongly)
            keep_set_pt = bool(eng_pt and eng_pt.get('set_point') and (not oc or oc.get('both', 1.0) >= 0.4))
            if c.get('people', True) and not plan and not keep_set_pt and held_share(tr_, c['near'], serve, dead) < 0.25 and not (oc and oc['three'] >= ON_COURT_KEEP):
                # ("people": false: a fast reel, fastreel.py. The tracker knows nobody then, so it cannot say who is out of the picture.)
                # the near pair is out of the picture for most of the rally (25 November 2026: legs at the bottom
                # edge and an empty court; the good clips held the pair 42 to 50% of each rally, this one 14%)
                print(f'c{n} shows its players too little: left out'); pts.append(None); left.append({'id': f'c{n}', 'why': 'out_of_frame'}); continue
            # the clip opens when players are on the court: the near pair, or two players anywhere. A far pair that
            # serves while the near pair waits under the phone is play (27 November 2026: the clip began 2.7 s after
            # such a serve, at the first near player)
            seen = [x for x in (first_seen(tr_, c['near'], a, dead), first_on_court(cc, a, dead)) if x is not None]
            if seen and not plan:
                start = max(start, min(seen) - 0.3)
        start = round(max(a + 0.05, min(start, dead - 4.0)), 2)
        end = round(min(b - 0.05, dead + (2.5 if ball_verified_dead else 5.0)), 2)
        p = {'id': f'c{n}', 'match': f'{M}/match-{c["match"]}.json', 'start_t': start, 'serve_t': round(serve, 2), 'last_t': round(last, 2), 'dead_t': dead,
             'end': end, 'next_serve_t': round(b + 1.05, 2), 'track': trf, 'title': planned_title(dead - serve) if plan else rally_title([h[0] for h in r]),
             'sub': (f"Match {WORDS[c['match'] - 1] if c['match'] <= len(WORDS) else c['match']}" if multi and c.get('match_sure', True) else '' if plan else f'Point {n + 1}'), 'hits': [h[0] for h in r],
             'names_sure': c.get('names_sure', True), **({} if c.get('match_sure', True) else {'match_sure': False})}      # who.py: which match it is, is not sure
        if plan: p['planned'] = True      # its "sub" is empty: n counts the clips of the reel, and a viewer reads "Point 6" as the sixth point of the match
        if ball_verified_serve and eng_pt is not None:
            p['engine_serve_t'] = round(float(eng_pt['serve_t']), 2)
            p['ball_verified_serve'] = True
        if ball_verified_dead:
            p['ball_verified_dead'] = True
        if eng_pt and eng_pt.get('set_point'):
            p['set_point'] = True
            if not p.get('title'):
                p['title'] = 'Set point'
        k = (KEY or {}).get(f'c{n}')
        if k:       # one clip, one point: from the played serve to the dead ball, cut before the next point
            serve, dead = k['serve_t'], k['dead_t']
            r = [h for h in hs if serve - 0.3 <= h[0] <= dead + 0.01]
            start = round(max(a + 0.05, serve - 1.5), 2); end = round(min(b - 0.05, k['cut_t'], dead + 3.5), 2)
            title = key_title(k['len'], [h[0] for h in r])
            if not title and not k.get('special'):
                print(f'c{n}: the sound hears {len(r)} hits in {k["len"]} s, not a long rally: left out')
                pts.append(None); left.append({'id': f'c{n}', 'why': 'short'}); continue
            p.update(start_t=start, serve_t=round(serve, 2), last_t=round(dead - 0.75, 2), dead_t=round(dead, 2), end=end, title=title,
                     hits=[h[0] for h in r], key=True)
        pts.append(p)
        if os.path.exists(trf):
            tr = json.load(open(trf))
            misses = []
            if k: rx = key_reaction(tr, c['near'], k.get('react'), p['end'], json.load(open(f'{M}/match-{c["match"]}.json')).get('names'))
            elif os.environ.get('AUTO_REACT') == '1': rx = reaction(tr, c['near'], dead, end, misses)
            else: rx = None
            if rx: p['react'] = rx
            elif misses: left.append({'id': f'c{n}', 'why': 'closeup'})
            if k:       # a key point: only the shot the key names (key_shot), never the fastest wrist of the rally
                ks = key_shot(tr, json.load(open(f'{M}/match-{c["match"]}.json')).get('names'), k.get('shot'))
                if ks:
                    import closeup
                    ks['zoom'], why = closeup.fit_shot(tr, ks['who'], ks['t'] - ks['before'], ks['t'] + ks['after'], ks['t'], ks.get('zoom'), wide=bool(ks.get('wide')))
                    if why: no_replay[n] = why
                    else: p['replay'] = ks
                elif k.get('shot'): no_replay[n] = 'the tracker does not show the player whom the key names, at the shot that it names'
                continue
            import tallfollow
            _ball = f'{M}/ball/c{n}.npz'; got, bgot, why = replay_or_ball(tr, c, tallfollow.flights_of(_ball), hs, serve, dead, start, end, net_y, cut_ball=ball_for_replay(_ball))
            if got: cands.append((got.pop('wrist'), n, got['who'], got))
            elif bgot: ball_cands.append((bgot['seen'], dead - serve, n, bgot))
            else: no_replay[n] = why
    # the full reel keeps its longest points (the owner, 27 November 2026: "the clips should focus on the longest
    # rallies"). film_plan.js "longest" plans more stretches than the reel needs, because a third of a busy hall's
    # "rallies" are not points: the checks above leave those out, and here the shorter points go (never a set point).
    # A plan of the point finder has the number of clips that the reel needs, so nothing goes here.
    if REQ.get('whole') and not PLAN:
        kept = sorted((p for p in pts if p is not None), key=lambda p: (bool(p.get('set_point')), p['last_t'] - p['serve_t']), reverse=True)
        for p in kept[WHOLE_KEEP:]:
            pts[int(p['id'][1:])] = None; left.append({'id': p['id'], 'why': 'shorter'})
            print(f"{p['id']} is shorter than the {WHOLE_KEEP} longest points: left out")
    # at most four replays, one in a clip, the fastest wrists first, and the two pairs in turn: the owner, 14 November
    # 2026, "we should of course not single out one team or one player"; on 25 November one pair had three replays
    # and the other one, and one player none
    team_of = {}
    for c in C:
        mt = json.load(open(f'{M}/match-{c["match"]}.json'))
        # only to give the two pairs turns: which pair is which team does not matter here, so the full list of who.py is right
        team_of[c['match']] = {int(k): v for k, v in ((mt.get('roster') or {}).get('team') or mt.get('team') or {}).items()}
    cap = min(4, max(2, sum(p is not None for p in pts) // 2 + 1)); cap -= cap % 2      # even: as many for each pair
    if KEY: cap = sum(p is not None for p in pts)     # the owner, 5 December 2026: the shot of each rally, when captured
    chosen = choose_replays(cands, ball_cands, lambda n: pts[n] is not None, lambda n, who: team_of[C[n]['match']].get(int(who), 0), cap); used = {n for n, _, _ in chosen}
    for n, _, rep in chosen: pts[n]['replay'] = rep
    for _, n, *_ in cands:
        if n not in used: no_replay[n] = f'{len(chosen)} other points have a replay, and that is enough for this reel'
    for _, _, n, _ in ball_cands:
        if n not in used: no_replay[n] = f'{len(chosen)} other points have a replay, and that is enough for this reel'
    cheers = sorted(f for f in os.listdir(os.environ['CHEERS']) if f.endswith('.mp3')) if os.environ.get('CHEERS') else []
    # A reel from a key has no cheers (the owner, 6 December 2026: "the sound effects are almost always off": a laugh
    # over a player who walks back, a cheer in the middle of a rally). The players' own sound is the sound.
    for n, ch in ({} if KEY else cheer_of(pts, cheers)).items(): pts[n]['cheer'] = ch
    # an opening before the first clip of each match after the first (versus.py, VERSUS for the first one)
    out, seen = [], {C[0]['match'] if C[0].get('match_sure', True) else 1} if C else set()
    for c, p in zip(C, pts):
        if p is None: continue
        if c['match'] not in seen and c.get('match_sure', True):
            seen.add(c['match']); out.append({'file': f'{M}/versus-m{c["match"]}-wide.mp4', 'file_tall': f'{M}/versus-m{c["match"]}-tall.mp4'})
        out.append(p)
    P = {'points': out, 'left_out': left, 'no_replay': {f'c{n}': why for n, why in sorted(no_replay.items()) if pts[n] is not None}}      # reel.json says it too: a point without a replay is no fault, a wrong replay is
    for n, why in P['no_replay'].items(): print(f'{n}: no replay, {why}')
    up = os.environ.get('UPLOAD_DIR')       # the player's upload: meta.json (the clip times) and hr.json (a watch)
    if up and os.path.exists(f'{up}/hr.json') and os.path.exists(f'{up}/meta.json'):
        m = meter_of(C, json.load(open(f'{up}/meta.json')).get('times'), json.load(open(f'{up}/hr.json')))
        if m: P['meter'] = m; print('meter', m['label'], len(m['series']), 'values')
    ec_path = os.environ.get('ENDCARD') or ''
    P['outro'] = {
        'line1': 'A free highlights reel',
        'line2': 'with every game you play on kicksma.sh',
        'shot': ec_path if (ec_path and os.path.isfile(ec_path)) else None,
        'shot_title': 'The community builds Kicksmash',
        'shot_sub': ['Tap "Tell us what should change"', 'on any screen.'],
        'dur': 5.0,
    }
    json.dump(P, open(outf, 'w'), indent=1)
    for p in (p for p in pts if p is not None): print(p['id'], p['start_t'], p['serve_t'], p['last_t'], p['dead_t'], p['end'], repr(p['title']), p.get('replay'), len(p['hits']), 'hits')
    print('openings', [o['file'] for o in out if o.get('file')])


if __name__ == '__main__':
    main()
