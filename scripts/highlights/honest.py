"""What a reel from the whole film may claim: the score box, the winner of each point and the numbers, or none of them.

usage: honest.py <score, e.g. "6-3 6-2"> <points the sound found> [<points with a sure winner>]      (prints the verdict)

The owner's rule (27 November 2026): the score box, the winner of each point and the numbers of the score engine appear
only when the engine is sure. A score needs every point of the match with its winner. The sound gives an upper bound of
the points: every rally it heard in the whole film, warm-up and breaks included (`film_plan.js`, "rallies"). On the film
of 24 November 2026 the readers of the frames found 59 points in 99 candidates of a match whose 17 games need 68 at the
least (README, "The same reel from the whole film"). So, in this order:

  no_score     the match has no set score on its page: nothing to check the points against
  few_points   the sound found fewer points than the set scores need
  no_winners   the points can be there, but the job reads no sure winner for each of them (no step does yet)

When one of them holds, `strip` takes out of points.json what would claim a score: the card of numbers ("card"), the
score box ("score_box") and the winner of each point ("won"). reel.json keeps the code, and the match page says it in
a row of the fold under the reel ("What this reel could not do", missing.py). Pure, the standard library only.

The verdict has tiers (`tiers`), because the engine is sure of more than the point score (README, "The score is
counted backwards from what is sure"): a new server is a new game, and the typed set scores say how many games each
pair won. Which games they were rests on the winners of the points under them.
  sets         the sets, when score_engine.py agrees with the typed score ("ok")
  games        the games of the box, and the numbers that rest on games (stats.py: games in a row, breaks), when
               every game is sure: no count gives it to the other pair for less than GAME_SURE ("game_margin" of
               score_engine.py; a file without margins has no sure game)
  points       a point score (15-30) only at the moments where score_rows.py gives one (every valid count of the
               game agrees there), in a sure game
  winners      a winner line only where the count forces the winner of a sure game (its last point, every point of
               a game of four: `stats.forced`) or where the detector is sure of it (winner.py, `SURE`)
`strip(points, tier)` takes out each claim whose tier is off, and nothing else. `verdict` stays as it was for the
callers that pass no count.
"""
import json, math, os, re, sys, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stats

SURE = 0.95      # the detector's chance of its winner at which a winner line may stand alone (winner.py measures it)
GAME_SURE = round(math.log(19), 2)   # a game is sure when the other winner costs 19 times the chance or more (log units)
COUNTED = 'counted from the film'     # the verdict of a score file that no typed score proves: each row has its own chance (`counted`)
COUNT_SURE = 0.90                    # the least chance of a row of such a file that the box may show (the owner, 28 December 2026: at 0.99 half of the rallies had no box; a row's chance is that of its whole box)
COUNT_ENDS = ('near', 'far')         # the two words of such a file for its rows: the end of the court where each pair stands at that point
COUNT_NEAR = 2.0                     # s: a rally and its row in such a file are one point; in two films the closest points stood 5 s apart, so the 4 s of stamp.match_score_row can reach the next one
CUT = 0.1                            # s: a clip of the film may end this much beside its stretch in the plan: it is cut to an even number of pictures (film_clips.even_frames), so up to two of them are left out: 0.083 s at 24 a second

WHY = ('no_score', 'few_points', 'no_winners')
NO_ACCENT = str.maketrans({'ø': 'o', 'ł': 'l', 'đ': 'd', 'ð': 'd', 'ı': 'i', 'æ': 'ae', 'œ': 'oe', 'þ': 'th'})      # letters that Unicode does not take apart

REST = 120.0      # s: the longest rest between two rallies in the rules (the one after a set). In a longer silence there can be rallies that the count does not have


def sets_of(score):
    """The sets of a score as (a, b) games, or [] when it is not one: "6-3 6-2", "7-6 4-6 10-8". Pure."""
    out = []
    for part in str(score or '').split():
        m = re.fullmatch(r'(\d{1,2})-(\d{1,2})(\(\d{1,2}\))?', part)
        if not m: return []
        out.append((int(m.group(1)), int(m.group(2))))
    return out


