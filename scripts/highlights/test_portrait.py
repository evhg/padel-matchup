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
