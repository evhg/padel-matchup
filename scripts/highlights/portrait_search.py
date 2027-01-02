"""The portraits of the opening from the WHOLE film, cut out and ready for the card (fight_card.py).

usage: portrait_search.py <match dir> <match.json> <portraits.json> [<film> <faces.json>]
       portrait_search.py cut <match.json> <jobs.json>                            (its own second process: the model that cuts a person out)

portrait.py looks only in the clips of the reel, where a player who is large is often in a stroke or looks away. The film is 30 times as long, and
between the points a player walks to the camera. This tool looks there, with what the job has already:
1. The pictures of the film (one a second) in which the point finder saw a large body on this court (match/point-looks.json and court-exact.json): the face in its upper part (YuNet), and
   who it is: the face must look like the proven faces of one player (<faces.json>, PORTRAIT_FACES of portrait.py, and the learned faces of that player, GALLERY) and more so than like those of any other (portrait_checks.own_face).
   Then once more (`again`): the clips can have few and poor faces of a player, so the faces that this found, one for each moment, go to the proven ones, and all faces of the film are asked again with the same limits.
2. The best MOMENTS of each player, a second of 4K film around each: ffmpeg cuts the window of the player, no whole 4K picture comes here. Each picture gets the
   factors of portrait.py (to the camera, level, eyes, sharp, light, skin, size, hands down, upright, nobody in front), with the shoulders to the camera and the eyes open (eyes_open.py), and its name once more: the
   picture itself AND the mean of its second must be the player's. Which picture wins stands on its neighbours too (`steady`), so that the noise of the film, which is not the same with each ffmpeg, does not choose.
3. The best CUTS of each player are cut out by the function of versus.py, one after the other in one process, and the cut itself is judged (whole, down to the
   waist, no loose piece, no ball on the player, and nobody else in it: a cut with a second person is none). The best one that is left is the portrait. A player whose cuts are all refused gets the next moments cut.
4. The portrait must not end in a straight line (`mended`): the window of 2. stands still, and a player who walks leaves it. Then the same picture is read once more with the window around the face as it is there. Where the film
   itself ends in the body no read helps, and the player gets the best other moment with a whole body. Every other portrait stays as it is.
A player without proven faces is not looked for: no face is better than a wrong face. Without <film>, and for a player that the film does not give, the choice of portrait.py stays and is cut out.
When the clips and the learned faces of a player are two people, one of them is wrong: no portrait, and <portraits.json> has {"no": why} for the player.
Out: <portraits.json> again, each first entry with "cut": {"file", "face", "open": [left, right]} (a PNG beside it; "open": the edge of the film cuts the player there) and "from": "film" or "clips".
env: HL_HOME, GALLERY=<faces.json> (the learned faces of players, gallery.py: for the players of the request whose name is sure; without names it is not read), COURT_FF_WRAP (a lock before each read of the film), SEARCH_THREADS (2), SEARCH_SEEN=<file.json> (keeps step 1 for a second run: {"rows", "refs": the proven faces with those of the film, "learned": the players who had learned faces too; those faces themselves are never in it}; a list alone, of an older run, has no "refs"), SEARCH_SHEET=<file.jpg> (the cut-outs with their scores), PORTRAIT_NAMES=0 (an opening without names: no name
proves a face, and a player without a portrait is no racket, because the card then shows nobody), PORTRAIT_FILM=<file.json> with PORTRAIT_PROOF (portrait.py's), also for an opening without names: what the first pass of step 1
proves (`first_proof`) goes to the file, and when a player needs it and it does not prove them, or when two players look like one person in the faces that the search uses, it stops there. The picture then comes from a face inside the match, or from the clips.
SEARCH_LIMIT=<seconds>: later than that it stops with an error, wherever it is (`in_time`, `backstop`).
"""
import json, math, os, shlex, signal, subprocess, sys, time, types
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import eyes_open as EO, measured, portrait as PT, portrait_checks as PC, ways_out          # noqa: E402

S = os.environ.get('HL_HOME') or os.path.dirname(HERE)
POSE = f'{S}/models/rtmpose-m/20230831/rtmpose_onnx/rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504/end2end.onnx'
SEEN_W = 1920             # step 1 reads the film at this width
BODY = 0.27               # a body lower than this share of the picture has a face under 75 pixels in 4K
FACE_MIN = 26             # step 1, in pixels of SEEN_W: 52 in 4K
MOMENTS, APART = 60, 4.0  # moments of each player for step 2, and the seconds between two. With 40 a better picture stood at place 41, and the noise of the film decided if it was read
MANY = 12                 # so many proven faces of one player go on as their mean: portrait.py proves 8 at most, the film can add hundreds, and each picture is asked against all of them
HALF, STEP = 0.5, 3       # step 2: seconds on each side of a moment, and every third picture (20 a second at 60)
SECOND_LONG = 0.95 * 2 * HALF      # two pictures of step 1 so far apart have an own second each
WIN = (4.4, 2.3, 6.2)     # the window of step 2 in face sizes: to each side, above and below the middle of the face
CUTS = 4                  # pictures of each player that are cut out
WIDER = 2.05              # one step more than WIDE, for the picture that is read again (its window has room for it)
EDGE = 0.12               # a cut ends in a straight line when its outline runs along a side of its picture for more than so many face heights
OTHERS = 6                # so many other moments of a player are cut out when the edge of the film cuts the best one, or when no cut of the player is good
SECOND = 2                # so many points of another body in a cut (portrait_checks.second_person) are a second person: one alone can be a mistake of the pose
WIDE = (1.22, 1.62)       # the cut is this much wider than the one of versus.py, so that no arm ends in a straight line; the second value when the first still cuts an arm
FACE_FULL = 95            # a face of this many pixels in the film is large enough: the card shows it 220 high, and the best pictures of the hand-made reel had 92 to 101
NEAR = PC.NEAR            # a face of the film must be this near to the player's proven faces: strangers pass by here, in the clips they do not
NEAR_FEW, LEAD_FEW = 0.55, 0.15      # the same, and the lead over the next player, when not all four have proven faces: the one without can stand here
SHOULDERS = 1.55          # shoulders as wide as this many faces: the body stands to the camera
PICK = 0.2                # step 2: seconds between two pictures of a second that can be the portrait. Next to each other they are near equal, and then the noise of the film chooses
JUMPY = ('yaw', 'pitch', 'roll', 'reflection', 'mesh')      # the turn of the head, the glass and the mesh before the face: where one is near its limit it jumps, by up to 0.3 of the score, from picture to picture, so it is the middle one of five, not of three
WAYS = (1, 4, 6, 4, 1)    # the eyes of a picture are the mean of five pictures, the near ones count more: the count of eyes_open.py alone jumps by 5 hits when nothing but noise changes
SMILE, MOUTH, STILL = 0.55, 4, 2     # a wide mouth counts for so much of the score; the powers of portrait.py's factors for a dark (open) mouth and for a body that moves: a grimace in a stroke is no portrait
LIKE = 0.5                # how like the proven faces is a face: from 0.25 (nothing) to so much more (all)
SHARP = (1.3, 0.55)       # the sharpness that is enough, against the player's own (the 80th of 100 best pictures), and its power
BALL = 0.08               # so much of the face in the ball's colour: a ball flies in front of it (in 6439 pictures: two balls with 0.11 and 0.09; the lawn at the rim of the box had 0.07 at most)
EYES_AT_ONCE = 4          # the eyes of so many pictures of a second are looked at at the same time, when SEARCH_THREADS is as much
SHUT = 0.15               # eyes_open.py under this: the eyes are closed. No face of a player with closed eyes goes on the card
LIDS = (0.5, 0.2)         # eyes less open than the first give their place to a picture next to them with eyes that are wider open by the second: at the end of a blink the noise says closed in one run and half open in the next
GLASSES = 0.6             # the share of dark pixels at the eyes (portrait.looks): so dark is no closed eye, it is a dark glass
PART, GAP = 240.0, 20.0   # step 1 reads at most so many seconds of the film in one command (key pictures alone: 500 s took 118 s on a busy Mac), and leaves out a stretch of GAP seconds in which nobody is large: the lock of the film is free between two
PART_ALL, KEY_FAR = 20.0, 10.0       # the same for a film with far key frames: there every picture is decoded, in 4K at 60 a second up to 3.6 s for each second of film with 2 threads; KEY_FAR: so many seconds it may decode before its first picture


# ---------------------------------------------------------------- who
def whose(e, refs, near=NEAR):
    """The player whose face this surely is, or None. refs: {player: proven faces}. With fewer than four players in it, the face can be one that is missing there: it must then be nearer. Pure."""
    got = [k for k in refs if PC.own_face(e, refs[k], [refs[q] for q in refs if q != k])]
    if len(got) != 1: return None
    like = {k: sum(float(a) * b for a, b in zip(e, PC.mean_face(v))) for k, v in refs.items() if v}; mine = like.pop(got[0]); few = len(like) < 3
    return got[0] if mine >= (max(near, NEAR_FEW) if few else near) and not (few and like and mine - max(like.values()) < LEAD_FEW) else None


def face_print(rec, img, f):
    """SFace's numbers of the face f (YuNet's row in img), length 1, or None."""
    R = 1.2 * max(f[2], f[3]); x0, y0 = int(max(0, f[0] + f[2] / 2 - R)), int(max(0, f[1] + f[3] / 2 - R)); cr = img[y0:int(f[1] + f[3] / 2 + R), x0:int(f[0] + f[2] / 2 + R)]; g = np.array(f, np.float32); g[PT.XS] -= x0; g[PT.YS] -= y0
    try: e = rec.feature(rec.alignCrop(cr, g))[0]
    except cv2.error: return None
    return e / (np.linalg.norm(e) + 1e-9)