def typed_score(score):
    """What a typed result is: {"sets": [[a, b]], "decided", "open"}, or the reason why it has no card, in plain words. The app stores one to five sets of 0 to 30 games for each side,
    and no 0-0 (`validateSets` in src/lib/domain/scores.ts); whether a set looks like padel it only asks (`isUsualSet`). So a result can be stored whose last set was not finished.
      sets that are over      6-0 to 6-4, 7-5, 7-6; in a match of short sets 4-0 to 4-2, 5-3, 5-4; a pro set alone, 8-0 to 8-6 or 9-0 to 9-8; as the last set a match tie-break
      "open"                  the last set is not over: its games can still go on. After a set to six, 4-2 and 5-4 are such sets
      "decided"               every set is over, and one team won more of them. 4-2, 5-3 and 5-4 as the whole result can be a short set or a set to six that stopped: nobody
                              knows, so it is not decided and not open
    A set that is none of these ("7-4", "6-4 9-2"), or one that stopped before the last one, is more likely a wrong number than a score. "1-0" alone is the word of the app for who won,
    with no games (`isWinnerOnly`). The number of a tie-break, "(5)", stands only behind a set with a tie-break; the app has no such number. Pure."""
    text = str(score or '').split(); sets = sets_of(score); no = 'the typed result "' + ' '.join(text)[:40] + '" '
    if not sets: return no + 'is not a result of a padel match'
    if len(sets) > 5 or any(max(s) > 30 or max(s) == 0 for s in sets): return no + 'is not one that the app stores'
    if len(sets) == 1 and sum(sets[0]) == 1: return no + 'says who won, and not the games'
    tied = [sorted(s) for t, s in zip(text, sets) if '(' in t]
    if any(s not in ([6, 7], [4, 5], [8, 9]) for s in tied) or ([4, 5] in tied and any(max(s) in (6, 7) for s in sets)): return no + 'has the number of a tie-break behind a set with no tie-break'
    kind = lambda w, l: 'six' if (w == 6 and l <= 4) or (w == 7 and l in (5, 6)) else 'four' if (w == 4 and l <= 2) or (w == 5 and l in (3, 4)) else None
    *first, (w, l) = [(max(s), min(s)) for s in sets]; length = {kind(*s) for s in first}; last = kind(w, l)
    if None in length or len(length) > 1: return no + 'has a set before the last one that no such match can have'
    length = length.pop() if length else None
    over = last is not None and last == (length or last) or (w >= 10 and w - l >= 2 and (w == 10 or w - l == 2)) or (not first and ((w == 8 and l <= 6) or (w == 9 and l <= 8)))
    goes_on = w <= 3 or (w == 4 and l >= 3) if length == 'four' else w <= 5 or (w == 6 and l >= 5)
    if not over and not goes_on: return no + 'has a last set that no such match can have'
    won = [a > b for a, b in sets]
    return {'sets': [list(s) for s in sets], 'decided': over and 2 * sum(won) != len(won) and (last != 'four' or bool(first)), 'open': not over}


def typed_sets(score):
    """The sets of a typed result that has a card (`typed_score`) as [[a, b]], or None. Pure."""
    got = typed_score(score)
    return got['sets'] if isinstance(got, dict) else None


def least_points(score):
    """The fewest points the set scores can be played in, or None for no score. A game is four points at least; a set
    of 7-6 adds a tie-break of seven points; a set past seven games is a match tie-break (10-8): its own points. Pure."""
    sets = sets_of(score)
    if not sets: return None
    n = 0
    for a, b in sets:
        if max(a, b) > 7: n += a + b                       # a match tie-break: the numbers are points
        elif {a, b} == {7, 6}: n += 4 * 12 + 7               # twelve games, then the tie-break
        else: n += 4 * (a + b)
    return n


def name_words(name):
    """The words of a name in one normal form, to compare names: no accent, small letters, and a new word at everything that is not a letter
    or a digit. "José", "Jose\u0301", "JOSE." and the first word of "José-Luis" are all "jose". Every place that compares names uses this. Pure."""
    text = unicodedata.normalize('NFKD', str(name or '')).casefold().translate(NO_ACCENT)
    return re.findall(r'[^\W_]+', ''.join(c for c in unicodedata.normalize('NFKD', text) if unicodedata.category(c)[0] != 'M'))


def match_no(point):
    """The number of the match that a point of points.json is of ("match": ".../match-2.json"), or None when it names no match. Pure."""
    m = re.search(r'match-(\d+)\.json$', str(point.get('match') or ''))
    return int(m.group(1)) if m else None


