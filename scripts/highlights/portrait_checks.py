"""Pure-Python face-occlusion checks for portrait.py: cage mesh, glass reflection, and profile-photo fallback.

Closes the two open portrait faults documented in ROADMAP.md (5-6 December 2026):
  1. Cage mesh over a face: welded-wire or chain-link fencing introduces repeating periodic dark bars
     across both axes of the inner face crop (`mesh_score`).
  2. Glass reflection over a face/mouth: a specular glass reflection mixes with skin tone so the YCrCb
     skin test still passes 1.0, yet creates a bright low-contrast veil or streak across the face
     (`reflection_score`).
  3. Profile-photo fallback (`choose_portrait_with_fallback`): when every film frame scores below
     `MIN_CLEAN_SCORE` or is degraded by cage mesh / reflection, falls back cleanly to the player's
     profile photo (`PORTRAIT_PROFILES`) when supplied.

Pure Python, standard library only (runs in CI without OpenCV/NumPy; called by portrait.py on a 64x64
grayscale inner-face grid).
"""
import math
import statistics

SAME_FACE = 0.363            # SFace calls two faces one person from this cosine (gallery.SAME)
NEAR = 0.52                  # a face of the film must be this near to the proven faces of a player, and the learned faces to those of the clips: two different people come to 0.495
OWN_LEAD = 0.10              # a face is nearer to its own player than to each other one by more than this (41 real faces: 0.146 or more)
ONE_PERSON = 0.45            # two players whose mean faces are this near are one person, when not both names are sure. Means are steadier than one face: on two real films two different players
                             # came to 0.384 at most, and the two halves of one player's faces to 0.508 at least. On a third film two different players come to 0.477 in the few faces of the clips, so for two sure names the limit is the next one
ONE_PERSON_SURE = 0.60       # the same for two players whose names are both sure: something else has told them apart. On a third film two different players come to
                             # 0.460 (0.495 on small faces), and the two halves of one player's faces to 0.71 at least
LEARNED_OTHER = 0.375        # learned faces this near to another player of the match are not used, when nothing says how near is near (`with_learned`). A strict number: on one real film the entry of that other player came to 0.347 or more against two faces of that player, but also the right entry of a player to 0.424 against all clip faces of another one
LEARNED_MARGIN = 0.10        # when something says it: learned faces must be this much further from the other player than they are from the player's own clip faces, or than that other player's own entry is. On that film right entries were 0.124 further or more, against all clip faces; the entry of the other player itself is 0 further
LONE_LEAD = 0.03             # ONE clip face that is not like the entry of its player is still a face of that player when it is this much nearer to the entry than to the clip faces AND to the entry of every other player: 0.127 on a real run. With 0.05 more right faces are lost (165 of 240 drawn cases find the player, with 0.03 it is 194), and none of the two lets an entry of another player in
LONE_LIKE = 0.20             # and when it is a little like the entry at all: right faces came to 0.205 or more. Under it the entry is a stranger's who is only less unlike than the other players are
ONE_ENTRY = 0.60             # two entries this near are one person: on real entries two different people come to 0.495 at most, and one person with two entries to 0.760
LEARNED_LEAST = 6            # an entry with fewer learned faces is not used at all: one match writes six. On one real film entries of 2 to 4 faces of another player of the match were taken for the player, and right ones of 1 or 2 faces looked like another person
FILM_MOMENTS, FILM_STRETCHES = 8, 3    # a player with proven moments in just one clip needs so many moments of the whole film for an opening without names, in so many separate stretches
STRETCH = 60.0               # a moment so many seconds or more after the one before it begins a new stretch of the film
SURE_CONF, SURE_MARGIN = 0.9, 2.3      # a sighting is surely the player's from here (faces.py has the same limits)
REAL_FACE = 0.85             # YuNet's score from which its box is a face that can say who somebody is (faces.py has the same limit). Under it the box can be the back of a head, or an arm
MIN_CLEAN_SCORE = 0.22
MIN_OCCLUSION_FACTOR = 0.45


def sure_sighting(s):
    """A sighting of an ident file that is surely the player it is listed under. One that does not say how sure it is, is not sure. Pure."""
    return (s.get('conf') or 0) >= SURE_CONF and (s.get('margin') or 0) >= SURE_MARGIN


def real_face(score):
    """Is a box of YuNet with this score a face, and not the back of a head? The numbers of a back of a head look like those of every other back of a head: as a proven face it finds the wrong people, and never the player's own face. Pure."""
    return float(score) >= REAL_FACE


