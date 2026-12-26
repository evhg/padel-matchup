"""The rules of point_finder.py that come after the numbers: where the warm-up ends, what is a break, which rallies go into the reel, when a film is refused.
Standard library only, so that their tests run on a machine without any package (test_point_finder_rules.py, tests/point-finder.test.ts)."""
from itertools import accumulate
from math import log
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


# How the match shows itself. In a match one pair serves for a whole game, from the right, the left, the right ... In a knock-up nobody serves, or all serve in any order.
# Where each number comes from: README, "The point finder". "Rule" is a rule of padel, "count" was counted on four films, "fit" was chosen on the same four films, "guess" is a guess.
SAME_GAME, TURNS, FROM_RIGHT = 0.8, 0.85, 0.85      # rule, less what the finder misses: from one found rally to the next still the same game; then the other side (a rally that is not found, or a false one, breaks the turn); a new game begins at the right
UNSEEN, BLIND = (0.06, 0.5), (0.03, 0.8, 0.3)       # no serve is seen at a rally of the match: as a rule (count), and in a stretch where a player is hard to see (fit); such a stretch begins, goes on, and is there when the match begins (fit)
NO_SERVE = 0.5                                      # guess: no serve is seen at a rally of the knock-up
RIGHT_END, RIGHT_SIDE = 0.99, 0.97                  # count: an end, a side that is read is right (295 of 295, 269 of 271)
LACK, PULL, MOST = -3.7, 0.6, 1.0                   # fit: log odds that lie halfway between a knock-up and the match; how much each one under it counts, and what one rally can say at most: a slow first set lacks a little everywhere, and that is no knock-up
DOUBT, NEARLY = 4.0, 0.5                            # fit: a knock-up must show itself by this much, else the film begins with the match; of the starts that are nearly as good, the first: a game that is cut is worse than a knock-up that stays
DISORDER = 1.0                                      # log odds that the serves that are SEEN must speak for a knock-up: weak rallies alone, or rallies where nobody is seen to serve, may be a slow start of the match. A start at the right side
                                                    # alone gives up to 0.44 (log of FROM_RIGHT by the 0.55 of any side), so this is a little more than twice that (guess)
FIRST, LATE = 1200.0, 10                            # guess: s: a match begins in the first 20 minutes, and in the first half of a shorter film; so many points after that tell what is usual on this film
GAME = 3                                            # rule: a game has four points, less one that is not found


def match_starts(seen, order_only=False):
    """seen: [(end 'near' | 'far' | None, side 'right' | 'left' | None, how much its odds lack)] of the rallies in order -> for each the log odds that the match starts with it, against "it starts with the first one".
    What is before a start is a knock-up: no order in it. What is after it is a match: one end and the two sides in turn, then the next game. A start is worth what both parts say together.
    order_only: only the serves that are seen speak, not the odds of the rallies and not that a serve is missing."""
    if not seen: return []
    G = [(e, s, dim) for e in ('near', 'far') for s in ('right', 'left') for dim in (0, 1)]; first = lambda s: FROM_RIGHT if s == 'right' else 1 - FROM_RIGHT

    def step(a, b):
        go = (1 - SAME_GAME) / 2 * first(b[1]) + (SAME_GAME * (TURNS if a[1] != b[1] else 1 - TURNS) if a[0] == b[0] else 0)
        return go * (BLIND[a[2]] if b[2] else 1 - BLIND[a[2]])

    def match(g, o):
        if o[0] is None: return 1.0 if order_only else UNSEEN[g[2]]
        p = (1.0 if order_only else 1 - UNSEEN[g[2]]) * (RIGHT_END if o[0] == g[0] else 1 - RIGHT_END)
        return p * (1 if o[1] is None or o[0] != g[0] else RIGHT_SIDE if o[1] == g[1] else 1 - RIGHT_SIDE)

    def knock_up(o):
        if order_only: return 0.0 if o[0] is None else log(.5 if o[1] is None else .25)
        return log(NO_SERVE if o[0] is None else (1 - NO_SERVE) / 2 * (1 if o[1] is None else .5)) + max(-MOST, min(MOST, PULL * (LACK - o[2])))
    way = {a: [(b, step(a, b)) for b in G] for a in G}; later, held, M = dict.fromkeys(G, 1.0), 0.0, []
    for o in reversed(seen):      # from the end: how well a match that starts here explains all that follows
        here = {g: match(g, o) * later[g] for g in G}; clear = lambda g: BLIND[2] if g[2] else 1 - BLIND[2]; M.append(held + log(sum(v * first(g[1]) / 2 * clear(g) for g, v in here.items())))
        later = {a: sum(p * here[b] for b, p in way[a]) for a in G}; held_first = held; m = max(later.values()); held += log(m); later = {g: v / m for g, v in later.items()}
    M[-1] = max(M[-1], held_first + log(sum(v / 4 * clear(g) for g, v in here.items())))      # the film may begin in the middle of a game
    M.reverse(); before = [0.0, *accumulate(map(knock_up, seen))]
    return [before[k] + M[k] - M[0] for k in range(len(seen))]