def own_score(point, doc, points):
    """Is this score the score of the point's own match? A score file has the pairs and the count of one match, and one upload can hold more.
    "match" in the file says which one (score_bridge.py). A file that does not say it is only for a reel with no point of a second match. Pure."""
    if doc.get('match') is not None: return match_no(point) == doc['match']
    return all(match_no(p) in (None, 1) for p in points if isinstance(p, dict))


def counted(doc):
    """May the box show this count of the games? Its proof is not a typed score but its own rows: each sure row has a chance of COUNT_SURE or more, and
    over the film the score only goes on: nothing that was won goes away, and the games start again only with a new set. One wrong row refuses the file.
    A count knows no winner ("won": None). A row that is not sure holds its place in the film with no score, and "after": None says that nobody knows the score once the ball is dead. Pure."""
    number = lambda x: type(x) in (int, float)
    whole = lambda x: isinstance(x, list) and len(x) == 2 and all(type(n) is int and 0 <= n <= 7 for n in x)
    words = lambda x: isinstance(x, list) and len(x) == 2 and all(isinstance(n, str) for n in x)
    try:
        if not isinstance(doc, dict) or doc['verdict'] != COUNTED or not words(doc['pairs']) or not isinstance(doc['points'], list): return False
        at, sets, games = -1.0, [0, 0], [0, 0]
        for r in doc['points']:
            if not (number(r['serve_t']) and 0 <= r['serve_t'] < math.inf and at < r['serve_t']): return False
            at = float(r['serve_t'])
            if r['sure'] is not True: continue
            if r['won'] is not None or not (number(r['p']) and COUNT_SURE <= r['p'] <= 1): return False
            for st in [r['before']] + [r['after']] * (r['after'] is not None):
                s, g = st['sets'], st['games']
                if not (whole(s) and whole(g) and words(st.get('names', doc['pairs']))) or s[0] < sets[0] or s[1] < sets[1] or (s == sets and (g[0] < games[0] or g[1] < games[1])): return False
                sets, games = s, g
        return True
    except (AttributeError, KeyError, OverflowError, TypeError): return False


def near_row(state):
    """The row of a count (0 or 1) whose pair stands at the near end in this state, or None: its "names" are not the two words for the ends. Pure."""
    words = [' '.join(name_words(n)) for n in state.get('names') or []]
    return words.index(COUNT_ENDS[0]) if sorted(words) == sorted(COUNT_ENDS) else None


def names_teams(names):
    """Can the box of a count stand under these two names? Each says something, they differ, and none is a word for an end of the court (the owner, 29 December
    2026: with "Near" and "Far" nobody can tell who leads). The one rule for the job (score_bridge.py) and for the drawer (scorebox.py). Pure."""
    a, b = (' '.join(name_words(n)) for n in names)
    return bool(a and b) and a != b and not {a, b} & set(COUNT_ENDS)


def wrong_starts(plan, clips):
    """Why "found" of this film-plan.json is not used for the clips of the reel (film.json: [from, to] in the film), or None. It must be a list of times (null: nobody knows the start of
    that rally), and the plan must be the plan of these clips: as many of each, and each stretch is its clip (CUT). And each start stands at its own rally: before its dead ball, and
    not before the dead ball of the clip before it. So a list in another order is not used. Pure."""
    num = lambda x: type(x) in (int, float) and -1e9 < x < 1e9      # no nan, no inf
    spans = lambda L: isinstance(L, list) and all(isinstance(s, list) and len(s) == 2 and num(s[0]) and num(s[1]) for s in L)
    found, cut, rallies = plan['found'], plan.get('stretches'), plan.get('serves')
    if not isinstance(found, list) or not all(f is None or num(f) for f in found): return 'it is not a list of times'
    if not (spans(cut) and spans(rallies) and spans(clips) and len(found) == len(cut) == len(rallies) == len(clips)): return 'the plan does not have the clips of this reel'
    if any(abs(x - y) > CUT for s, c in zip(cut, clips) for x, y in zip(s, c)): return 'the plan is of other clips'
    if any(f is not None and not (rallies[k - 1][1] if k else 0) <= f < rallies[k][1] for k, f in enumerate(found)): return 'a start does not stand at its own rally'


