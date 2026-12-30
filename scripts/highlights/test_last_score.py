"""Tests of the two cards with the score of the match (score_card.py): "final score" for a typed result, and "last sure score on film" for a match with none, whose film can stop before the match ends.

run: python3 -I scripts/highlights/test_last_score.py                                             (the rules, the words, the plan and the examiner: the standard library)
     HL_HOME=<folder with fonts/> ~/kicksmash/venv/bin/python scripts/highlights/test_last_score.py      (and the drawing and the parts of a reel: pillow, opencv)

Made-up input only. A row of a count is written here as (sets, games, the score after the ball: (sets, games), or None when nobody knows it); "?" is a rally with no sure score.
"""
import contextlib, io, json, os, runpy, subprocess, sys, tempfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import honest, look_plan, reel_qa, score_bridge as sb, score_card

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


def count(*rows):
    st = lambda s, g: {'sets': list(s), 'games': list(g), 'names': ['Near', 'Far']}; out = []
    for i, r in enumerate(rows):
        out.append({'serve_t': 100.0 + 20 * i, 'sure': False} if r == '?' else {'serve_t': 100.0 + 20 * i, 'sure': True, 'p': 0.95, 'won': None, 'before': st(*r[:2]), 'after': st(*r[2]) if r[2] else None})
    d = {'verdict': honest.COUNTED, 'pairs': ['', ''], 'points': out}; assert honest.counted(d), rows; return d


def last(*rows):
    """-> (the sets that are over as "4-6", "won 1" (no sure games) or "?" (nobody can say who), the games of the running set)."""
    d = honest.last_score(count(*rows))
    return d and ([('-'.join(map(str, s['games'])) if s['games'] else '?' if s['won'] is None else f"won {s['won']}") for s in d['sets']], d['running'])


O = (0, 0)
same = lambda s, g: (s, g, (s, g))      # a point after which the games are the same
S45 = same(O, (4, 5)); B = (0, 1)       # the last point of set 1 at 4-5; one set for the second row

# ---- 1. the score at the last sure point
check(last(S45, (O, (4, 5), (B, O)), same(B, O), (B, (1, 1), None), '?') == (['4-6'], [1, 1]), 'the film of 28 December: 4-6, and 1-1 when the film stops; the rally with no sure score after it counts for nothing')
check(honest.last_score(count(S45, (O, (4, 5), (B, O)), same(B, O), (B, (1, 1), None), '?'))['serve_t'] == 160.0, 'the time of the last sure point, not of the last rally')
check(last(same(O, (2, 1)), (O, (2, 1), (O, (3, 1)))) == ([], [3, 1]), 'one set; the score after the last point, when the count knows it')
check(last(same(O, (2, 1)), (O, (3, 1), None)) == ([], [3, 1]), 'the score before the last point, when nobody knows what came after it')
check(last('?', '?') is None and honest.last_score(dict(count(S45), verdict='x')) is None and honest.last_score(None) is None, 'no sure point, or no good count: no score')
check(last((O, (5, 2), ((1, 0), O))) == (['6-2'], None), 'the film stops with the last point of a set: no set 2 of 0-0, because no point of it is on the film')
check(last((O, (5, 2), ((1, 0), O)), same((1, 0), O)) == (['6-2'], [0, 0]), 'the first point of set 2 is on the film: 0-0')
check(last((O, (5, 2), ((1, 0), O)), ((1, 0), (6, 6), ((1, 1), O)), ((1, 1), (3, 2), None)) == (['6-2', '6-7'], [3, 2]), 'a third set, and a tie-break that is over')
check(last(same(O, (6, 6))) == ([], [6, 6]), 'the film stops in a tie-break')

# ---- 2. the games of a set that is over: only when they follow from the sure points
for games, won, want in (((5, 0), 0, [6, 0]), ((0, 5), 1, [0, 6]), ((5, 4), 0, [6, 4]), ((6, 5), 0, [7, 5]), ((5, 6), 1, [5, 7]), ((6, 6), 0, [7, 6]), ((6, 6), 1, [6, 7]),
                         ((5, 5), 0, None), ((5, 5), 1, None), ((4, 5), 0, None), ((6, 5), 1, None), ((3, 4), 1, None), ((0, 0), 0, None), ((2, 2), 1, None), ((5, 6), 0, None), ((7, 6), 0, None)):
    check(honest.set_end(games, won, 0, 0) == want, (games, won, want))
check(all(honest.set_ends(1) == [e[::-1] for e in honest.set_ends(0)] and len(honest.set_ends(w)) == 7 for w in (0, 1)), 'seven legal ends for each pair')
check(last((O, (4, 5), None), same(B, O)) == (['4-6'], [0, 0]), 'the next sure point is the next rally: one game lies between')
check(last((O, (4, 5), None), *'???????', same(B, O)) == (['4-6'], [0, 0]), 'seven rallies between: 5-7 needs two games more, so eight')
check(last((O, (4, 5), None), *'????????', same(B, O)) == (['won 1'], [0, 0]), 'eight rallies between: it can be 5-7')
check(last((O, (3, 5), None), *'???', same(B, O)) == (['3-6'], [0, 0]) and last((O, (3, 5), None), *'????', same(B, O)) == (['won 1'], [0, 0]), 'from 3-5 one game more (4-6) needs four rallies')
check(honest.set_end((5, 6), 1, 6, 0) == [5, 7] and honest.set_end((5, 6), 1, 7, 0) is None, 'from 5-6 the longer set has a tie-break: seven rallies')
check(honest.set_end((6, 6), 1, 40, 0) == [6, 7], 'from 6-6 there is one end only')
check(honest.set_end((5, 2), 0, 3, 0) == [6, 2] and honest.set_end((5, 2), 0, 4, 0) is None and all(honest.set_end((a, b), 0, n, 0) == (honest.set_end((b, a), 1, n, 0) or [None])[::-1] or honest.set_end((a, b), 0, n, 0) is honest.set_end((b, a), 1, n, 0) is None
      for a in range(7) for b in range(7) for n in range(30)), 'the same rule for both teams')
check(last((O, (4, 5), None), *'?????', same(B, (0, 1))) == (['4-6'], [0, 1]), 'five rallies, and four of them are the first game of set 2')
check(last((O, (4, 5), None), *'???', same(B, (0, 1))) == (['won 1'], [0, 1]), 'a game of set 2 is over in three rallies: the count does not have all of them, so nothing follows')
check(last((O, (3, 4), None), same(B, O)) == (['won 1'], [0, 0]), 'two games lie between: the winner of the set, and no number')
check(last(same((1, 0), (2, 2))) == (['won 0'], [2, 2]), 'no point of set 1 is sure')
check(last(S45, same((0, 2), (1, 0))) == (['won 1', 'won 1'], [1, 0]), 'a whole set with no sure point: both sets are of one pair')
check(last(S45, same((0, 2), O)) == (['won 1', 'won 1'], [0, 0]), 'also when the next sure point comes at once: the last sure games are of one of the two sets, and never of both')
check(last(S45, same((1, 1), (1, 0))) == (['?', '?'], [1, 0]), 'one set each, and nobody can say which')