def edits(a, b):
    """The number of letters to add, remove or change to make a into b (Levenshtein). Pure."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def gallery_key(known, p, near=True):
    """The entry of player p ({"id", "name"}) in the learned faces ("players" of the gallery), or None: by the id as text (0 is an id too), then by the same first name, and only then (near) by a name with one other letter ("Jon", "John"). Capitals and the spaces around a name do not matter. Pure."""
    word = lambda n: (n or '').strip().lower(); i, name = '' if p.get('id') is None else str(p['id']), word(p.get('name'))
    if i and i in known: return i
    one = next((n for n in known if name and word(n) == name), None)
    return one if one is not None or not near or len(name) < 4 else next((n for n in known if edits(word(n), name) <= 1), None)


def with_learned(refs, known, players, named, numbers=None):
    """The proven faces of the clips and the learned faces of the same players (the gallery): a player who stands with the back to the camera in the clips has no face there, or one poor one. -> (the faces, {player: the learned faces that are in them}, {player: why the learned ones are not used},
    {player: why there is no portrait}). refs: {player: proven faces of the clips}; known: "players" of the gallery; players: those of the request, in its order: the number of a player is the place in it (who.py); named: the players whose name is sure: the learned faces belong to a name, so no other player gets them.
    An entry can hold the faces of somebody else, so it never stands above the film:
    - An entry of fewer than LEARNED_LEAST faces is not used at all: not to find a face, and not to take one away.
    - With clip faces the learned ones add one face, their mean, and only when it is NEAR the clip faces. When the entry of the same id is another person than the clip faces (under SAME_FACE), one of the two is wrong and nobody knows which: no portrait. But ONE clip face can be a poor picture of the right player, and it is when it is a little like the entry (LONE_LIKE) and still nearer to it than to the clip faces and to the entry of every other player (by LONE_LEAD): the entries of two players can be exchanged, and then the face is like the entry that the other one has. Then it is left out, and the entry stands alone as for a player without clip faces. When the entry falls there, nobody knows again: no portrait. An entry that was found by the name can be of somebody else with that name: it is not used, and the clip faces stay.
    - No entry may look like another player of the match. How near two different people come is not the same on each film, so it is measured on this one: the entry must be further from the other player than it is from the player's own clip faces, and without those, than that other player's own entry is from that player's clip faces (by LEARNED_MARGIN, and never as near as ONE_PERSON). An entry of two players measures nothing, and also not one that itself looks like the clip faces of a third player. With nothing to measure on, LEARNED_OTHER counts.
    - No entry may be the same person as the entry of another player (ONE_ENTRY): somebody can stand in the gallery twice, or in the entry of somebody else, and the clip faces of the other player can be too poor to show it.
    - Without clip faces nothing else checks the entry, so it must be of the same id or name, and each other player must have two faces to compare with: with fewer, nobody sees that the entry holds that player.
    - Two players who come to one entry: it is of one of them at most, so neither gets it.
    numbers: a dict that gets the likenesses which decide, for `numbers_line`. Pure but for that."""
    like = lambda a, b: sum(x * y for x, y in zip(mean_face(a), mean_face(b))); refs = {k: list(v) for k, v in refs.items() if v}; clips = dict(refs); add, no, odd, lone = {}, {}, {}, {}
    key = {str(i): gallery_key(known, p) for i, p in enumerate(players)}; same = {str(i): gallery_key(known, p, near=False) for i, p in enumerate(players)}
    entry = {k: [mean_face([t]) for t in (known.get(q) or {}).get('templates') or [] if t] if q is not None else [] for k, q in key.items()}; shared = lambda k: list(key.values()).count(key[k]) > 1
    good = {k: T for k, T in entry.items() if k in named and len(T) >= LEARNED_LEAST and not shared(k)}          # the entries that say who somebody is
    near = {k: d for k, T in good.items() if k in refs and (d := like(refs[k], T)) >= SAME_FACE and all(j == k or like(T, v) < min(ONE_PERSON, d - LEARNED_MARGIN) for j, v in clips.items())}          # how near an entry comes to the clip faces of its own player, on this film
    for k in key:
        T = entry[k] if k in named else []
        if not T: continue
        d = like(refs[k], T) if k in refs else None; own = gallery_key(known, {'id': players[int(k)].get('id')}) is not None and list(same.values()).count(same[k]) == 1
        others = [v for j in key if j != k for v in (clips.get(j), entry[j] if key[j] != key[k] else None) if v]          # everything that shows another player
        if d is not None and LONE_LIKE <= d < SAME_FACE and own and len(refs[k]) == 1 and len(clips) > 1 and d - max(like(refs[k], v) for v in others) >= LONE_LEAD and len(T) >= LEARNED_LEAST: lone[k] = refs.pop(k); d = None
        if len(T) < LEARNED_LEAST: no[k] = f'fewer than {LEARNED_LEAST} learned faces'
        elif d is not None and d < SAME_FACE and own: odd[k] = 'the faces of the clips and the learned faces are not of one person'
        elif shared(k): no[k] = 'another player of the match has the same entry'
        elif d is not None and d < NEAR: no[k] = 'they are not near enough to the faces of the clips'
        elif d is None and same[k] is None: no[k] = 'no face in the clips, and the name in the learned faces is another one'
        else: add[k] = T if d is None else [mean_face(T)]
    whole = lambda k: [*refs.get(k, []), *add.get(k, [])]; proof = lambda k: refs[k] if len(refs.get(k, [])) > 1 else whole(k)
    limit = lambda k, j: LEARNED_OTHER if (d := near.get(k if k in refs else j)) is None else min(ONE_PERSON, d - LEARNED_MARGIN); other = lambda k: any(j != k and like(add[k], proof(j)) >= limit(k, j) for j in {*refs, *add}) or any(j != k and like(add[k], T) >= ONE_ENTRY for j, T in good.items())
    if numbers is not None:
        top = lambda k, sets: max((like(entry[k], v) for j, v in sets.items() if j != k), default=None)
        for k in sorted(k for k in named if entry.get(k)):
            room, most = min(((limit(k, j) - like(add[k], proof(j)), limit(k, j)) for j in {*refs, *add} if j != k), default=(None, None)) if k in add else (None, None)
            numbers[k] = {'own': like(clips[k], entry[k]) if k in clips else None, 'other clips': top(k, clips), 'other entry': top(k, good), 'limit': most, 'room': room}
    while (gone := {k: 'they look like another player of the match' if other(k) else 'another player has fewer than two faces to compare them with' for k in add if k not in refs and (other(k) or any(len(proof(j)) < 2 for j in key))}          # who stands on the learned faces alone goes first: a wrong entry must not take anything from the others
                   or {k: 'they look like another player of the match' for k in add if other(k)}):          # then those with clip faces; and all are asked again, because each learned face that goes can be one that another player was compared with
        no.update(gone); add = {k: v for k, v in add.items() if k not in gone}; good = {k: v for k, v in good.items() if k not in gone}          # an entry that is out says nothing of the others
    for k in lone.keys() - add.keys(): refs[k] = lone[k]; odd[k] = f'the one face of the clips is not like the learned faces, and {no.pop(k)}'          # the face stays in the refs: it says who the others are not
    return {k: whole(k) for k in {**refs, **add}}, add, no, odd


LIMBS = ((0, 5), (0, 6), (5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16))       # the lines of a body between the 17 points of the pose
POINT = 0.5                  # a point of the pose is seen from this score
AWAY = 0.6                   # a point further from every line of the player's own body than so many faces is not of that body
ON_BODY = 0.25               # a head behind the player's own trunk, arm or leg: its points lie in the trunk or nearer than so many faces to one of these lines, about half the width of an arm. With 0.30 a head that looks over the shoulder begins to count as hidden


def numbers_line(numbers):
    """The numbers of `with_learned` as one line for the log, likenesses only: for each player how near the entry is to the own clip faces, to those of the nearest other player and to the nearest other entry, and the limit for another player that leaves the least room (room under 0: the entry is not used). A film on which the room gets small for right entries needs another look at the limits. Pure."""
    return ' | '.join(f'player {k}: ' + ', '.join(f"{n} {'-' if v is None else format(v, '.3f')}" for n, v in q.items()) for k, q in sorted(numbers.items()))


def left_out(refs, new, add):
    """The players whose one face of the clips does not count, because it is not like the learned faces (`with_learned`). refs, new: the faces before and after. Pure."""
    return sorted(k for k in add if k in refs and not any(f in new[k] for f in refs[k]))


def no_clip_picture(refs, new, add, odd):
    """{player: why the picture of the clips is no portrait}: of a face that is left out, and of the players who get no portrait at all (odd). A player whose face is left out is still looked for in the film (`looked_for`). Pure."""
    return {**{k: 'the one face of the clips is not like the learned faces' for k in left_out(refs, new, add)}, **odd}


def looked_for(refs, odd):
    """The players who are looked for in the film: who has faces, but for those who get no portrait (odd of `with_learned`). Pure."""
    return [k for k in refs if k not in odd]


def learned_alone(new, add):
    """The players who stand on learned faces alone. When they are two or more, their entries can be exchanged, and no face of the film speaks against it: the job must say it. Pure."""
    return sorted(k for k in add if len(new[k]) == len(add[k]))


def not_own(chosen, clips, learned):
    """The last check, which does not ask how a face was chosen: is each portrait nearer to its own player than to any other one, by OWN_LEAD? chosen: {player: the numbers of the face on the portrait, or None}; clips: {player: all proven faces of the clips, also one that was left out}; learned: {player: the learned faces in use}.
    The own player is the mean of both sets. Another player is each set alone, and the portrait of that player: a face on two portraits is the wrong one on one of them, so neither stays. A learned face that is not in use says nothing here: it can be of the very player whom it would speak against. Who has no face to compare with is not judged. -> {player: why the portrait goes}. Pure."""
    out = {}
    for k, e in chosen.items():
        own = [*clips.get(k, []), *learned.get(k, [])]; like = lambda faces: sum(float(a) * b for a, b in zip(e, mean_face(faces)))
        if e is None or not own: continue
        rest = [(like(v), j) for j in sorted({*clips, *learned, *chosen} - {k}) for v in (clips.get(j), learned.get(j), [chosen[j]] if chosen.get(j) is not None else None) if v]; near, j = max(rest, default=(-1.0, '')); mine = like(own)
        if mine - near < OWN_LEAD: out[k] = f'the face on the portrait is not surely of this player: {mine:.2f} like the own faces, {near:.2f} like player {j}'
    return out


def off_body(q, own, face, lines=LIMBS):
    """How far the point q lies from the player's own body, in sizes of the face: 0 between the shoulders and the hips. own: the 17 points (x, y, score) of the player; lines: the lines of the body that count. Pure."""
    x, y = q[:2]; best = 1e9; P = [own[i] for i in (5, 6, 12, 11)]
    if min(p[2] for p in P) >= 0.3:          # inside the four corners of the trunk?
        side = [(b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) for a, b in zip(P, P[1:] + P[:1])]
        if all(s >= 0 for s in side) or all(s <= 0 for s in side): return 0.0
    for i, j in lines:
        a, b = own[i], own[j]
        if min(a[2], b[2]) < 0.3: continue
        dx, dy = b[0] - a[0], b[1] - a[1]; t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / max(1e-9, dx * dx + dy * dy))); best = min(best, math.hypot(x - a[0] - t * dx, y - a[1] - t * dy))
    return best / max(face[2], face[3])