def first_found(match_dir, say=print):
    """Where the point finder found each rally of the reel first, film seconds, in the order of the clips: "found" of match/film-plan.json (`stretches_of_points` in modal/fastreel.py).
    None at a place: nobody knows it. [] when the plan does not say it (an older run, a plan by the sound), and when it cannot be trusted (`wrong_starts`): `say` then gets the reason.
    It never raises. The one place where the job, the drawer and the drawings that are kept (local_reel.corner_of) get it (`count_row`)."""
    def read(*f):
        try: return json.load(open(os.path.join(*f)))
        except FileNotFoundError: return {}
        except (OSError, ValueError, RecursionError): return None
    plan, film = read(match_dir, 'film-plan.json'), read(os.path.dirname(os.path.abspath(match_dir)), 'film.json')
    if isinstance(plan, dict) and 'found' not in plan: return []
    why = wrong_starts(plan, film.get('clips') if isinstance(film, dict) else None) if isinstance(plan, dict) else 'the file cannot be read'
    if why: say(f'the starts that were found first (match/film-plan.json) are not used: {why}'); return []
    return plan['found']


def count_row(point, doc, points, stretches, film, found):
    """(the row of a count (`counted`) that gives this rally of the reel its box, or None; the time of its serve). The one rule for the drawer (scorebox.py) and for the
    job, which says how many boxes there are (score_bridge.py): the rally is surely of the match of the count, and the row is a sure one of the rally itself.
    found: `first_found`. A count has one row for each point as the finder found it, and the ball can move the serve of a rally after that (rally_times.py), up to the serve of
    another point. So when the plan has these starts, the row is the one that stands COUNT_NEAR to the start of this rally, and nothing else: no row there, two of them, one that is
    not sure or a start that nobody knows is no box. The serve is not asked then. What follows for a count that is made after the ball moved the serves: it must keep its rows at the
    first-found starts ("found_s" of a point), or its rallies have no box.
    Only when the plan has no such starts at all ([]) the row is the one COUNT_NEAR to the serve, found by the time of the film (a row found by the time of the clip is another point). Pure."""
    import stamp
    cid, t = str(point.get('id', '')), point.get('serve_t')
    if t is None or not cid[1:].isdigit(): return None, t
    if found:
        at = stamp.film_time(int(cid[1:]), float(t), stretches, film); first = found[int(cid[1:])] if at is not None and len(found) == len(film) else None      # at None: the clip has no place in the film
        near = [r for r in doc['points'] if first is not None and abs(r['serve_t'] - first) <= COUNT_NEAR]; row = near[0] if len(near) == 1 else None; at = t if at is None else at
    else:
        row, clock, at = stamp.match_score_row(doc['points'], t, int(cid[1:]), stretches, film)
        if clock != 'film' or abs(row['serve_t'] - at) > COUNT_NEAR: row = None
    good = row and point.get('match_sure', True) and own_score(point, doc, points) and row['sure'] is True
    return row if good else None, at


def set_ends(won):
    """The legal ends of a set that pair `won` (0 or 1) wins, as (games, games): 6-0 to 6-4, 7-5 and 7-6. Pure."""
    return [e if won == 0 else e[::-1] for e in [(6, n) for n in range(5)] + [(7, 5), (7, 6)]]


def set_end(games, won, rallies, begun, start=0, silent=False):
    """The games of a set that is over, or None when they do not follow from the sure points. `games`: at the last sure point of the set; `won`: the pair that has the set;
    `rallies`: the rallies with no sure score between that point and the next sure one; `begun`: the games of the next set that are played there; `start`: the fewest rallies that
    the game of the last sure score still needs: none when that point itself can end it, one when it did not, four (a tie-break seven) when the game had not begun; `silent`: between
    the two points is a time with no rally that is longer than a rest (REST), so rallies can be missing.
    Too few rallies for that game and the games of the next set: the count does not have them all, so nothing follows. One more game for `won` must be a legal end of the set, and no
    other end may fit: a longer set needs more games, a game needs four rallies (a tie-break seven), and they are not on the film. From 6-6 there is one end only. Pure."""
    end = tuple(n + (i == won) for i, n in enumerate(games)); longer = [e for e in set_ends(won) if e != end and e[0] >= games[0] and e[1] >= games[1]]; low = start + 4 * begun
    if end not in set_ends(won) or rallies < low: return None
    if not longer: return list(end)
    need = lambda e: 4 * (sum(e) - sum(games) - 1) + (3 if sum(e) == 13 else 0)
    return list(end) if rallies < low + min(map(need, longer)) and not silent else None


