"""The one way to read a court.json: every file of this folder that needs the court of a film reads it here.

court.json is written by court_find.py (or by hand, or by an older court_find.py). It can say:
  accuracy     "exact"   the camera measured at the film's own size, with its stated spread ("uncertainty");
               "coarse"  the court of a 1920 px median: good enough to say which half a player stands in, 20 to 45 px
                         (at 4K) off at the near floor. No ball height, no line call and no speed may stand on it;
               absent    an older file or one drawn by hand: it is read as it always was.
  accuracy_px  the error beside it, in px of a 3840 px wide picture: how far off a line of the floor may be at its worst
               place (accuracy_cm, accuracy_at: across a painted line on the floor, in cm, and its place). exact: the worst block of the track (each says its own, err_px: see error_px); the spread of the
               fit alone is in uncertainty.lines_px. accuracy_cm leaves out the lines whose paint is too thin in the picture to be held to cm:
               the far service line may be 14 to 23 cm off while accuracy_cm says 1.9. A reader gets the bound of such a line from
               pieces[].err_lines, and that of any place from floor_error. coarse: COARSE_PX. (Exact files of before 24 December 2026 say one
               standard deviation of the fit here, and nothing about the track.)
  drift        the turns of the phone during the film. Such a court has a camera for a film time, and none before,
               after or between the parts of the track (a phone that was knocked or slid). A block can say f_scale: the
               focal length at that time against the camera's (a lens that gets warm or refocuses: some tenths of a
               percent), and cam: which of `cameras` it turns (absent: 0).
  pieces       the parts of the track, each with two kinds of number. The BOUND, how far off the court may be: err_px, err_cm, err_lines, and
               err_floor (cm along X and Y at the places of err_floor_at; null: the camera does not see that place). The MEASURED agreement: rms_px, near_px, how well the tracked
               points lie on the camera. A slide of the phone can hide behind a small rms_px. So a line call uses the bound (floor_error)
               and never rms_px or near_px.
  cameras      only when the phone's place changed and the camera was fitted again: the cameras (as camera_4k; the
               first one is camera_4k itself).
A file without `accuracy` and `drift` comes back exactly as it is, whatever is asked.

load_court(path or doc, t, need_exact)   the court.json, for film time t: its fields, H and camera are those of t
error_px(doc, t, t1)                     the stated error of that time (px at 4K, as accuracy_px)
floor_error(doc, x, y, t, t1)            the bound for a ball at the court place (x, y) at that time: cm along X, cm along Y
camera_at(doc, t, t1)                    only the camera (a dict: f, C, ypr, k1(, k2), size), standard library only
cut_off(box), near_end(camera), hidden_depth(project)   which picture edge cuts a box; at which end the camera stands; how much of the near floor the picture does not show
film_clock(match_dir)                    clip time -> film time, for the readers of a reel folder (points, tracks, ball)
All raise CoarseCourt (need_exact on a coarse court) or NoCamera (no camera at t): never the last camera.
court_find.load_camera() gives the same camera as a court_find.Camera. Tests: test_court_find.py (Readers)."""
import json, os

EXACT, COARSE = 'exact', 'coarse'
EDGE_PX = 8                # a box this near a picture edge is cut off by it (the number of fast_points.py EDGE)
FEET_CUT = ('bottom', 'corner', 'side')      # the edges of `cut_off` past which a person can leave the picture. Not 'top': the feet of that box are in the picture
NEAR_GLASS_M = 0.5         # a camera this near a back glass, or behind it, stands at that end. IMG_7788: 3 cm behind it, IMG_7705: 7 cm before it
COARSE_PX = 40.0           # px at 4K: what a coarse court may be off on the floor (20 to 45 px at the near floor on three films)
COARSE_CONFIDENCE = 0.3    # the confidence of a coarse court at the most. No file of this folder calls a value under 0.5 good


class CourtError(ValueError):
    """This court file cannot give what was asked."""


class CoarseCourt(CourtError):
    """The court is coarse and the reader needs the exact camera."""


class NoCamera(CourtError):
    """The court file has no camera at this film time."""


def read(src):
    if src is None or isinstance(src, dict): return src
    with open(os.fspath(src)) as fh: return json.load(fh)


def accuracy(doc):
    """'exact', 'coarse' or None (an older file, a court drawn by hand)."""
    a = doc.get('accuracy')
    if a is not None: return EXACT if a == EXACT else COARSE            # a word nobody knows is not exact
    e = doc.get('exact')
    return COARSE if isinstance(e, dict) and e.get('status') == 'failed' else None


def coarse(doc, why=None):
    """The same court marked coarse (a copy): the error stated, the confidence never high."""
    out = dict(doc, accuracy=COARSE, accuracy_px=COARSE_PX)
    out['confidence'] = min(COARSE_CONFIDENCE, float(doc.get('confidence') or 0.0))
    if why is not None: out['exact'] = dict(status='failed', why=why)
    return out


def need(doc, need_exact=True):
    if need_exact and accuracy(doc) == COARSE:
        why = (doc.get('exact') or {}).get('why'); why = '; '.join(why) if isinstance(why, list) else why
        raise CoarseCourt(f"the court is coarse (up to {doc.get('accuracy_px', COARSE_PX)} px off at 4K), not exact" + (f': {why}' if why else ''))


