"""Unit checks for scripts/highlights/portrait_checks.py and syntax check for portrait.py."""
import math
import os
import py_compile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portrait_checks as pc

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _clean_face(size=64):
    """Smooth synthetic grayscale face with realistic cheek shading, dark eye band, and subtle mouth line."""
    g = []
    for r in range(size):
        row = []
        for c in range(size):
            # Gentle radial illumination centered on nose bridge
            dx = (c - size * 0.5) / (size * 0.5)
            dy = (r - size * 0.45) / (size * 0.5)
            val = 148.0 - 24.0 * (dx * dx + dy * dy)
            # Two eyes around row 20, cols 18 and 46
            if abs(r - 20) <= 2 and (abs(c - 18) <= 4 or abs(c - 46) <= 4):
                val -= 55.0
            # Subtle closed mouth around row 46, cols 22..42
            if abs(r - 46) <= 1 and 22 <= c <= 42:
                val -= 28.0
            row.append(max(10.0, min(250.0, val)))
        g.append(row)
    return g


# 1. Clean face passes both mesh and reflection checks with high factors.
clean = _clean_face()
m_clean = pc.mesh_score(clean)
r_clean = pc.reflection_score(clean)
ok(m_clean['mesh'] < 0.15 and m_clean['factor'] == 1.0, f'clean face flagged as mesh: {m_clean}')
ok(r_clean['reflection'] < 0.15 and r_clean['factor'] > 0.85, f'clean face flagged as reflection: {r_clean}')

# 2. Welded-wire cage mesh (periodic dark vertical + horizontal wires every 8 px) is caught strongly.
welded = [list(row) for row in clean]
for r in range(64):
    for c in range(64):
        if c % 8 == 0 or r % 8 == 0:
            welded[r][c] = max(15.0, welded[r][c] - 58.0)
m_welded = pc.mesh_score(welded)
ok(m_welded['mesh'] >= 0.45 and m_welded['factor'] < 0.55, f'welded cage mesh missed: {m_welded}')

# 3. Diagonal chain-link cage mesh is caught via diagonal bar profile.
chain = [list(row) for row in clean]
for r in range(64):
    for c in range(64):
        if (c - r) % 9 == 0:
            chain[r][c] = max(15.0, chain[r][c] - 55.0)
m_chain = pc.mesh_score(chain)
ok(m_chain['diag_bars'] >= 0.35 and m_chain['factor'] < 0.70, f'chain-link mesh missed: {m_chain}')

# 4. Bright glass reflection streak across mouth/lower face is caught strongly (even if skin-colored).
refl = [list(row) for row in clean]
for r in range(34, 58):
    for c in range(8, 56):
        # Wide bright washed-out specular glass band across mouth and cheeks
        if abs((r - 44) - 0.15 * (c - 32)) <= 6.5:
            refl[r][c] = 224.0
r_bad = pc.reflection_score(refl)
ok(r_bad['reflection'] >= 0.50 and r_bad['factor'] < 0.60, f'glass reflection over mouth missed: {r_bad}')
ok(r_bad['streak_ratio'] >= 0.50, f'expected long specular streak: {r_bad}')

# 5. Diagonal glass glare band across face is also caught.
diag_refl = [list(row) for row in clean]
for r in range(64):
    for c in range(64):
        if abs(r - c) <= 4:
            diag_refl[r][c] = 232.0
r_diag = pc.reflection_score(diag_refl)
ok(r_diag['reflection'] >= 0.55 and r_diag['factor'] < 0.55, f'diagonal glass glare missed: {r_diag}')

# 6. Small natural nose/forehead highlight is NOT falsely penalized.
nose_hi = [list(row) for row in clean]
for r in range(28, 33):
    for c in range(30, 34):
        nose_hi[r][c] = 200.0
r_nose = pc.reflection_score(nose_hi)
ok(r_nose['factor'] >= 0.90, f'small nose highlight over-penalized: {r_nose}')

# 7. Profile-photo fallback logic.
good_cand = [{'f': '000010.jpg', 'score': 0.52, 'why': {'mesh': 1.0, 'reflection': 0.95}}]
c_good = pc.choose_portrait_with_fallback(good_cand, profile_photo_path='/vol/profiles/p1.jpg')
ok(c_good['source'] == 'film' and c_good['f'] == '000010.jpg', f'clean film frame should win: {c_good}')

mesh_cand = [{'f': '000012.jpg', 'score': 0.35, 'why': {'mesh': 0.28, 'reflection': 1.0}}]
c_mesh = pc.choose_portrait_with_fallback(mesh_cand, profile_photo_path='/vol/profiles/p1.jpg')
ok(c_mesh['source'] == 'profile_photo' and c_mesh['reason'] == 'mesh_over_face', f'mesh should trigger profile fallback: {c_mesh}')

refl_cand = [{'f': '000014.jpg', 'score': 0.30, 'why': {'mesh': 1.0, 'reflection': 0.32}}]
c_refl = pc.choose_portrait_with_fallback(refl_cand, profile_photo_path='/vol/profiles/p1.jpg')
ok(c_refl['source'] == 'profile_photo' and c_refl['reason'] == 'glass_reflection', f'reflection should trigger profile fallback: {c_refl}')

low_cand = [{'f': '000016.jpg', 'score': 0.10, 'why': {'mesh': 1.0, 'reflection': 1.0}}]
c_low = pc.choose_portrait_with_fallback(low_cand, profile_photo_path='/vol/profiles/p1.jpg')
ok(c_low['source'] == 'profile_photo' and c_low['reason'] == 'low_film_score', f'low score should trigger fallback: {c_low}')

c_nofb = pc.choose_portrait_with_fallback(low_cand, profile_photo_path=None)
ok(c_nofb['source'] == 'film' and c_nofb.get('low_quality') is True, f'without profile photo keep best film frame marked low_quality: {c_nofb}')

c_empty = pc.choose_portrait_with_fallback([], profile_photo_path='/vol/profiles/p1.jpg')
ok(c_empty['source'] == 'profile_photo' and c_empty['reason'] == 'no_film_frame', f'empty candidates with profile photo failed: {c_empty}')
ok(pc.choose_portrait_with_fallback([], profile_photo_path=None) is None, 'empty candidates without profile photo should be None')