# ---------------------------------------------------------------- 1. the whole film, one picture a second
def on_court(looks, court):
    """-> f(time, box): does this body stand on the court of the match? By point_finder.py's own rule, with the camera as its find() has it: who sits beside the court, or plays on the next one, is
    nobody whose face is looked at. SystemExit when the court has no camera."""
    import point_finder as PF
    floor = PF.Floor(court, tuple(looks['size'])); by = {q[0]: q[1:] for q in looks.get('turned') or []}

    def ok(t, box):
        c = floor.cam(t)
        if c is None:
            n = floor.nearest(t); c = None if n is None else floor.cam(n)
            if c is not None and t in by: c = floor.turned(c, by[t])
        return c is not None and bool(PF.bodies_on_court(floor, c, [box]))
    return ok


def bodies(looks, least=BODY, on=None):
    """{the time of a picture: [boxes of large bodies, as shares of the picture]} of point-looks.json. on: on_court(), without it every box counts. Pure."""
    info = looks.get('info') or {}; w, h = looks.get('size') or (1280, 1280 * info.get('h', 9) / info.get('w', 16)); out = {}
    for t, B, *_ in looks.get('pictures') or []:      # a row can hold more than the time and the boxes: the point finder also keeps the colours of the bodies
        B = B or []; big = [[b[0] / w, b[1] / h, b[2] / w, b[3] / h] for b in B if (b[3] - b[1]) / h >= least and (on is None or on(t, b))]
        if big: out[round(float(t), 3)] = {'big': big, 'all': [[b[0] / w, b[1] / h, b[2] / w, b[3] / h] for b in B]}
    return out


def size_factor(px):
    """portrait.py asks for a face of 140 pixels, because its card was 4K; here a calm face of FACE_FULL is as good as a large one. px: the larger of its width and its height in the film. Pure."""
    return min(1.0, px / FACE_FULL) ** 2


def first_score(L, G, scale=2.0):
    """How good a picture looks: the light parts of portrait.py's score, without its caps for one player, and without the ball: grass in the sun has its colour, so the cut is asked for it (ball_on). scale: film pixels for each pixel of L."""
    f = PT.look_factors(L, {'sharp': 1200.0, 'eyes_dark': 0.3}); f['size'] = size_factor(scale * max(L['w'], L.get('h', 0))); f['ball'] = 1.0
    return float(np.prod([*f.values(), *G.values()]))


def parts(times, part=PART, gap=GAP):
    """[(from, to, [times])]: the stretches of the film to read for these pictures. A border is between two pictures, 0.4 s from both. Pure."""
    out = []
    for t in sorted(times):
        if out and t - out[-1][-1] < gap and t - out[-1][0] <= part: out[-1].append(t)
        else: out.append([t])
    return [(max(0.0, q[0] - 0.4), q[-1] + 0.4, q) for q in out]