def whose_body(bodies, face):
    """Which of the bodies (each 17 points) has this face [x, y, w, h]? The one whose nose, eyes and ears are nearest to its middle, and not further than one face. None: nobody. Pure."""
    cx, cy = face[0] + face[2] / 2, face[1] + face[3] / 2; r = max(face[2], face[3]); d = []
    for n, b in enumerate(bodies):
        P = [p for p in b[:5] if p[2] >= 0.3]
        if P: d.append((math.hypot(sum(p[0] for p in P) / len(P) - cx, sum(p[1] for p in P) / len(P) - cy) / r, n))
    return min(d)[1] if d and min(d)[0] <= 1.0 else None


def second_person(bodies, face, inside):
    """How many points of another body stand in the cut-out of a player? None when nobody has the player's face, so nobody can say it. bodies: the poses of all people in the picture; face: the player's; inside(x, y): is this pixel in the cut-out?
    A person behind the player whom the cut-out touches is one piece with the player, so no count of loose pieces sees them. A point counts when it is seen (POINT), in the cut-out, and AWAY from the player's own body: the pose of somebody who is
    hidden behind the player puts its points on the player. A head close beside the player's lies near the lines of the player's body, so the points of a head (nose, eyes, ears) also count alone: those that are AWAY from the middle of the player's face
    and not on the player's trunk, arms or legs (ON_BODY; the lines from the face to the shoulders do not count here): the pose guesses the head of somebody who stands behind the chest or the arm there, and the cut-out shows only the player. The larger count is the answer. Pure."""
    me = whose_body(bodies, face)
    if me is None: return None
    cx, cy, r = face[0] + face[2] / 2, face[1] + face[3] / 2, max(face[2], face[3]); there = lambda b: [p for p in b if p[2] >= POINT and inside(p[0], p[1])]
    return max([max(sum(off_body(p, bodies[me], face) > AWAY for p in there(b)), sum(math.hypot(p[0] - cx, p[1] - cy) > AWAY * r and off_body(p, bodies[me], face, LIMBS[2:]) > ON_BODY for p in there(b[:5]))) for n, b in enumerate(bodies) if n != me] or [0])