def last_score(doc):
    """The score at the last sure point of a count (`counted`), or None when it has none: {"serve_t": that point, "sets": the sets that are over [{"won": the row, or None
    when nobody can say which of the two, "games": [n, n], or None when they are not sure (`set_end`)}], "running": the games of the set after them, or None when no sure
    point of it is on the film}. When the count knows the score after that point, it is that one. A count can write the end of a set as its games (6-4) before it gives the set to
    the winner: that set is over here. None too when a set has games that no set can have, or goes on after its end. It is the score of a moment, and not the result of the match. Pure."""
    if not counted(doc): return None
    at, over, sets, games, running, rallies = None, [], [0, 0], [0, 0], False, 0
    start, silent, t, ended = 0, False, None, None      # of `set_end`; the time of the last rally; the state that was the end of a set, as the count wrote it
    for r in doc['points']:
        silent = silent or (t is not None and r['serve_t'] - t > REST); t = r['serve_t']
        if r['sure'] is not True: rallies += 1; continue
        for st in [r['before']] + [r['after']] * (r['after'] is not None):
            now, g, first = st['sets'], st['games'], st is r['before']; up = [b - a for a, b in zip(sets, now)]
            if (now, g) != ended:
                if min(up) < 0: return None      # the set went on after its end
                if any(up):
                    won = None if all(up) else up.index(max(up))
                    over += [{'won': won, 'games': set_end(games, won, rallies, sum(g), start, silent) if sum(up) == 1 else None} for _ in range(sum(up))]
                last = next((w for w in (0, 1) if tuple(g) in set_ends(w)), None); running = last is None and (first or running and not any(up) or any(g))
                start = 0 if first else 1 if not any(up) and g == games else 7 if g == [6, 6] else 4
                if last is None:
                    if max(g) > 5 and sorted(g) not in ([5, 6], [6, 6]): return None
                    sets, games, ended = now, g, None
                else: over.append({'won': last, 'games': list(g)}); sets, games, ended = [n + (i == last) for i, n in enumerate(now)], [0, 0], (now, g)
            rallies, silent = 0, False
        at = r['serve_t']
    return None if at is None else {'serve_t': at, 'sets': over, 'running': list(games) if running else None}


def verdict(scores, found, sure_winners=0):
    """(shown, why, need) for the matches of a reel. `scores`: each match's set score; `found`: the points the sound
    found in the whole film (None: not counted, as for stretches a person chose); `sure_winners`: the points with a
    winner read for sure. Shown only when every match has a score, the sound found the points all of them need, and each
    needed point has a sure winner. Pure."""
    needs = [least_points(s) for s in scores]
    if not needs or any(n is None for n in needs): return False, 'no_score', None
    need = sum(needs)
    if found is not None and found < need: return False, 'few_points', need
    if sure_winners < need: return False, 'no_winners', need
    return True, None, need