def key_before(film, a, wrap):
    """The time of the key frame from which ffmpeg decodes when it starts at a (one packet is read), or a when nobody can say."""
    import point_finder as PF
    r = read_film([*wrap, PF.ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', '-read_intervals', f'{a:.3f}%+#1', film]).stdout.decode(errors='replace').split(',')[0]
    try: return min(a, float(r))
    except ValueError: return a


def wanted(film, info, times, threads, wrap):
    """(time, picture) of the film for each of the times, which are the point finder's own. The film is read in parts, never in one piece. Where the key frames are far apart, the pictures are those of whole seconds,
    so a part starts at one. A thread of its own reads, so the film (and its lock) is free as soon as the pictures are out of it."""
    import point_finder as PF, queue, threading
    key = info['key_gap'] <= PF.KEY_MAX_S; Q = queue.Queue(24); stop = threading.Event()

    def put(o):
        while not stop.is_set():
            try: Q.put(o, timeout=0.5); return True
            except queue.Full: pass
        return False

    def read():
        try:
            for a, b, T in parts(times, PART if key else PART_ALL):
                i = 0
                if not key:
                    a, b = float(math.floor(T[0] + 0.05)), T[-1] + 1.0
                    if a - key_before(film, a, wrap) > KEY_FAR: continue          # it would decode the film from far before: these pictures are left out
                for t, img in PF.pictures(film, info, threads=threads, wrap=wrap, a=a, b=b):
                    while i < len(T) and T[i] < t - 0.05: i += 1          # ffmpeg says a time with six digits, so it differs a little when a read starts later
                    if i < len(T) and abs(T[i] - t) <= 0.05:
                        if not put((T[i], img)): return
                        i += 1
            put(None)
        except BaseException as e: put(e)
    th = threading.Thread(target=read, daemon=True); th.start()
    try:
        while (o := Q.get()) is not None:
            if isinstance(o, BaseException): raise o
            yield o
    finally: stop.set(); stop_reads(); th.join(30)


def without(refs, add):
    """refs without the faces that are in add ({player: faces}); a player who has none left goes. Pure."""
    return {k: q for k, v in refs.items() if (q := [f for f in v if f not in add.get(k, ())])}


def again(faces, refs, named, add={}):
    """Who the faces of the film are, asked twice. faces: every face that step 1 measured ({"e", "t", "s", ...}); refs: {player: proven faces}; named: the players with a sure name (portrait_checks.two_of_one). First against
    the proven faces of the clips. Then the faces that were found, the best one of each moment (best_moments: APART seconds), go to the proven ones, and all are asked again, one time, with the same limits: the mean of
    a player's faces is then nearer to the player. A box that is perhaps the back of a head ("real" is False) never goes to them. When nothing was found, the first answer stays. When two players of the larger set look like one person, it stays too, but not with the
    learned faces of these players (add: {player: learned faces in refs}): they can be of the wrong person, so the question is asked without them. A player who stands on learned faces alone is not a sure one here: the name says whose entry it is, not whose faces are in it. -> (the faces with "k", the refs that gave them). Pure but for its line."""
    def ask(refs): return [dict(o, k=k) for o in faces if (k := whose(o['e'], refs)) is not None]
    first = ask(refs); more = {k: [[float(v) for v in o['e']] for o in best_moments([o for o in first if o['k'] == k and o.get('real', True)], len(first))] for k in refs}
    if not first: return first, refs
    big = {k: [*v, *more[k]] for k, v in refs.items()}; clips = without(refs, add); one = PC.two_of_one(big, {k for k in named if k in clips})
    if one:
        print(f'portrait search: with the faces of the film the players {", ".join(sorted(one))} look like one person with another player, so the proven faces of the clips stay alone', flush=True); less = without(refs, {k: v for k, v in add.items() if k in one})
        return (first, refs) if less == refs else (ask(less), less)
    second = ask({k: [PC.mean_face(v)] for k, v in big.items() if v}); print('portrait search: asked again with the faces of the film,', {k: f'{sum(o["k"] == k for o in first)} -> {sum(o["k"] == k for o in second)}' for k in refs}, flush=True); return second, big


def two_faces(a, b):
    """Are two boxes [x, y, w, h] two faces? Two large bodies that overlap give the same face twice: then the middle of one lies in the other. Pure."""
    return not all(abs(a[i] + a[i + 2] / 2 - b[i] - b[i + 2] / 2) < max(a[i + 2], b[i + 2]) / 2 for i in (0, 1))


def first_proof(faces, refs, span):
    """What the FIRST pass says of each player, for portrait_checks.film_no: an opening without names, in which a player can have just one proven moment in the clips. faces: as in `again`; refs: the proven faces of the clips, and nothing else; span: portrait_checks.match_span.
    A face counts when it is the player's by the limits of `whose`, inside the match, and nobody else's: it is not NEAR to another player too, and no second face of the same picture is this player's. One face for each moment (best_moments).
    -> {"span", "players": {player: {"moments": [times], "outside": faces that lie outside the match, "shared": faces that another could claim}}, "one": the players who look like one person when these faces go to those of the clips}. Pure."""
    mine = [(o, whose(o['e'], refs)) for o in faces if o.get('real', True)]; mean = {k: PC.mean_face(v) for k, v in refs.items()}; out, sets = {}, {}
    for k in refs:
        R = [o for o, q in mine if q == k]; ins = in_match(R, span)
        own = [o for o in ins if not any(p['t'] == o['t'] and two_faces(p['face'], o['face']) for p in R) and all(sum(float(a) * b for a, b in zip(o['e'], m)) < NEAR for q, m in mean.items() if q != k)]
        M = best_moments(own, len(own)); out[k] = {'moments': sorted(o['t'] for o in M), 'outside': len(R) - len(ins), 'shared': len(ins) - len(own)}; sets[k] = [*refs[k], *([float(v) for v in o['e']] for o in M)]
    return {'span': span, 'players': out, 'one': sorted(PC.two_of_one(sets, ()))}


def one_person(rows, refs):
    """The players who look like one person, with nobody named, when these faces of the film ([{"k", "e", "t", "s"}], one for each moment) go to the proven ones of the clips. Not to the larger set of `again`: that has most of them already, and a moment counts once. Pure."""
    return PC.two_of_one({k: [*v, *([float(q) for q in o['e']] for o in best_moments([o for o in rows if o['k'] == k], len(rows)))] for k, v in refs.items()}, ())


def in_match(faces, span):
    """The faces inside the match (portrait_checks.match_span). Who is on the court before or after it is perhaps not of it. Pure."""
    return [o for o in faces if span and span[0] <= o['t'] <= span[1]]


def seen(film, looks, refs, threads, on=None, named=(), prove=None, add={}):
    """Every face of step 1 that is surely one player's: ([{"k", "t", "face" and "body" (shares of the picture), "s"}], the proven faces that say so: refs, or the larger set of `again`, `first_proof` or None). prove: {"span"} for an opening without names: then only the
    faces inside the match go on, to the larger set and to the choice, so that the proof and the picture stand on the same ground; and two players who look like one person in what goes on are in the proof ("one"). add: the learned faces in refs (`again`)."""
    import point_finder as PF
    PF.LOOK_W = SEEN_W; info = looks['info']; B = bodies(looks, on=on); det, rec = PT.models(); out = []; wrap = shlex.split(os.environ.get('COURT_FF_WRAP', '')); n = 0
    for t, img in wanted(film, info, list(B), threads, wrap):
        in_time(); P = B[t]; H, W = img.shape[:2]
        for b in P['big']:
            x0, y0, x1, y1 = b[0] * W, b[1] * H, b[2] * W, b[3] * H; h = y1 - y0; m = 0.12 * h; X, Y = int(max(0, x0 - m)), int(max(0, y0 - m)); cr = img[Y:int(y0 + 0.5 * h), X:int(x1 + m)]; n += 1
            if min(cr.shape[:2]) < 40: continue
            q = min(1.0, 480 / max(cr.shape[:2])); sm = cv2.resize(cr, None, fx=q, fy=q, interpolation=cv2.INTER_AREA) if q < 1 else cr; det.setInputSize((sm.shape[1], sm.shape[0])); F = det.detect(sm)[1]
            for f in ([] if F is None else F):
                f = f.copy(); f[:14] /= q; f[PT.XS] += X; f[PT.YS] += Y
                if f[14] < 0.7 or f[2] < FACE_MIN: continue
                G = PT.face_score(f); L = PT.looks(img, f)
                if L is None or min(G['yaw'], G['pitch'], G['roll']) < 0.15: continue
                L['h'] = float(f[3])
                e = face_print(rec, img, f)
                if e is not None: out.append({'e': e, 'real': PC.real_face(f[14]), 't': float(t), 'face': [float(f[0]) / W, float(f[1]) / H, float(f[2]) / W, float(f[3]) / H], 'body': b, 'others': [o for o in P['all'] if o != b], 's': first_score(L, G, info['w'] / W)})
    proof = first_proof(out, refs, prove['span']) if prove else None; clips = refs; out, refs = again(in_match(out, prove['span']) if prove else out, refs, named, add)
    if prove: proof['one'] = sorted({*proof['one'], *one_person(out, clips)})
    print(f'whole film: {len(B)} pictures with a large body, {n} bodies, faces that are surely a player\'s:', {k: sum(o["k"] == k for o in out) for k in refs}, flush=True)
    return [{'k': o['k'], **{q: v for q, v in o.items() if q not in ('e', 'k', 'real')}} for o in out], refs, proof


END = None                # main: when the time of this search is over (SEARCH_LIMIT)


class OutOfTime(SystemExit): pass


def in_time():
    """Stops the search when its time is over, so that the job still has time for the plain card. It is asked before each picture, each moment in 4K, each cut and each picture that is read again."""
    if END is not None and time.time() > END: raise OutOfTime('portrait search: out of time')


def backstop(seconds):
    """For one step that hangs: the same stop, from outside, `seconds` from now. A command that runs then is stopped too."""
    def ring(*_): raise OutOfTime('portrait search: out of time')
    signal.signal(signal.SIGALRM, ring); signal.alarm(max(1, int(seconds)))


READS = set()             # the commands that read the film now
GRACE = 5.0               # after SIGTERM: the seconds that a lock around the command has to give itself back (local_reel.py waits SLOW = 4). Then SIGKILL


def read_film(cmd):
    """One command that reads the film, to its end or to the end of the time (END; None: no limit). -> what it wrote: stdout and stderr, bytes. A lock can stand around the command (COURT_FF_WRAP): ffmpeg is then a child of it and holds the pipe,
    so the command gets a process group of its own, and the whole group is stopped. Also out of another thread: `stop_reads`."""
    in_time(); p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, env=measured.env()); READS.add(p)
    try:
        while True:
            try: return types.SimpleNamespace(**dict(zip(('stdout', 'stderr'), p.communicate(timeout=1.0 if END is None else min(1.0, max(0.01, END - time.time()))))))
            except subprocess.TimeoutExpired: in_time()
            if p not in READS: raise OutOfTime('portrait search: out of time')          # stop_reads was here, and a process outside the group still holds the pipe
    except BaseException: stop_read(p); raise
    finally: READS.discard(p)


def stop_read(p):
    """Stops the group of this command, and nothing else: SIGTERM, and SIGKILL for what is there after GRACE."""
    READS.discard(p)
    def there(sig=0):
        p.poll()          # a leader that has ended is no member any more
        try: os.killpg(p.pid, sig); return True
        except (ProcessLookupError, PermissionError): return False          # nobody, or only what has ended
    for sig, s in ((signal.SIGTERM, GRACE), (signal.SIGKILL, 1.0)):
        end = time.time() + s; there(sig)
        while there() and time.time() < end: time.sleep(0.02)
    try: p.wait(1.0)          # it has ended: its number is given back
    except subprocess.TimeoutExpired: pass


def stop_reads():
    """Stops each read of the film that still runs, also one that another thread waits for."""
    for p in list(READS): stop_read(p)


def on_term():
    """SIGTERM ends the search as an error does, so that its reads end too: they have groups of their own, which who stops the group of this program (local_reel.py) does not reach."""
    def end(*_): signal.signal(signal.SIGTERM, signal.SIG_IGN); raise SystemExit(128 + signal.SIGTERM)
    signal.signal(signal.SIGTERM, end)


def best_moments(rows, n=MOMENTS, apart=APART):
    """The best rows, each `apart` seconds from the others. Pure."""
    took = []
    for o in sorted(rows, key=lambda o: (-o['s'], o['t'])):
        if len(took) >= n: break
        if all(abs(o['t'] - q['t']) >= apart for q in took): took.append(o)
    return took


def to_read(rows, n=MOMENTS):
    """The rows whose second is read in full size: the best moments, then, up to n, the other seconds of the same moments. Who walks to the camera for 4 seconds can look down in the best second of step 1 and smile in the next one. Pure."""
    took = best_moments(rows, n); free = [o for o in rows if all(abs(o['t'] - q['t']) >= SECOND_LONG for q in took)]; return took + best_moments(free, n - len(took), SECOND_LONG)


# ---------------------------------------------------------------- 2. a second of 4K around each
def window(face, W, H):
    """The window of the film (x, y, w, h: even, inside W x H) around a face given in shares of the picture. Pure."""
    fw, fh = face[2] * W, face[3] * H; cx, cy = face[0] * W + fw / 2, face[1] * H + fh / 2; r = max(fw, fh)
    x0, x1, y0, y1 = max(0, cx - WIN[0] * r), min(W, cx + WIN[0] * r), max(0, cy - WIN[1] * r), min(H, cy + WIN[2] * r); x0, y0 = int(x0) // 2 * 2, int(y0) // 2 * 2; return x0, y0, int(x1 - x0) // 2 * 2, int(y1 - y0) // 2 * 2


def plain(tone):
    """The house curve without the contrast that the reel gets on top (eq): on a large still it makes a dark shirt black and a face hard. Pure."""
    return tone.partition(',eq=')[0]


def read_second(film, info, o, threads):
    """The pictures of the second around o, only the window of the player. -> (the pictures, the window, the time of the first one, every which picture, what ffmpeg said)"""
    import film_clips as FC
    x, y, w, h = window(o['face'], info['w'], info['h']); t0 = max(0.0, o['t'] - HALF); fps = info['fps']; step = STEP if fps > 40 else 1 if fps < 26 else 2
    tone = plain(FC.TONE.get(info['trc'], 'format=yuv420p')); wrap = shlex.split(os.environ.get('COURT_FF_WRAP', ''))
    r = read_film([*wrap, 'ffmpeg', *measured.ARGS, '-v', 'error', '-nostdin', '-threads', str(threads), '-ss', f'{t0:.3f}', '-t', f'{2 * HALF:.3f}', '-i', film, '-an', '-vf', f"select='not(mod(n,{step}))',crop={w}:{h}:{x}:{y},{tone},scale=flags={FC.NEAREST},format=bgr24", '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'])
    n = w * h * 3; return [np.frombuffer(r.stdout, np.uint8, n, i * n).reshape(h, w, 3) for i in range(len(r.stdout) // n)], (x, y, w, h), t0, step, r.stderr


def bursts(film, info, moments, refs, pose, threads):
    """The best picture of each moment. The next second is read while this one is judged. Moments that ffmpeg gives no picture for are said in one line: the
    job shows the lines that start with "portrait", and a search that reads nothing must not look like a film without a good picture. When it is stopped, it does not wait for the read that runs."""
    out = []; none = []; in_time(); ex = ThreadPoolExecutor(1); nxt = None
    try:
        nxt = ex.submit(read_second, film, info, moments[0], threads) if moments else None
        for i, o in enumerate(moments):
            in_time(); got = nxt.result(); nxt = ex.submit(read_second, film, info, moments[i + 1], threads) if i + 1 < len(moments) else None; b = burst(film, info, o, refs, pose, threads, got); none += [got[4]] if not got[0] else []; del got
            if b: out.append(b)
    except BaseException:
        ex.shutdown(wait=False, cancel_futures=True); end = time.time() + 1.0
        while nxt and not nxt.done() and time.time() < end: stop_reads(); time.sleep(0.02)          # more than once: a read can be just about to start
        raise
    ex.shutdown()
    if none: print(f"portrait search: {len(none)} of {len(moments)} moments of player {moments[0]['k']} gave no picture of the film: {' '.join(next((e for e in reversed(none) if e), b'').decode(errors='replace').split())[-300:]}", flush=True)
    return out


def shut(img, f, dark):
    """(are the eyes closed, how open they are). f: YuNet's row in img; dark: the share of dark pixels at the eyes. A dark glass is no closed eye."""
    v = EO.openness(img, f[4:6], f[6:8])[0]; return v < SHUT and dark < GLASSES, v


def fine(img, face):
    """How sharp the inner face is, at one size for every face. portrait.looks() measures it on a box of whole pixels: when noise moves the face by a part of a pixel, a hard edge at the rim (hair, a collar) comes in, and its
    number becomes 2 or 3 times as large. Here the rim is soft, the size is the face's own, and edges finer than 1.5 pixels of 96, which the noise makes too, do not count. Pure."""
    x, y, w, h = (float(v) for v in face[:4]); k = 96 / (0.64 * w); X, Y = int(max(0, x)), int(max(0, y)); g = cv2.cvtColor(img[Y:math.ceil(y + h), X:math.ceil(x + w)], cv2.COLOR_BGR2GRAY).astype(np.float32)
    g = cv2.GaussianBlur(cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR), (0, 0), 1.5); D = cv2.Laplacian(g, cv2.CV_32F)
    def rim(n, first, a, b): u = (np.arange(n) + 0.5) / k + first; return np.clip(np.minimum(u - a, b - u) / (0.12 * (b - a)), 0, 1)
    W = np.outer(rim(g.shape[0], Y - y, 0.22 * h, 0.92 * h), rim(g.shape[1], X - x, 0.18 * w, 0.82 * w))
    if not W.sum(): return 0.0          # the inner face is outside the picture
    m = (W * D).sum() / W.sum(); return float((W * (D - m) ** 2).sum() / W.sum())


def number(v):
    """v, or 0 when it is no number (NaN): max() and min() would take that for the best. Pure."""
    return v if v == v else 0.0


def middle(x, r=1):
    """{number of a picture: value} -> the median of each picture and the r before and after it. The detector has two boxes for some faces, one 10% larger, and noise decides which: a single picture never does. Pure."""
    return {i: float(np.median([number(x[j]) for j in range(i - r, i + r + 1) if j in x])) for i in x}


def nearly(x, ways=(1, 2, 1)):
    """{number of a picture: value} -> the mean of each picture and its neighbours, as far as they are there; the picture itself counts most. Pure."""
    r = len(ways) // 2; q = {i: [(k, x[i + d]) for d, k in enumerate(ways, -r) if i + d in x] for i in x}; return {i: sum(k * v for k, v in q[i]) / sum(k for k, _ in q[i]) for i in x}


def rated(L, G, P, like):
    """Every factor of one picture but its sharpness and its eyes: those of portrait.py, with the smile, the mouth and the calm of this card. like: how like the player's proven faces. Pure."""
    f = {**P, **PT.look_factors(L, {'sharp': 1.0, 'eyes_dark': 1.0}), 'size': size_factor(max(L['w'], L.get('h', 0))), 'ball': 1.0, **G, 'same': float(min(1.0, max(0.2, (like - 0.25) / LIKE)))}
    f.pop('sharp'); f.pop('eyes'); f['smile'] = 1 - SMILE + SMILE * (f['smile'] - 0.85) / 0.15; f['mouth'] **= MOUTH; f['still'] = f.get('still', 1.0) ** STILL; return f


def ball_over(img, face):
    """How much of the face has the ball's colour. The face alone: the grass behind a player has that colour too. Pure."""
    x, y, w, h = (float(v) for v in face[:4]); return PT.ball_in_cut(img[int(max(0, y)):int(y + h), int(max(0, x)):int(x + w)], (0, 0, w, h))


def steady(rows, mid, gap):
    """The best picture of a second: (its number, its factors, its sharpness), or None when the eyes are closed in all. rows: {number of a picture: (rated(), fine(), openness(), eyes_dark, ball_over())}. Noise of one level in the film must not change
    the answer, so no number stands on one picture (`middle`, `nearly`), and only every gap-th picture, counted from mid, the moment of step 1, can win. When such a
    picture has no sure face, or a ball flies in front of the face, which is over in one picture or two, the one after it has its place, or the one before it. Eyes that are closed or half closed do so only for much wider eyes (LIDS). Pure."""
    F = {n: middle({i: r[0][n] for i, r in rows.items()}, 1 + (n in JUMPY)) for n in next(iter(rows.values()))[0]} if rows else {}; X = middle({i: r[1] for i, r in rows.items()}); eyes = {i: r[2] for i, r in rows.items()}; lids, eyes = middle(eyes), nearly(eyes, WAYS)          # the lids: the last picture of a blink has open eyes beside it, and is still none
    b = {i: float(np.prod([f[i] for f in F.values()])) * open_(eyes[i]) for i in rows if min(eyes[i], lids[i]) >= SHUT or rows[i][3] >= GLASSES}; s = nearly({i: v * X[i] ** SHARP[1] for i, v in b.items()})
    if not s: return None
    free = [i for i in s if rows[i][4] < BALL] or [*s]; line = []
    for i in range(min(rows), max(rows) + 1):
        if (i - mid) % gap: continue
        near = [j for j in (i + 1, i - 1) if j in free]; wide = [j for j in near if i in rows and rows[i][3] < GLASSES and lids[i] < LIDS[0] and lids[j] >= lids[i] + LIDS[1]]
        line += wide[:1] or [i] * (i in free) or near[:1] * (i in s or i not in rows)
    i = max(line or free, key=lambda i: (s[i], -i)); return i, {**{n: f[i] for n, f in F.items()}, 'open': open_(eyes[i]), 'near': nearly(b)[i] / b[i] if b[i] > 0 else 1.0}, X[i]


def open_(wide):
    """The factor of the eyes: 0.3 closed, 1 open; half open is nearer to open. Pure."""
    return 1 - 0.7 * (1 - wide) ** 2


def burst(film, info, o, refs, pose, threads, got=None):
    """The best picture of the second around o (`steady`): {"img" (JPEG of the window), "face" (in it), "at" (the window), "t", "L", "F" (its factors), "fine", "like", "e"}, or None. A picture with closed eyes is none. got: read_second()'s answer, when it is read already."""
    F, (x, y, w, h), t0, step, err = got or read_second(film, info, o, threads); det, rec = PT.models(); W, H, fps = info['w'], info['h'], info['fps']
    if not F: print('no picture at', round(o['t'], 2), err[-200:], flush=True); return None
    fw = o['face'][2] * W; c0 = (o['face'][0] * W + fw / 2 - x, o['face'][1] * H + o['face'][3] * H / 2 - y); mid = int(round((o['t'] - t0) * fps / step)); rows = {}
    for way in (range(min(mid, len(F) - 1), len(F)), range(min(mid, len(F) - 1) - 1, -1, -1)):      # from the moment of step 1 to both ends: the face is followed
        cx, cy = c0; miss = 0
        for i in way:
            f = PT.detect_near(det, F[i], cx, cy, fw)
            if f is None:
                miss += 1
                if miss > 3: break
                continue
            miss = 0; cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
            if not PC.real_face(f[14]): continue          # perhaps the back of a head: it says nothing of who it is, and it is no portrait
            L = PT.looks(F[i], f)
            if L is None: continue
            L['h'] = float(f[3]); rows[i] = {'i': i, 'f': f, 'L': L, 'G': PT.face_score(f), 'e': face_print(rec, F[i], f), 'c': (float(cx), float(cy))}
    es = [q['e'] for q in rows.values() if q['e'] is not None]
    if not es or whose(PC.mean_face(es), refs) != o['k']: return None          # the whole second must be this player
    body = [o['body'][0] * W - x, o['body'][1] * H - y, o['body'][2] * W - x, o['body'][3] * H - y]; bh = body[3] - body[1]; others = [[b[0] * W - x, b[1] * H - y, b[2] * W - x, b[3] * H - y] for b in o['others']]; mine = PC.mean_face(refs[o['k']]); found = {}
    rows = [q for q in rows.values() if q['e'] is not None and whose(q['e'], refs) == o['k']]
    with ThreadPoolExecutor(max(1, min(EYES_AT_ONCE, threads))) as ex: wide = list(ex.map(lambda q: EO.openness(F[q['i']], q['f'][4:6], q['f'][6:8])[0], rows))          # by far the slowest part, and no picture needs another one
    for q, eyes in zip(rows, wide):
        near = [p for p in rows if 0 < abs(p['i'] - q['i']) <= 3]; speed = float(np.median([np.hypot(p['c'][0] - q['c'][0], p['c'][1] - q['c'][1]) / abs(p['i'] - q['i']) for p in near])) * fps / step / bh if near else None
        dx, dy = q['c'][0] - c0[0], q['c'][1] - c0[1]; bx = [body[0] + dx, body[1] + dy, body[2] + dx, body[3] + dy]; img = F[q['i']]; kp, sc = pose(img, bboxes=[bx]); kp = np.concatenate([kp[0], sc[0][:, None]], 1)
        P = PT.pose_score(kp, bx, others, float(q['f'][2]), [float(v) for v in q['f'][:4]], w if x > 0 or x + w < W else W, h, speed)
        P['front'] = front(kp, q['f']); P['room'] = room([float(v) for v in q['f'][:4]], x, y, W, H); q['like'] = float(sum(float(a) * b for a, b in zip(q['e'], mine)))
        found[q['i']] = rated(q['L'], q['G'], P, q['like']), fine(img, q['f']), eyes, q['L']['eyes_dark'], ball_over(img, q['f'])
    best = steady(found, mid, max(1, round(PICK * fps / step)))
    if best is None: return None
    i, why, sharp = best; q = next(q for q in rows if q['i'] == i)
    return {'k': o['k'], 't': round(t0 + i * step / fps, 3), 'nth': (t0, i * step), 'face': [float(v) for v in q['f'][:4]], 'at': (x, y, w, h), 'L': q['L'], 'F': why, 'fine': sharp, 'like': round(q['like'], 3), 'e': q['e'], 'eyes': float(PT.geometry(q['f'])[3] / q['f'][2]), 'img': cv2.imencode('.png', F[i], [cv2.IMWRITE_PNG_COMPRESSION, 1])[1], 'mark': face_of(F[i], q['f'])}


def front(kp, face):
    """Does the body stand to the camera? 1 with shoulders of SHOULDERS faces, less when it is turned to the side; 1 when the shoulders are not seen, which is no proof. Pure."""
    a, b = kp[5], kp[6]; return float(min(1.0, abs(a[0] - b[0]) / max(face[2], face[3]) / SHOULDERS) ** 1.5) if min(a[2], b[2]) > 0.3 else 1.0


def room(face, x, y, W, H):
    """Is there film around the player? 1 with 2 face sizes to each side, and with 3.2 below the middle of the face. The card can stand a player at its edge, so one short side is no end. Pure."""
    fx, fy, fw, fh = face; r = max(fw, fh); cx, cy = x + fx + fw / 2, y + fy + fh / 2; side = min(1.0, min(cx, W - cx) / (2.0 * r)); low = min(1.0, (H - cy) / (3.2 * r)); top = min(1.0, cy / (0.95 * r)); return float(max(0.02, side ** 1.5 * low ** 4 * top ** 3))


def scored(rows):
    """The score of each row of one player: its factors (`steady`), and its sharpness against the player's own: the light and the skin of a face set that number. Best first; the earlier one when two are equal."""
    top = float(np.percentile([number(o['fine']) for o in rows] or [1.0], 80))
    for o in rows: o['why'] = {**o['F'], 'sharp': min(1.0, number(o['fine']) / (SHARP[0] * top + 1e-9)) ** SHARP[1]}; o['score'] = float(np.prod(list(o['why'].values())))
    return sorted(rows, key=lambda o: (-o['score'], o.get('t', 0)))


# ---------------------------------------------------------------- 3. the cut
def cutter(match):
    """versus.py's own portrait(), with its model and its rules for loose pieces, and nothing of its card: the file up to its layout. -> its names"""
    src = open(f'{HERE}/versus.py').read(); head, mark, _ = src.partition('# ---- the layout ----')
    if not mark or 'def portrait(' not in head: raise RuntimeError('portrait_search.py: versus.py has no portrait() before its layout')
    old = sys.argv; sys.argv = ['versus.py', match, os.devnull + '.json', '-', '-']; g = {'__name__': 'versus_cut', '__file__': f'{HERE}/versus.py'}
    try: exec(compile(head.replace('json.load(open(facesf))', '{}'), f'{HERE}/versus.py', 'exec'), g)
    finally: sys.argv = old
    return g


def asked(face, wide=WIDE[0]):
    """The face box to ask versus.py for, so that its cut is `wide` times as large around the same top and middle. Pure."""
    x, y, w, h = face; r = max(w, h); q = r * wide; return [x + w / 2 - q / 2, y - 1.1 * r + 1.1 * q, q, q]


def cut_all(match, jobs):
    """The second process: jobs [{"img", "face", "out"}] -> <out>.png with its alpha, and "at", where the cut stands in img. A picture that fails is said and left out.
    A player's jobs come best first, and a cut only takes from a score: a picture whose score is under the best cut of its player ("k") is not cut, but for a job with "every"."""
    for k in ('BEAT', 'SCALE', 'TALL', 'GRADE', 'HDR', 'KF4K'): os.environ.pop(k, None)
    os.environ['CUTOUT'] = 'birefnet-general-lite'; g = cutter(match); g['K'] = 1.0; done = []; best = {}; poses = people_of()
    for j in jobs:
        in_time()
        if not j.get('every') and j.get('score', 0) <= best.get(j.get('k'), -1): continue
        try:
            H, W = cv2.imread(j['img']).shape[:2]
            for wide in j.get('wides') or WIDE:
                f = asked(j['face'], wide); r = f[2]; cx = f[0] + r / 2; x0, x1, y0, y1 = int(max(0, cx - 2.1 * r)), int(min(W, cx + 2.1 * r)), int(max(0, f[1] - 1.1 * r)), int(min(H, f[1] + 3.9 * r))
                g['facesf'] = j['img']; g['FACES']['0'] = [{'hi': {'file': os.path.basename(j['img']), 'face': f, 't': j.get('t', 0)}, 'score': j.get('score', 0)}]; a = time.time(); im, _ = g['portrait'](0, y1 - y0); a = time.time() - a
                rgba = np.array(im); x, y, w, h = j['face']; near = [x - x0, y - y0, w, h]
                if rgba.shape[:2] != (y1 - y0, x1 - x0): raise RuntimeError(f'the cut is {rgba.shape[:2]}, not {(y1 - y0, x1 - x0)}')
                rgba[..., :3] = cv2.cvtColor(cv2.imread(j['img'])[y0:y1, x0:x1], cv2.COLOR_BGR2RGB)      # versus.py's outline, the film's own pixels: it sharpens for its small card, fight_card.py does it once more
                rgba = alone(unfade(rgba), near); at = [x0, y0, x1, y1]
                if cut_factors(rgba, near, at, [W, H], j.get('whole', (True, True)))[0]['arms'] == 1.0 or (x0 == 0 and x1 == W): break
            cv2.imwrite(j['out'], cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)); others = in_cut(poses(j['img']), rgba, at, j['face']); done.append(dict(j, at=at, size=[W, H], s=round(a, 1), others=others))
            if not one_alone(others): print(f"a cut of player {j.get('k', '')} at {j.get('t', 0):.2f} s is refused: " + ('nobody can say who is in it' if others is None else f'a second person is in it ({others} points)'), flush=True); continue
            if 'k' in j: best[j['k']] = max(best.get(j['k'], -1), j['score'] * float(np.prod(list(judged(cv2.imread(j['out'], cv2.IMREAD_UNCHANGED), near, at, [W, H], j.get('whole', (True, True)))[0].values()))))
        except Exception as e: print('no cut of', j['out'], type(e).__name__, str(e)[:300], flush=True)
    return done


def people_of():
    """-> f(file): the poses of all people in a picture, each 17 x (x, y, score). The person detector and the pose model of the job. A box inside another one stays (det.nms drops it): it is the person behind the player."""
    had = []

    def poses(path):
        if not had:          # with the first cut, not before
            import det; from rtmlib import RTMPose
            had[:] = det.Yolox(f'{S}/models/yolox_s.onnx', threads=2), RTMPose(POSE, model_input_size=(192, 256), backend='onnxruntime', device='cpu')
        model, pose = had; img = cv2.imread(path); B = model.raw(img); B = B[B[:, 4] >= 0.3]; keep = []
        for b in B[np.argsort(-B[:, 4])]:
            if all(PT.iou(b, q) < 0.6 for q in keep): keep.append(b)
        if not keep: return []
        kp, sc = pose(img, bboxes=[[float(v) for v in b[:4]] for b in keep]); return np.concatenate([kp, sc[:, :, None]], 2).tolist()
    return poses


def in_cut(bodies, rgba, at, face):
    """portrait_checks.second_person for a cut: how many points of another body are in it, None when nobody can say it. bodies and face: in the picture; at: the cut in it. Pure."""
    a = rgba[..., 3] > 128; h, w = a.shape
    def inside(x, y): x, y = int(x - at[0]), int(y - at[1]); return 0 <= x < w and 0 <= y < h and a[y, x]
    return PC.second_person(bodies, face, inside)


def one_alone(others):
    """Is the player alone in the cut? others: of in_cut. Pure."""
    return others is not None and others < SECOND


def unfade(rgba):
    """versus.py lets the lowest 14% of a cut fade out. The card has its own edge there (the net), so the fade goes, and the rows that are nearly gone go too. Pure."""
    h = rgba.shape[0]; n = int(h * 0.14); fade = np.ones(h, np.float32); fade[h - n:] = np.linspace(1, 0, n) ** 0.7; keep = int(np.count_nonzero(fade >= 0.3)); out = rgba[:keep].copy()
    out[..., 3] = np.clip(np.round(out[..., 3] / fade[:keep, None]), 0, 255).astype(np.uint8); return out


def alone(rgba, face):
    """The cut without the people and things that stand apart from the player: a piece further than a third of a face from the body goes. Pure."""
    a = (rgba[..., 3] > 60).astype(np.uint8); n, lab, st, _ = cv2.connectedComponentsWithStats(a, 8); x, y, w, h = [int(v) for v in face]; q = lab[max(0, y):y + h, max(0, x):x + w]; q = q[q > 0]
    if n <= 2 or not q.size: return rgba
    k = int(np.bincount(q).argmax()); d = max(3, int(0.33 * w)) | 1; near = cv2.dilate((lab == k).astype(np.uint8), np.ones((d, d), np.uint8)); keep = set(np.unique(lab[near > 0])) - {0}; out = rgba.copy(); out[..., 3][(lab > 0) & ~np.isin(lab, list(keep))] = 0; return out


def cut_factors(rgba, face, at, size, whole):
    """How good a cut is, each 0..1. face: in the cut's pixels; at: the cut in its picture; size: the size of that picture; whole: (left, right), True where the edge of the picture is the edge of the film.
    -> (factors, [open on the left, open on the right])"""
    a = rgba[..., 3] > 128; h, w = a.shape; fx, fy, fw, fh = face; cy = fy + fh / 2; rows = np.flatnonzero(a.sum(1) >= 0.7 * fw); low = (rows[-1] + 1 - cy) / fh if len(rows) else 0.0
    n, lab, st, _ = cv2.connectedComponentsWithStats(a.astype(np.uint8), 8); area = np.sort(st[1:, cv2.CC_STAT_AREA])[::-1] if n > 1 else np.array([0]); loose = float(area[1:].sum()) / max(1.0, float(area.sum()))
    y0 = int(max(0, cy - fh)); side = [int(a[y0:, :2].any(1).sum()), int(a[y0:, -2:].any(1).sum())]; opened = [bool(side[i] > 0.12 * fh and whole[i] and (at[0] <= 1 if i == 0 else at[2] >= size[0] - 1)) for i in (0, 1)]
    straight = [bool(side[i] > 0.12 * fh and not opened[i]) for i in (0, 1)]; face_in = a[int(max(0, fy + 0.1 * fh)):int(fy + 0.9 * fh), int(max(0, fx + 0.15 * fw)):int(fx + 0.85 * fw)]
    top = np.flatnonzero(a.any(1)); head = bool(len(top) and top[0] <= 1)
    return {'low': float(min(1.0, max(0.02, low / 2.45)) ** 3), 'one': float(max(0.1, 1 - 6 * loose)), 'arms': 0.25 if any(straight) else 1.0, 'edge': 0.05 if all(opened) else 0.6 if any(opened) else 1.0, 'face_in': float(min(1.0, (face_in.mean() if face_in.size else 0.0) / 0.97)) ** 4, 'head': 0.1 if head else 1.0}, opened


def ball_on(bgra, face):
    """portrait.py's factor for a ball, asked of the player alone: grass in the sun behind the player has the ball's colour. Pure."""
    return PT.ball_factor(PT.ball_in_cut(bgra[..., :3] * (bgra[..., 3:] > 128).astype(np.uint8), face))


def judged(bgra, face, at, size, whole):
    """cut_factors() and the ball: every factor of a cut as it is in its file. -> (factors, open)"""
    F, opened = cut_factors(bgra, face, at, size, whole); F['ball'] = ball_on(bgra, face); return F, opened


def cut_out(M, match, rows, more=''):
    """The cuts of the rows ({"img" (bytes or a file), "face", "at" ...}), in one second process. Each row that has a cut gets "cut" and "cut_why".
    more: a second call: a word in its file names, so that the files of the first stay; a row is also cut wider, and when nothing comes the portraits of before stay. For `mended` every row is cut, also one that cannot be the best."""
    d = f'{M}/portraits'; os.makedirs(d, exist_ok=True); jobs = []
    for i, o in enumerate(rows):
        f = f'{d}/film-{o["k"]}-{i}{more}.png'
        with open(f, 'wb') as fh: fh.write(o['img'].tobytes() if hasattr(o['img'], 'tobytes') else open(o['img'], 'rb').read())
        jobs.append({'i': i, 'k': o['k'], 'img': f, 'face': o['face'], 'whole': [bool(v) for v in o.get('whole', (True, True))], 'out': f'{d}/cut-{o["k"]}-{i}{more}.png', 't': o['t'], 'score': o['score']})
        if more: jobs[-1].update(wides=[*WIDE, WIDER], every=more in ('-again', '-other', '-last'))
    if not jobs: return
    jf = f'{d}/cut-jobs{more}.json'; json.dump(jobs, open(jf, 'w'))
    if os.path.exists(jf + '.done'): os.remove(jf + '.done')      # the answer of an earlier run is of other pictures
    in_time(); r = subprocess.run([sys.executable, '-u', os.path.abspath(__file__), 'cut', match, jf], capture_output=True, text=True, env=dict(os.environ, SEARCH_END=str(END or ''))); in_time(); bad = [l for l in r.stdout.splitlines() if l.startswith('no cut of ')]
    for l in bad: ways_out.say('portrait candidates', 'the other cut-outs', l)      # not `portraits`, where "strict" stops: `main` says that of a player who has no cut at the end
    if r.returncode: ways_out.say(*(('portrait candidates', 'the cut-outs of before') if more else ('portrait candidates', 'the cut-outs that were ready') if os.path.exists(jf + '.done') else ('portraits', 'no cut-out of any player')), f'the program that cuts stopped with {r.returncode}: {r.stderr[-300:]}')
    print((r.stdout + '\n' * bool(r.stdout and not r.stdout.endswith('\n')) + r.stderr[-800:] * bool(r.returncode))[-3000:], flush=True)
    for j in json.load(open(jf + '.done')) if os.path.exists(jf + '.done') else []:
        o = rows[j['i']]; im = cv2.imread(j['out'], cv2.IMREAD_UNCHANGED); x, y, w, h = o['face']; face = [x - j['at'][0], y - j['at'][1], w, h]; F, opened = judged(im, face, j['at'], j['size'], o.get('whole', (True, True)))
        if 'others' in j: F['alone'] = float(one_alone(j['others']))          # 0: a second person is in the cut, so its total is 0 and `best_first` never takes it
        o['cut'] = {'file': f'portraits/{os.path.basename(j["out"])}', 'face': [round(v, 1) for v in face], 'open': opened}; o['cut_why'] = F; o['file'] = f'portraits/{os.path.basename(j["img"])}'; o['total'] = o['score'] * float(np.prod(list(F.values())))


def straight(bgra, face):
    """Where a cut ends in a straight line: the sides of its picture ("left", "right", "top") that its outline runs along for more than EDGE of a face. The bottom is no fault: the net of the card stands there. Pure."""
    a = bgra[..., 3] > 128; n = {'left': a[:, :2].any(1).sum(), 'right': a[:, -2:].any(1).sum(), 'top': a[:2].any(0).sum()}; return [k for k in n if n[k] > EDGE * face[3]]


def best_first(rows, k):
    """The rows of player k that have a cut, the best one first."""
    return sorted((o for o in rows if o['k'] == k and o.get('cut') and o['total'] > 0), key=lambda o: -o['total'])


def face_of(img, f):
    """The pixels of the face box f in img: the mark by which a picture that is read again is known (`read_again`). A copy, so that the picture itself can go."""
    return img[int(max(0, f[1])):int(f[1] + f[3]), int(max(0, f[0])):int(f[0] + f[2])].astype(np.int16)


def read_again(film, info, o, refs, threads):
    """The very picture of the row o, read once more with the window around the face as it is there (`window`), which is not where it was at the moment of step 1. Two guards, for the best picture and for each spare one:
    the pixels of the face are those of before ("mark"), and the face is the player's (`whose`). -> the row with it, or None: ffmpeg gave no picture, or another one, or nobody can check it, or the face is not surely the player's."""
    import film_clips as FC
    in_time()
    W, H = info['w'], info['h']; X, Y = o['at'][:2]; x0, y0, fw, fh = o['face']; whole = [(X + x0) / W, (Y + y0) / H, fw / W, fh / H]; x, y, w, h = window(whole, W, H); t0, n = o['nth']; wrap = shlex.split(os.environ.get('COURT_FF_WRAP', ''))
    r = read_film([*wrap, 'ffmpeg', *measured.ARGS, '-v', 'error', '-nostdin', '-threads', str(threads), '-ss', f'{t0:.3f}', '-t', f'{2 * HALF:.3f}', '-i', film, '-an', '-vf', f"select='eq(n,{n})',crop={w}:{h}:{x}:{y},{plain(FC.TONE.get(info['trc'], 'format=yuv420p'))},scale=flags={FC.NEAREST},format=bgr24", '-fps_mode', 'passthrough', '-frames:v', '1', '-f', 'rawvideo', '-'])
    if len(r.stdout) != w * h * 3: print('portrait search: the picture at', o['t'], 'was not read again:', r.stderr[-200:].decode(errors='replace'), flush=True); return None
    img = np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3); face = [x0 + X - x, y0 + Y - y, fw, fh]
    a, b = o.get('mark'), face_of(img, face)
    if a is None or a.shape != b.shape or np.abs(a - b).mean() > 2: print('portrait search: the picture at', o['t'], 'cannot be checked' if a is None else 'came back as another one', flush=True); return None
    det, rec = PT.models(); f = PT.detect_near(det, img, face[0] + fw / 2, face[1] + fh / 2, fw); e = face_print(rec, img, f) if f is not None else None
    if e is None or whose(e, refs) != o['k']: print('portrait search: the face at', o['t'], f"is not surely the one of player {o['k']} in the picture that was read again", flush=True); return None
    return {**{q: v for q, v in o.items() if q not in ('cut', 'cut_why', 'file', 'total')}, 'img': cv2.imencode('.png', img, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1], 'face': face, 'at': (x, y, w, h), 'whole': (x <= 1, x + w >= W - 1)}