def game_before(seen, rests, k):
    """Could a whole game of the match lie just before rally k? Then the match may begin earlier, and every game has another number. seen: as `match_starts` takes it; rests: the seconds before each rally.
    The rallies just before k that the same end serves belong to the game of k: that end serves again only after a change of ends, and nobody changes ends in less than BREAK. Before them, GAME rallies that one server
    can have served (one end, the sides in turn; what is not seen fits everything) may be a game."""
    end = next((e for e, _, _ in seen[k:] if e), None)
    while k > 0 and rests[k] < BREAK and seen[k - 1][0] in (None, end): k -= 1
    run = seen[max(0, k - GAME):k]; return len(run) == GAME and len({e for e, _, _ in run if e}) < 2 and all(a[1] is None or a[1] != b[1] for a, b in zip(run, run[1:]))


def one_game(seen, rests, k, j):
    """Do rallies k to j look like one game: one end serves, and no rest long enough for a change of ends? Then it does not matter for the number of any game which of them is the first of the match."""
    return len({e for e, _, _ in seen[k:j + 1] if e}) < 2 and all(r < BREAK for r in rests[k + 1:j + 1])


def warm_up(points, first=FIRST):
    """Where does the match begin? -> dict(cut, start_sure, why). Two questions with two costs, so two answers:
      cut         film time: what lies before it is a knock-up and goes; 0.0: nothing goes. In doubt less is cut, because a game that is lost is worse for the reel than a rally of the knock-up that stays.
      start_sure  the first game of the match begins at `cut`: the score may count from there. In doubt False, because one game more or less makes every number of a game wrong.
      why         why the start is not sure: `short_film` (too few points to know what is usual), `no_warm_up_seen` (the film may begin in the match), `may_begin_earlier` (rallies just before the start could be a game),
                  `may_begin_later` (a start in a later game, `one_game`, is less than DOUBT worse, or the start is at the edge of what was looked at). None: it is sure.
    Two things tell a knock-up from the match. In the match one pair serves, from the right and the left in turn (`serve_end` and `serve_side` of a point, where the pictures show them), and the odds of its points
    are those of this film (their median after `first`). See `match_starts`. A match that starts slowly has weak odds too, and its serves may be hard to see, so the serves that are seen must themselves be out of
    order (DISORDER) before anything is cut."""
    if not points: return dict(cut=0.0, start_sure=False, why='short_film')
    v = [p['evidence']['serve'] + p['evidence']['play'] + p['evidence']['play_low'] for p in points]; first = min(first, (points[0]['serve_t'] + points[-1]['end_t']) / 2); late = [x for x, p in zip(v, points) if p['serve_t'] >= first]; n = len(points) - len(late)
    if len(late) < LATE: return dict(cut=0.0, start_sure=False, why='short_film')
    no = dict(cut=0.0, start_sure=False, why='no_warm_up_seen')
    if not n: return no
    usual = median(late); seen = [(p.get('serve_end'), p.get('serve_side'), x - usual) for x, p in zip(v, points)][:n + 20]      # 20 rallies more: about two games, so that a start near `first` is seen from both sides
    odds = [0.0, *(x - DOUBT for x in match_starts(seen)[1:n])]; k = next(k for k, x in enumerate(odds) if x >= max(odds) - NEARLY)
    if not k or max(match_starts(seen, True)[1:k + 1]) < DISORDER: return no
    rests = [0.0, *(opens(b) - a['end_t'] for a, b in zip(points, points[1:]))]; why = 'may_begin_later' if k + GAME >= n or any(x > odds[k] - DOUBT and not one_game(seen, rests, k, j) for j, x in enumerate(odds) if j > k) else 'may_begin_earlier' if game_before(seen, rests, k) else None
    return dict(cut=float(opens(points[k])), start_sure=why is None, why=why)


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
