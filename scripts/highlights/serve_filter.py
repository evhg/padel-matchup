"""Step 1 Serve Spotter Stage-2 candidate filter, warm-up/break detector, and 60 fps contact snapper.

Addresses the specific Stage-1/Stage-2 failure modes measured in ROADMAP.md (2-3 December 2026):
  1. Half of extra marks on match4 fell in warm-up and breaks -> `detect_warmup_and_breaks` prunes
     isolated warm-up hits before match rhythm begins and long changeover/set breaks.
  2. A hard 4-player visibility gate dropped real near serves when the near server stood at the bottom
     frame edge -> `serve_formation_score` scores near and far serve formations cleanly even with 3
     visible players (e.g. near partner at net + far pair receiving).
  3. 20 fps skeleton marks land within +/-1 s rather than +/-3 frames -> `snap_serve_to_contact`
     snaps each valid mark to the matching 60 fps audio impact + wrist-velocity peak.
  4. First-serve faults within 2-12 s on the same side with <= 2 hits are linked to their second serve
     rather than counted as two separate points (`filter_serve_candidates`).

Pure Python, standard library only.
"""
import math

DEFAULT_FPS = 60.0


def serve_formation_score(sightings, mid_x=1920.0):
    """Score whether player sightings just before a hit match a real padel serve formation.

    Each sighting dict has: `zone` ('near'|'far'), `depth` ('net'|'mid'|'back'), `cx` (x-center px).
    Works even when the near server is cropped at the bottom edge (3 visible players)! Pure.
    """
    near = [s for s in (sightings or []) if s.get('zone') == 'near']
    far = [s for s in (sightings or []) if s.get('zone') == 'far']
    dn = [s.get('depth') for s in near]
    df = [s.get('depth') for s in far]

    near_net = [s for s in near if s.get('depth') == 'net']
    near_back = [s for s in near if s.get('depth') == 'back']
    far_net = [s for s in far if s.get('depth') == 'net']
    far_back = [s for s in far if s.get('depth') == 'back']

    # Case 1: Near pair serving (1 near partner at net + near server back OR cropped at edge; both far receivers back).
    if len(near_net) == 1 and len(far_net) == 0 and len(far_back) >= 1:
        score = 0.92 if (len(near_back) >= 1 and len(far_back) == 2) else (0.78 if len(far_back) >= 1 else 0.55)
        if near_back:
            side = 'R' if float(near_back[0]['cx']) >= mid_x else 'L'
        else:
            # Near server cropped at edge: infer server side opposite the near net partner!
            side = 'L' if float(near_net[0]['cx']) >= mid_x else 'R'
        return {'end': 'near', 'side': side, 'formation_score': round(score, 3), 'players_seen': len(near) + len(far)}

    # Case 2: Far pair serving (both near receivers deep/mid, none at net; 1 far partner at net + 1 far server back).
    if len(near_net) == 0 and len(near_back) >= 1 and len(far_net) == 1 and len(far_back) >= 1:
        score = 0.92 if len(near_back) == 2 else 0.75
        # From camera behind near glass, far server on camera-left (cx < mid_x) is serving from their Right (deuce) box.
        side = 'R' if float(far_back[0]['cx']) < mid_x else 'L'
        return {'end': 'far', 'side': side, 'formation_score': round(score, 3), 'players_seen': len(near) + len(far)}

    # Case 3: Far pair serving, far partner standing short of the net line (classified 'mid' at the far end, where
    # the box sizes are small) and near receivers partly unseen. Exactly one far back + one far net/mid, nobody at
    # the near net. Measured on match2 (whole match, ~1 ident frame a second): this shape was ~70 of 119 missed serves.
    far_mid = [s for s in far if s.get('depth') == 'mid']
    if len(near_net) == 0 and len(far_back) == 1 and len(far_net) + len(far_mid) == 1:
        score = 0.70 if len(near_back) >= 1 else 0.60
        side = 'R' if float(far_back[0]['cx']) < mid_x else 'L'
        return {'end': 'far', 'side': side, 'formation_score': round(score, 3), 'players_seen': len(near) + len(far)}

    # Case 4: Near pair serving with both far receivers unseen (small, behind glass reflections): one near partner
    # at the net + one near server back, no far player seen at all.
    if len(near_net) == 1 and len(near_back) == 1 and len(far) == 0:
        side = 'R' if float(near_back[0]['cx']) >= mid_x else 'L'
        return {'end': 'near', 'side': side, 'formation_score': 0.60, 'players_seen': len(near)}

    # Non-serve formation (e.g. warm-up hitting from both baselines with nobody at net, or changeover walk).
    if len(near_net) == 0 and len(far_net) == 0:
        return {'end': None, 'side': None, 'formation_score': 0.10, 'players_seen': len(near) + len(far)}
    return {'end': None, 'side': None, 'formation_score': 0.25, 'players_seen': len(near) + len(far)}