def next_ones(M, match, film, info, rows, spare, refs, threads):
    """The next moments (OTHERS) of each player who was cut out and has no good cut, read again and cut. They go out of `spare`. -> their rows."""
    todo = []
    for k in sorted({o['k'] for o in rows if not o.get('clip')}):
        if not best_first(rows, k): todo += spare.get(k, [])[:OTHERS]; spare[k] = spare.get(k, [])[OTHERS:]
    if not todo: return []
    print('portrait search: no cut-out is good, so the next moments are cut:', {k: sum(o['k'] == k for o in todo) for k in sorted({o['k'] for o in todo})}, flush=True)
    new = [r for o in todo if (r := read_again(film, info, o, refs, threads))]; cut_out(M, match, new, '-next'); return new


def mended(M, match, film, info, rows, spare, refs, threads):
    """No portrait may end in a straight line. rows: all that were cut; spare: {player: the moments that were not}. The choice is made before: only the best cut of a player is looked at, and one that is whole is not touched. The
    one that ends straight is read again around the face (`read_again`) and cut again. When it is still straight, the edge of the film is in the body (or an arm goes further than WIDER): then the player gets the best other moment with a whole
    body, as if that one had not been there: the noise of the film decides how good it is, and it must not change how the others are judged. So first the moments are cut that were not, because that one stood before
    them; then a cut that ends straight too is read again, when it is still better than each whole one: it would have been the best. A cut that was refused (its total is 0) is read again only when nothing is whole. When there is none either, the cut
    stays, and a way out says it. -> {player: the rows, best first}, of the players that changed."""
    side = lambda o: straight(cv2.imread(f"{M}/{o['cut']['file']}", cv2.IMREAD_UNCHANGED), o['cut']['face']); L = {k: q for k in {o['k'] for o in rows} if (q := best_first(rows, k))}; bad = {k: s for k, q in sorted(L.items()) if (s := side(q[0]))}; out = {}
    def once_more(todo, word): new = [r for o in todo if (r := read_again(film, info, o, refs, threads))]; cut_out(M, match, new, word); return [o for o in new if o.get('cut') and o['total'] > 0]
    if not bad: return out
    new = {o['k']: o for o in once_more([L[k][0] for k in bad if not L[k][0].get('clip')], '-again')}
    for k in [k for k in bad if k in new and not side(new[k])]: out[k] = [new[k], *L[k][1:]]; print(f"portrait {k}: the cut-out at {new[k]['t']:.2f} s ended in a straight line ({', '.join(bad.pop(k))}): the window of the film was too small, the same picture was read again", flush=True)
    fit = {k: [o for o in L[k][1:] if not side(o)] for k in bad}
    for word in ('-other', '-last'):          # the moments that were not cut yet and could be better than the cuts that are whole; then the cuts that end straight and are better than these, and, for who has nothing, those that were refused
        todo = []
        for k in bad:
            top = max([f['total'] for f in fit[k]], default=0)
            if word == '-other': q = [o for o in [*(o for o in rows if o['k'] == k and not o.get('cut')), *spare.get(k, [])] if o['score'] > top]
            else: q = [o for o in L[k][1:] if o['total'] > top] + [o for o in rows if o['k'] == k and o.get('cut') and o['total'] <= 0 and not fit[k]]
            todo += [o for o in q if not o.get('clip')][:OTHERS]
        rest = once_more(todo, word) if todo else []
        fit = {k: best_first([*q, *(o for o in rest if not side(o))], k) for k, q in fit.items()}
    for k in bad:
        good = fit[k]; now = new.get(k) or L[k][0]; what = f"player {k} at {L[k][0]['t']:.2f} s: {', '.join(side(now))}"
        if good: out[k] = good; print(f"portrait {k}: the cut-out ends in a straight line also in the picture that was read again, so the edge of the film is in the body, or an arm goes very far ({what}): another moment, {good[0]['t']:.2f} s", flush=True); continue
        if k in new and len(side(now)) < len(bad[k]): out[k] = [now, *L[k][1:]]
        ways_out.say('portrait candidates', 'a cut-out that ends in a straight line', f'{what}; no other moment shows the whole body')
    return out