def tiers(scores, found, engine=None, rows=None, detector=None, sure=SURE):
    """What a reel may claim, tier by tier. `engine`: the file of score_engine.py for the match (None: no count);
    `rows`: the file of score_rows.py for it; `detector`: {serve_t: (winner, chance)} of winner.py. ->
    {"sets": bool, "games": bool, "sure_games": [sure, of], "why": code or None, "need": points,
    "points": [serve_t with a point score], "winners": {serve_t: [winner, "forced" | "detector"]}}. A winner of the
    detector that the count contradicts is not shown. The codes of `why` are the three of `verdict`, so the line of the
    app stays the same. Pure."""
    def off(why, need): return {'sets': False, 'games': False, 'sure_games': [0, 0], 'why': why, 'need': need, 'points': [], 'winners': {}}
    needs = [least_points(s) for s in scores]
    if not needs or any(n is None for n in needs): return off('no_score', None)
    need = sum(needs)
    if found is not None and found < need: return off('few_points', need)
    if not engine or not engine.get('ok'): return off('no_winners', need)
    G = stats.games_of(engine)
    by_set = []
    for g in G:
        s_no = g.get('set')
        if not by_set or by_set[-1][0] != s_no:
            by_set.append((s_no, []))
        by_set[-1][1].append(g)

    def sure_game(g, set_all_vote_only=False):
        pts = g['points']
        if not all('game_margin' in r and (r['game_margin'] is None or r['game_margin'] >= GAME_SURE) for r in pts):
            return False
        # Defense-in-depth: if every observed point in the set is $0 pass-1 vote-only, only structurally forced
        # games (`game_margin is None`, e.g. 0-6 or the set-winning last game) may be marked sure.
        if set_all_vote_only and any(r.get('game_margin') is not None for r in pts):
            return False
        return True

    in_sure = set()
    n_sure = 0
    # Prefix-or-suffix invariance (owner decision, 10 Dec 2026) plus verified dual-pass spoken game_calls anchors:
    # within each set, a sure game's cumulative game score is mathematically invariant iff every game between it and
    # an exact anchor (0-0 start, typed final set score, or a dual-pass verified spoken game call) is sure.
    lock_calls = {}
    for lk in (engine.get('locks') or []):
        if isinstance(lk, dict) and lk.get('set') is not None and isinstance(lk.get('game_calls'), dict):
            lock_calls[lk['set']] = {int(k) for k in lk['game_calls'].keys() if str(k).isdigit()}
    in_proven_cum = set()
    for s_no, sg in by_set:
        set_obs = [r for g in sg for r in g['points'] if not r.get('unseen')]
        set_all_vote = bool(set_obs) and all(r.get('vote_only') for r in set_obs)
        flags = [sure_game(g, set_all_vote_only=set_all_vote) for g in sg]
        anchors = {0, len(sg)} | {idx for idx in lock_calls.get(s_no, set()) if 0 <= idx <= len(sg)}
        for k, g in enumerate(sg):
            if flags[k]:
                n_sure += 1
                for r in g['points']:
                    if r.get('serve_t') is not None:
                        in_sure.add(r['serve_t'])
            if flags[k]:
                anchored_left = any(a <= k and all(flags[a:k]) for a in anchors)
                anchored_right = any(a >= k + 1 and all(flags[k + 1:a]) for a in anchors)
                if anchored_left or anchored_right:
                    for r in g['points']:
                        if r.get('serve_t') is not None:
                            in_proven_cum.add(r['serve_t'])
    won = {r['serve_t']: r['won'] for r in engine.get('points', []) if r.get('serve_t') is not None and not r.get('unseen')}
    sure_det = {t: w for t, (w, c) in (detector or {}).items() if c >= sure and won.get(t) == w}
    # what the count forces alone is "forced"; what it forces only with the sure winners of the detector rests on them.
    # A forced winner rests on its game's winner, so only a sure game forces.
    person = {r['serve_t']: r['won'] for r in engine.get('points', []) if r.get('confidence') == 1.0 and not r.get('unseen')}
    winners = {t: [w, 'detector'] for t, w in sure_det.items()}
    for t, w in stats.forced(engine, sure={**person, **sure_det}).items():
        if t in in_sure: winners.setdefault(t, [w, 'detector'])
    for t, w in stats.forced(engine, sure=person).items():
        if t in in_sure: winners[t] = [w, 'forced']
    shown = sorted(r['serve_t'] for r in (rows or {}).get('points', []) if 'points' in (r.get('before') or {}) and r['serve_t'] in in_proven_cum)
    return {'sets': True, 'games': n_sure == len(G), 'sure_games': [n_sure, len(G)], 'proven_games': sorted(in_proven_cum),
            'why': None, 'need': need, 'points': shown, 'winners': winners}


def strip(points, tier=None):
    """points.json without what claims a score: the card of numbers, the score box, the winner of each point. In
    place; answers what it took out. With `tier` (from `tiers`), only the claims whose tier is off: the box and the
    card stay when every game is sure (the box draws the games), and a point keeps "won" only where its winner line
    may stand. Pure but for the change in place."""
    keep_box = bool(tier and tier.get('games')); lines = (tier or {}).get('winners') or {}
    gone = [] if keep_box else [k for k in ('card', 'score_box') if points.pop(k, None) is not None]
    for p in points.get('points', []):
        if not isinstance(p, dict) or 'won' not in p: continue
        line = lines.get(p.get('serve_t'))
        if line is not None and line[0] == p['won']: continue
        p.pop('won'); gone.append(f"won:{p.get('id', '?')}")
    return gone


if __name__ == '__main__':
    print(verdict([sys.argv[1]], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 0))
