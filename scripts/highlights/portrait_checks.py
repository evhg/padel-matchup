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
OWN_LEAD = 0.10              # a face is nearer to its own player than to each other one by more than this (41 real faces: 0.146 or more)
ONE_PERSON = 0.45            # two players whose mean faces are this near are one person. Means are steadier than one face: on two real films
                             # two different players come to 0.384 at most, and the two halves of one player's faces to 0.508 at least
ONE_PERSON_SURE = 0.60       # the same for two players whose names are both sure: something else has told them apart. On a third film two different players come to
                             # 0.460 (0.495 on small faces), and the two halves of one player's faces to 0.71 at least
FILM_MOMENTS, FILM_STRETCHES = 8, 3    # a player with proven moments in just one clip needs so many moments of the whole film for an opening without names, in so many separate stretches
STRETCH = 60.0               # a moment so many seconds or more after the one before it begins a new stretch of the film
SURE_CONF, SURE_MARGIN = 0.9, 2.3      # a sighting is surely the player's from here (faces.py has the same limits)
MIN_CLEAN_SCORE = 0.22
MIN_OCCLUSION_FACTOR = 0.45


def sure_sighting(s):
    """A sighting of an ident file that is surely the player it is listed under. One that does not say how sure it is, is not sure. Pure."""
    return (s.get('conf') or 0) >= SURE_CONF and (s.get('margin') or 0) >= SURE_MARGIN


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