def clip_shut(path, face):
    """Has the picture that portrait.py took from the clips closed eyes? No picture, or a face that is not found again, is no yes."""
    im = cv2.imread(path)
    if im is None: return False
    x, y, w, h = face; f = PT.detect_near(PT.models()[0], im, x + w / 2, y + h / 2, w); L = PT.looks(im, f) if f is not None else None
    return L is not None and shut(im, f, L['eyes_dark'])[0]


def from_clips(D, folder, ks, none):
    """The pictures that portrait.py took from the clips, as rows for `cut_out`, of the players ks. One with closed eyes is none: why goes to none."""
    rows = []
    for k in ks:
        o = (D.get(k) or [{}])[0]; hi = o.get('hi')
        if not hi: continue
        img = os.path.join(folder, hi['file'])
        if clip_shut(img, hi['face']): print(f'portrait {k}: closed eyes in the clips and no better picture in the film: no portrait', flush=True); none[k] = 'closed eyes in the clips and no better picture in the film'; continue
        rows.append({'k': k, 'img': img, 'face': hi['face'], 't': hi['t'], 'score': o.get('score') or 0.0, 'why': o.get('why') or {}, 'clip': True})
    return rows


def drawn_court(M):
    """Is the court one that the request brought? Then nobody measured an exact one, and that is no fault."""
    try: return json.load(open(f'{M}/court-source.json')).get('source') == 'request'
    except (OSError, ValueError): return False


