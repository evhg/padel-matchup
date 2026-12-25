"""The rules of point_finder.py that come after the numbers: where the warm-up ends, what is a break, which rallies go into the reel, when a film is refused.
Standard library only, so that their tests run on a machine without any package (test_point_finder_rules.py, tests/point-finder.test.ts)."""
from itertools import accumulate
from statistics import median

# ---------------------------------------------------------------- what is not play

HOLE = 2.0                # s without a known picture that no number may bridge
BREAK = 40.0              # s with no point: a break (change of ends, a drink, a knock-up). Between two points of a game it is 5 to 35 s
PAUSE = 35.0              # s from the last ball to a first serve that did not count, when the serve that counts comes after BREAK


def opens(p):
    """The film time of the first serve of a point, also of one that did not count: nobody rests between that serve and the next one, so a break ends there."""
    return p.get('first_serve_t', p['serve_t'])


def rest(end, p):
    """Is the time from `end` to the point p a break? A first serve that did not count ends it, but a ball that somebody passes back looks like one, so it cannot take a long rest away."""
    return p['serve_t'] - end >= BREAK and opens(p) - end >= PAUSE


def warm_up_end(points, first=1200.0, margin=0.5, least=20.0, last=8, start=4.5):
    """The film time at which the match begins. In a knock-up the ball is in play as in a match, but the odds of its "points" (a serve, play, the weakest play) are lower than
    those of the points of the match, and a break ends it. So: of the breaks in the first `first` s, the one before which the points lack the most against the usual point of
    this film (its median after `first`, less `margin`). They must lack `least` in all, and the `last` points before the break must lack too (else it is a break in the match,
    some time after a knock-up that no break ended), and the first six points of the film must be weak (their median `start` under the usual one: else the film begins with the
    match): else 0.0. Such a knock-up stays in, because points of the match would go with it when this is wrong."""
    v = [p['evidence']['serve'] + p['evidence']['play'] + p['evidence']['play_low'] for p in points]; late = [p['serve_t'] >= first for p in points]
    if sum(late) < 10: return 0.0            # too short a film to know what is usual
    usual = median([x for x, l in zip(v, late) if l]) - margin; c = [0.0, *accumulate(x - usual for x in v)]
    k = min([0] + [k for k in range(1, len(points)) if not late[k] and rest(points[k - 1]['end_t'], points[k])], key=lambda k: c[k])
    return float(opens(points[k])) if c[k] <= -least and c[k] < c[max(0, k - last)] and median(v[:min(6, k)]) <= usual + margin - start else 0.0


def not_play(points, dark, t0, t1, warm, empty):
    """[{from, to, kind, ...}]: no_camera, warm_up, break. `empty` (a, b) -> the share of the pictures with fewer than two bodies on the court."""
    out = [dict(zip(('from_s', 'to_s', 'kind'), (round(a, 1), round(b, 1), 'no_camera'))) for a, b in dark]
    if warm > t0 + 5: out.append(dict(from_s=round(t0, 1), to_s=round(warm, 1), kind='warm_up'))
    cur = max(t0, warm); dark = [d for d in dark if d[1] - d[0] >= HOLE]      # one dark picture does not part a break
    for p in [*points, dict(serve_t=t1, end_t=t1)]:
        parts = [(cur, opens(p))]
        for a, b in dark: parts = [q for x, y in parts for q in ((x, min(y, a)), (max(x, b), y)) if q[1] > q[0]]
        out += [dict(from_s=round(a, 1), to_s=round(b, 1), kind='break', court_empty=round(empty(a, b), 2)) for a, b in parts if b - a >= BREAK or b == opens(p) and rest(a, p)]; cur = max(cur, p['end_t'])
    return sorted(out, key=lambda q: q['from_s'])


# ---------------------------------------------------------------- the reel

LEAD, TAIL = 2.0, 3.0     # s: a clip starts this long before the serve and runs this long after the found end of the play
REEL_MIN, REEL_SURE = 10.5, 0.6   # s from the serve to the dead ball (the players stop about 1.5 s later), and the least confidence that the clip holds one whole rally
LONG, LONG_LESS = 15.0, 0.1       # s: a rally this long is what the reel is for, and may be this much less sure: of those between 0.45 and 0.6, 2 in 3 are whole on a film that the model does not know
REEL_QUIET = 0.8          # the same for a film without a sound: the pictures alone are wrong more often at 0.6 (one clip in five on the second film)
SOON, NEW_SERVE = 6.0, 1.5        # a "point" that starts within this many s of the one before, with odds of a serve under this, may be the second half of one rally


def reel(points, length=REEL_MIN, sure=REEL_SURE, spans=((0.0, 1e9),)):
    """The best long rallies, best first: by the confidence and the length that is sure (`sure_s`), because a short rally that is found too long would lead the reel. Only points that are `sure` enough: a wrong clip is worse than none. A clip never reaches into the point beside it, nor out of the
    stretch of `spans` (the film, less the times without a camera) that holds it. A point that the edge of such a stretch cuts is never in, nor one that looks like the
    second half of the rally before it (a very high lob: all stand still for some seconds, and the odds of play fall)."""
    out = []
    for k, p in enumerate(points):
        n = p['end_t'] - p['serve_t']
        if n < length or p['confidence_whole'] < (max(sure, REEL_QUIET) if p.get('sound') == 'none' else sure) - LONG_LESS * (n >= LONG) - 1e-9 or p.get('warm_up') or p.get('cut_off'): continue
        if k and p['serve_t'] - points[k - 1]['end_t'] < SOON and p['evidence']['serve'] < NEW_SERVE: continue
        a, b = p['serve_t'] - LEAD, p['end_t'] + TAIL; lo, hi = next((q for q in spans if q[0] <= p['serve_t'] <= q[1]), (p['serve_t'], p['end_t'])); a, b = max(a, lo), min(b, hi)
        if k: a = max(a, min(points[k - 1]['end_t'] + 0.5, p['serve_t'] - 0.5))
        if k + 1 < len(points): b = min(b, max(opens(points[k + 1]) - 1.0, p['end_t'] + 0.5))
        out.append(dict(serve_t=p['serve_t'], end_t=p['end_t'], length_s=round(n, 1), clip=[round(a, 2), round(b, 2)], confidence=p['confidence_whole'], score=round(p.get('sure_s', n) * p['confidence_whole'], 2), **{k: p[k] for k in ('first_serve_t',) if k in p}))
    return sorted(out, key=lambda r: -r['score'])