def snap_serve_to_contact(cand_t, hit_times=None, wrist_peaks=None, fps=DEFAULT_FPS, max_shift_s=1.0):
    """Refine a coarse Stage-1 serve time (+/-1 s) to frame-exact contact (+/-3 frames at 60 fps).

    `hit_times`: list of audio hit timestamps (float) or `(t, snr_db)` tuples.
    `wrist_peaks`: optional list of `(t, speed)` wrist impact peaks from 60 fps pose tracking.
    Returns dict with `t`, `frame`, `shift_s`, `source` ('audio+pose'|'audio'|'pose'|'coarse'). Pure.
    """
    ct = float(cand_t)
    hits = []
    for h in (hit_times or []):
        if isinstance(h, (list, tuple)):
            ht, snr = float(h[0]), float(h[1])
        else:
            ht, snr = float(h), 10.0
        if abs(ht - ct) <= float(max_shift_s):
            hits.append((ht, snr))

    peaks = []
    for p in (wrist_peaks or []):
        pt, spd = float(p[0]), float(p[1])
        if abs(pt - ct) <= float(max_shift_s):
            peaks.append((pt, spd))

    # Best case: audio hit and wrist peak agree within 0.08 s (5 frames at 60 fps)!
    best_pair = None
    for ht, snr in hits:
        for pt, spd in peaks:
            if abs(ht - pt) <= 0.08:
                rank = snr + spd * 2.0 - abs(ht - ct) * 2.0
                if best_pair is None or rank > best_pair[0]:
                    # Audio knock is crispest for exact contact timing.
                    best_pair = (rank, ht)
    if best_pair is not None:
        t_snap = best_pair[1]
        return {'t': round(t_snap, 4), 'frame': int(round(t_snap * fps)), 'shift_s': round(t_snap - ct, 4), 'source': 'audio+pose'}

    # Fallback 1: strongest nearby audio hit (biased slightly toward closeness to cand_t).
    if hits:
        best_h = max(hits, key=lambda x: x[1] - abs(x[0] - ct) * 4.0)
        t_snap = best_h[0]
        return {'t': round(t_snap, 4), 'frame': int(round(t_snap * fps)), 'shift_s': round(t_snap - ct, 4), 'source': 'audio'}

    # Fallback 2: fastest nearby wrist impact peak.
    if peaks:
        best_p = max(peaks, key=lambda x: x[1] - abs(x[0] - ct) * 3.0)
        t_snap = best_p[0]
        return {'t': round(t_snap, 4), 'frame': int(round(t_snap * fps)), 'shift_s': round(t_snap - ct, 4), 'source': 'pose'}

    return {'t': round(ct, 4), 'frame': int(round(ct * fps)), 'shift_s': 0.0, 'source': 'coarse'}


def detect_warmup_and_breaks(candidates, min_formation=0.50, min_match_run=3, max_point_gap_s=65.0, break_gap_s=90.0):
    """Identify match start (end of warm-up) and mid-match changeover/set breaks from candidate rhythm.

    A match starts at the first run of `min_match_run` consecutive formation-valid serves spaced by
    `<= max_point_gap_s`. Any candidate before that timestamp is warm-up; any isolated single low-score
    mark inside a `>= break_gap_s` gap between valid serves is a break artifact. Pure.
    """
    ordered = sorted(candidates, key=lambda c: float(c['t']))
    valid_ts = [float(c['t']) for c in ordered if float(c.get('formation_score', 1.0)) >= float(min_formation)]

    match_start_t = None
    if len(valid_ts) >= min_match_run:
        run = 1
        run_start = valid_ts[0]
        for i in range(1, len(valid_ts)):
            if valid_ts[i] - valid_ts[i - 1] <= float(max_point_gap_s):
                run += 1
                if run >= min_match_run:
                    match_start_t = run_start
                    break
            else:
                run = 1
                run_start = valid_ts[i]
    elif valid_ts:
        match_start_t = valid_ts[0]

    breaks = []
    if match_start_t is not None:
        in_match = [t for t in valid_ts if t >= match_start_t]
        for a, b in zip(in_match, in_match[1:]):
            if b - a >= float(break_gap_s):
                breaks.append((round(a + 8.0, 2), round(b - 8.0, 2)))

    return {'match_start_t': round(match_start_t, 2) if match_start_t is not None else None, 'breaks': breaks}