def film_says(M, proof):
    """An opening without names (PORTRAIT_FILM): `first_proof` goes to that file, and the answer is why the four are not proven, or ''. Then nobody gets a portrait, and the long part of the search is not needed."""
    out = os.environ['PORTRAIT_FILM']
    if proof:
        with open(out + '.tmp', 'w') as fh: json.dump(proof, fh, default=float)
        os.replace(out + '.tmp', out)
    pairs, why = PC.sure_without_names(json.load(open(os.environ['PORTRAIT_PROOF'])), json.load(open(f'{M}/clips.json'))['clips'], proof); return '' if pairs else why


def clip_print(path, face):
    """The numbers of the face on a picture that portrait.py took from the clips, or None: no picture, or a face that is not found again."""
    im = cv2.imread(path)
    if im is None: return None
    x, y, w, h = face; det, rec = PT.models(); f = PT.detect_near(det, im, x + w / 2, y + h / 2, w); return None if f is None else face_print(rec, im, f)


def learned(M, refs):
    """The learned faces (GALLERY, gallery.py) of the players whose name is sure (portrait_checks.with_learned). -> (refs with them, {player: the learned faces in it}, {player: why there is no portrait}). No file, or one that cannot be read: refs as they are."""
    f = os.environ.get('GALLERY'); N = {}
    if not f or not os.path.exists(f): return refs, {}, {}
    try: known = json.load(open(f))['players']; players = json.load(open(f'{M}/request.json'))['matches'][0]['players']; new, add, no, odd = PC.with_learned(refs, known, players, PT.sure_names(M, [str(i) for i in range(len(players))]), N)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e: print(f'portrait search: the learned faces cannot be used: {type(e).__name__}: {e}', flush=True); return refs, {}, {}
    print('portrait search: proven faces of the clips', {k: len(v) for k, v in sorted(refs.items())}, 'with the learned ones', {k: len(new[k]) for k in sorted(add)}, *(['not used:', no] if no else []), flush=True)
    print('portrait search: how like the learned faces are:', PC.numbers_line(N) or 'none', flush=True)
    if len(on := PC.learned_alone(new, add)) > 1: ways_out.say('portrait candidates', f'the learned faces alone for the players {", ".join(on)}', 'no usable face of the clips says who they are: if their learned faces are exchanged, nothing in the film can show it')
    for k in PC.left_out(refs, new, add): print(f'portrait {k}: the one face of the clips is not like the {len(add[k])} learned faces of the player, so it is left out', flush=True)
    for k, w in odd.items(): print(f'portrait {k}: no portrait, {w}', flush=True)
    return new, add, odd