def _pieces(drift):
    return [[b for b in drift if b.get('piece', 0) == p] for p in sorted({b.get('piece', 0) for b in drift})]


def _state(drift, t):
    """(the piece's blocks, [yaw, pitch, roll in degrees, focal length against the camera's]) at film time t, or None."""
    for B in _pieces(drift):
        if not B[0]['t0'] <= t <= B[-1]['t1']: continue
        row = lambda b, e: [*b['ypr' + (e or '_delta')], b.get('f_scale' + e, b.get('f_scale', 1.0))]
        A = [(b['t'], row(b, '')) for b in B]
        if 'ypr_t0' in B[0] and B[0]['t0'] < A[0][0]: A.insert(0, (B[0]['t0'], row(B[0], '_t0')))
        if 'ypr_t1' in B[-1] and B[-1]['t1'] > A[-1][0]: A.append((B[-1]['t1'], row(B[-1], '_t1')))
        if t <= A[0][0]: return B, [float(v) for v in A[0][1]]
        for (ta, a), (tb, b) in zip(A[:-1], A[1:]):
            if t <= tb: w = (t - ta) / (tb - ta); return B, [float(u + w * (v - u)) for u, v in zip(a, b)]
        return B, [float(v) for v in A[-1][1]]
    return None


def turn_at(drift, t):
    """The drift turn (degrees) at film time t: linear between the blocks' times (and to the turn measured at the
    ends of a piece), never from one piece to another. None where the camera is not known: outside the blocks and
    between two pieces (a knock, a slide). Blocks without a piece (files of 23 December 2026) are one piece."""
    if not drift: return [0.0, 0.0, 0.0]
    s = _state(drift, t); return s and s[1][:3]


def camera_at(doc, t=None, t1=None):
    """The camera of the film time t (a dict as doc['camera'], with its size). t1: the camera must hold from t to t1
    (one piece of the track; the turn is that of the middle). Without a drift track, or with t None: doc['camera']."""
    c = doc.get('camera')
    if not c: raise NoCamera('the court file has no camera')
    if t is None or not doc.get('drift'): return c
    a, b = sorted((float(t), float(t if t1 is None else t1)))
    if not any(B[0]['t0'] <= a and b <= B[-1]['t1'] for B in _pieces(doc['drift'])):
        u = doc.get('usable_s')
        raise NoCamera(f'no camera at film time {a:.1f}' + (f' to {b:.1f}' if b > a else '') + ' s: the phone moved there or was not measured'
                       + (f' (usable {u[0]:.0f} to {u[1]:.0f} s)' if u else ''))
    B, (*d, fs) = _state(doc['drift'], (a + b) / 2); big = doc.get('camera_4k') or c; size = c.get('size') or [1920, 1080]
    if B[0].get('cam'): big = doc['cameras'][B[0]['cam']]
    k = size[0] / float((big.get('size') or size)[0])
    return dict(big, f=big['f'] * k * fs, ypr=[v + x for v, x in zip(big['ypr'], d)], size=list(size))


def error_px(doc, t=None, t1=None):
    """The stated error at film time t (or the worst from t to t1), px of a 3840 px wide picture: that of the drift blocks
    whose turns the camera of that time comes from. Without t, or in a file whose blocks do not say it: accuracy_px."""
    e = doc.get('accuracy_px')
    if t is None or not doc.get('drift'): return e
    camera_at(doc, t, t1); a, b = sorted((float(t), float(t if t1 is None else t1)))      # NoCamera
    B = next(B for B in _pieces(doc['drift']) if B[0]['t0'] <= a and b <= B[-1]['t1'])
    v = [x.get('err_px') for x in B[max(0, sum(x['t'] <= a for x in B) - 1):sum(x['t'] < b for x in B) + 1]]
    return e if None in v else max(v)


def floor_error(doc, x, y, t=None, t1=None):
    """How far off a place of the floor may be (cm along X, cm along Y) when it is read from the picture with the camera of film time t (or of t
    to t1; without t: of the whole track), against the court's own lines. (x, y): the court place in m. This is the bound a call of a
    ball in or out needs: across the service lines the second number, across the centre line and the side walls the first. It is that of
    the worst block of the piece. doc: the whole file (not load_court(..., t), which is one camera without its track). Never a number that nobody
    measured: NoCamera when no piece of the track holds the time; CourtError when the file does not say it (coarse, an older file), when the
    place is outside the court, or when the camera does not see all the places of the table around it (outside the picture or at its edge). Then no call."""
    need(doc); P = doc.get('pieces') or []; at = doc.get('err_floor_at')
    if not at or not P or not all(p.get('err_floor') for p in P): raise CourtError('the court file does not state its error on the floor')
    if t is not None:
        camera_at(doc, t, t1); a, b = sorted((float(t), float(t if t1 is None else t1))); P = [p for p in P if p['t0'] <= a and b <= p['t1']]
        if not P: raise NoCamera(f'no piece of the track holds film time {a:.1f}' + (f' to {b:.1f}' if b > a else '') + ' s')
    if not (at[0][0] <= x <= at[0][-1] and at[1][0] <= y <= at[1][-1]): raise CourtError(f'({x:.2f}, {y:.2f}) m is outside the court')

    def cell(v, g):
        i = min(len(g) - 2, sum(u <= v for u in g) - 1); return i, (v - g[i]) / (g[i + 1] - g[i])
    (i, u), (j, v) = cell(x, at[0]), cell(y, at[1]); out = [0.0, 0.0]
    for p in P:
        c = [(p['err_floor'][j + n][i + m], (u if m else 1 - u) * (v if n else 1 - v)) for n in (0, 1) for m in (0, 1)]; c = [(e, w) for e, w in c if w > 0]
        if any(e is None for e, _ in c): raise CourtError(f'the error at ({x:.1f}, {y:.1f}) m is not known: the camera does not see all around it')
        out = [max(o, sum(e[k] * w for e, w in c)) for k, o in enumerate(out)]
    return tuple(round(o, 2) for o in out)