SAYS = dict(tall_near='the near bodies are {} times as high as it says', tall_far='the far bodies are {} times as high as it says', tall_front='the far bodies at the net are {} times as high as the near ones',
            tall_deep='the far bodies are {} times as high as the near ones', tall_side='the far bodies at the left are {} higher than those at the right', front_far='the far player in front stands {} m from the net',
            front_near='the near player in front stands {} m from the net', mid_far='the middle of the far pair is {} m from the left wall', mid_near='the middle of the near pair is {} m from the left wall')
KINDS = (('tall_near', 'tall_far'), ('front_far', 'front_near'), ('mid_far', 'mid_near'))      # one of each kind must be measured, else nobody can say whether the camera is right
ENOUGH, LEAST = 250, 50   # pictures of a pair in play: with fewer than ENOUGH the usual place is less sure, and the limits are wider by the root of the lack; under LEAST nothing is measured


def misfit(guard, signs):
    """How far the bodies are from where players stand and how high they are, by the camera of the court file -> ({measure: its distance from the usual value, 1 = the limit}, the root of
    the sum of their squares). What is not measured is not in it."""
    z = {}
    for k, (usual, limit) in guard.get('fit', {}).items():
        if signs.get(k) is None: continue
        n = [signs.get('pairs_' + h) or 0 for h in ('far', 'near') if h in k or k in ('tall_front', 'tall_deep') or h == 'far' and k == 'tall_side']
        if min(n) >= LEAST: z[k] = (signs[k] - usual) / limit / max(1.0, (ENOUGH / min(n)) ** .5)
    return z, sum(v * v for v in z.values()) ** .5


def strange(points, guard, signs=None):
    """Can the numbers of this film be trusted? -> the reasons in words, or None. A film that fails gets no reel list: its confidences come from films that the model knows, so
    they say nothing here. guard: the limits (point_finder_model.json); signs: see point_finder.signs, None: not measured.
      fit                  the bodies are not where players stand, or not as high as players are, by the camera of the court file: one measure over its limit, or all together over
                           `fit_all`. The usual values and the limits come from five films with right and with wrong cameras. When no height, no depth or no side could be measured, nobody
                           can say that the camera is right: no reel either, because a wrong camera makes wrong clips and nothing else would show it
      tape                 the net hides the feet of many far bodies: their boxes end at the tape, 0.9 m high. By a wrong camera that line is at another height
      far_seen, near_seen  the pictures show too few of the players
      play, serve          the usual odds of the points are low: another kind of view, a knock-up, no match"""
    if not points: return 'no point was found'
    out, signs = [], signs or {}; z, most = misfit(guard, signs)
    if 'fit' in guard:
        lack = [k for k in KINDS if not any(q in z for q in k)]; far = sorted(z, key=lambda k: -abs(z[k])); say = lambda k: SAYS[k].format(f'{signs[k]:.3f}' if k.startswith('tall') else f'{signs[k]:.2f}') + f' (usual {guard["fit"][k][0]:.2f})'
        if far and (abs(z[far[0]]) > 1 or most > guard['fit_all']): out.append(f'the camera of the court file does not fit: {" and ".join(say(k) for k in far[:2])}, misfit {most:.2f}, most {guard["fit_all"]:.2f}')
        elif lack: out.append(f'nobody can say whether the camera of the court file is right: too few bodies to measure {" and ".join({"tall_near": "how high they are", "front_far": "how far from the net they stand", "mid_far": "where between the walls they stand"}[k[0]] for k in lack)}')
    h = signs.get('tape')
    if h is not None and 'tape' in guard and not guard['tape'][0] <= h <= guard['tape'][1]: out.append(f'the camera of the court file does not fit: by it the tape of the net, where the feet of the far players disappear, is {h:.2f} m high (0.90 is right)')
    for k, w in (('far_seen', 'far'), ('near_seen', 'near')):
        if k in guard and signs.get(k) is not None and signs[k] < guard[k]: out.append(f'the pictures show only {100 * signs[k]:.0f} % of the {w} players (least {100 * guard[k]:.0f} %)')
    v = {k: median(p['evidence'][k] for p in points) for k in ('play', 'serve') if k in guard}; low = [f'{dict(serve="a serve", play="play")[k]} {v[k]:.2f}, least {guard[k]:.2f}' for k in v if v[k] < guard[k]]
    if low: out.append(f'its points do not look like the points of a match (usual odds of {" and of ".join(low)})')
    return '; '.join(out) + ': no reel from this film' if out else None


def wrong_sound(guard, signs):
    """The sound does not belong to these pictures (another film, or a copy that begins at another time): the reason, or None. The hits must fall where the pictures show play."""
    lag, fit = signs.get('sound_lag'), signs.get('sound_fit')
    if lag is None or 'sound_lag' not in guard or guard['sound_lag'][0] <= lag <= guard['sound_lag'][1] or fit < guard['sound_fit']: return None
    return f'not used: it does not fit the pictures (it would fit {abs(lag):.0f} s {"earlier" if lag < 0 else "later"})'