def rallies(M):
    """The span of the match (portrait_checks.match_span) by the point finder, or None."""
    try: return PC.match_span(json.load(open(f'{M}/point-finder.json')).get('points'))
    except (OSError, ValueError, AttributeError, TypeError, KeyError): return None


def main():
    global END
    END = time.time() + float(os.environ['SEARCH_LIMIT']) if os.environ.get('SEARCH_LIMIT') else None; ask, proof = os.environ.get('PORTRAIT_FILM'), None; bare = os.environ.get('PORTRAIT_NAMES') == '0'
    M, match, outf = sys.argv[1:4]; film, facesf = (sys.argv[4:6] + ['', ''])[:2]; a0 = time.time(); D = json.load(open(outf)); threads = int(os.environ.get('SEARCH_THREADS') or 2); looksf = f'{M}/point-looks.json'; got = {}; spare = {}; info = None; none = {}; used = {}; add = {}
    refs = {k: v for k, v in (json.load(open(facesf)) if facesf and os.path.exists(facesf) else {}).items() if v}; clip = refs
    def save():
        with open(outf + '.tmp', 'w') as fh: json.dump(D, fh, default=float)
        os.replace(outf + '.tmp', outf)
    if not bare and film:
        refs, add, none = learned(M, refs); used = add; bad = PC.no_clip_picture(clip, refs, add, none)          # a face that is left out is no portrait either: only the film can give one
        if bad: D.update({k: [{'no': w}] for k, w in bad.items()}); save()          # at once: also a search that breaks off leaves no wrong face. The faces stay in refs: they say who the others are not
    span = rallies(M) if ask else None
    if ask and film and not span: print('portrait search: the job knows no rally of the match, so no picture of the film is taken', flush=True); film = ''; proof = {'span': None, 'players': {}, 'one': []}
    if film and refs and os.path.exists(looksf):
        looks = json.load(open(looksf)); keep = os.environ.get('SEARCH_SEEN')
        if keep and os.path.exists(keep): R = json.load(open(keep)); R, refs, proof = (R['rows'], {k: q for k in dict.fromkeys([*R['refs'], *R.get('learned', ())]) if (q := [*R['refs'].get(k, []), *(add.get(k, []) if k in R.get('learned', ()) else [])])}, R.get('proof')) if isinstance(R, dict) else (R, refs, None)
        else:
            try: on = on_court(looks, json.load(open(f'{M}/court-exact.json')).get('court'))
            except (OSError, ValueError, KeyError, SystemExit) as e: print(f'portrait search: no exact court, so nobody is looked for in the film: {e}', flush=True); on = None; drawn_court(M) or ways_out.say('portrait candidates' if bare else 'portraits', 'the portraits of the clips alone', f'court-exact.json: {type(e).__name__}: {e}')
            R, refs, proof = seen(film, looks, refs, threads, on, PT.sure_names(M, refs), {'span': span} if ask else None, add) if on else ([], refs, None)
            if keep:
                own = without(refs, add)          # the learned faces stay in the gallery: the file says only who had them
                with open(keep, 'w') as fh: json.dump({'rows': R, 'refs': own, 'learned': sorted(k for k in refs if refs[k] != own.get(k)), **({'proof': proof} if proof else {})}, fh, default=float)
        used = {k: v for k, v in add.items() if any(f in refs.get(k, []) for f in v)}          # `again` can have put learned faces aside
        if ask and (no := film_says(M, proof)): print(f'portrait search: stopped after {time.time() - a0:.0f} s, when the film was read: {no}', flush=True); return
        a1 = time.time(); import film_clips as FC; from rtmlib import RTMPose
        info = FC.probe(film); pose = RTMPose(POSE, model_input_size=(192, 256), backend='onnxruntime', device='cpu')
        refs = {k: v if len(v) < MANY else [PC.mean_face(v)] for k, v in refs.items()}          # only the mean of a player's faces is ever asked
        for k in PC.looked_for(refs, none):
            rows = bursts(film, info, to_read([r for r in R if r['k'] == k]), refs, pose, threads)
            for b in rows: b['whole'] = (b['at'][0] <= 1, b['at'][0] + b['at'][2] >= info['w'] - 1)
            rows = scored(rows); got[k] = rows[:CUTS]; spare[k] = [dict(o, img=None) for o in rows[CUTS:]]
        if ask and (one := PC.two_of_one({k: [o['e'] for o in [*got[k], *spare[k]]] for k in got}, ())): proof = proof or {'span': span, 'players': {}, 'one': []}; proof['one'] = sorted({*proof['one'], *one}); print(f'portrait search: stopped, by the pictures in 4K: {film_says(M, proof)}', flush=True); return
        print(f'the film read in {a1 - a0:.0f} s, the best moments in 4K in {time.time() - a1:.0f} s', flush=True)
    elif ask and (no := film_says(M, proof)): print(f'portrait search: nothing of the film is searched: {no}', flush=True); return
    a2 = time.time(); in_time(); folder = os.path.dirname(os.path.abspath(outf))
    allr = [o for v in got.values() for o in v] + from_clips(D, folder, [k for k in D if not got.get(k)], none); cut_out(M, match, allr)
    try:
        if info: allr += next_ones(M, match, film, info, allr, spare, refs, threads)
        last = from_clips(D, folder, [k for k in D if got.get(k) and not best_first(allr, k)], none)          # the film gave moments, and all their cuts are refused: the picture of the clips, with the same checks
        if last: print('portrait search: no cut-out of the film is good, so the picture of the clips is cut:', [o['k'] for o in last], flush=True); cut_out(M, match, last, '-clip'); allr += last
        print(f'{len(allr)} pictures cut out in {time.time() - a2:.0f} s', flush=True); again_ = mended(M, match, film, info, allr, spare, refs, threads)
    except (Exception, OutOfTime) as e:
        if isinstance(e, OutOfTime) and bare: raise          # without names: the plain card. With them the portraits are there, only the second look at them is not
        again_ = {}; ways_out.say('portrait candidates', 'the cut-outs of before', f'the second look at them stopped: {type(e).__name__}: {str(e)[:300]}')          # it takes no portrait away
    best = {k: L for k in {o['k'] for o in allr} if (L := again_.get(k) or best_first(allr, k))}
    for k, w in PC.not_own({k: clip_print(L[0]['img'], L[0]['face']) if L[0].get('clip') and (clip.get(k) or used.get(k)) else L[0].get('e') for k, L in best.items()}, clip, used).items(): print(f'portrait {k}: no portrait, {w}', flush=True); D[k] = [{'no': w}]; none[k] = w; best.pop(k)
    for k, L in best.items():
        o = L[0]
        if o.get('clip'): D[k][0].update(cut=o['cut'], **{'from': 'clips'})
        else: D[k] = [{'f': 'film', 't': q['t'], 'face': q['face'], 'sharp': round(q['L']['sharp'], 1), 'eyes': round(q['eyes'], 3), 'score': round(q['score'], 4), 'total': round(q['total'], 4), 'like': q['like'], 'px': round(q['face'][3]), 'why': {n: round(v, 3) for n, v in {**q['why'], **q['cut_why']}.items()},
                       'hi': {'file': q['file'], 'face': q['face'], 't': q['t']}, 'cut': q['cut'], 'from': 'film'} for q in L]
        print(f"portrait {k}: {'the clips' if o.get('clip') else 'the whole film'} at {o['t']:.2f} s, face {o['face'][3]:.0f} px, score {o['score']:.3f}, with its cut {o['total']:.3f}", flush=True)
    racket = ('portraits', 'a racket in the place of player') if not bare else ('portrait candidates', 'no portrait of player')          # a card without names shows four portraits or nobody
    for k in map(str, range(4)):
        if not (D.get(k) or [{}])[0].get('cut'): ways_out.say(racket[0], f'{racket[1]} {k}', none.get(k) or ('no picture of this player could be cut out' if any(o['k'] == k for o in allr) else 'no picture where this player is sure'))
    save()
    if os.environ.get('SEARCH_SHEET'): sheet(M, [*allr, *(q[0] for q in again_.values() if not any(q[0] is o for o in allr))], os.environ['SEARCH_SHEET'])
    print(f'portrait search in {time.time() - a0:.0f} s', flush=True)