# 8. No face is better than a wrong face (24 December 2026): the sighting is sure, and the face is the player's more than anybody else's.
ok([pc.sure_sighting({'conf': c, 'margin': m}) for c, m in ((.9, 2.3), (.899, 9), (.99, 2.29), (.329, .71))] == [True, False, False, False], 'the limits of faces.py')
ok([pc.sure_sighting(s) for s in ({}, {'conf': .99}, {'margin': 9}, {'conf': None, 'margin': 9}, {'conf': .99, 'margin': None})] == [False] * 5, 'a sighting that does not say how sure it is, is not sure')
A, B = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0); mixed = (.6, .8, 0.0)
ok(pc.own_face(A, [A, A], [[B], []]) is True and pc.own_face(A, [A, None], [[None]]) is True, 'like the own faces, and nobody else is like it')
ok(pc.own_face(mixed, [A, A], [[B, B]]) is False and pc.own_face(mixed, [A, A], [[]]) is True, 'over the limit to the own faces (0.6), but nearer to another player (0.8)')
ok(pc.own_face((.36, 0.0, .93), [A], []) is False and pc.own_face((.37, 0.0, .93), [A], []) is True, 'the limit of SFace for one person')
ok(pc.own_face(A, [], [[B]]) is False and pc.own_face(None, [A], [[B]]) is False, 'one face alone proves nothing, and a face with no numbers neither')
# the lead over each other player: just the lead is not enough (0.125 and 0.75, 0.625 have no rounding)
keep, pc.OWN_LEAD = pc.OWN_LEAD, 0.125
ok(keep == 0.10 and [pc.own_face((.75, y, 0.0), [A], [[C], [B]]) for C in ((0.0, 0.0, 1.0),) for y in (.625, .624, .626)] == [False, True, False], 'a tie shows no face')
pc.OWN_LEAD = keep
sun, shade = (.97, .2431, 0.0), (.97, 0.0, .2431)      # one person in two tracks: each face is a little nearer to its own track (1.00 and 0.94)
ok(pc.own_face(sun, [sun, sun], [[shade, shade]]) is False and pc.own_face(shade, [shade], [[sun]]) is False, 'one person in two tracks: no face over two plates')
near = (.5, .8660, 0.0)      # as near to A as the means of one person (ONE_PERSON), and far enough away to pass own_face
ok(pc.own_face(A, [A], [[near]]) is True and pc.own_face(near, [near], [[A]]) is True, 'own_face lets both of them go')
ok([pc.two_of_one({0: [A, A], 1: [near], 2: [(0.0, 0.0, 1.0)]}, set(n)) for n in ((), (0, 1, 2), (0,), (1,), (2,))] == [{0, 1}, set(), {1}, {0}, {0, 1}], 'neither has a face, only the one with a sure name when it is alone; two sure names at 0.50 are two people')
ok([pc.two_of_one({0: [A], 1: [(c, (1 - c * c) ** .5, 0.0)]}, {0, 1}) for c in (.61, .59, .46)] == [{0, 1}, set(), set()] and pc.ONE_PERSON_SURE == 0.60, 'the limit for two sure names (two different players of a real film come to 0.460)')
ok([pc.two_of_one({0: [A], 1: [(c, (1 - c * c) ** .5, 0.0)]}, ()) for c in (.46, .44, .384)] == [{0, 1}, set(), set()] and pc.ONE_PERSON == 0.45 and pc.two_of_one({0: [A], 1: [], 2: [None]}, ()) == set(), 'the limit for two means (two different players of a real film come to 0.384), and nobody to compare with')

# four players whose names are all sure, with the likeness of a real film: 0 and 2 come to 0.460, and they are two people
def alike(G):
    """Made-up faces with the likeness G to each other (the rows of its Cholesky factor)."""
    L = [[0.0] * len(G) for _ in G]
    for i in range(len(G)):
        for j in range(i + 1):
            s = G[i][j] - sum(L[i][k] * L[j][k] for k in range(j)); L[i][j] = s ** .5 if i == j else s / L[j][j]
    return {i: [tuple(r)] for i, r in enumerate(L)}
film = alike([[1, .311, .460, .279], [.311, 1, .392, .213], [.460, .392, 1, .193], [.279, .213, .193, 1]]); like = sum(a * b for a, b in zip(film[0][0], film[2][0]))
ok(abs(like - .460) < 1e-9 and pc.two_of_one(film, {0, 1, 2, 3}) == set(), 'four sure names of a real film: four faces')
ok([pc.two_of_one(film, n) for n in ({0, 1, 3}, {1, 2, 3}, {1, 3}, set())] == [{2}, {0}, {0, 2}, {0, 2}], 'a pair with a name that is not sure keeps the limit of 0.45')

# a proven face is a face (29 December 2026): on a real film two pictures of the back of a head were the proven faces of a player, so the search found the backs of other heads and never the face of the player
ok([pc.real_face(v) for v in (.70, .75, .80, .849, .85, .95)] == [False] * 4 + [True] * 2, 'planted: a box that the detector is not sure of can be the back of a head or an arm: it is no face that says who somebody is')
ok("f[14] < 0.85" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'faces.py')).read() and pc.REAL_FACE == 0.85, 'faces.py and portrait_checks.py have one limit')
# the learned faces of the players whose name is sure
_ax = lambda i: tuple(float(j == i) for j in range(8)); _to = lambda i, c, j=6: tuple(c * x + (1 - c * c) ** .5 * y for x, y in zip(_ax(i), _ax(j)))          # a face with the likeness c to person i, and to nobody else
_entry = lambda f, n=pc.LEARNED_LEAST: {'templates': [f] * n}; _names = ('Nora', 'Emil', 'Maria', 'Mario'); _crew = [{'id': f'p{i}', 'name': n} for i, n in enumerate(_names)]; _all = set('0123'); _clips = lambda *no, n=2: {str(i): [_ax(i)] * n for i in range(4) if str(i) not in no}
def _learn(refs, known, crew=_crew, named=_all):
    """-> {player: how many learned faces it got}, who has none and why, who gets no portrait; and the faces of every other player are untouched."""
    new, add, no, odd = pc.with_learned(refs, known, crew, named); assert {k: v[:len(refs.get(k, []))] for k, v in new.items() if k in refs} == {k: list(v) for k, v in refs.items()} and all(new[k][len(refs.get(k, [])):] == v for k, v in add.items()) and set(new) == {*refs, *add}, new
    return {k: len(v) for k, v in add.items()}, no, odd