def mean_face(faces):
    """The mean of the faces that are there (length 1), or None. Pure."""
    faces = [f for f in faces if f is not None]
    if not faces: return None
    m = [sum(float(f[i]) for f in faces) for i in range(len(faces[0]))]; n = math.sqrt(sum(v * v for v in m))
    return [v / n for v in m] if n else m


def own_face(face, own, others):
    """No face is better than a wrong face: is this face surely the player's? face: its 128 numbers (length 1), or None; own: the
    player's faces of other moments; others: the faces of each other player. It must look like the mean of the player's
    other faces, and more so than like the mean of anybody else's, by more than OWN_LEAD (just OWN_LEAD is not enough). With no
    other face of the player nothing proves it. Pure."""
    if face is None: return False
    def like(faces, lead=OWN_LEAD):
        m = mean_face(faces)
        return None if m is None else sum(float(a) * v for a, v in zip(face, m)) + lead
    mine = like(own, 0.0)
    return mine is not None and mine >= SAME_FACE and all(v is None or v < mine for v in map(like, others))


def two_of_one(faces, named):
    """The players who get no face because another player has the face of the same person (one person can be in two tracks). faces: {player:
    the faces that own_face proved, or all its faces when it proved none}; named: the players whose name is sure. Two means that are one person
    (ONE_PERSON): neither has a face, but when just one of the two has a sure name, that one keeps it. Two sure names need more to be one person (ONE_PERSON_SURE). Pure."""
    M = {k: m for k, m in ((k, mean_face(v)) for k, v in faces.items()) if m is not None}
    return {k for k in M for j in M if j != k and sum(a * b for a, b in zip(M[k], M[j])) >= (ONE_PERSON_SURE if k in named and j in named else ONE_PERSON) and (k not in named or j in named)}