def sheet(M, rows, path):
    """The cut-outs of each player on one row, on a flat colour, with their scores and their three weakest factors. To look at."""
    out = []; ks = sorted({o['k'] for o in rows})
    for k in ks:
        tiles = []
        for o in sorted((o for o in rows if o['k'] == k), key=lambda o: -o.get('total', 0)):
            t = np.full((520, 420, 3), (60, 200, 170), np.uint8)
            if o.get('cut'):
                im = cv2.imread(f"{M}/{o['cut']['file']}", cv2.IMREAD_UNCHANGED).astype(np.float32); f = o['cut']['face']; s = 130 / f[3]; Z = np.float32([[s, 0, 210 - s * (f[0] + f[2] / 2)], [0, s, 150 - s * (f[1] + f[3] / 2)]]); a = im[..., 3:] / 255; q = cv2.warpAffine(np.concatenate([im[..., :3] * a, a], 2), Z, (420, 520), flags=cv2.INTER_AREA); t = (t * (1 - q[..., 3:]) + q[..., :3]).astype(np.uint8)
            cv2.putText(t, f"{o['t']:.1f}s {o['face'][3]:.0f}px {o['score']:.3f}>{o.get('total', 0):.3f}", (6, 22), 0, .62, (0, 0, 0), 2)
            for i, (n, v) in enumerate(sorted({**o['why'], **o.get('cut_why', {})}.items(), key=lambda q: q[1])[:4]): cv2.putText(t, f'{n} {v:.2f}', (6, 430 + 24 * i), 0, .62, (0, 0, 255), 2)
            tiles.append(t)
        out.append(tiles)
    n = max(map(len, out)) if out else 0
    if n: cv2.imwrite(path, np.vstack([np.hstack(t + [np.zeros((520, 420, 3), np.uint8)] * (n - len(t))) for t in out]), [cv2.IMWRITE_JPEG_QUALITY, 88])


if __name__ == '__main__':
    if sys.argv[1] == 'cut':
        END = float(os.environ['SEARCH_END']) if os.environ.get('SEARCH_END') else None
        done = cut_all(sys.argv[2], json.load(open(sys.argv[3])))
        with open(sys.argv[3] + '.done', 'w') as fh: json.dump(done, fh)
    else:
        on_term()
        if os.environ.get('SEARCH_LIMIT'): backstop(float(os.environ['SEARCH_LIMIT']) + 30)
        main()