# which entry (1): the id as text, the same name, and only then a name with one other letter
_k = {'Maris': 1, 'Maria': 2, 'Nora': 3, 'Tom': 4, '7': 5, 'x9': 6}
ok([pc.gallery_key(_k, p) for p in ({'id': 7, 'name': 'Nora'}, {'id': 'x9'}, {'id': 'zz', 'name': 'maria'}, {'id': 'zz', 'name': 'Norra'}, {'id': 'zz', 'name': 'Tim'}, {'name': 'Tom'}, {'id': 'zz', 'name': 'Ada'})] == ['7', 'x9', 'Maria', 'Nora', None, 'Tom', None], 'an id that is a number, by id, the same name before one that is near and stands first, one other letter; a name of three letters must be the same')
ok(pc.gallery_key(_k, {'id': 'zz', 'name': 'Norra'}, near=False) is None and pc.gallery_key(_k, {'id': 'zz', 'name': 'Nora'}, near=False) == 'Nora' and pc.gallery_key({'': 1, 'A': 2}, {'id': 'x'}) is None and pc.gallery_key({'': 1, 'A': 2}, {'id': '', 'name': None}) is None, 'without the near names; no name and no id is nobody')
ok([pc.gallery_key(k, p, near=False) for k, p in (({'0': 1}, {'id': 0, 'name': 'Ada'}), (_k, {'id': 'zz', 'name': ' Maria '}), ({'Nora ': 1}, {'id': 'zz', 'name': 'Nora'}), ({' ': 1}, {'id': 'zz', 'name': '  '}))] == ['0', 'Maria', 'Nora ', None], 'planted: the id 0 is an id; spaces around the name of the player or of the entry do not matter; spaces alone are no name')
ok([pc.gallery_key(k, {'id': 'zz', 'name': n}) for k, n in (({'Mario ': 1}, 'Maria'), ({'Tim': 1}, 'Tom '), ({'Maria': 1}, ' Mario'))] == ['Mario ', None, 'Maria'], 'planted: one other letter is counted without the spaces, and a name of three letters stays one')
# a player without a proven face in the clips
ok(_learn(_clips('3'), {'p3': _entry(_ax(3))}) == ({'3': 6}, {}, {}) and _learn(_clips('1'), {'emil': _entry(_ax(1))})[0] == {'1': 6} and pc.with_learned(_clips('3'), {'p3': _entry((0, 0, 0, 3.0, 0, 0, 0, 0))}, _crew, _all)[0]['3'] == [list(_ax(3))] * 6, 'no face in the clips: the learned ones, by the id or by the same name, each of length 1')
_space = [*_crew[:3], {'id': 0, 'name': 'Anton '}]; ok([_learn(_clips('3'), {n: _entry(_ax(3))}, _space) for n in ('Anton', '0')] == [({'3': 6}, {}, {})] * 2 and _learn(_clips(), {'Anton': _entry(_ax(6))}, _space)[1:] == ({'3': 'they are not near enough to the faces of the clips'}, {}) and list(_learn(_clips(), {'0': _entry(_ax(6))}, _space)[2]) == ['3'], 'planted: a space behind the name, and the id 0: the entry is found; by the name it still takes no portrait away, by the id it does')
r = _learn(_clips('3'), {'Marlo': _entry(_ax(3))}); ok(r[0] == {} and list(r[1]) == ['3'] and r[2] == {}, f'planted: only a name with one other letter, and nothing in the clips to check it: not used: {r}')
# an entry of fewer than six faces: it finds nobody, it does not go to the faces of the clips, and it is no sign of another person
r = [_learn(c, {'p3': _entry(f, n)}) for c, f in ((_clips('3'), _ax(3)), (_clips(), _ax(3)), (_clips(), _ax(6))) for n in (1, 2, 5)]; ok(r == [({}, {'3': 'fewer than 6 learned faces'}, {})] * 9, f'planted: a thin entry is not used at all: {r}')
r = _learn(_clips('3'), {'p3': _entry(_ax(3)), 'p0': _entry(_to(3, .5), 5)}); ok(r[0] == {'3': 6} and list(r[1]) == ['0'], f'planted: the thin entry of another player says nothing of this one: {r}')
ok(_learn(_clips('3'), {'p3': _entry(_ax(3))}, named=set('012')) == ({}, {}, {}) and _learn(_clips('3'), {'p3': {'templates': []}}) == ({}, {}, {}) and _learn(_clips('3'), {}) == ({}, {}, {}), 'planted: a name that is not sure brings no learned face: it could be the one of somebody else; no entry, and an empty one')
r = _learn(_clips('3'), {'Maria': _entry(_ax(2))}); ok(r[0] == {} and set(r[1]) == {'2', '3'} and r[2] == {}, f'planted: Maria has an entry and Mario has none: both come to it, and neither gets it: {r}')
ok(_learn(_clips('3'), {'Maria': _entry(_ax(2)), 'Mario': _entry(_ax(3))})[0] == {'2': 1, '3': 6}, 'both have an own entry: each gets its own')
# a player with proven faces in the clips (2): one face more, and only from NEAR
_six = lambda c: {'p1': {'templates': [_to(1, c)] * 6}}; new = pc.with_learned(_clips(), _six(.53), _crew, _all)[0]['1']; ok(len(new) == 3 and max(abs(x - y) for x, y in zip(new[2], _to(1, .53))) < 1e-9 and pc.NEAR == .52, f'six learned faces are one face beside two of the clips: {len(new)}')
r = _learn(_clips(), _six(.51)); ok(r[0] == {} and list(r[1]) == ['1'] and r[2] == {}, f'planted: under NEAR the faces of the clips stand alone, and it is no sign of another person: {r}')
# the clips and the learned faces are two people (4)
r = _learn(_clips(), _six(.36)); ok(r[0] == {} and r[1] == {} and list(r[2]) == ['1'] and 'not of one person' in r[2]['1'] and _learn(_clips(), _six(.37))[2] == {}, f'planted: the entry of the same id is another person: one of the two is wrong, so no portrait; the limit of SFace for one person: {r}')
_lone = {**_clips(), '1': [_ax(1)]}; r = pc.with_learned(_lone, _six(.36), _crew, _all); ok(len(r[0]['1']) == 6 and r[0]['1'] == r[1]['1'] and max(abs(x - y) for x, y in zip(r[0]['1'][0], _to(1, .36))) < 1e-9 and r[2] == {} and r[3] == {} and _lone['1'] == [_ax(1)] and all(r[0][k] == list(_lone[k]) for k in '023'), f'ONE face of the clips that is not like six learned faces of the same id is left out, and the entry stands alone: {r[1:]}')
_mix = lambda **q: tuple(sum(q.get(f'a{i}', 0.0) * x for i, x in enumerate(col)) for col in zip(*map(_ax, range(8)))); _rest = lambda i, *q: {f'a{i}': (1 - sum(c * c for c in q)) ** .5}          # a face made of several persons, and what it has of person i when it has q of the others
r = [pc.with_learned({**_lone, '1': [f]}, {'p1': _entry(t)}, _crew, _all) for f, t in ((_ax(1), _to(0, .9)), (_ax(1), _ax(6)), (_ax(0), _ax(1)), (_mix(a1=.9, a0=.28, **_rest(7, .9, .28)), _to(1, .33)))]; ok([(x[1], x[2], list(x[3])) for x in r] == [({}, {}, ['1'])] * 4 and all('not of one person' in x[3]['1'] for x in r) and r[0][0] == _lone, f'planted: the one face is no nearer to the entry than to another player: the entry is another player, or a stranger, or the face is another player, or it is only 0.02 nearer: nobody knows which of the two is wrong, so no portrait, and the face still says who the others are not: {[x[1:] for x in r]}')
r = pc.with_learned({**_lone, '1': [_mix(a1=.9, a0=.26, **_rest(7, .9, .26))]}, {'p1': _entry(_to(1, .33))}, _crew, _all); ok(list(r[1]) == ['1'] and r[2] == r[3] == {} and (pc.LONE_LEAD, pc.LEARNED_MARGIN) == (.03, .10), f'and 0.037 nearer is enough: {r[1:]}')
# the lead counts over everybody else: over their clip faces, over their learned faces, and also over a face that is itself left out (the reviews of 30 December 2026)
_lead = lambda clips, **q: (lambda r: (sorted(r[1]), sorted(r[3])))(pc.with_learned(clips, q, _crew, _all)); _one = {**_clips('3'), '1': [_ax(1)]}
r = _lead(_one, p1=_entry(_mix(a1=.30, a3=.95, **_rest(6, .30, .95))), p3=_entry(_ax(1))); ok(r == ([], ['1']), f'planted: the entries of players 1 and 3 are exchanged, 1 has one true face in the clips and 3 has none: the face is like the entry that 3 has, so nobody gets a portrait of the other one: {r}')
r = [_lead(_one, p1=_entry(_to(1, .33)), p3=_entry(_mix(a3=.9, a1=c, **_rest(7, .9, c)))) for c in (.31, .29)]; ok([x[1] for x in r] == [['1'], []], f'planted: the learned faces of another player count with the same lead: 0.02 nearer is not enough, 0.04 is: {r}')
r = _lead({**_clips(), '1': [_mix(a2=.95, a1=.312)]}, p1=_entry(_ax(1))); ok(r == ([], ['1']), f'planted: the one face is of player 2, the last of the others: the lead is over each of them, not over one: {r}')
r = _lead({**_clips(), '1': [_ax(1)], '3': [_mix(a1=.28, a3=.96)]}, p1=_entry(_to(1, .35)), p3=_entry(_mix(a3=.3125, a7=.95))); ok('3' in r[1], f'planted: two players with one face that is not like the entry: the face of 1 is left out, and it still counts for 3, whose face is only 0.02 nearer to the own entry: {r}')
r = [_lead({**_clips(), '1': [_mix(a6=d, a0=o, a2=o, a3=o, **_rest(1, d, o, o, o))]}, p1=_entry(_ax(6))) for d, o in ((-.02, -.08), (.05, -.02), (.19, .10), (.21, .10))]; ok(r == [([], ['1'])] * 3 + [(['1'], [])] and pc.LONE_LIKE == .20, f'planted: the entry of a stranger, who is unlike the face, and less unlike than the other players: that is no sign: {r}')
r = [pc.with_learned(c, {'p1': _entry(t)}, _crew, _all) for c, t in ((_lone, _mix(a1=.3, a0=.9, **_rest(6, .3, .9))), ({**_lone, '2': [_ax(2)]}, _to(1, .33)))]; ok([(x[1], x[2], list(x[3]), x[0]['1']) for x in r] == [({}, {}, ['1'], [_ax(1)])] * 2 and 'and they look like another player' in r[0][3]['1'] and 'and another player has fewer than two faces' in r[1][3]['1'], f'planted: the entry takes the place of the one face and falls then: no portrait, and not the one poor face again: {[x[1:] for x in r]}')
r = pc.with_learned({'1': [_ax(1)]}, _six(.36), _crew, _all); ok(r[1] == {} and list(r[3]) == ['1'], f'planted: nobody else has a face, so nothing says that the one face is of the player: {r[1:]}'); r = _learn({**_lone, '1': [_ax(1)]}, {'p1': _entry(_to(1, .33), 5)}); ok(r == ({}, {'1': 'fewer than 6 learned faces'}, {}), f'planted: a thin entry takes no face of the clips away: {r}')
r = pc.with_learned(_lone, {'emil': {'templates': [_to(1, .36)] * 6}}, _crew, _all); ok(r[0]['1'] == [_ax(1)] and r[1] == {} and 'not near enough' in r[2]['1'], f'planted: an entry found by the name does not take the one face of the clips away: {r[1:]}')
ok([_learn(_clips(), {n: _entry(_ax(6))}) for n in ('EMIL', 'Emll')] == [({}, {'1': 'they are not near enough to the faces of the clips'}, {})] * 2, 'planted: an entry with the same name, or a near one, is another person: somebody else has that name too, so it is not used and takes no portrait away')
r = _learn(_clips(), {'p1': _entry(_ax(6))}, [*_crew[:2], {'id': 'p1', 'name': 'Maria'}, _crew[3]]); ok(r[0] == {} and set(r[1]) == {'1', '2'} and r[2] == {}, f'two players with one id: the entry is of one of them at most, so it is no sign against the other: {r}')
_twins = [*_crew[:2], {'id': 'a', 'name': 'Maria'}, {'id': 'b', 'name': 'Maria'}]; r = _learn(_clips(), {'Maria': _entry(_ax(2))}, _twins); ok(r[0] == {} and set(r[1]) == {'2', '3'} and r[2] == {}, f'two players with one name: the entry can be of one of them at most, so it is no sign against the other: {r}')
r = _learn(_clips(), {'Maria': _entry(_ax(6))}, [*_crew[:2], {'id': 'Maria', 'name': 'Maria'}, _crew[3]]); ok(list(r[2]) == ['2'] and list(r[1]) == ['3'], f'planted: Mario comes to the entry of Maria by one letter: it is still hers by the id, so it speaks against her faces: {r}')
# two players, one person (3)
_like = lambda c: {'p3': _entry(_to(0, c))}; r = _learn(_clips('3'), _like(.38)); ok(r[0] == {} and 'another player' in r[1]['3'] and _learn(_clips('3'), _like(.37))[0] == {'3': 6} and .372 < pc.LEARNED_OTHER < .380, f'planted: the entry holds another player of the match: not used: {r}')
r = _learn({**_clips('3'), '0': [_ax(0)]}, {'p3': _entry(_ax(3))}); ok(r[0] == {} and 'fewer than two faces' in r[1]['3'], f'planted: another player has one face alone: nobody can see that the entry holds that player: {r}')
ok(_learn({**_clips('3'), '0': [_ax(0)]}, {'p3': _entry(_ax(3)), 'p0': _entry(_to(0, .9))})[0] == {'0': 1, '3': 6} and _learn(_clips('0', '3'), {'p3': _entry(_ax(3))})[0] == {} and _learn(_clips('0', '3'), {'p3': _entry(_ax(3)), 'p0': _entry(_ax(0))})[0] == {'0': 6, '3': 6}, 'one face and the learned one are two; a player without any face: the same; two players who stand on their own entries')
ok(_learn(_clips('0', '3'), {'p3': _entry(_ax(3)), 'p0': _entry(_to(3, .5))})[0] == {}, 'planted: two players without a face in the clips whose entries are one person: neither'); ok(_learn(_clips('0', '3'), {'p3': _entry(_ax(3)), 'p0': _entry(_to(1, .5))})[0] == {}, 'planted: one entry is another player, so it goes; then the other player cannot be compared any more')
_l = tuple(.55 * x + (1 - .55 ** 2) ** .5 * y for x, y in zip(_ax(3), _ax(0))); r = _learn({**_clips(), '3': [_ax(3)]}, {'p3': _entry(_l)}); ok(r[0] == {} and 'another player' in r[1]['3'] and r[2] == {}, f'planted: with the learned face a player with one face of the clips looks like another player: the clips alone: {r}')
# how near is too near, measured on the film itself: (the likeness of player 0's own entry to player 0, that of the entry of 3 to player 0) -> is the entry of 3 used?
_near = lambda own, c, n=6: '3' in _learn(_clips('3'), {'p0': _entry(_to(0, own, 7), n), 'p3': _entry(_to(0, c))})[0]
ok([_near(.75, c) for c in (.38, .41, .44, .46)] == [True, True, True, False] and [_near(.50, c) for c in (.39, .41)] == [True, False] and [_near(.40, c) for c in (.29, .31)] == [True, False], 'the entry must be 0.10 further from the other player than that player\'s own entry is, and never as near as 0.45: with a good entry of player 0 a right one may come to 0.44, and with a poor one 0.31 is too near')
ok([_near(*x) for x in ((.36, .37), (.36, .38), (.75, .38, 5))] == [True, False, False], 'planted: the entry of player 0 is another person, or a thin one: it measures nothing, and the strict number counts')
_own = lambda d, c, **q: _learn(_clips(), {'p3': _entry(_mix(a3=d, a0=c, **_rest(6, d, c))), **q}); ok([list(_own(*x)[0]) for x in ((.54, .43), (.54, .45), (.70, .44), (.70, .46))] == [['3'], [], ['3'], []] and _own(.70, .44, p0=_entry(_to(0, .5, 7)))[0] == {'3': 1}, 'a player with faces of the clips: the entry must be 0.10 nearer to these than to the other player; how near the entry of the other player is does not count then')
# what measures nothing: an entry of two players, and one that itself looks like a third player. It must not make the limit of somebody else wider than the strict number
_wide = lambda own, crew=_crew: sorted(_learn(_clips('3'), {**own, 'p3': _entry(_to(0, .44))}, crew)[0]); ok('3' in _wide({'p0': _entry(_to(0, .65, 7))}), 'a good entry of player 0 lets a right entry of player 3 come to 0.44'); ok([_wide({'p0': _entry(_mix(a0=.65, a1=.65, **_rest(7, .65, .65)))}), _wide({'Marla': _entry(_to(0, .65, 7))}, [{'id': 'x0', 'name': 'Marla'}, {'id': 'x1', 'name': 'Marlo'}, *_crew[2:]])] == [[], []], 'planted: the entry of player 0 is as near to player 1, or players 0 and 1 share it: it goes, and it measures nothing for player 3')
r = _learn(_clips('2'), {'p0': _entry(_mix(a0=.68, a5=(1 - .68 ** 2) ** .5)), 'p2': _entry(_mix(a0=.41, a5=.295, **_rest(2, .41, .295)))}); ok(r == ({'2': 6}, {'0': 'they look like another player of the match'}, {}), f'planted: two people who are alike: the entry of 0 goes only because of the ENTRY of 2, not because of a face of the film: it still measures, and player 2, who has nothing else, keeps the right entry: {r}')
# two entries of one person: somebody stands in the gallery twice, or in the entry of somebody else
_twin = lambda x: _learn(_clips('3'), {'p0': _entry(_mix(a0=.70, a5=(1 - .70 ** 2) ** .5)), 'p3': _entry(_mix(a0=.44, a5=x, **_rest(6, .44, x)))}); r = [_twin(x) for x in (.63, .423, .395)]; ok([sorted(x[0]) for x in r] == [['0'], ['0'], ['3']] and pc.ONE_ENTRY == .60, f'planted: the entry of player 3 is 0.76, 0.61 and 0.59 like the entry of player 0, and 0.44 like the faces of player 0 in the clips: from 0.60 it is player 0: {r}')
_t5 = _to(0, .60, 7); r = _learn(_clips('3'), {'p0': _entry(_t5), 'p3': {'templates': [_ax(3)] * 3 + [_t5] * 3}}); ok(sorted(r[0]) == ['0'], f'planted: three of the six faces of an entry are of player 0: {r}'); _bent = _to(0, .30, 7); r = _learn(_clips('3'), {'p0': _entry(_bent), 'p3': _entry(_bent)}); ok(r[0] == {} and list(r[2]) == ['0'] and list(r[1]) == ['3'], f'planted: the faces of player 0 in the clips are poor, 0.30 like the own entry, and player 3 has the same entry: the clips do not show it, the two entries do: {r}')
r = _learn(_clips(), {'p0': _entry(_mix(a0=.70, a5=.7141)), 'p3': _entry(_mix(a3=.70, a5=.7141))}); ok(sorted(r[0]) == ['0', '3'], f'and entries that are half alike stay: {r}'); r = _learn(_clips(), {'p0': _entry(_mix(a0=.60, a5=.80)), 'p3': _entry(_mix(a3=.60, a5=.80))}); ok(r == ({}, dict.fromkeys('03', 'they look like another player of the match'), {}), f'planted: two players with faces in the clips, and entries that are 0.64 alike: neither gets a learned face, and both keep the own ones: {r}')
r = _learn({**_clips('3'), '0': [_ax(0)]}, {'p0': _entry(_to(0, .53, 1)), 'p3': _entry(_to(0, .42))}); ok(r == ({}, {'0': 'they look like another player of the match', '3': 'they look like another player of the match'}, {}), f'planted: the learned face of player 0 goes, and only with it the entry of 3 was far enough from player 0: 3 is asked again: {r}')
r = _learn(_clips('3'), {'p0': _entry(_to(0, .9)), 'p3': _entry(_to(0, .8))}); ok(r == ({'0': 1}, {'3': 'they look like another player of the match'}, {}), f'planted: the entry of 3 is player 0: it goes first, and player 0 keeps the learned face: {r}')
# the numbers that decide, for one line in the log
_say = {}; pc.with_learned(_clips('3'), {'p0': _entry(_to(0, .65, 7)), 'p1': _entry(_to(1, .40, 7)), 'p3': _entry(_to(0, .41))}, _crew, _all, _say); r = {k: {n: None if v is None else round(v, 2) for n, v in q.items()} for k, q in _say.items()}
ok(r == {'0': {'own': .65, 'other clips': 0.0, 'other entry': .70, 'limit': .45, 'room': .18}, '1': {'own': .40, 'other clips': 0.0, 'other entry': .70, 'limit': None, 'room': None}, '3': {'own': None, 'other clips': .41, 'other entry': .27, 'limit': .45, 'room': .04}}, f'for each player with learned faces: how near they are to the own faces and to others, and the limit that leaves the least room; no room for one that is not used anyway: {r}')
_line = pc.numbers_line({'3': {'own': None, 'other clips': .41, 'limit': .45}, '0': {'own': .6512}}); ok(_line == 'player 0: own 0.651 | player 3: own -, other clips 0.410, limit 0.450' and pc.numbers_line({}) == '', f'one line, likenesses only: {_line}')
# what the clips and the film are still asked after the learned faces: a face that is left out is no portrait, and its player is looked for in the film all the same
_l3 = {**_clips(), '1': [_ax(1)]}; r = pc.with_learned(_l3, {'p1': _entry(_to(1, .33)), 'p2': _entry(_ax(7))}, _crew, _all); bad = pc.no_clip_picture(_l3, r[0], r[1], r[3]); ok(pc.left_out(_l3, r[0], r[1]) == ['1'] and set(bad) == {'1', '2'} and bad['1'] == 'the one face of the clips is not like the learned faces' and 'not of one person' in bad['2'], f'no picture of the clips: of the face that is left out, and of the player whose faces are two people: {bad}')
ok(sorted(pc.looked_for(r[0], r[3])) == ['0', '1', '3'], f'planted: the player whose one face is left out IS looked for in the film, and nobody else is lost; the one without a portrait is not: {pc.looked_for(r[0], r[3])}')
ok(pc.left_out({'0': [[1.0]], '1': [[2.0]], '3': [[3.0]]}, {'0': [[1.0], [5.0]], '1': [[6.0]] * 6, '2': [[7.0]] * 6, '3': [[3.0]]}, {'0': [[5.0]], '1': [[6.0]] * 6, '2': [[7.0]] * 6}) == ['1'] and pc.no_clip_picture({'0': [[1.0]]}, {'0': [[1.0]]}, {}, {}) == {}, 'left out: only a face that is not in the faces any more, and a player without any is none')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'portrait_search.py')).read(); ok(all(_src.count(w) == 1 for w in ('refs, add, none = learned(M, refs)', 'bad = PC.no_clip_picture(clip, refs, add, none)', 'for k in PC.looked_for(refs, none):', 'in PC.not_own({')) and 'none = bad' not in _src, 'portrait_search.py asks these functions, with the players who get no portrait and not with those whose picture of the clips does not count (test_opening.py runs it, where cv2 is)')
r = pc.with_learned(_clips('1', '3'), {'p0': _entry(_to(0, .9)), 'p1': _entry(_ax(1)), 'p3': _entry(_ax(3))}, _crew, _all); ok(pc.learned_alone(r[0], r[1]) == ['1', '3'] and pc.learned_alone(*pc.with_learned(_lone, _six(.36), _crew, _all)[:2]) == ['1'] and pc.learned_alone(_clips(), {}) == [], 'who stands on learned faces alone: without a face in the clips, or with one that is left out; not who has own faces too')
# the last check: is each chosen face nearest to its own player?
_ch = {str(i): _ax(i) for i in range(4)}; _go = lambda chosen, clips=_clips(), learned={}: sorted(pc.not_own({**_ch, **chosen}, clips, learned)); ok(_go({}) == [] and pc.OWN_LEAD == .10, 'four right faces stay')
r = [[_go({'0': _mix(a0=.6, a1=c, **_rest(7, .6, c))}), _go({'0': _mix(a0=.6, a5=c, **_rest(7, .6, c))}, learned={'2': [_ax(5)] * 6})] for c in (.51, .49)]; ok(r == [[['0'], ['0']], [[], []]], f'planted: the chosen face is only 0.09 nearer to its own player than to the clip faces of another one, or to the learned faces: no portrait; with 0.11 it stays: {r}')
r = [_go({'0': _mix(a0=.5, a6=c, **_rest(7, .5, c)), '3': _mix(a3=.8, a6=.6)}) for c in (.7, .6)]; ok(r == [['0'], []], f'planted: it is 0.08 nearer to its own player than to the portrait of another one: {r}'); ok(_go({'3': _ax(0)}) == ['0', '3'], 'planted: one face on two portraits: neither stays')
_ex = {**_clips('3'), '1': [_ax(1)]}; r = pc.not_own({'1': _ax(3), '3': _ax(1)}, _ex, {'1': [_to(3, .95)] * 6, '3': [_to(1, .95)] * 6}); ok(list(r) == ['3'] and 'like player 1' in r['3'], f'planted: the learned faces of 1 and 3 are exchanged, and both faces were chosen by them: the one face of the clips that was left out speaks against the portrait of 3: {r}')
r = pc.not_own({'1': _mix(a1=.42, a0=.36, **_rest(7, .42, .36))}, {**_clips(), '1': [_ax(1)] * 2}, {'1': [_mix(a1=.6, a7=.8)] * 6}); ok(r == {}, f'the own player is the mean of the clip faces and the learned ones: together they lead: {r}')
ok(pc.not_own({'0': None, '1': _ax(1), '3': _ax(3)}, _clips('3'), {}) == {} and pc.not_own({}, {}, {}) == {} and pc.not_own({'0': _ax(0)}, {}, {}) == {}, 'a face that cannot be measured, and a player with nothing to compare with, are not judged')
# who else is in a cut-out: the poses, in sizes of the face
def stand(x, y, r, seen=.9):
    """The 17 points of somebody who stands with the face (size r) at x, y."""
    return [(x + a * r, y + b * r, seen) for a, b in ((0, 0), (-.2, -.1), (.2, -.1), (-.4, 0), (.4, 0), (-1, 1.2), (1, 1.2), (-1.2, 2.4), (1.2, 2.4), (-1.2, 3.4), (1.2, 3.4), (-.6, 3.6), (.6, 3.6), (-.6, 5.2), (.6, 5.2), (-.6, 6.6), (.6, 6.6))]