def cut_off(b, W=1920, H=1080):
    """Which edge of the picture cuts this box [x0, y0, x1, y1, ...]: 'bottom' (the feet are under the picture), 'corner' (under it and past a side
    edge: the feet can be at any place that the picture does not show), 'side', 'top' (the feet are in the picture), or None."""
    side = b[0] <= EDGE_PX or b[2] >= W - EDGE_PX
    if b[3] >= H - EDGE_PX: return 'corner' if side else 'bottom'
    return 'side' if side else 'top' if b[1] <= EDGE_PX else None


def near_end(cam):
    """The Y (0 or 20) of the back glass that this camera stands at or behind (a dict as doc['camera']): the near end of its pictures. None: the camera stands
    at another place, so neither half of the court is the near one."""
    y = float(cam['C'][1])
    return 0.0 if y <= NEAR_GLASS_M else 20.0 if y >= 20.0 - NEAR_GLASS_M else None


def hidden_depth(project, W=1920, H=1080, end=0.0):
    """How deep into the near half (metres from the near back glass) the floor goes that the picture does not show, as (under the lower edge, at any
    edge, the upper one too). A player whose feet are under the lower edge stands no deeper than the first number; one who is out of the picture no deeper
    than the second. project: (X, Y, Z) in metres -> the pixel, or None: behind the camera. end: `near_end` of that camera. The floor is read every 5 cm along
    Y and 25 cm along X; the step along Y is in the number. The first number counts the whole lower edge, not only the columns of one box."""
    under = every = 0.0; n = 200
    for i in range(n, -1, -1):      # from the net to the glass: the first place that is hidden is the answer
        d = 10.0 * i / n
        for j in range(41):
            p = project((j / 4, abs(end - d), 0.0))
            low = p is None or p[1] >= H - EDGE_PX
            if low and not under and (p is None or -EDGE_PX <= p[0] <= W + EDGE_PX): under = d + 10.0 / n
            if not every and (low or p[1] <= EDGE_PX or not EDGE_PX < p[0] < W - EDGE_PX): every = d + 10.0 / n
        if under and every: break
    return under, every


def film_clock(match_dir):
    """-> f(clip, t): the film time of time t of a clip ("c3"), the clock of `drift` and `usable_s`.

    points.json, tracks/ and ball/ of a reel folder count in CLIP time: the clock of proxy.mp4, the clips one after
    the other. match/stretches.json has each clip's place there and film.json its place in the film (stamp.film_time).
    A folder with neither file is the film itself: t comes back as it is. A clip without a place in the film, or a
    folder with only one of the two files, raises NoCamera: clip time read as film time is a wrong camera."""
    work = os.path.dirname(os.path.abspath(match_dir))      # a variant folder (v8d/) stands beside match/
    def rows(key, *paths):
        path = next((p for p in paths if os.path.isfile(p)), None)
        if path is None: return None
        try: return read(path).get(key) or []
        except (ValueError, AttributeError): return []      # a broken file: no clip has a place
    st = rows('stretches', os.path.join(match_dir, 'stretches.json'), os.path.join(work, 'match', 'stretches.json'))
    film = rows('clips', os.path.join(work, 'film.json'))
    if st is None and film is None: return lambda clip, t: float(t)
    import stamp

    def at(clip, t):
        n = str(clip)[1:]; ft = stamp.film_time(int(n) if n.isdigit() else None, float(t), st or [], film or [])
        if ft is None: raise NoCamera(f'clip {clip} has no place in the film (stretches.json, film.json): its film time is not known')
        return ft
    return at


def load_court(src, t=None, need_exact=False):
    """court.json (a path or the doc). t: the film time; then the pixel fields, H and the camera are those of t, for a
    reader that knows no drift. need_exact: a coarse court raises CoarseCourt."""
    doc = read(src)
    if not isinstance(doc, dict): return doc
    need(doc, need_exact)
    if t is None or not doc.get('drift'): return doc
    camera_at(doc, t)                  # NoCamera, with the reason
    import court_find
    return court_find.court_at(doc, t)