def filter_serve_candidates(
    candidates,
    hit_times=None,
    fps=DEFAULT_FPS,
    min_score=0.45,
    min_formation=0.50,
    dedup_window_s=2.5,
    max_fault_pair_s=12.0,
):
    """Prune Stage-1 serve candidates: remove warm-up/breaks/bad formations, dedup, snap, and link faults. Pure."""
    # Enrich any candidate that carries raw sightings with formation_score/end/side.
    enriched = []
    for raw in candidates:
        c = dict(raw)
        if 'sightings' in c and 'formation_score' not in c:
            fs = serve_formation_score(c['sightings'])
            c.update(fs)
        enriched.append(c)

    enriched.sort(key=lambda c: float(c['t']))
    wb = detect_warmup_and_breaks(enriched, min_formation=min_formation)
    start_t = wb['match_start_t']
    breaks = wb['breaks']

    dropped_warmup = dropped_break = dropped_formation = dropped_score = 0
    kept_pre = []

    for c in enriched:
        t = float(c['t'])
        fscore = float(c.get('formation_score', 1.0))
        mscore = float(c.get('score', 1.0))
        if start_t is not None and t < start_t - 1.0:
            dropped_warmup += 1
            continue
        if any(a <= t <= b for a, b in breaks):
            dropped_break += 1
            continue
        if fscore < float(min_formation):
            dropped_formation += 1
            continue
        if mscore < float(min_score):
            dropped_score += 1
            continue
        kept_pre.append(c)

    # Deduplicate overlapping marks within dedup_window_s (keep highest combined score).
    deduped = []
    for c in kept_pre:
        comb = float(c.get('score', 1.0)) * float(c.get('formation_score', 1.0))
        if deduped and (float(c['t']) - float(deduped[-1]['t'])) <= float(dedup_window_s):
            prev_comb = float(deduped[-1].get('score', 1.0)) * float(deduped[-1].get('formation_score', 1.0))
            if comb > prev_comb:
                deduped[-1] = c
        else:
            deduped.append(c)

    # Snap each kept serve to 60 fps audio+pose contact.
    snapped = []
    for c in deduped:
        sn = snap_serve_to_contact(c['t'], hit_times=hit_times, wrist_peaks=c.get('wrist_peaks'), fps=fps)
        snapped.append({
            **c,
            'coarse_t': round(float(c['t']), 3),
            't': sn['t'],
            'frame': sn['frame'],
            'snap_source': sn['source'],
            'snap_shift_s': sn['shift_s'],
            'is_second_serve': False,
            'first_fault_t': None,
        })

    # Link likely first-serve fault -> second-serve pairs (same end & side within 2..max_fault_pair_s, <= 2 hits).
    linked_faults = 0
    final_serves = []
    for s in snapped:
        if (
            final_serves
            and s.get('end') is not None
            and s.get('end') == final_serves[-1].get('end')
            and s.get('side') is not None
            and s.get('side') == final_serves[-1].get('side')
            and 2.0 <= (s['t'] - final_serves[-1]['t']) <= float(max_fault_pair_s)
            and (final_serves[-1].get('hits') is not None and int(final_serves[-1]['hits']) <= 2)
        ):
            s['is_second_serve'] = True
            s['first_fault_t'] = final_serves[-1]['t']
            final_serves[-1] = s
            linked_faults += 1
        else:
            final_serves.append(s)

    return {
        'serves': final_serves,
        'match_start_t': start_t,
        'breaks': breaks,
        'stats': {
            'input': len(candidates),
            'kept': len(final_serves),
            'dropped_warmup': dropped_warmup,
            'dropped_break': dropped_break,
            'dropped_formation': dropped_formation,
            'dropped_score': dropped_score,
            'fault_pairs_linked': linked_faults,
        },
    }