me, face_, all_in = stand(400, 200, 60), [370, 170, 60, 60], lambda x, y: True; behind = stand(280, 150, 40)
ok(pc.whose_body([behind, me], face_) == 1 and pc.whose_body([behind], [900, 170, 60, 60]) is None and pc.whose_body([], face_) is None and pc.whose_body([stand(400, 200, 60, .1)], face_) is None, 'the body with the face of the player; nobody has it, or its head is not seen')
ok(pc.second_person([me], face_, all_in) == 0 and pc.second_person([me, behind], face_, all_in) >= 10, f'planted: a person behind the player who is in the cut-out: {pc.second_person([me, behind], face_, all_in)}')
ok(pc.second_person([me, behind], face_, lambda x, y: x > 330) == 0, 'the same person, whom the cut-out left out: the player is alone')
ok(pc.second_person([me, [(x + 4, y - 3, s) for x, y, s in me]], face_, all_in) == 0 and pc.second_person([me, stand(405, 190, 45)], face_, all_in) == 0, 'the player found twice, and the pose of somebody who is hidden behind the player: these points are on the player')
ok(pc.second_person([me, stand(280, 150, 40, .4)], face_, all_in) == 0 and pc.second_person([behind], face_, all_in) is None, 'points that the pose does not see count for nothing; without the body of the player nobody can say it')
beside = [(x, y, .9) for x, y in ((345, 255), (339, 252), (351, 252), (333, 255), (357, 255))] + [(0, 0, 0)] * 12; ok(max(pc.off_body(p, me, face_) for p in beside[:5]) < pc.AWAY and pc.second_person([me, beside], face_, all_in) == 5, f'planted: a head close beside the head of the player, over the shoulder: its points lie on the lines of the player, and still it is a second person: {pc.second_person([me, beside], face_, all_in)}')
ok(pc.second_person([me, beside], face_, lambda x, y: x < 340) == 2 and pc.second_person([me, [(x, y, .4) for x, y, _ in beside]], face_, all_in) == 0 and pc.second_person([me, [*beside[5:10], *beside[:5], *beside[10:]]], face_, all_in) == 0, 'the points of that head that are in the cut, and that are seen; the same places as points of an arm are on the player')
# somebody who stands behind the player, and whom the cut-out left out: the pose puts the head on the shirt or on the arm of the player
head = lambda x, y, r=30: [(x, y, .9), (x - .2 * r, y - .1 * r, .9), (x + .2 * r, y - .1 * r, .9), (x - .4 * r, y, .9), (x + .4 * r, y, .9)] + [(0, 0, 0)] * 12; hid = {'the chest': (400, 310), 'beside the trunk, on its edge': (356, 350), 'the upper arm': (334, 310), 'the lower arm': (328, 380), 'the leg': (364, 480)}
ok({k: pc.second_person([me, head(*v)], face_, all_in) for k, v in hid.items()} == dict.fromkeys(hid, 0), f'planted: a head behind the own body of the player: a clean cut-out is not refused: { {k: pc.second_person([me, head(*v)], face_, all_in) for k, v in hid.items()} }')
ok([pc.second_person([me, head(*v)], face_, all_in) for v in ((400, 130), (330, 240), (292, 330))] == [5] * 3 and pc.second_person([me[:5] + [(0, 0, 0)] * 12, head(400, 310)], face_, all_in) == 5, 'a head over the player, over the shoulder and outside the arm is a second person; so is one in the chest when the pose does not see the body of the player')
arm = [(0, 0, 0)] * 9 + [(270, 300, .9), (0, 0, 0)] + [(0, 0, 0)] * 6; arm[7] = (200, 280, .9); ok(pc.second_person([me, arm], face_, all_in) == 2, 'planted: only the arm of somebody is in the picture')
ok(pc.off_body((400, 350, 1), me, face_) == 0.0 and abs(pc.off_body((400, 100, 1), me, face_) - 100 / 60) < 1e-6 and pc.off_body((100, 200, 1), me, face_) > 3, 'between the shoulders and the hips it is the player; above the head it is not')
big = lambda b: [(x * 3, y * 3, s) for x, y, s in b]; ok(pc.second_person([big(me), big(behind)], [v * 3 for v in face_], all_in) == pc.second_person([me, behind], face_, all_in), 'a film with three times as many pixels gives the same answer')