# the score after a point says that its set went on, so the game that ends the set still needs rallies
check(last(S45, same(B, O)) == (['won 1'], [0, 0]) and last(S45, '?', same(B, O)) == (['4-6'], [0, 0]), 'after the last sure point it is still 4-5: one rally at least is between, or the count does not have them all')
check(last(S45, *'????', same(B, (0, 1))) == (['won 1'], [0, 1]) and last(S45, *'?????', same(B, (0, 1))) == (['4-6'], [0, 1]), 'and four more for a game of the next set')
check(last((O, (4, 4), (O, (4, 5))), *'???', same(B, O)) == (['won 1'], [0, 0]) and last((O, (4, 4), (O, (4, 5))), *'????', same(B, O)) == (['4-6'], [0, 0]), 'a game that begins after the last sure point needs four rallies')
check(last((O, (5, 6), (O, (6, 6))), *'??????', same(B, O)) == (['won 1'], [0, 0]) and last((O, (5, 6), (O, (6, 6))), *'???????', same(B, O)) == (['6-7'], [0, 0]), 'and a tie-break seven')
check(last(S45, *'????????', same(B, O)) == (['4-6'], [0, 0]) and last(S45, *'?????????', same(B, O)) == (['won 1'], [0, 0]), '5-7 needs the end of this game and two more: nine rallies')


def gap(rows, i, s):
    """-> the sets of a count with `s` seconds more before row i."""
    d = count(*rows)
    for r in d['points'][i:]: r['serve_t'] += s
    return [x['games'] for x in honest.last_score(d)['sets']]


NEXT = ((O, (4, 5), None), '?', same(B, O)); check([gap(NEXT, i, s) for i, s in ((1, 0), (1, 100), (1, 101), (2, 101), (1, 880))] == [[[4, 6]], [[4, 6]], [None], [None], [None]], 'a silence longer than a rest: rallies can be missing, so no number')
check(gap((*NEXT, '?'), 3, 900) == [[4, 6]] and gap(((O, (3, 5), None), *NEXT), 1, 900) == [[4, 6]] and gap(((O, (6, 6), None), same(B, O)), 1, 900) == [[6, 7]], 'a silence at another place says nothing about this set; from 6-6 there is one end only')

# a count can write the end of a set as its games, before the set is given to its winner: the set is over, and its games are known
for g, won in (((6, 4), 0), ((0, 6), 1), ((7, 5), 0), ((6, 7), 1)):
    low = tuple(n - (i == won) for i, n in enumerate(g)); word = '-'.join(map(str, g)); one = (1 - won, won)
    check(last((O, low, (O, g))) == ([word], None), ('a set that is over is not the running one', g))
    check(last((O, low, (O, g)), same(one, O)) == ([word], [0, 0]) and last((O, low, (O, g)), (one, (1, 0), None)) == ([word], [1, 0]), ('and is not lost when the next set begins', g))
    check(last((O, low, (O, g)), (O, g, None)) == ([word], None), ('the same end once more is the same set', g))
    check(last((O, low, (O, g)), same((1, 1), (2, 1))) == ([word, f'won {1 - won}'], [2, 1]), ('and a whole set after it with no sure point', g))
for rows in (((O, (6, 4), None), (O, (7, 4), None)), ((O, (6, 3), None), (O, (6, 4), None)), (same(O, (7, 7)),), (same(O, (7, 2)),), ((O, (5, 4), (O, (6, 4))), same(B, O))): check(last(*rows) is None, ('games that no set can have, or a set that goes on after its end: no score', rows))
check(last(same(O, (6, 5))) == ([], [6, 5]) and last(same(O, (5, 5))) == ([], [5, 5]), 'these sets go on')