def pairs_by_play(clips, when):
    """Who plays with whom, from the play alone, for an opening without names: -> ([[id, id], [id, id]], ''), or (None, why). clips: of match/clips.json ("near": the players at the near end
    in that clip); when: {player: the times of its proven faces, on the clock of the clips}. Partners share a half of the court. So (1) each clip with two of the four at the near end
    must say the same two pairs, and (2) each pair must be seen: one clip in which both have a proven face. (2) stands on the faces and not on the clothes by which who.py sorts the clips: tracks
    that mix two pairs who look alike have their faces in different clips. A clip with more people on the court than the play has ("crowd", who.py) proves no pair: one of the two can be the extra person. Without that sign
    nobody here sees a fifth person: who.py puts each one into one of the four tracks. A film with more than one match is not judged, and so no clip of another match than the first: which clip is of which match leans on the names. Pure."""
    four = sorted(map(str, when)); when = {str(k): v for k, v in when.items()}
    if len(four) != 4: return None, f'the pairs are not sure: {len(four)} players, not four'
    if any(c.get('match', 1) != 1 or c.get('match_sure') is False for c in clips): return None, 'the pairs are not sure: the film has more than one match'
    ways, seen = set(), set()
    for c in clips:
        near = tuple(sorted({str(k) for k in c.get('near') or []}))
        if not set(near) <= set(four): return None, 'the pairs are not sure: the clips have a player who is not one of the four'
        if len(near) != 2: continue
        ways.add(tuple(sorted((near, tuple(k for k in four if k not in near)))))
        if not c.get('crowd') and all(any(c['a'] <= t < c['b'] for t in when[k]) for k in near): seen.add(near)
    if len(ways) != 1: return None, 'the pairs are not sure: ' + ('the clips do not agree' if ways else 'no clip has two players at the near end')
    pairs = [list(p) for p in ways.pop()]; no = [p for p in pairs if tuple(p) not in seen]
    return (None, f'the pairs are not sure: no clip has a proven face of both player {no[0][0]} and player {no[0][1]}') if no else (pairs, '')