# the opening without names: the pairs from the play, and the proof that needs no name (the owner, 26 December 2026)
clip = lambda n, near, **k: {'a': 10.0 * n, 'b': 10.0 * n + 10, 'match': 1, 'near': near, **k}; play = [clip(0, [0, 1]), clip(1, [3, 2]), clip(2, [1]), clip(3, [])]; when = {'0': [1.0, 2.0, 35.0], '1': [3.0, 25.0], '2': [11.0, 12.0, 36.0], '3': [13.0, 19.9, 37.0]}
ok(pc.pairs_by_play(play, when) == ([['0', '1'], ['2', '3']], ''), 'who stands at one end together plays together')
ok(pc.sure_without_names(when, play) == ([['0', '1'], ['2', '3']], 'player 0, 1, 2, 3: proven moments in two or more clips'), 'rule (a) alone: moments in two clips for each of the four, and no word of the film is asked')
ok(pc.pairs_by_play([clip(0, [2, 0]), clip(1, [1, 3])], {'0': [1.0], '2': [2.0], '1': [11.0], '3': [12.0]})[0] == [['0', '2'], ['1', '3']], 'other pairs, in a fixed order')
ok(pc.pairs_by_play(play, {int(k): v for k, v in when.items()})[0] == [['0', '1'], ['2', '3']], 'a number or a word as the key')
no = lambda c, w=when: (lambda r: r[1] if r[0] is None else 'SURE')(pc.pairs_by_play(c, w))
ok(no([*play, clip(4, [0, 2])]) == 'the pairs are not sure: the clips do not agree', 'planted: one clip has two of other pairs together')
ok(no(play[:1] + play[2:]) == 'the pairs are not sure: no clip has a proven face of both player 2 and player 3', 'planted: the second pair was never seen at the near end')
ok(no(play[1:]) == 'the pairs are not sure: no clip has a proven face of both player 0 and player 1', 'planted: nor the first')
ok(no(play, {**when, '3': [1.0, 20.0]}) == 'the pairs are not sure: no clip has a proven face of both player 2 and player 3', 'planted: tracks that mix two pairs who look alike: the faces of two partners are in no clip together (20.0 is the next clip)')
ok(no(play, {**when, '3': [10.0]}) == 'SURE' and no([], when) == no([clip(0, [1])], when) == 'the pairs are not sure: no clip has two players at the near end', 'the first moment of a clip is in it; and no clip is no proof')
ok(no([*play, clip(4, [0, 4])]) == no([*play, clip(4, [4, 5])]) == no([*play, clip(4, [0, 1, 7])]) == no([*play, clip(4, [7])]) == 'the pairs are not sure: the clips have a player who is not one of the four', 'planted: a list with a player who is nobody: it is not left out')
crowd = lambda n: [dict(c, crowd=True) if i == n else c for i, c in enumerate(play)]; ok(no(crowd(0)) == 'the pairs are not sure: no clip has a proven face of both player 0 and player 1' and no(crowd(1)).endswith('player 2 and player 3') and no([*crowd(0), clip(4, [0, 1])], {**when, '0': [1.0, 41.0], '1': [3.0, 42.0]}) == 'SURE', 'planted: five people on the court in the one clip that shows a pair: it proves no pair; another clip can')
ok(no([dict(clip(0, [0, 2]), crowd=True), *play]) == 'the pairs are not sure: the clips do not agree', 'and a clip with too many people that says other pairs still stops the card')
ok(no([*play, clip(4, [0, 1], match=2)]) == no([*play, clip(4, [0, 1], match_sure=False)]) == 'the pairs are not sure: the film has more than one match' and no([{k: v for k, v in c.items() if k != 'match'} for c in play]) == 'SURE', 'planted: which clip is of which match leans on the names')
ok(no([dict(c, match=2) for c in play]) == 'the pairs are not sure: the film has more than one match', 'planted: all clips are of one match, and it is not the first')
ok(no([*play, clip(4, [0, 1, 2])]) == 'SURE', 'planted: three of the four at the near end: that clip says no pair, and it is no other pair')
ok('3 players' in no(play, {k: when[k] for k in '012'}) and '5 players' in no(play, {**when, '4': [1.0]}), 'four players, no more and no less')
less = lambda w: pc.sure_without_names(w, play); ok(less({**when, '1': [3.0]}) == (None, 'player 1 has proven moments in one clip alone, and the search in the film gave no proof') and less({**when, '1': [], '3': []}) == (None, '2 of 4 players have a face that is surely their own: not player 1, 3'), 'planted: three sure portraits are none, and one face alone proves nothing')
half = [play[0], *(dict(c, near=[]) for c in play[1:])]      # nobody saw the second pair
# rule (a) counts clips (the review of 26 December 2026): two moments of one clip are one witness, they can be the same wrong person
ok(less({**when, '1': [6.0, 7.0]}) == less({**when, '1': [0.0, 3.0, 6.0, 9.99]}) == (None, 'player 1 has proven moments in one clip alone, and the search in the film gave no proof') and less({**when, '1': [9.99, 10.0]})[0] is not None, 'planted: two moments of one clip, one second apart; and four; each side of a border is two clips')
ok(less({**when, '3': [10.0]}) == (None, 'player 3 has proven moments in one clip alone, and the search in the film gave no proof'), 'planted: one moment on the border of two clips is in one of them')
five = [play[0], play[1], dict(play[2], crowd=True), play[3]]; ok(pc.sure_without_names({**when, '1': [3.0, 25.0]}, five) == (None, 'player 1 has proven moments in one clip alone, and the search in the film gave no proof') and less({**when, '1': [3.0, 25.0]})[0] is not None and pc.sure_without_names({**when, '1': [3.0, 25.0, 35.0]}, five)[0] is not None, 'planted: the second clip of a player shows five people: it is no witness for rule (a); a third clip is')
ok(pc.sure_without_names({**when, '1': [25.0]}, five) == (None, 'the pairs are not sure: no clip has a proven face of both player 0 and player 1'), 'and such a clip alone proves no pair')
ok(less({**when, '1': [99.0, 120.0]}) == (None, '3 of 4 players have a face that is surely their own: not player 1') and less({**when, '1': [3.0, 99.0]})[0] is None, 'planted: a time that is in no clip is no witness')
# rule (b) (26 December 2026): proven moments in one clip, and the first pass of the search in the film. Each guard alone
one1 = {**when, '1': [3.0]}; EIGHT = [500.0, 510.0, 520.0, 530.0, 620.0, 630.0, 640.0, 700.0]; HAS = 'player 1 has proven moments in one clip alone, and '
def by_film(t=EIGHT, w=one1, span=(400.0, 900.0), one=(), **k): return pc.sure_without_names(w, play, {'span': span and list(span), 'players': {'1': {'moments': t, 'outside': 0, 'shared': 0, **k}}, 'one': list(one)})
def why_not(*a, **k): r = by_film(*a, **k); return r[1] if r[0] is None else 'SURE'
ok(by_film() == ([['0', '1'], ['2', '3']], 'player 0, 2, 3: proven moments in two or more clips; player 1: proven moments in one clip and 8 moments of the film'), f'rule (b): 8 moments in 3 stretches: {by_film()}'); ok(why_not(w={**when, '1': [6.0, 7.0]}) == 'SURE', 'also with two moments of one clip')
ok(why_not(EIGHT[1:]) == HAS + "7 moments of the film are surely this player's, 8 are needed", 'planted: 7 moments')
ok(why_not(EIGHT[1:], outside=2, shared=1) == HAS + "7 moments of the film are surely this player's, 8 are needed (not counted: 2 outside the match and 1 that another player could claim)", 'and the reason says what did not count')
ok([pc.stretches(t) for t in ([], [5.0], [5.0, 64.9], [5.0, 65.0], [130.0, 5.0, 65.0], [5.0, 40.0, 80.0, 120.0, 160.0])] == [0, 1, 1, 2, 3, 1], 'a new stretch begins 60 s after the moment before, not after the first one')
one_break = [599.5, 607.0, 615.0, 624.0, 633.0, 642.0, 651.0, 660.05]; ok(len({int(t // 60) for t in one_break}) == 3 and why_not(one_break) == HAS + 'the 8 moments of the film are in 1 separate stretch, 3 are needed', 'planted: one break of a minute that touches three minutes of the clock')
other = [59.0, 63.0, 67.0, 71.0, 75.0, 79.0, 83.0, 120.5]; ok(len({int(t // 60) for t in other}) == 3 and why_not(other, span=(0.0, 900.0)) == HAS + 'the 8 moments of the film are in 1 separate stretch, 3 are needed', 'planted: the same, of the second review')
ok(why_not([500.0 + 10 * n for n in range(6)] + [610.0, 620.0]) == HAS + 'the 8 moments of the film are in 2 separate stretches, 3 are needed' and why_not([500.0 + 10 * n for n in range(6)] + [610.0, 670.0]) == 'SURE', 'planted: two stretches; one more is enough')
ok(why_not(span=None) == HAS + 'the job knows no rally of the match', 'planted: nobody knows when the match was')
ok(why_not(one=['2', '1']) == 'the players 1, 2 look like one person' and why_not(one=['0', '2']) == 'the players 0, 2 look like one person', 'planted: two of the four are one person, also when it is not this player')
ok(why_not(w=when, one=['0', '2']) == 'the players 0, 2 look like one person' and why_not(w=when) == 'SURE', 'planted: all four are proven by the clips, and the faces of the film say that two of them are one person: nobody is shown')
two = lambda n, w=when, **k: pc.sure_without_names(w, play, matches=n, **k); ok(two(2) == two(2, film=False) == (None, 'the request has 2 matches, and without names nobody knows which clip is of which') and two(1)[0] is not None, 'planted: every clip says one and the same match, and the request has two')
m2 = [{'a': 0, 'b': 10, 'match': 2, 'near': [0, 1]}, {'a': 10, 'b': 20, 'match': 2, 'near': [2, 3]}]; w2 = {'0': [1.0, 11.0], '1': [2.0, 12.0], '2': [3.0, 13.0], '3': [4.0, 14.0]}; ok(pc.sure_without_names(w2, m2, None, 2)[0] is None and pc.sure_without_names(w2, m2) == (None, 'the pairs are not sure: the film has more than one match') and pc.sure_without_names(w2, [dict(c, match=1) for c in m2])[0] is not None, 'planted: all clips are of match two, and the request has one: the plain card')
ok(why_not(w={**when, '1': []}) == '3 of 4 players have a face that is surely their own: not player 1', 'planted: no proven moment in the clips: the film alone proves nobody'); ok(why_not(w={**when, '3': [13.0]}) == "player 3 has proven moments in one clip alone, and 0 moments of the film are surely this player's, 8 are needed", 'planted: the moments of another player help nobody')
ok(pc.sure_without_names({**one1, '3': [13.0]}, play, {'span': [1, 2], 'players': {}, 'one': []})[1].count('in one clip alone') == 2, 'each player who fails has the reason'); ok(pc.sure_without_names(one1, half, {'span': [400, 900], 'players': {'1': {'moments': EIGHT}}, 'one': []})[1].startswith('the pairs'), 'rule (b) needs the two sure pairs as well')
ok(pc.sure_without_names(one1, play, False)[0] is not None and pc.sure_without_names({**one1, '3': []}, play, False)[0] is None and pc.sure_without_names(one1, half, False)[0] is None, 'before the search: a player with one moment may still be proven, one with none or a card without pairs is not worth the search')
ok(pc.match_span([{'serve_t': 50.0, 'end_t': 60.0}, {'serve_t': 20.0, 'end_t': 31.5}, {'serve_t': None, 'end_t': 99.0}, {'serve_t': 5.0, 'end_t': None}, {'serve_t': 5.0}, {}]) == [20.0, 60.0] and pc.match_span([]) is None and pc.match_span(None) is None, 'the match goes from the first serve to the end of the last rally')
ok((pc.FILM_MOMENTS, pc.FILM_STRETCHES, pc.STRETCH, pc.ONE_PERSON, pc.OWN_LEAD) == (8, 3, 60.0, 0.45, 0.10), 'the limits of the owner')
ok(less({k: when[k] for k in '012'})[0] is None and less({**when, '4': [1.0, 25.0]})[0] is None and less({})[0] is None and pc.sure_without_names(when, half)[1].startswith('the pairs'), 'three players, five, nobody; and sure faces without sure pairs')

# 9. portrait.py itself compiles cleanly with zero syntax errors.
py_compile.compile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'portrait.py'), doraise=True)
ok(True, 'portrait.py compiles')

print(f'ok {checks} checks')