# ---- 3. when there is a card, and what reel.json says
FOUR = [{'id': f'p{k}', 'name': n, 'team': k // 2} for k, n in enumerate(('Ana', 'Bo', 'Cy', 'Di'))]
WHO = {'state': 'sure', 'ask': [], 'tracks': [{'track': k, 'player': f'p{k}', 'name': '', 'confidence': 0.99} for k in range(4)], 'near_pairs': [[0, 1]] * 2}
FILM = count(S45, (O, (4, 5), (B, O)), same(B, O), (B, (1, 1), None), '?')


def job(doc=FILM, score='', serves=(5.0, 45.0), start='2026-12-28T18:02:38+07:00', matches=None, files=None, who=WHO, **req):
    """What the job makes of a match folder: -> (points.json, "last_score" of the score, how often it asked when the film began). The two rallies of the reel are served at 100 and 120 s of the film."""
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        m = f'{td}/match'; os.makedirs(m); J = lambda d, f: json.dump(d, open(f'{td}/{f}', 'w')); asked = []
        J({'clips': [[95.0, 115.0], [115.0, 135.0]]}, 'film.json'); J({'stretches': [[0.0, 20.0], [40.0, 60.0]]}, 'match/stretches.json'); J({'clips': [{}, {}]}, 'match/clips.json'); J(who, 'match/who.json')
        if doc is not None: J(doc, 'match/score-count.json')
        for f, d in (files or {}).items(): J(d, f'match/{f}')
        p = {'points': [{'id': f'c{i}', 'serve_t': s, 'won': 0} for i, s in enumerate(serves)], 'last_score': 'of an earlier run'}
        r = {'matches': matches or [{'code': 'A', 'score': score, 'players': FOUR}], 'score_count': True, **req}
        got = sb.prepare_fastreel_score(m, r, p, start=lambda: (asked.append(1), start)[1]); return p, sb.said_last_score(m, r, got['score']), len(asked)


p, said, asked = job(FILM)
card = {'names': ['Ana & Bo', 'Cy & Di'], 'sets': [{'won': 1, 'games': [4, 6]}], 'running': [1, 1], 'clock': '18:05'}
check(p['last_score'] == card, ('the card: the names of the box, the sets, the running set, and the time at the court (18:02:38 and 160 s)', p.get('last_score')))
check(said == {'shown': True, 'from': 'count', 'why': None, 'film_s': 160.0, **card}, ('reel.json says it, and from what', said))
check(p['score_box'] is True and 'card' not in p, 'the box is as it was')
for none in ('', None, 'yesterday', '2026-12-28', '20261228', '2026-12-28T', '2026-12-28T25:00:00'): check(job(FILM, start=none)[0]['last_score']['clock'] is None, ('nobody knows when the film began: nothing about the time', none))
check(job(FILM, start='2026-12-28 18:02')[0]['last_score']['clock'] == '18:04', 'an hour and a minute are a time of day')
for score in ('6-4 6-2', '4-6 6-4 10-8', ' 6-4', '4-6 1-1'):
    q, why, asked = job(FILM, score=score); check('last_score' not in q and why == {'shown': False, 'from': 'typed result', 'why': 'the match has a typed result'} and not asked, ('a typed result: no such card', score, why))
for score in ('  ', '6-4 7-4', 'walkover', '1-0'): check(job(FILM, score=score)[0].get('last_score') == card and job(FILM, score=score)[1]['shown'] is True, ('what is no result of a padel match does not stop the card of the count', score))
OTHER = dict(WHO, near_pairs=[[0, 2], [0, 2]])
for why, k in {sb.NO_COUNT: {'doc': None}, 'the count has no sure point': {'doc': count('?', '?')},
               'the upload has more than one match': {'matches': [{'score': '', 'players': FOUR}] * 2}, 'the older engine has its own score of this match': {'files': {'score-engine.json': {}}},
               'no rally of the reel has a sure score, so nobody can say which team a row of the count is': {'serves': (15.0, 55.0)},
               'no clip says which team a row of the count is: in none is it sure which two partners stand at the near end': {'who': OTHER}}.items():
    q, got, _ = job(**{'doc': FILM, **k}); check('last_score' not in q and got == {'shown': False, 'from': None, 'why': why}, (why, got, q.get('last_score')))
q, got, _ = job(count(same(O, (6, 2)), same(O, (7, 2)))); check('last_score' not in q and got == {'shown': False, 'from': None, 'why': 'the count has a set with games that no set can have'}, got)
for k in ({'doc': dict(FILM, points=FILM['points'][::-1])}, {'score_count': False}, {'score_count': False, 'doc': None}): check(job(**k)[1] == {'shown': False, 'from': None, 'why': sb.NO_COUNT}, ('a count that is refused is the same for the reel as none', k.keys()))
q, got, _ = job(FILM, matches=[{'score': '6-4 6-2', 'players': FOUR}] * 2); check('last_score' not in q and got == {'shown': False, 'from': None, 'why': 'the upload has more than one match'}, ('two matches: the result of one of them is not the reason', got))

for whole, why in (({'matches': [{'score': '6-4'}]}, 'the match has a typed result'), ({'matches': [{'score': ''}]}, sb.NO_COUNT), ({}, sb.NO_COUNT)):
    check(sb.last_score_card('/nowhere', whole, None, None) == (None, {'shown': False, 'from': 'typed result' if 'typed' in why else None, 'why': why}), ('clips and no whole film: reel.json has a reason too', why))

# ---- 3b. the typed result
DECIDED = ('6-0', '6-4 6-2', '4-6 7-5 7-6', '7-6(5) 6-7(12) 6-3', '6-4 3-6 10-8', '6-4 3-6 14-12', '6-4 3-6 30-28', '6-4 3-6 10-0', '4-2 5-3 5-4', '4-1 5-4(3)', '4-2 2-4 10-7', '8-6', '9-8', '9-8(4)', '10-8', '6-1 6-1 6-1 1-6 6-1', '  6-4   6-2 ')
LEVEL = ('6-4 3-6', '7-6 6-7', '4-2 2-4', '6-4 3-6 6-0 0-6', '4-2', '3-5', '5-4', '5-4(3)')      # as many sets for each team; or one set that can be a short one, or one to six that stopped
OPEN = ('4-6 1-1', '6-4 4-2', '6-4 4-1', '6-4 4-0', '6-4 5-3', '6-4 5-4', '4-6 6-4 4-2', '4-6 4-2', '6-4 6-2 1-0', '6-4 5-5', '6-4 6-5', '6-4 6-6', '6-4 5-2', '3-2', '6-5', '4-2 3-3', '4-2 4-4', '0-2', '4-3', '4-2 4-3')
NO = {'is not a result of a padel match': ('', None, ' ', 'walkover', '6-4,6-2', '6:4', '6-4 6-2 ret', '-6-4', '100-98'), 'is not one that the app stores': ('0-0', '6-4 6-2 0-0', '6-4 ' * 6, '99-97', '31-29', '6-4 3-6 32-30'), 'says who won, and not the games': ('1-0', '0-1'),
      'has the number of a tie-break behind a set with no tie-break': ('6-4(5)', '6-4(5) 6-2', '6-4 7-5(3)', '6-4 5-4(3)', '7-5 5-4(3)', '10-8(1)'), 'has a set before the last one that no such match can have': ('10-8 6-4', '4-3 4-2', '1-1 6-4', '7-4 6-4', '6-4 4-2 6-4', '4-2 6-4 6-4', '6-4 6-5 6-2', '8-3 6-4'),
      'has a last set that no such match can have': ('7-4', '7-7', '8-7', '9-9', '6-4 8-3', '6-4 9-2', '6-4 3-6 10-9', '6-4 3-6 13-10', '6-4 3-6 9-7', '4-2 6-4', '4-2 5-2', '4-2 5-5', '4-2 6-5')}
for scores, want in ((DECIDED, (True, False)), (LEVEL, (False, False)), (OPEN, (False, True))):
    for s in scores: r = honest.typed_score(s); check(isinstance(r, dict) and (r['decided'], r['open']) == want and r['sets'] == honest.typed_sets(s) and len(r['sets']) == len(s.split()), ('is the match decided, and is its last set not over', s, r))
for why, scores in NO.items():
    for s in scores: check(str(honest.typed_score(s)).endswith(why) and honest.typed_sets(s) is None, ('no card, and why', s, honest.typed_score(s)))
check(honest.typed_sets('4-6 7-6(5)') == [[4, 6], [7, 6]], 'as it was typed, in its order')
own = lambda score='4-6 7-5 6-3', **k: {'matches': [dict({'code': 'A', 'score': score, 'players': FOUR}, **k)]}
FINAL = {'names': ['Ana & Bo', 'Cy & Di'], 'sets': [[4, 6], [7, 5], [6, 3]], 'decided': True, 'open': False}
check(sb.final_score_card(own()) == (FINAL, {'shown': True, 'why': None, **FINAL}), sb.final_score_card(own()))
check(sb.final_score_card(own(players=FOUR[::-1]))[0]['names'] == ['Bo & Ana', 'Di & Cy'], 'the first number is of the first team, in any order of the players')
for team in ((1, 2), ('a', 'b')): check(sb.final_score_card(own(players=[dict(p, team=team[p['team']]) for p in FOUR]))[0] == FINAL, ('the two words for the teams', team))
check(sb.final_score_card(own(title_a='The Aces', title_b='Lobs'))[0]['names'] == ['The Aces', 'Lobs'] and sb.final_score_card(own(title_a='The Aces'))[0]['names'] == ['The Aces', 'Cy & Di'], 'the titles, as on the score box')
for why, r in {'the match has no typed result': own(''), 'the typed result "6-4 7-4" has a last set that no such match can have': own(' 6-4  7-4'), 'the typed result "1-0" says who won, and not the games': own('1-0'), 'the typed result "walkover" is not a result of a padel match': own('walkover'), 'the upload has more than one match': {'matches': own()['matches'] * 2},
               'the request does not give two different names for the two teams': own(players=[dict(p, name='Ana') for p in FOUR])}.items(): check(sb.final_score_card(r) == (None, {'shown': False, 'why': why}), (why, sb.final_score_card(r)))
TWO = {'title_a': 'The Aces', 'title_b': 'Lobs'}
one = lambda i, **k: [dict(p, **k) if j == i else p for j, p in enumerate(FOUR)]
for ps in ([], one(1, no_team=True), one(1, team=None), one(3, team=' '), [dict(p, team=p['team'] or None) for p in FOUR], [dict(p, team=' ' if p['team'] else 0) for p in FOUR], [{k: v for k, v in p.items() if k != 'team'} for p in FOUR], [dict(p, team=0) for p in FOUR], [dict(p, no_team=True) for p in FOUR]):
    for title in ({}, TWO): check(sb.final_score_card(own(players=ps, **title)) == (None, {'shown': False, 'why': 'the request does not say who plays with whom'}), ('a player with no team: no card, as for the box of a count, and no pair with one name', ps, title))
    check(sb.teams_of_rows({}, own(players=ps), WHO, [])[1] == 'the request does not say who plays with whom', 'the same rule')
for k in ({'title_a': 'Team A', 'title_b': 'Team B'}, {'title_b': 'team b'}, {'title_a': 'Pair A'}, {'title_a': 'Player 1 & Player 2'}, {'title_a': 'Ana and Player 2'}, {'players': one(2, name='Unknown')}): check(sb.final_score_card(own(**k)) == (None, {'shown': False, 'why': 'the request has a word in the place of a name'}), ('no name is better than a wrong one', k))
check(sb.final_score_card(own(title_a='+1 Crew', title_b='Team Spirit'))[0]['names'] == ['+1 Crew', 'Team Spirit'], 'these are names')
with mock.patch.object(sb, 'no_font', side_effect=lambda names, fonts=None: f'no font for {names} in {fonts}'):
    q, said, _ = job(FILM, score='6-4 6-2'); got = sb.put_final_score(q, own('6-4 6-2'), 'F'); check(got == {'shown': False, 'why': "no font for ['Ana & Bo', 'Cy & Di'] in F"} and score_card.part(q) is None and said['why'] == 'the match has a typed result', ('names that cannot be drawn: no card, and the count does not take its place', got))
REPO = os.path.join(HERE, '..', '..', 'src', 'lib', 'og', 'fonts')


def fonts_of(folder):
    """The fonts of the repository under the names of the house font: -> a folder for HL_HOME."""
    os.makedirs(f'{folder}/fonts'); [os.symlink(os.path.abspath(f'{REPO}/Inter-{a}.ttf'), f'{folder}/fonts/BarlowCondensed-{b}.ttf') for a, b in (('ExtraBold', 'ExtraBold'), ('ExtraBold', 'ExtraBoldItalic'), ('Regular', 'SemiBold'))]; return folder


with tempfile.TemporaryDirectory() as td:
    F = f'{fonts_of(td)}/fonts'; check(sb.final_score_card(own(), F)[0] == FINAL and 'no font of the job can draw' in sb.final_score_card(own(title_a='\U00013000\U00013001x'), F)[1]['why'], ('a sign that no font has', sb.final_score_card(own(title_a='\U00013000\U00013001x'), F)))
for r in ({}, None): check(sb.final_score_card(r) == (None, {'shown': False, 'why': 'the match has no typed result'}), r)
p = {'final_score': 'of an earlier run', 'points': []}; check(sb.put_final_score(p, own('')) == {'shown': False, 'why': 'the match has no typed result'} and p == {'points': []}, ('no typed result: points.json is as it was, and the card of an earlier run goes', p))
check(sb.put_final_score(p, own())['shown'] and p == {'points': [], 'final_score': FINAL}, p)
q, said, _ = job(FILM, score='4-6 7-5 6-3'); sb.put_final_score(q, own()); check('final_score' in q and 'last_score' not in q and score_card.part(q)[0] == 'final_score', 'a typed result and a good count: the typed result alone')
q, said, _ = job(FILM, score='6-4 7-4'); sb.put_final_score(q, own('6-4 7-4')); check('last_score' in q and 'final_score' not in q and score_card.part(q)[0] == 'last_score', 'a typed text that is no result: the card of the count, by its own rule')
q, said, _ = job(None, score='6-4 7-4'); sb.put_final_score(q, own('6-4 7-4')); check(score_card.part(q) is None and not said['shown'], 'and no card without a count')
q, said, _ = job(FILM, score='4-6 1-1'); sb.put_final_score(q, own('4-6 1-1')); check(q['final_score'] == {'names': ['Ana & Bo', 'Cy & Di'], 'sets': [[4, 6], [1, 1]], 'decided': False, 'open': True} and 'last_score' not in q, 'a typed result that stopped in its second set: its own card')

# ---- 3c. the words of the cards (score_card.py), and the names in their plates
won = lambda w, *g: {'won': w, 'games': list(g) or None}
say = score_card.last([won(1, 4, 6), won(0, 7, 6)], [2, 3], '18:41')
check([c['label'] for c in say['cols']] == ['SET 1', 'SET 2', 'SET 3'] and [c['now'] for c in say['cols']] == [False, False, True], ('the set that is not finished is the last one, and only that one', say))
check([c['cells'] for c in say['cols']] == [[('4', False), ('6', True)], [('7', True), ('6', False)], [('2', True), ('3', True)]], ('each number on the row of its own team, bright for the winner of the set', say))
check((say['head'], say['under'], say['mark'], say['foot']) == ('LAST SURE SCORE ON FILM', 'AT 18:41', 'NOT FINISHED', 'THIS MAY NOT BE THE FINAL RESULT'), say)
check(score_card.last([], [0, 0])['under'] == '' and not any(c['now'] for c in score_card.last([won(1, 4, 6)], None)['cols']), 'no time: not a word about it; no running set: nothing is "not finished"')
check([c['cells'] for c in score_card.last([won(1), won(None)], None)['cols']] == [[('', False), ('WON', True)], [('', False), ('', False)]], 'games that are not sure: WON for the winner, never a number; nobody knows who: no word at all')
say = score_card.final([[4, 6], [7, 5], [10, 8]], True, False); check([c['cells'] for c in say['cols']] == [[('4', False), ('6', True)], [('7', True), ('5', False)], [('10', True), ('8', False)]], say)
check(say['head'] == 'FINAL SCORE' and (say['under'], say['mark'], say['foot']) == ('', '', '') and not any(c['now'] for c in say['cols']), ('a result: nothing is not finished, and no line says that it may not be the result', say))
check([c['label'] for c in score_card.final([[6, 4]] * 5, True, False)['cols']] == ['S1', 'S2', 'S3', 'S4', 'S5'], 'five sets have short labels')
for score, head, now in (('6-4 3-6', 'MATCH SCORE', False), ('4-2', 'MATCH SCORE', False), ('6-4 4-2', 'MATCH SCORE', True), ('4-6 1-1', 'MATCH SCORE', True), ('6-4', 'FINAL SCORE', False)):
    r = honest.typed_score(score); say = score_card.final(r['sets'], r['decided'], r['open']); check((say['head'], say['under'], say['foot'], say['mark']) == (head, '', '', 'NOT FINISHED' * now) and [c['now'] for c in say['cols']] == [False] * (len(r['sets']) - 1) + [now], ('the headline is true, and the mark stands under a set that is not over', score, say))
    check([tuple(int(w) for w, _ in c['cells']) for c in say['cols']] == [tuple(s) for s in r['sets']] and (not now or [b for _, b in say['cols'][-1]['cells']] == [True, True]), ('the numbers as typed; a set that is not over has no winner', score, say))
ruler = dict(width=lambda s, size: len(s) * size / 2, stands=lambda lines, size: len(lines) * size <= 170, cut=lambda s, size, room: s[:int(room / size * 2)])
for one, two in (([['Ana & Bo'], ['Cy & Di']], [['Ana &', 'Bo'], ['Cy &', 'Di']]), ([['A' * 17 + ' & ' + 'B' * 16], ['Bo']], [['A' * 17 + ' &', 'B' * 16], ['Bo']]), ([['W' * 36], ['Bo']], [['W' * 36], ['Bo']])):
    for room in (250, 400, 800):
        rows, size = score_card.fit(one, two, room, **ruler); check(all(ruler['width'](s, size) <= room for lines in rows for s in lines) and all(ruler['stands'](lines, size) for lines in rows) and score_card.NAME_LOW <= size <= 84, ('a name stays in its plate', one, room, rows, size))
check(score_card.fit([['Ana & Bo'], ['Cy & Di']], [['Ana &', 'Bo'], ['Cy &', 'Di']], 800, **ruler) == ([['Ana & Bo'], ['Cy & Di']], 84) and score_card.fit([['W' * 36], ['Bo']], [['W' * 36], ['Bo']], 400, **ruler) == ([['W' * 26], ['Bo']], 30), 'the largest letters that fit; a word that never fits is cut')
check(score_card.part({}) is None and score_card.part({'last_score': None, 'final_score': None, 'points': [], 'card': {'rows': []}}) is None and score_card.part({'last_score': card, 'final_score': FINAL})[:2] == ('final_score', 'finalscore'), 'no score, no part; both: the typed result')


# ---- 3d. the plan of a reel (reel_points.py "plan") with stand-ins for what needs pictures: which parts there are, and what is drawn
def dry(more, tall=False):
    """-> ([(the name of a part, its plan)], what cards.py was asked to draw: [(the function, the names, ...)])"""
    fake = {n: mock.MagicMock(name=n) for n in ('numpy', 'cv2', 'gfx', 'hdr', 'closeup', 'scorebox', 'cards', 'look_place')}; fake['cv2'].imencode.return_value = (True, mock.Mock(tobytes=lambda: b'x')); fake['hdr'].kind.return_value = None; fake['numpy'].array.return_value = 0
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        m, w = f'{td}/match', f'{td}/reel'; os.makedirs(f'{m}/kf'); J = lambda d, f: json.dump(d, open(f'{m}/{f}', 'w')); open(f'{m}/kf_times.txt', 'w').write('0\n')
        J({'names': {str(i): n['name'] for i, n in enumerate(FOUR)}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'Ana & Bo', 'pair_b': 'Cy & Di', 'score': '', 'date': '', 'venue': ''}, 'match-1.json'); J({'beat': 0.48}, 'look.json')
        J({'points': [{'id': 'c0', 'serve_t': 2.0, 'start_t': 0.5, 'last_t': 7.0, 'dead_t': 8.0, 'end': 11.0, 'track': 'c.json', 'planned': True, 'round': {'n': 1, 'of': 1, 'final': False}}], 'outro': {'line1': 'a', 'line2': 'b'}, **more}, 'points.json')
        argv = ['reel_points.py', f'{td}/proxy.mp4', f'{m}/points.json', f'{m}/match-1.json', w, f'{td}/x.mp4', 'plan']
        with mock.patch.dict(sys.modules, fake), mock.patch.dict(os.environ, HL_HOME=td, TALL=str(int(tall)), VERSUS='', LOOK='1'), mock.patch.object(sys, 'argv', argv):
            try: runpy.run_path(f'{HERE}/reel_points.py', run_name='__main__')
            except SystemExit as e: assert not e.code, e.code
        return [(f[3:-5], json.load(open(f'{w}/{f}'))) for f in sorted(os.listdir(w)) if f[:2].isdigit()], [(c[0], *c[1][1:]) for c in fake['cards'].method_calls]


plain, drawn = dry({}); check([n for n, _ in plain] == ['point0', 'outro'] and drawn == [], ('no typed result and no count: the parts of a reel as before', plain, drawn))
for more, name, call in (({'last_score': card}, 'lastscore', ('last_score', card['names'], card['sets'], card['running'], card['clock'])), ({'final_score': FINAL}, 'finalscore', ('final_score', FINAL['names'], FINAL['sets'], True, False))):
    for tall in (False, True):
        got, drawn = dry(more, tall); check([n for n, _ in got] == ['point0', name, 'outro'] and drawn == [(*call, tall)], ('one part more, after the last rally and before the end card, drawn from points.json', got, drawn))
        d = dict(got)[name]; check(d['kind'] == 'card' and d['hold_end'] is True and d['to_beat'] is True and d['dur'] >= 4.5 and d['image'].endswith(f'/{name}.png'), ('no black picture before the end card, and the end card comes on a beat', d))
        check(dict(got)['point0'] == dict(plain)['point0'] and {k: v for k, v in dict(got)['outro'].items() if k != 'image'} == {k: v for k, v in dict(plain)['outro'].items() if k != 'image'}, 'the other parts are the same')
check([dry({'final_score': dict(FINAL, decided=d, open=o)})[1][0][3:5] for d, o in ((True, False), (False, False), (False, True))] == [(True, False), (False, False), (False, True)], 'the drawer hears if the match is decided and if the last set is open')
check([n for n, _ in dry({'last_score': card, 'final_score': FINAL})[0]] == ['point0', 'finalscore', 'outro'], 'never both')
check([n for n, _ in dry({'card': {'title': 'N', 'rows': [['8', 'rallies']]}, 'final_score': FINAL})[0]] == ['point0', 'card', 'finalscore', 'outro'], 'after the card of numbers')

fades = lambda **more: dict(dry(more)[0])['point0'].get('fade_audio_out'); check(fades(outro=None) is None and fades(outro=None, final_score=FINAL) == fades(outro=None, last_score=card) == fades() == 0.8, 'the sound of the last rally goes down before the card, also in a reel with no end card')
code = next(s for s in open(f'{HERE}/reel_points.py') if 'code = max(' in s); check(all(f"'{f}'" in code for f in ('cards.py', 'score_card.py')), 'a part is drawn again when the words of the card change')

# ---- 4. the plan: where the card stands, and for how long
FPS = look_plan.FPS; clip = {'kind': 'clip', 't0': 0.5, 't1': 11.0, 'serve_t': 2.0, 'dead': 8.0, 'round': {'n': 1, 'of': 1, 'final': False}}
lay = lambda *cards: (lambda segs: (look_plan.lay(segs, {'beat': 0.48}), segs))([('versus', {'kind': 'file', 'n': 200}), ('point0', dict(clip))] + [(n, dict(d)) for n, d in cards])
LAST, END = ('lastscore', {'kind': 'card', 'dur': 4.5, 'hold_end': True, 'to_beat': True}), ('outro', {'kind': 'card', 'dur': 5.0, 'hold_end': True})
L, segs = lay(LAST, END); a, b = L['parts'][-2:]; n = b['from'] - a['from']
check([q['name'] for q in L['parts']] == ['versus', 'point0', 'lastscore', 'outro'] and a['to'] == b['from'] and b['to'] - b['from'] == 149, ('the parts follow each other', L['parts']))
check(a['on_beat'] is True and 4.5 - 1 / FPS <= n / FPS < 4.5 + 0.48 + 1 / FPS, ('the end card comes on a beat, and the card stays its own time or up to one beat more', a))
check(round(segs[2][1]['dur'] * FPS) == n == segs[2][1]['look']['n'], 'the drawer (render.py) makes as many pictures as the plan has')
plain = lay(END)[0]['parts'][-1]; check(plain['to'] - plain['from'] == 149 and lay(END)[1][-1][1]['dur'] == 5.0, 'the end card keeps its time')
check(lay(('card', {'kind': 'card', 'dur': 4.0}), END)[0]['parts'][-2]['to'] - lay(END)[0]['parts'][-1]['from'] == 119, 'a card of numbers keeps its time')

# ---- 5. the examiner of the reel
seg = lambda name, kind, dur: {'name': name, 'kind': kind, 'dur': dur}; CLIP, CARD, OUT = seg('point0', 'clip', 9.0), seg('lastscore', 'card', 4.8), seg('outro', 'card', 5.0)
look = lambda *s, **k: reel_qa.check_ending_and_audio([CLIP, *s], **k)
r = look(CARD, OUT, want_last_score=True); check(r['ok'] and r['has_last_score'] and r['has_outro'], r)
r = look(OUT, want_last_score=False); check(r['ok'] and not r['has_last_score'], r); check(look(OUT)['ok'] and look(CARD, OUT)['ok'], 'nobody asks')
r = look(CARD); check(r['failures'] == ['missing outro end card at end of reel'] and not r['has_outro'], ('this card is not the end card', r))
check(look(seg('card', 'card', 4.0))['ok'], 'a plain last card counts as the end card, as before')
check('too short' in look(dict(CARD, dur=2.9), OUT)['failures'][0], 'a card that nobody can read')
check(look(OUT, want_last_score=True)['failures'] == ['0 cards of the last score, the plan has 1'] and look(CARD, OUT, want_last_score=False)['failures'] == ['1 cards of the last score, the plan has 0'], 'the plan and the reel say the same')
check('2 cards' in look(CARD, CARD, OUT, want_last_score=True)['failures'][0], 'two of them')
for order in ((CARD, CLIP, OUT), (CARD, seg('card', 'stats_card', 5.0), OUT)): check(look(*order)['failures'] == ['the card of the last score is not right before the end card'], order)
BOX = dict(FILM, pairs=['Ana & Bo', 'Cy & Di']); whole = lambda score, doc=BOX, **k: reel_qa.check_reel_integrity({'matches': [{'score': score}]}, k or {'last_score': card}, doc); check(whole('')['ok'] and whole(None)['ok'] and whole('6-4 7-4')['ok'] and 'typed result' in whole('6-4')['failures'][0] and not whole('4-6 1-1')['ok'], 'a typed result and this card in one reel')
for bad in ({'sets': [{'won': 1, 'games': [5, 7]}]}, {'sets': [{'won': 0, 'games': [4, 6]}]}, {'sets': []}, {'running': [1, 2]}, {'running': None}, {'names': card['names'][::-1]}): check(['the card of the last score says' in f for f in whole('', last_score=dict(card, **bad))['failures']] == [True], ('the card has the numbers of the count, on their rows', bad))
check(not whole('', None)['ok'] and not whole('', {'pairs': ['', ''], 'points': []})['ok'], 'a card with no count behind it')
TYPED = seg('finalscore', 'card', 4.8); r = look(TYPED, OUT, want_final_score=True, want_last_score=False); check(r['ok'] and r['has_final_score'] and not r['has_last_score'] and r['has_outro'], r)
check(look(OUT, want_final_score=True)['failures'] == ['0 cards of the final score, the plan has 1'] and look(TYPED, OUT, want_final_score=False)['failures'] == ['1 cards of the final score, the plan has 0'], 'the same for the card of the typed result')
check(look(TYPED)['failures'] == ['missing outro end card at end of reel'] and look(dict(TYPED, dur=2.9), OUT)['failures'] == ['card of the final score too short (2.9s < 3.0s)'] and look(TYPED, CLIP, OUT)['failures'] == ['the card of the final score is not right before the end card'], 'its place and its time')
check(whole('4-6 7-5 6-3', final_score=FINAL)['ok'] and [f.split(',')[0] for f in whole('6-4 7-5 6-3', final_score=FINAL)['failures']] == ['the card of the final score says [[4'] and not whole('', final_score=FINAL)['ok'], 'the card has the numbers that were typed')
for bad in ({'decided': False}, {'open': True}): check(not whole('4-6 7-5 6-3', final_score=dict(FINAL, **bad))['ok'], ('and the headline and the mark that they ask for', bad))
with tempfile.TemporaryDirectory() as td:
    check(reel_qa._score_card_s(td) == 0.0, 'no such part'); json.dump({'dur': 4.8}, open(f'{td}/09-lastscore.json', 'w')); json.dump({'dur': 5.0}, open(f'{td}/10-outro.json', 'w')); check(reel_qa._score_card_s(td) == 4.8, 'its seconds, and not those of the end card')
    os.rename(f'{td}/09-lastscore.json', f'{td}/09-finalscore.json'); check(reel_qa._score_card_s(td) == 4.8, 'the card of the typed result is no light of the court either')

# ---- 6. the drawing
try: import cv2, numpy as np; from PIL import Image      # noqa: F401
except ImportError: print(f'ok {CHECKS} checks, WITHOUT cv2: the card was not drawn'); sys.exit(0)
KEEP = tempfile.TemporaryDirectory()
if 'HL_HOME' not in os.environ: os.environ['HL_HOME'] = fonts_of(f'{KEEP.name}/home')      # no house font here: the fonts of the repository
import cards, gfx                                        # noqa: E402

LONG = ['Maximiliana-Alexandra & Bartholomeus', 'Wolfeschlegelsteinhausenbergerdorffs']; check([len(x) for x in LONG] == [36, 36])
NAMES = [('Ana & Bo', 'Cy & Di'), LONG, (LONG[1], 'Bo'), ('W' * 36, 'M' * 36), ('Ñandú & Ångström', 'Ágnes & Žižka')]; over = lambda w, *g: {'won': w, 'games': list(g) or None}
SETS = [([], [3, 2]), ([over(1, 4, 6)], [1, 1]), ([over(1, 4, 6), over(0, 7, 6)], [6, 6]), ([over(1), over(None)], None), ([over(1)] * 6, [0, 0])]
for tall in (False, True):
    PW, PH = (1080, 1920) if tall else (1920, 1080); side = 54 if tall else 96; black = np.zeros((1080, 1920, 3), np.uint8)
    for K in ('1', '2'):
        os.environ['SCALE'] = K; k = gfx.reel_scale()
        for names in NAMES if K == '1' else NAMES[:2]:
            for sets, running in SETS:
                n = len(sets) + (running is not None); q = cards.last_score_plan(list(names), n, tall); what = (tall, K, names, n, q)
                check(q['x'] >= side and q['x'] + q['nw'] + n * q['cw'] <= PW - side, ('the plates are inside the safe area', what))
                pad, gap = cards.NAME_PAD[0], 2 * (q['size'] > cards.NAME_LOW)
                check(q['size'] >= cards.NAME_LOW and all(pad + gfx.name_w(s, q['size'], gap) <= q['nw'] - 24 for lines in q['rows'] for s in lines), ('a name stays in its plate', what))
                check(all(cards.name_lines(lines, q['size'], q['rh']) for lines in q['rows']), ('and in its height', what))
                check(honest.names_teams([' '.join(x) for x in q['rows']]), ('two teams that nobody can mix up', what))
        for names, (sets, running) in ((NAMES[0], SETS[1]), (LONG, SETS[2]), (NAMES[0], SETS[3])):
            im = cards.last_score(black, list(names), sets, running, '18:41', tall); check(im.shape == (PH * k, PW * k, 3), im.shape)
            ys, xs = np.where(im.max(2) > 40); check(xs.min() >= side * k - 2 and xs.max() <= (PW - side) * k + 2 and ys.min() >= 0.05 * PH * k and ys.max() <= 0.95 * PH * k, ('every word is in the safe area', tall, K, names, xs.min(), xs.max(), ys.min(), ys.max()))
    os.environ['SCALE'] = '1'; gfx.reel_scale(); draw = lambda sets, running, clock=None, names=('Ana & Bo', 'Cy & Di'): cards.last_score(black, list(names), sets, running, clock, tall)
    q = cards.last_score_plan(['Ana & Bo', 'Cy & Di'], 2, tall); cell = lambda im, r, i: im[q['y'] + r * (q['rh'] + q['gap']):, q['x'] + q['nw'] + i * q['cw'] + 2:][:q['rh'], :q['cw'] - 2]
    a, b = draw([over(1, 4, 6)], [1, 1]), draw([over(1)], [1, 1])
    check(np.array_equal(cell(a, 0, 1), cell(a, 1, 1)) and np.array_equal(cell(a, 0, 1), cell(b, 0, 1)) and not np.array_equal(cell(a, 0, 0), cell(a, 1, 0)), 'the running set is in the last cell, the set that is over in the first')
    lone = draw([over(None)], [1, 1]); check(np.array_equal(cell(b, 0, 0) > 100, cell(lone, 0, 0) > 100) and np.array_equal(cell(lone, 0, 0), cell(lone, 1, 0)) and (cell(b, 1, 0) > 200).sum() > 1000, 'games that are not sure: a dash, and WON for the pair that has the set')
    check(150 < (cell(lone, 0, 0).min(2) > 140).sum() < 600, ('the dash is there, and it is no word', (cell(lone, 0, 0).min(2) > 140).sum()))
    ink = lambda im, r, i: cell(im, r, i)[:, 2:-2].min(2) > 128; far = lambda x, y: (x != y).sum() / max(x.sum(), y.sum()); w = draw([over(0, 6, 2)], [2, 6]); six = ink(w, 0, 0)
    check(far(ink(w, 1, 1), six) < 0.05 and far(ink(w, 0, 1), six) > 0.3, ('the games of the running set stand on the row of their own pair: the 6 of the second pair is the 6 of set 1', far(ink(w, 1, 1), six), far(ink(w, 0, 1), six)))
    wide = lambda x: np.ptp(np.where(x.any(0))[0]); check(wide(ink(b, 1, 0)) > 1.3 * wide(six), ('WON is a word, and no number of games', wide(ink(b, 1, 0)), wide(six)))
    other = draw([over(1, 3, 6)], [1, 1]); d = np.abs(other.astype(int) - a).max(2) > 0; ys, xs = np.where(d); x0 = q['x'] + q['nw']; check(xs.min() >= x0 and xs.max() < x0 + q['cw'] and ys.max() < q['y'] + q['rh'], 'another number changes its own cell only')
    d = np.abs(draw([over(1, 4, 6)], [1, 1], '18:41').astype(int) - a).max(2) > 0; ys, xs = np.where(d); check(d.any() and ys.max() < q['y'] - 70, 'the time stands over the plates, and without a time there is nothing')
    ended = draw([over(1, 4, 6)], None); under = q['y'] + 2 * q['rh'] + q['gap'] + 18; lime = lambda im: (np.abs(im[under:under + 48].astype(int) - np.array(gfx.LIME[::-1])).max(2) < 3).sum(); check(lime(a) > 3000 and lime(ended) == 0, 'NOT FINISHED stands under a running set, and only there')
    typed = cards.final_score(black, ['Ana & Bo', 'Cy & Di'], [[4, 6], [6, 2]], False, False, tall); same_cells = draw([over(1, 4, 6), over(0, 6, 2)], None); check(all(np.array_equal(cell(typed, r, i), cell(same_cells, r, i)) for r in (0, 1) for i in (0, 1)), 'the typed result has the look of the other card')
    foot = q['y'] + 2 * q['rh'] + q['gap'] + 2; check(typed[foot:].max() == 0 and same_cells[foot:].max() > 200 and lime(typed) == 0, 'and under its plates there is nothing')
    stopped = cards.final_score(black, ['Ana & Bo', 'Cy & Di'], [[4, 6], [1, 1]], False, True, tall); check(all(np.array_equal(cell(stopped, r, i), cell(a, r, i)) for r in (0, 1) for i in (0, 1)) and lime(stopped) == lime(a) and stopped[under + 48:].max() == 0, 'a typed set that is not over has the mark, and there is no line under it')
    pill = lambda im: (lambda box: np.where((box.max(2) < 90).any(1))[0])(im[under:under + 48, slice(*(lambda xs: (xs.min() + 9, xs.max() - 8))(np.where((np.abs(im[under + 20].astype(int) - np.array(gfx.LIME[::-1])).max(1) < 3))[0]))])
    rows = pill(a); check(len(rows) > 12 and abs(rows.min() - (47 - rows.max())) <= 1, ('the words of the mark stand in its middle', rows.min(), 47 - rows.max()))
    # the headline: there is one, each card has its own, and it is in the middle
    top = 330 if tall else 100; head = lambda im: im[top:top + 118].min(2) > 128; heads = [head(cards.final_score(black, ['Ana & Bo', 'Cy & Di'], [[4, 6], [6, 2]], d, False, tall)) for d in (True, False)] + [head(a)]
    for h in heads: ys, xs = np.where(h); check(h.sum() > 3000 and abs(xs.min() + xs.max() - PW) < 12, ('a headline over the plates', h.sum()))
    check(all(far(x, y) > 0.3 for x, y in ((heads[0], heads[1]), (heads[0], heads[2]), (heads[1], heads[2]))), 'three headlines')
    # each name on the row of its own team, for both cards: the long one makes more ink, and a change of the two teams changes the rows
    pair = ('Maximiliana & Bartholomeus', 'Bo'); plate = lambda im, names, r: (lambda q: im[q['y'] + r * (q['rh'] + q['gap']):, q['x'] + 12:][:q['rh'], :q['nw'] - 14].min(2) > 128)(cards.last_score_plan(list(names), 2, tall))
    for card_of in (lambda names: draw([over(1, 4, 6)], [1, 1], names=names), lambda names: cards.final_score(black, list(names), [[4, 6], [6, 2]], False, False, tall)):
        one_, two_ = card_of(pair), card_of(pair[::-1]); ink_ = [[plate(im, ns, r) for r in (0, 1)] for im, ns in ((one_, pair), (two_, pair[::-1]))]; check(ink_[0][0].sum() > 3 * ink_[0][1].sum() > 0 and ink_[1][1].sum() > 3 * ink_[1][0].sum() > 0, ('the name of a team is on its own row', [[int(x.sum()) for x in y] for y in ink_]))
    for names in NAMES:
        for sets in ([[6, 4]], [[4, 6], [7, 6], [10, 8]], [[6, 4]] * 5):
            ys, xs = np.where(cards.final_score(black, list(names), sets, True, False, tall).max(2) > 40); check(xs.min() >= side - 2 and xs.max() <= PW - side + 2 and ys.min() >= 0.05 * PH and ys.max() <= 0.95 * PH, ('every word of it is in the safe area', tall, names, sets))

# ---- 7. the parts of a reel, with the real drawing: with a card of the score one part more
with tempfile.TemporaryDirectory() as R:
    M = f'{R}/match'; os.makedirs(f'{M}/kf'); J = lambda d, f: json.dump(d, open(f, 'w')); os.symlink(f"{os.environ.get('HL_HOME') or gfx.S}/fonts", f'{R}/fonts')
    open(f'{M}/kf_times.txt', 'w').write('0\n'); cv2.imwrite(f'{M}/kf/000001.jpg', np.full((1080, 1920, 3), 90, np.uint8)); subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=320x180:r=30:d=0.2', f'{R}/proxy.mp4'], check=True)
    J({'names': {str(i): n['name'] for i, n in enumerate(FOUR)}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'Ana & Bo', 'pair_b': 'Cy & Di', 'score': '', 'date': '', 'venue': ''}, f'{M}/match-1.json')
    J({'t0': 0.0, 'fps': 30.0, 'far': [], 'players': {}}, f'{M}/c.json'); J({'beat': 0.48}, f'{M}/look.json')
    base = {'points': [{'id': 'c0', 'serve_t': 2.0, 'start_t': 0.5, 'last_t': 7.0, 'dead_t': 8.0, 'end': 11.0, 'track': f'{M}/c.json', 'title': 'R', 'planned': True, 'round': {'n': 1, 'of': 1, 'final': False}}], 'outro': {'line1': 'a', 'line2': 'b'}}
    more = {'title': 'N', 'rows': [['8', 'rallies'], ['12', 'shots'], ['31', 'seconds']]}

    def parts(points, tall, **env):
        J(points, f'{M}/points.json'); w = tempfile.mkdtemp(dir=R)
        r = subprocess.run([sys.executable, f'{HERE}/reel_points.py', f'{R}/proxy.mp4', f'{M}/points.json', f'{M}/match-1.json', w, f'{R}/x.mp4', 'plan'], capture_output=True, text=True, env=dict(os.environ, HL_HOME=R, TALL=str(int(tall)), **env)); check(r.returncode == 0, r.stderr[-1500:])
        return {f: open(f'{w}/{f}', 'rb').read().replace(w.encode(), b'<w>') for f in sorted(os.listdir(w)) if not os.path.isdir(f'{w}/{f}')}
    stem = lambda got: [f[3:-5] for f in got if f[:2].isdigit()]
    for tall in (False, True):
        off, on = parts(base, tall), parts(dict(base, last_score=card), tall); check(stem(off) == ['point0', 'outro'] and stem(on) == ['point0', 'lastscore', 'outro'], ('the card is after the last rally and before the end card', stem(on)))
        d = json.loads(on['01-lastscore.json']); im = cv2.imdecode(np.frombuffer(on['lastscore.png'], np.uint8), 1); L = json.loads(on['look.json'])['parts']; check(d['kind'] == 'card' and d['hold_end'] is True and im.shape[:2] == ((1920, 1080) if tall else (1080, 1920)), d)
        check(L[1]['name'] == 'lastscore' and L[1]['on_beat'] and round(d['dur'] * FPS) == L[1]['to'] - L[1]['from'] and L[2]['from'] == L[1]['to'], ('its pictures are in the plan of the look', L))
        check(on['00-point0.json'] == off['00-point0.json'] and on['outro.png'] == off['outro.png'] and {k: v for k, v in json.loads(on['02-outro.json']).items()} == json.loads(off['01-outro.json']), 'the other parts are the same')
        check(stem(parts(dict(base, last_score=card), tall, LOOK='0')) == ['point0', 'lastscore', 'outro'], 'and without the look')
    q, _, _ = job(FILM, score='6-4 6-2'); typed = dict(base, card=more); check('last_score' not in q and stem(parts(typed, False)) == ['point0', 'card', 'outro'], 'a typed result: no card of this kind')
    for tall in (False, True):
        off, on = parts(typed, tall), parts(dict(typed, final_score=FINAL), tall); check(stem(on) == ['point0', 'card', 'finalscore', 'outro'] and on['00-point0.json'] == off['00-point0.json'] and on['outro.png'] == off['outro.png'], stem(on))
        im = cv2.imdecode(np.frombuffer(on['finalscore.png'], np.uint8), 1); check(im.shape[:2] == ((1920, 1080) if tall else (1080, 1920)), im.shape)
print(f'ok {CHECKS} checks')