def match_span(points):
    """[the start of the first rally, the end of the last one] of the point finder's rallies, in seconds of the film, or None. Who is on the court before or after them is perhaps not of this match. Pure."""
    t = [(p['serve_t'], p['end_t']) for p in points or [] if p.get('serve_t') is not None and p.get('end_t') is not None]; return [min(a for a, _ in t), max(b for _, b in t)] if t else None


def stretches(times):
    """In how many separate stretches of the film are these moments? A new one begins STRETCH seconds or more after the moment before. Whole minutes of the clock would not do: one break of the play touches three of them. Pure."""
    t = sorted(times); return bool(t) + sum(b - a >= STRETCH for a, b in zip(t, t[1:]))


def film_no(k, film):
    """Why the whole film does not prove player k, or ''. film: portrait_search.first_proof: only what the first pass found, with the faces of the clips alone. The second pass leans on the first, so it is no proof.
    FILM_MOMENTS moments that are surely this player's and nobody else's, inside the match, in FILM_STRETCHES separate stretches: a wrong face in the clips could else prove itself with one break of the play. Pure."""
    if not film: return 'the search in the film gave no proof'
    if not film.get('span'): return 'the job knows no rally of the match'
    p = film['players'].get(k) or {}; t = p.get('moments') or []; n = stretches(t); out = [f'{p[q]} {w}' for q, w in (('outside', 'outside the match'), ('shared', 'that another player could claim')) if p.get(q)]
    if len(t) < FILM_MOMENTS: return f'{len(t)} moments of the film are surely this player\'s, {FILM_MOMENTS} are needed' + (f' (not counted: {" and ".join(out)})' if out else '')
    return f'the {len(t)} moments of the film are in {n} separate stretch{"es" * (n != 1)}, {FILM_STRETCHES} are needed' if n < FILM_STRETCHES else ''


def sure_without_names(proof, clips, film=None, matches=1):
    """May the opening show the four players without their names? -> (the pairs, what proved each player) or (None, why not). proof: of portrait.py without names (PORTRAIT_PROOF): {player: the times of its proven faces}. A face is
    proven by faces alone (own_face, two_of_one with nobody named). A player is proven by (a) proven moments in two different clips or more, or by (b) proven moments in one clip and the whole film (`film_no`): two moments of one clip are
    one witness, and a clip with more people on the court than the play has ("crowd") is none for (a). Never without a moment of the clips. Four such players and two sure pairs, or nobody; and nobody when two of the four look like one person in anything that the search used (film["one"]), whatever proved them.
    film: portrait_search.first_proof, None when there is none, or False before the search: the players who need it are then let through. matches: how many the request has. The names say which clip is of which match, so more than one is not judged. Pure."""
    if matches != 1: return None, f'the request has {matches} matches, and without names nobody knows which clip is of which'
    of = {str(k): [c for c in clips if any(c['a'] <= t < c['b'] for t in v)] for k, v in proof.items()}; seen = {k: sum(not c.get('crowd') for c in v) for k, v in of.items()}; none = sorted(k for k, v in of.items() if not v); one = sorted(k for k in of if of[k] and seen[k] < 2)
    if len(proof) != 4 or none: return None, f'{len(proof) - len(none)} of 4 players have a face that is surely their own' + (f': not player {", ".join(none)}' if none else '')
    if film and film['one']: return None, f'the players {", ".join(sorted(film["one"]))} look like one person'
    pairs, why = pairs_by_play(clips, proof); no = [] if film is False else [f'player {k} has proven moments in one clip alone, and {w}' for k in one if (w := film_no(k, film))]
    if not pairs or no: return None, why or '; '.join(no)
    two = [k for k in sorted(seen) if seen[k] > 1]; said = [f'player {", ".join(two)}: proven moments in two or more clips'] if two else []
    return pairs, '; '.join(said + [f'player {k}: proven moments in one clip and ' + (f'{len(film["players"][k]["moments"])} moments of the film' if film else 'the film, not read yet') for k in one])


def _as_grid(patch):
    """Accept a 2D list/tuple or numpy array (via .tolist()) and return a list of float rows."""
    if hasattr(patch, 'tolist'):
        patch = patch.tolist()
    if not patch or not patch[0]:
        return []
    return [[float(v) for v in row] for row in patch]


def _periodic_bar_strength(profile):
    """Measure repeating dark-bar dips along a 1D luminance profile (normalized 0..1).

    Clean faces vary smoothly across columns (cheek -> nose -> cheek) and have at most two broad dark
    bands across rows (eyes, mouth). Cage mesh creates 4+ repeating sharp narrow dark dips spaced
    roughly 5-16 px apart on a 64 px crop. Pure.
    """
    n = len(profile)
    if n < 16:
        return 0.0
    # Local 7-pixel baseline (sliding mean) vs value: sharp narrow dark dips have large positive residual.
    dips = []
    half = 3
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        local_mean = sum(profile[lo:hi]) / (hi - lo)
        dips.append(max(0.0, local_mean - profile[i]))

    # Count distinct local-maximum dark-bar dips deeper than 8 luminance units.
    peaks = []
    for i in range(1, n - 1):
        if dips[i] >= 8.0 and dips[i] >= dips[i - 1] and dips[i] >= dips[i + 1]:
            if not peaks or (i - peaks[-1][0]) >= 3:
                peaks.append((i, dips[i]))

    if len(peaks) < 3:
        return 0.0

    # Check spacing regularity: cage mesh bars have fairly regular pitch (coefficient of variation < 0.45).
    spacings = [peaks[i + 1][0] - peaks[i][0] for i in range(len(peaks) - 1)]
    mean_sp = sum(spacings) / len(spacings)
    if mean_sp < 3.0 or mean_sp > 20.0:
        return 0.0
    std_sp = math.sqrt(sum((s - mean_sp) ** 2 for s in spacings) / len(spacings))
    cv = std_sp / max(1e-6, mean_sp)
    regularity = max(0.0, min(1.0, (0.55 - cv) / 0.35))
    mean_depth = sum(d for _, d in peaks) / len(peaks)
    depth_norm = max(0.0, min(1.0, (mean_depth - 6.0) / 28.0))
    count_norm = max(0.0, min(1.0, (len(peaks) - 2) / 5.0))
    return round(min(1.0, regularity * depth_norm * count_norm * 1.4), 4)


def mesh_score(gray_patch):
    """Detect welded-wire / chain-link cage mesh over an inner face patch (0..1 severity, 1..0.15 factor). Pure."""
    grid = _as_grid(gray_patch)
    h = len(grid)
    if h < 16 or len(grid[0]) < 16:
        return {'mesh': 0.0, 'col_bars': 0.0, 'row_bars': 0.0, 'factor': 1.0}
    w = len(grid[0])

    # Column-mean profile (catches vertical cage wires) and row-mean profile (catches horizontal wires).
    row_prof = [sum(row) / w for row in grid]
    col_prof = [sum(grid[r][c] for r in range(h)) / h for c in range(w)]

    col_bars = _periodic_bar_strength(col_prof)
    row_bars = _periodic_bar_strength(row_prof)

    # Diagonal-mean profile catches 45-degree chain-link diamonds too.
    diag_prof = []
    for k in range(-(h // 2), w - (h // 4)):
        vals = [grid[r][r + k] for r in range(h) if 0 <= r + k < w]
        if len(vals) >= h // 3:
            diag_prof.append(sum(vals) / len(vals))
    diag_bars = _periodic_bar_strength(diag_prof)

    # Welded mesh lights up both axes (or strong vertical + diagonal); a single eye/mouth band never lights up columns.
    combined = max(
        0.65 * col_bars + 0.55 * row_bars,
        0.85 * diag_bars,
        0.90 * col_bars,
    )
    sev = round(max(0.0, min(1.0, combined)), 4)
    # Clean faces score < 0.15; penalize smoothly from 0.15 -> 0.70 down to factor 0.15.
    penalty = max(0.0, min(1.0, (sev - 0.15) / 0.55))
    factor = round(1.0 - 0.85 * penalty, 4)
    return {'mesh': sev, 'col_bars': col_bars, 'row_bars': row_bars, 'diag_bars': diag_bars, 'factor': factor}


def reflection_score(gray_patch, bright_delta=38.0, bright_floor=195.0):
    """Detect a bright glass reflection veil or specular streak over an inner face patch.

    Works even when the reflection mixes with skin tone (passing YCrCb skin checks): measures both
    washed-out bright-low-gradient veiled area (weighted heavier in the lower face/mouth half) and
    long contiguous specular streaks crossing the face. Pure.
    """
    grid = _as_grid(gray_patch)
    h = len(grid)
    if h < 12 or len(grid[0]) < 12:
        return {'reflection': 0.0, 'veil_share': 0.0, 'streak_ratio': 0.0, 'factor': 1.0}
    w = len(grid[0])

    flat = [v for row in grid for v in row]
    med = statistics.median(flat)
    thresh = max(bright_floor, med + bright_delta)
    # Also catch very high specular peaks relative to a darker face (med < 145 -> med + 48).
    if med < 145.0:
        thresh = min(thresh, med + 48.0)

    # Mark bright pixels that are washed-out (flat local gradient < 14) or near-specular (> 228).
    veil_weight = 0.0
    total_weight = 0.0
    bright_mask = [[False] * w for _ in range(h)]

    for r in range(1, h - 1):
        # Lower half (mouth/chin/cheeks) carries 1.5x weight: glass reflections across the mouth ruin portraits.
        wt = 1.5 if r >= h // 2 else 1.0
        for c in range(1, w - 1):
            v = grid[r][c]
            total_weight += wt
            if v >= thresh:
                gx = abs(grid[r][c + 1] - grid[r][c - 1]) * 0.5
                gy = abs(grid[r + 1][c] - grid[r - 1][c]) * 0.5
                grad = math.hypot(gx, gy)
                if grad < 14.0 or v >= 228.0:
                    bright_mask[r][c] = True
                    veil_weight += wt

    veil_share = veil_weight / max(1.0, total_weight)

    # Longest contiguous bright streak horizontally, vertically, or diagonally.
    max_run = 0
    for r in range(h):
        run = 0
        for c in range(w):
            run = run + 1 if bright_mask[r][c] else 0
            if run > max_run:
                max_run = run
    for c in range(w):
        run = 0
        for r in range(h):
            run = run + 1 if bright_mask[r][c] else 0
            if run > max_run:
                max_run = run
    # Main diagonals
    for k in range(-(h - 1), w):
        run = 0
        for r in range(h):
            c = r + k
            if 0 <= c < w:
                run = run + 1 if bright_mask[r][c] else 0
                if run > max_run:
                    max_run = run
    for k in range(h + w - 1):
        run = 0
        for r in range(h):
            c = k - r
            if 0 <= c < w:
                run = run + 1 if bright_mask[r][c] else 0
                if run > max_run:
                    max_run = run

    streak_ratio = max_run / max(1.0, float(min(h, w)))
    # Normal highlights on forehead/nose cover < 6% and short runs (< 0.25 of face width).
    # A glass reflection covers 12%+ or cuts across 40%+ of the face.
    sev_veil = max(0.0, min(1.0, (veil_share - 0.06) / 0.28))
    sev_streak = max(0.0, min(1.0, (streak_ratio - 0.28) / 0.45))
    sev = round(max(0.0, min(1.0, 0.55 * sev_veil + 0.65 * sev_streak)), 4)
    factor = round(1.0 - 0.85 * sev, 4)
    return {
        'reflection': sev,
        'veil_share': round(veil_share, 4),
        'streak_ratio': round(streak_ratio, 4),
        'factor': factor,
    }


def choose_portrait_with_fallback(candidates, profile_photo_path=None, min_score=MIN_CLEAN_SCORE, min_occlusion=MIN_OCCLUSION_FACTOR):
    """Choose the best clean film portrait, or fall back to the player's profile photo when none is clean.

    `candidates`: list of portrait dicts sorted best-first, each with `score` and `why` (may contain
    `mesh` and `reflection`). Returns a chosen entry dict (with `source` = 'film' or 'profile_photo')
    or None if no film candidate and no profile photo exist. Pure.
    """
    best = candidates[0] if candidates else None
    if best is not None:
        why = best.get('why') or {}
        score_ok = float(best.get('score') or 0.0) >= float(min_score)
        mesh_ok = float(why.get('mesh', 1.0)) >= float(min_occlusion)
        refl_ok = float(why.get('reflection', 1.0)) >= float(min_occlusion)
        if score_ok and mesh_ok and refl_ok:
            return {**best, 'source': 'film'}

    if profile_photo_path:
        reason = 'no_film_frame'
        if best is not None:
            why = best.get('why') or {}
            if float(why.get('mesh', 1.0)) < float(min_occlusion):
                reason = 'mesh_over_face'
            elif float(why.get('reflection', 1.0)) < float(min_occlusion):
                reason = 'glass_reflection'
            else:
                reason = 'low_film_score'
        return {
            'source': 'profile_photo',
            'file': str(profile_photo_path),
            'reason': reason,
            'best_film_score': round(float(best.get('score') or 0.0), 4) if best else None,
        }

    if best is not None:
        return {**best, 'source': 'film', 'low_quality': True}
    return None
