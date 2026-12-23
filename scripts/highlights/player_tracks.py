"""Where each of the four players is, and who it is, at every moment of one wide rally clip (one film, one camera).

A rally clip is the wide 4K clip of one rally (3840x2160, H.264, SDR, 29.97 fps). For each output frame (every second
clip frame: 14.985 a second) and each of the four players the tool gives the box in 4K pixels, the feet point, the
court position in metres, a confidence and a state:
  seen     the player is in the picture and named;
  partly   the same, but the edge of the picture cuts the box;
  unsure   a person is there, but the name is not certain (the slot holds the more likely name, `alt` the other);
  out      the player is not in the picture (the last or next sight of this player touches the picture edge);
  gap      the tool lost the player inside the picture (hidden, or not found): no position. A gap is never guessed.

The pictures. The far half is read only as crops of the 4K frame that are not scaled: a 1920x640 window
(FAR_WIN), cut by ffmpeg, given to the detector as four 640x640 tiles at native size. The near half is read from the
full frame scaled to 1920x1080 (half the 4K pixels; the detector gets 640x640 tiles of it at native size and the whole
picture at 1/3); `proof` tests this against 4K crops. Python never holds a 4K frame.

Feet below the picture: a near player close to the camera has the feet under the bottom edge. Then the tool cuts the
camera ray of the knees (KNEE_Z above the floor) or else of the hips (HIP_Z) with that height, and says feet_est=true.
The ray uses the camera of court.json (court_find.Camera).

Names: the colours of the shirt and the shorts (people.colours) against per-end colour prototypes from a gallery
of frames of the same film outside the rallies (named by eye: `gallery`, then `protos`). One pair-to-end choice per
clip; inside one end, tracklets that are there at the same time get different names; a choice with too little
evidence is `unsure`. A tracklet ends when two people of one end overlap or a detection could belong to two tracks,
so a crossing never carries a name over to the other player.

Known limits (what the tool cannot see; a sure name can be wrong in these cases):
  1. A wrong run with fewer than N_MIN colour votes is not split. When one tracklet holds the wrong player for
     0, 1 or 2 voted frames (and any frames without votes behind them), it keeps the name of the whole tracklet.
  2. Exclusion trusts the sure partner. A tracklet named by exclusion is right only if its partner is right: a
     partner that looks like the other player in its colours spreads its error. Exclusion also trusts that the
     tracklet stays one person outside the overlap (it needs an overlap of N_MIN frames and half of its frames).
  3. The colours assume steady light. In a fade in or out, the colours change and the votes go wrong. Run the tool
     on clips without fades, or ignore the fade frames (the wide-v1 clips have a fade of 0.25 s at each end).
  4. feet_est positions (feet below the picture, legs behind the net) come from the camera ray of the knees or
     hips, or from the box bottom; they can be 2.5 to 3.5 m off. A side sliver with no good joints has court null.
  5. The near half is read at 1920x1080. It is not proven equal to 4K: 53 of 54 names equal, median box overlap
     0.94, minimum 0.43, and one small near player at the net found only in the 4K crops (`proof`).

python player_tracks.py gallery --film F.MOV --clips clips.json --dir G        # frames outside the rallies + sheets
python player_tracks.py protos --dir G --labels labels.json --out gallery.json
python player_tracks.py run CLIP.mp4 --clips clips.json --index 0 --gallery gallery.json --out clip-00.json
python player_tracks.py sheet CLIP.mp4 clip-00.json --out sheet-00.jpg
python player_tracks.py proof --clip-list a.mp4,b.mp4 --tracks DIR --gallery gallery.json --out proof.json
python player_tracks.py measure --truth truth-players.json --tracks DIR

The film must have its court in court.json (court_find.py) and players.json beside the clips folder.
"""
import os, sys, json, glob, time, math, argparse, subprocess, resource, tempfile
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if not os.environ.get('HL_HOME'):   # people.py finds its models under HL_HOME/models
    for d in sorted(glob.glob(os.path.expanduser('~/kicksmash-local/*/models/yolox_s.onnx')) + glob.glob(os.path.expanduser('~/kicksmash-local/*/*/models/yolox_s.onnx'))):
        os.environ['HL_HOME'] = os.path.dirname(os.path.dirname(d)); break
from det import nms, detect                      # noqa: E402
from court_find import camera_of                 # noqa: E402
import court_file                                # noqa: E402

FF = '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'  # has zscale (the HDR film); the clips are SDR and need no more
W4, H4 = 3840, 2160
STEP = 2                     # every second clip frame: 14.985 a second (the brief asks for at least 10)
FAR_WIN = (976, 880, 1920, 640)   # x, y, w, h (4K): the far court from net to back glass, with 0.6 m beside the
                                  # side lines at the net and 2.6 m of air above a 1.8 m player at the net
FAR_TILES = (0, 427, 853, 1280)   # four native 640x640 tiles over the window, 213 px overlap (a far player is <150 px wide)
NEAR_TILES = [(0, 440, 640, 640), (640, 440, 640, 640), (1280, 440, 640, 640)]  # in the 1920x1080 picture: the near half
MIN_SCORE = 0.3              # the detector's floor in det.detect, as everywhere in this folder
KP_MEAN = 0.35               # mean pose score of a person (people.py uses 0.4 on 1080p; far players are smaller)
KP_OK = 0.3                  # a keypoint counts above this score (people.colours uses the same)
EDGE = 6                     # px (4K): a box this close to the picture edge is cut by it
KNEE_Z, HIP_Z = 0.48, 0.90   # m above the floor of the knees and hips of a player in the ready stance
NET_Z, NET_UP, NET_DN = 0.90, 10, 24   # m: the top of the net (0.88 mid, 0.92 posts); px (4K) above and below it where a
                             # box that ends there ends on the band (the band is about 12 px high at 10 m, plus box noise)
BACK_Y = 19.0                # m: knees behind this say the player stands at the back glass
FOOT_AT = 0.12               # share of the box height: an ankle this close to the box bottom makes it the feet
HIDE_LOW, HIDE_X = 0.1, 0.3  # a box covers another's bottom when it reaches 10 % of that height lower and overlaps 30 % of its width
TORSO_M, TORSO_TOL = 0.5, 1.5  # m from shoulders to hips of an adult; the factor a seen torso may differ by (pose noise, bending)
X_LIM = (-0.6, 10.6)         # m: the court is 0..10 between glass walls; 0.6 m covers the feet error at the far end
Y_LIM = (-1.0, 21.0)         # m: 0..20 between back glasses; 1 m covers far feet error (10-15 px/m at the back)
VMAX = 7.0                   # m/s: a sprint; the gate of a track grows by this per second of absence
GATE0 = 0.6                  # m: feet noise from one frame to the next
IOU_LINK = 0.3               # boxes overlapping this much in consecutive frames are the same person (a jump moves
                             # the far feet point by metres; the box barely moves)
CROWD_IOU = 0.1              # two people of one end overlap: their tracklets end (no name crosses)
MAX_MISS = 7                 # output frames (0.47 s) a track waits for its person
INTERP = 6                   # output frames (0.4 s): a shorter hole between two sights of one name is filled
INTERP_D = 1.5               # m: ... when the two sights are this close
DROP_SHORT = 3               # output frames: a tracklet this short with no colour vote is noise
N_MIN, V_MIN, L_MIN = 3, 0.8, 1.0   # naming: votes needed, share of votes for the name, mean log-likelihood ratio
PAIR_MIN = 0.5               # mean log-likelihood ratio per vote for the pair-to-end choice of a clip
SIG_FLOOR = 0.02             # Lab/255: the smallest spread of a colour prototype
COLOURS = {1: (60, 60, 230), 2: (220, 60, 220), 3: (0, 160, 255), 4: (230, 220, 40)}   # BGR, fixed per player
PAIRS = ((1, 2), (3, 4))


# ---------- geometry ----------

class Court:
    """court.json of court_find.py: H (court metres -> pixels of size) and the camera. at(t): the court of one film
    time, for a file with a drift track; a file without one is one court for the whole film."""
    def __init__(self, src):
        d = court_file.load_court(src); self.doc = d; self.accuracy = court_file.accuracy(d); self._at = {}
        self.Hm = np.array(d['H'], float); self.Hi = np.linalg.inv(self.Hm)
        c = d['camera']; size = tuple(c.get('size', (1920, 1080)))
        self.cam = camera_of(dict(c, size=size))
        self.k = W4 / size[0]
        xs = np.linspace(-2, 12, 29); self._net = self.to_px(np.c_[xs, np.full(29, 10.0)], NET_Z)

    def at(self, t):
        """The court of film time t (None: the phone moved there, so no place on the court is known)."""
        if not self.doc.get('drift'): return self
        t = round(float(t), 1)          # a phone creeps under 0.01 px in 0.1 s
        if t not in self._at:
            try: self._at[t] = Court(court_file.load_court(self.doc, t))
            except court_file.NoCamera: self._at[t] = None
        return self._at[t]

    def net_y(self, x):
        """4K row of the top of the net at picture column x."""
        return float(np.interp(x, self._net[:, 0], self._net[:, 1]))

    def floor(self, uv):
        """4K pixels -> court metres on the floor."""
        p = np.asarray(uv, float).reshape(1, -1, 2) / self.k
        return cv2.perspectiveTransform(p, self.Hi).reshape(-1, 2)

    def to_px(self, xy, z=0.0):
        P = np.c_[np.asarray(xy, float).reshape(-1, 2), np.full(len(np.asarray(xy).reshape(-1, 2)), z)]
        return self.cam.project(P) * self.k

    def at_height(self, uv, z):
        """4K pixel -> court (X, Y) where the camera ray through it meets the height z; None if it never does."""
        c = self.cam; m = np.asarray(uv, float) / self.k
        n = (m - c.c) / c.f
        for _ in range(3):   # undo the barrel term
            r2 = (n ** 2).sum(); den = 1 + c.k1 * r2 + c.k2 * r2 * r2
            if not np.isfinite(den) or abs(den) < 1e-6: return None
            n = ((m - c.c) / c.f) / den
        d = c.R.T @ np.array([n[0], n[1], 1.0])
        if not np.isfinite(d).all() or abs(d[2]) < 1e-9: return None
        s = (z - c.C[2]) / d[2]
        if s <= 0: return None
        xy = (c.C + s * d)[:2]
        return xy if np.isfinite(xy).all() else None


def cut(b):
    return bool(b[0] <= EDGE or b[1] <= EDGE or b[2] >= W4 - EDGE or b[3] >= H4 - EDGE)


def in_court(xy):
    return xy is not None and X_LIM[0] <= xy[0] <= X_LIM[1] and Y_LIM[0] <= xy[1] <= Y_LIM[1]


def place(b, kp, court, hidden=False):
    """Box and keypoints in 4K pixels -> (feet pixel, court XY, estimated?). The feet are the box bottom under the
    ankles; under the picture edge they come from the knees or hips (see KNEE_Z). (None, None, True) if neither.
    The white band of the net hides the legs of a far player between net and back glass: a far box that ends on the
    band ends there, not at the feet. The band is also where the feet of a player at the back glass are (the camera,
    the band and the foot of the back glass are on one line), so the knees decide: in front of BACK_Y they give the
    place, behind it the box bottom does, and that place is marked estimated (the band hides the feet).
    The bottom of a box is the feet only if it is a body's bottom: when a nearer person covers it (hidden), or the
    side edge of the picture cuts the box and no ankle is at its bottom (an arm and a racket), the knees or hips
    give the place, or nothing does. At a side edge they give it only when the torso has the length that a body at
    that place would have (TORSO_M, TORSO_TOL): a head, a shoulder and an arm make up joints of their own."""
    s = kp[:, 2]; h = b[3] - b[1]
    side = b[0] <= EDGE or b[2] >= W4 - EDGE
    ank = [i for i in (15, 16) if s[i] > KP_OK and kp[i, 1] > b[3] - FOOT_AT * h]

    def joints(limit, check_torso=False):
        for idx, z in (([13, 14], KNEE_Z), ([11, 12], HIP_Z)):
            if min(s[idx]) > KP_OK and kp[idx, 1].max() < limit:
                xy = court.at_height(kp[idx, :2].mean(0), z)
                if xy is None: continue
                if check_torso and not torso_ok(kp, xy, court): return None, None, True
                return court.to_px(xy)[0], xy, True
        return None, None, True

    if hidden: return joints(b[3] - 4, side)
    if b[3] < H4 - EDGE and -NET_UP <= b[3] - court.net_y((b[0] + b[2]) / 2) <= NET_DN:
        for idx, z in (([13, 14], KNEE_Z), ([11, 12], HIP_Z)):
            if min(s[idx]) > KP_OK and kp[idx, 1].max() < b[3] - 4:
                xy = court.at_height(kp[idx, :2].mean(0), z)
                if xy is not None and 10 < xy[1] < BACK_Y: return court.to_px(xy)[0], xy, True
                break
        # the box ends on the band: an ankle there may be the pose model's guess, no ankle can show under the band,
        # so the feet are not seen. The box bottom gives the place, marked estimated.
        x = kp[[15, 16], 0].mean() if min(s[15], s[16]) > KP_OK else (b[0] + b[2]) / 2
        uv = np.array([x, b[3]]); return uv, court.floor(uv)[0], True
    if b[3] < H4 - EDGE:
        if side and not ank: return joints(b[3] - 4, True)
        x = kp[[15, 16], 0].mean() if min(s[15], s[16]) > KP_OK else (b[0] + b[2]) / 2
        uv = np.array([x, b[3]]); return uv, court.floor(uv)[0], False
    return joints(H4 - EDGE, side)


def torso_ok(kp, xy, court):
    """Do the shoulders and hips span what a torso of TORSO_M metres spans at court place xy (within TORSO_TOL)?"""
    s = kp[:, 2]
    if min(s[[5, 6, 11, 12]]) <= KP_OK: return False
    px = float(np.linalg.norm(kp[[11, 12], :2].mean(0) - kp[[5, 6], :2].mean(0)))
    dist = float(np.linalg.norm(np.r_[xy, HIP_Z + TORSO_M / 2] - court.cam.C))
    want = court.cam.f * court.k * TORSO_M / max(dist, 0.3)
    return want / TORSO_TOL <= px <= want * TORSO_TOL


def hidden_by(b, others):
    """Is the bottom of box b covered by a nearer person (a box that reaches lower and overlaps its bottom)?"""
    for o in others:
        if o[3] > b[3] + HIDE_LOW * (b[3] - b[1]) and o[1] < b[3] and min(b[2], o[2]) - max(b[0], o[0]) > HIDE_X * (b[2] - b[0]):
            return True
    return False


def iou(a, b):
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = iw * ih; u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


# ---------- pictures ----------

def read(path, vf, size, ff='ffmpeg', pre=()):
    """Frames of a video after the ffmpeg filter vf, as BGR arrays of size (w, h). One ffmpeg; frames are not
    duplicated or dropped to keep a rate (passthrough)."""
    cmd = [ff, '-v', 'error', '-nostdin', *pre, '-i', path, '-map', '0:v:0', '-vf', vf, '-fps_mode', 'passthrough',
           '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE); n = size[0] * size[1] * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n: break
            yield np.frombuffer(buf, np.uint8).reshape(size[1], size[0], 3)
    finally:
        if p.poll() is None: p.terminate()   # the caller left early: no decoding of the rest
        p.stdout.close(); p.wait()


def pick(ns):
    return "select='" + '+'.join(f'eq(n\\,{n})' for n in ns) + "'"


def every(step):
    return f"select='not(mod(n\\,{step}))'"


def tiles(model, img, xs, min_score=MIN_SCORE, cut_too=False):
    """Native 640-wide tiles of one picture (no whole-picture pass, nothing scaled). A box cut by an inner tile edge
    is dropped (the next tile holds it whole). cut_too: also return the boxes so dropped (a near person wider than
    the overlap of two tiles is cut in every tile; it still hides what is behind it)."""
    W = img.shape[1]; out = []; gone = []
    for x in xs:
        d = model.raw(img[:, x:x + 640])
        d = d[d[:, 4] >= min_score].copy()
        if not len(d): continue
        d[:, [0, 2]] += x
        inner = ((x > 0) & (d[:, 0] < x + 4)) | ((x + 640 < W) & (d[:, 2] > x + 636))
        out.append(d[~inner]); gone.append(d[inner])
    kept = nms(np.concatenate(out)) if out else np.zeros((0, 5))
    if not cut_too: return kept
    return kept, (np.concatenate(gone) if gone else np.zeros((0, 5)))


class Eyes:
    """The detector and the pose model of people.py."""
    def __init__(self):
        from people import Finder, colours
        self.f = Finder(); self.colours = colours

    def people(self, img, boxes, off, scale, hidden=None):
        """Poses and colours of boxes in img; returns 4K boxes and keypoints (img pixel * scale + off)."""
        if not len(boxes): return []
        kps = self.f.poses(img, boxes); out = []
        for n, (b, kp) in enumerate(zip(boxes, kps)):
            if kp[:, 2].mean() < KP_MEAN: continue
            col, ok = self.colours(img, kp, b)
            b4 = np.r_[b[:4] * scale + [off[0], off[1], off[0], off[1]], b[4]]
            k4 = kp.copy(); k4[:, :2] = kp[:, :2] * scale + off
            out.append((b4, k4, col, ok, bool(hidden[n]) if hidden is not None else False))
        return out

    def near(self, img, court):
        """img: the full frame at 1920x1080 -> people of the near end."""
        d = detect(self.f.det, img, NEAR_TILES, MIN_SCORE)
        keep, hid = [], []
        for i, b in enumerate(d):
            b4 = b[:4] * 2; h = hidden_by(b, [o for j, o in enumerate(d) if j != i])
            if b4[3] < H4 - EDGE and not h:
                xy = court.floor([(b4[0] + b4[2]) / 2, b4[3]])[0]
                if not (in_court(xy) and xy[1] < 10.5): continue
            keep.append(b); hid.append(h)
        return [r for r in (record(*p, court, 'near') for p in self.people(img, np.array(keep), (0, 0), 2.0, hid)) if r and r['end'] == 'near']

    def far(self, crop, court):
        """crop: the native 4K window FAR_WIN -> people of the far end."""
        d, gone = tiles(self.f.det, crop, FAR_TILES, cut_too=True)
        x0, y0 = FAR_WIN[:2]; keep, hid = [], []
        for i, b in enumerate(d):
            h = hidden_by(b, [o for j, o in enumerate(d) if j != i] + [o for o in gone if iou(o, b) < 0.5])
            xy = court.floor([(b[0] + b[2]) / 2 + x0, b[3] + y0])[0]
            if h or (in_court(xy) and xy[1] >= 9.5): keep.append(b); hid.append(h)
        out = []
        for p in self.people(crop, np.array(keep), (x0, y0), 1.0, hid):
            r = record(*p, court)
            if r and r['end'] == 'far':
                lb = p[0][:4] - [x0, y0, x0, y0]   # cut by the window: not wholly read
                r['cut'] = r['cut'] or bool(lb[0] <= 4 or lb[1] <= 4 or lb[2] >= FAR_WIN[2] - 4 or lb[3] >= FAR_WIN[3] - 4)
                out.append(r)
        return out


def record(b4, k4, col, ok, hidden, court, end_hint=None):
    """One person as stored. A sliver cut by a side edge of the picture whose joints give no believable place keeps
    its box, without a court place (xy None), in the end of the pass that found it (end_hint)."""
    uv, xy, est = place(b4, k4, court, hidden)
    if xy is None:
        if not (end_hint and (b4[0] <= EDGE or b4[2] >= W4 - EDGE)): return None
        end = end_hint
    elif not in_court(xy): return None
    else: end = 'near' if xy[1] < 10 else 'far'
    return {'box': [round(float(v), 1) for v in b4[:4]], 'score': round(float(b4[4]), 3),
            'feet': None if uv is None else [round(float(v), 1) for v in uv], 'xy': None if xy is None else [round(float(v), 3) for v in xy],
            'est': est, 'end': end, 'cut': cut(b4), 'hidden': hidden, 'col': [round(float(v), 4) for v in col],
            'ok': [int(v) for v in ok], 'kp': round(float(k4[:, 2].mean()), 3),
            'kps': [[round(float(v), 2) for v in q] for q in k4]}


def again(d, court):
    """A stored detection placed again (the same box and keypoints, the place rules of this version)."""
    k4 = np.array(d['kps']); b = np.array(d['box'])
    return record(np.r_[b, d['score']], k4, d['col'], d['ok'], d.get('hidden', False), court, d['end'])


# ---------- names ----------

def feat(col):
    """people.weigh: the shirt and shorts Lab with the colour axes stretched."""
    from people import weigh
    return weigh(np.asarray(col, np.float32))


def loglik(det, proto):
    """Log-likelihood of a detection's shirt (and shorts, if read) under one prototype; None without a shirt, with a
    prototype spread that is not positive, or with a result that is not a finite number."""
    if not det['ok'][0]: return None
    f = feat(det['col']); dims = list(range(6)) if det['ok'][1] else [0, 1, 2]
    mu = np.asarray(proto['mu'], float)[dims]; sg = np.asarray(proto['sd'], float)[dims]
    if not (np.isfinite(sg).all() and (sg > 0).all()): return None
    z2 = np.minimum(((f[dims] - mu) / sg) ** 2, 16.0)
    v = float(-0.5 * z2.sum() - np.log(sg).sum())
    return v if math.isfinite(v) and np.isfinite(f[dims]).all() else None


def lls(det, protos):
    """-> {player: log-likelihood} with the prototypes of the detection's end, or {}."""
    out = {}
    for p in (1, 2, 3, 4):
        v = loglik(det, protos[det['end']][str(p)])
        if v is None: return {}
        out[p] = v
    return out


def clipv(v, c=6.0):
    """A vote clipped to +-c; None (no vote) for a value that is not a finite number."""
    if v is None or not math.isfinite(v): return None
    return max(-c, min(c, v))


def vote(d, pair, protos):
    """Clipped log-likelihood ratio of pair[0] against pair[1] for one detection; None without one."""
    L = lls(d, protos)
    return clipv(L[pair[0]] - L[pair[1]]) if L else None


def pairs_of(players):
    """The two pairs from the `team` of each player of players.json."""
    teams = {}
    for p in players['players']: teams.setdefault(p['team'], []).append(int(p['n']))
    pr = tuple(sorted(tuple(sorted(v)) for v in teams.values()))
    if len(pr) != 2 or any(len(x) != 2 for x in pr): sys.exit('players file: two teams of two players are needed')
    return pr


def choose_pair(dets, protos, pairs=PAIRS):
    """dets: all detections of a clip. -> (near pair, far pair, mean LLR per vote, votes). The pair that fits the
    colours better at each end; LLR per detection is clipped at 6 so a few odd frames do not decide.
    m >= 0 means pairs[1] is at the near end."""
    s = 0.0; n = 0
    for d in dets:
        L = lls(d, protos)
        if not L: continue
        a = max(L[p] for p in pairs[1 if d['end'] == 'near' else 0])
        b = max(L[p] for p in pairs[0 if d['end'] == 'near' else 1])
        v = clipv(a - b)
        if v is None: continue
        s += v; n += 1
    m = s / n if n else 0.0
    near = pairs[1] if m >= 0 else pairs[0]
    return near, pairs[0] if near == pairs[1] else pairs[1], m, n


# ---------- tracks ----------

def link(frames, dt):
    """frames: per output frame, the detections of one end. -> tracklets: lists of (frame, detection index).
    Conservative: a detection that two tracks could take, a track that two detections could continue, and people
    who overlap all end their tracklets. A detection inside an overlap is a tracklet of one frame and ends at once."""
    from scipy.optimize import linear_sum_assignment
    active, done = [], []
    for k, dets in enumerate(frames):
        still = []
        for t in active: (still if k - t[-1][0] <= MAX_MISS else done).append(t)
        active = still
        crowd = _crowd_at(frames, k)
        ok = np.zeros((len(active), len(dets)), bool); cost = np.full((len(active), len(dets)), 1e6)
        for a, t in enumerate(active):
            lk, li = t[-1]; last = frames[lk][li]; g = GATE0 + VMAX * dt * (k - lk)
            for i, d in enumerate(dets):
                dist = math.dist(last['xy'], d['xy']) if last['xy'] is not None and d['xy'] is not None else math.inf
                if dist <= g or iou(last['box'], d['box']) >= IOU_LINK:
                    ok[a, i] = True; cost[a, i] = min(dist, 1e5)
        amb_t = {a for a in range(len(active)) if ok[a].sum() > 1}
        amb_d = {i for i in range(len(dets)) if ok[:, i].sum() > 1}
        taken = set(); keep = []
        if len(active) and len(dets):
            r, c = linear_sum_assignment(cost)
            for a, i in zip(r, c):
                if not ok[a, i] or a in amb_t or i in amb_d or i in crowd: continue
                active[a].append((k, i)); taken.add(i); keep.append(a)
        ended = [a for a in range(len(active)) if a not in keep and (a in amb_t or any(ok[a, i] and (i in amb_d or i in crowd) for i in range(len(dets))))]
        for a in sorted(ended, reverse=True): done.append(active.pop(a))
        for i in range(len(dets)):
            if i in taken: continue
            (done if i in crowd else active).append([(k, i)])
    return done + active


def _crowd_at(frames, k):
    d = frames[k]
    return {i for i in range(len(d)) for j in range(len(d)) if i != j and iou(d[i]['box'], d[j]['box']) > CROWD_IOU}


def strong(v):
    """Votes (one sign = one name) that name a player by themselves: enough, the same way, and clear."""
    v = np.asarray(v, float)
    if len(v) < N_MIN: return False
    m = v.mean(); share = float(np.mean(np.sign(v) == np.sign(m)))
    return share >= V_MIN and abs(m) >= L_MIN


class Piece(list):
    """A tracklet (list of (output frame, detection)) made by split_flips from one unbroken tracklet.
    frag  not the longest voted piece of that tracklet: sure only on strong own votes (2 N_MIN votes, V_MIN, 2 L_MIN),
          never by exclusion;
    why   'split' (cut where the votes change sides), 'inner' (a run of votes for the other name cut out of the middle),
          'unvoted' (frames without votes at a cut: a piece of their own, never sure), 'hold' (see hold);
    hold  a run of votes for the other name is in it, but no clean cut was found: the whole tracklet is unsure;
    src   the number of the tracklet it came from."""
    frag = False; why = None; hold = False; src = None


def _piece(t, why=None, hold=False):
    p = Piece(t); p.why = why; p.hold = hold
    return p


def split_flips(tracks, frames, pair, protos):
    """Two people linked as one: a tracklet whose colour votes change sides is cut where they change.
    (1) One cut: a run of at least N_MIN votes at its start for one name, the rest for the other; both runs strong.
    (2) Else a run of at least N_MIN votes inside it that is strong for the other name than the whole tracklet:
        it is cut out if the rest is strong for the name of the whole tracklet (a clean cut); else the whole
        tracklet is held unsure.
    Frames without votes between the two sides of a cut become a piece of their own. -> the tracklets, where the
    pieces of a cut or held tracklet are Piece (see there); tracklets that are not cut stay as they are."""
    out = []
    for n, t in enumerate(tracks):
        ps = _split(list(t), frames, pair, protos)
        if len(ps) == 1 and not getattr(ps[0], 'hold', False): out.append(t); continue
        voted = [i for i, p in enumerate(ps) if getattr(p, 'why', None) != 'unvoted']
        long_ = max(voted, key=lambda i: len(ps[i]))
        for i, p in enumerate(ps):
            q = p if isinstance(p, Piece) else _piece(p, 'split')
            q.src = n; q.frag = i != long_
            out.append(q)
    return out


def _split(t, frames, pair, protos):
    vs = [(n, v) for n, (k, j) in enumerate(t) for v in [vote(frames[k][j], pair, protos)] if v is not None]
    if len(vs) <= N_MIN: return [t]
    v = np.array([x for _, x in vs]); pos = [n for n, _ in vs]; best = None
    for s in range(N_MIN, len(v) - N_MIN + 1):                      # (1) one cut
        a, b = v[:s], v[s:]
        if np.sign(a.mean()) != np.sign(b.mean()) and strong(a) and strong(b):
            sc = abs(a.sum()) + abs(b.sum())
            if best is None or sc > best[0]: best = (sc, s)
    if best is not None:
        lo, hi = pos[best[1] - 1], pos[best[1]]
        mid = [_piece(t[lo + 1:hi], 'unvoted')] if hi > lo + 1 else []
        return _split(t[:lo + 1], frames, pair, protos) + mid + _split(t[hi:], frames, pair, protos)
    sg = np.sign(v.sum())                                            # (2) a run inside for the other name
    if sg == 0: return [t]
    cs = np.concatenate([[0.0], np.cumsum(v)]); co = np.concatenate([[0], np.cumsum(v * sg < 0)])
    run = None
    for i in range(len(v) - N_MIN + 1):
        for j in range(i + N_MIN, len(v) + 1):
            m = (cs[j] - cs[i]) / (j - i)
            if m * sg < 0 and abs(m) >= L_MIN and (co[j] - co[i]) / (j - i) >= V_MIN:
                if run is None or abs(cs[j] - cs[i]) > run[0]: run = (abs(cs[j] - cs[i]), i, j)
    if run is None: return [t]
    _, i, j = run; rest = np.concatenate([v[:i], v[j:]])
    if i == 0 or j == len(v) or not (strong(rest) and np.sign(rest.mean()) == sg):
        return [_piece(t, 'hold', hold=True)]                         # no clean cut: all of it unsure
    a0, a1, b0, b1 = pos[i - 1], pos[i], pos[j - 1], pos[j]
    out = _split(t[:a0 + 1], frames, pair, protos)
    if a1 > a0 + 1: out.append(_piece(t[a0 + 1:a1], 'unvoted'))
    out.append(_piece(t[a1:b0 + 1], 'inner'))
    if b1 > b0 + 1: out.append(_piece(t[b0 + 1:b1], 'unvoted'))
    return out + _split(t[b1:], frames, pair, protos)


def thin(tracks, frames, nmax=2):
    """At most nmax people of one end at once: where more tracklets overlap, the one with the fewest frames is
    dropped (a third person at one end is a wrong detection). Also drops short tracklets with no colour vote."""
    tracks = [t for t in tracks if len(t) >= DROP_SHORT or any(frames[k][i]['ok'][0] for k, i in t)]
    tracks.sort(key=len, reverse=True); kept = []
    for t in tracks:
        a, b = t[0][0], t[-1][0]
        cnt = np.zeros(b - a + 1, int)
        for u in kept:
            lo, hi = max(a, u[0][0]), min(b, u[-1][0])
            if lo <= hi: cnt[lo - a:hi - a + 1] += 1
        if cnt.max(initial=0) < nmax: kept.append(t)
    return kept


def colour2(tracks):
    """Tracklets that are there at the same time get different names: 2-colour the overlap graph. -> (side per
    tracklet 0/1, component per tracklet)."""
    n = len(tracks); span = [(t[0][0], t[-1][0]) for t in tracks]
    adj = [[j for j in range(n) if j != i and span[i][0] <= span[j][1] and span[j][0] <= span[i][1]] for i in range(n)]
    side = [-1] * n; comp = [-1] * n; c = 0
    for s in range(n):
        if side[s] >= 0: continue
        side[s] = 0; comp[s] = c; st = [s]
        while st:
            i = st.pop()
            for j in adj[i]:
                if side[j] < 0: side[j] = 1 - side[i]; comp[j] = c; st.append(j)
        c += 1
    return side, comp


def name_end(tracks, frames, pair, protos):
    """-> per tracklet (player, sure?, confidence, the other player, details).
    The component of overlapping tracklets chooses which side is which name from all its votes. A tracklet is sure
    only on its own evidence: its own votes are enough (N_MIN), the same way (V_MIN) and clear (L_MIN); or it is
    named by exclusion. Exclusion: a partner that is sure on its own votes is there at the same time on at least
    N_MIN frames and on at least half of the tracklet's own frames, and the tracklet has no contradicting votes
    (no votes, or a share of at least V_MIN for its name and a mean of at least 0). Never sure when its own votes are
    for the partner. A piece of a split tracklet (Piece.frag) is sure only on strong own votes: at least 2 N_MIN,
    share V_MIN, mean 2 L_MIN; never by exclusion. A held tracklet (Piece.hold) is never sure.
    details['lost'] tells why a tracklet that the v4 rule called sure is now unsure: 'fragment' (R2-B1),
    'contradicting' (R2-B2), 'overlap' (too short an overlap with the sure partner), 'hold' (no clean cut)."""
    side, comp = colour2(tracks); A, B = pair; res = [None] * len(tracks)
    span = [(t[0][0], t[-1][0]) for t in tracks]; ks = [{k for k, _ in t} for t in tracks]
    own = [[v for k, j in t for v in [vote(frames[k][j], pair, protos)] if v is not None] for t in tracks]
    for c in set(comp):
        idx = [i for i in range(len(tracks)) if comp[i] == c]
        votes = [v * (1 if side[i] == 0 else -1) for i in idx for v in own[i]]   # > 0: side 0 is A
        tot = sum(votes); n = len(votes); share = (sum(v > 0 for v in votes) / n) if n else 0.5
        s0 = A if tot >= 0 else B
        conf = share if tot >= 0 else 1 - share
        comp_sure = n >= N_MIN and conf >= V_MIN and abs(tot) / max(n, 1) >= L_MIN
        info = {}
        for i in idx:
            p = s0 if side[i] == 0 else (B if s0 == A else A)
            vi = [v if p == A else -v for v in own[i]]          # > 0: for this tracklet's name
            ni = len(vi); mi = sum(vi) / ni if ni else 0.0
            sh = sum(x > 0 for x in vi) / ni if ni else None
            frag = getattr(tracks[i], 'frag', False); hold = getattr(tracks[i], 'hold', False)
            own_v4 = comp_sure and strong(vi) and mi > 0                     # the rule of v4, to tell what changed
            own_now = (comp_sure and ni >= 2 * N_MIN and sh >= V_MIN and mi >= 2 * L_MIN) if frag else own_v4
            info[i] = {'p': p, 'n': ni, 'share': None if sh is None else round(sh, 3), 'mean': round(mi, 3),
                       'contra': ni > 0 and mi < 0, 'own_v4': own_v4, 'own': own_now and not hold, 'frag': frag, 'hold': hold,
                       'clean': ni == 0 or (sh >= V_MIN and mi >= 0)}
        for i in idx:
            f = info[i]; n_i = len(tracks[i])
            partners = [j for j in idx if side[j] != side[i] and span[i][0] <= span[j][1] and span[j][0] <= span[i][1]]
            excl_v4 = comp_sure and not f['contra'] and n_i >= N_MIN and any(info[j]['own_v4'] for j in partners)
            wide = [j for j in partners if info[j]['own'] and len(ks[i] & ks[j]) >= N_MIN and 2 * len(ks[i] & ks[j]) >= n_i]
            excl = comp_sure and n_i >= N_MIN and f['clean'] and not f['frag'] and not f['hold'] and bool(wide)
            sure = (f['own'] or excl) and not f['contra'] and not f['hold']
            lost = None
            if not sure and (f['own_v4'] or excl_v4):
                if f['hold']: lost = 'hold'
                elif f['frag']: lost = 'fragment'
                elif not f['clean']: lost = 'contradicting'
                elif excl_v4 and not any(info[j]['own'] and len(ks[i] & ks[j]) >= N_MIN and 2 * len(ks[i] & ks[j]) >= n_i for j in partners) \
                        and any(info[j]['own'] for j in partners): lost = 'overlap'
                else: lost = 'partner'          # its only sure partner is a fragment that is no longer sure
            cf = f['share'] if f['n'] else conf
            res[i] = (f['p'], sure, round(cf, 3), B if f['p'] == A else A,
                      {'by': 'own' if f['own'] else ('exclusion' if excl else None), 'own_votes': f['n'], 'own_share': f['share'],
                       'own_mean': f['mean'], 'component_sure': comp_sure, 'piece': getattr(tracks[i], 'why', None),
                       'fragment': f['frag'], 'from_track': getattr(tracks[i], 'src', None), 'lost': lost})
    return res


def smooth(xs):
    """3-frame median of court positions inside a tracklet (one odd feet point is not a step); a missing place
    (None) stays missing and is not used."""
    out = [None if x is None else np.asarray(x, float) for x in xs]
    for i in range(1, len(xs) - 1):
        w = xs[i - 1:i + 2]
        if all(x is not None for x in w): out[i] = np.median(np.asarray(w, float), 0)
    return out


def assemble(n_out, ends, pairs):
    """ends: {end: (frames, tracks, names)} -> per output frame {player: entry}. Named tracklets fill their slot;
    an unsure tracklet takes the free slot of its more likely name (else the other); a sure tracklet whose slot is
    taken is written `unsure` (with `alt`), never under the other name as sure. Holes between two `seen` sights
    are filled when short (not where a real entry of another slot covers the box the fill would draw: that
    person is there under another name, perhaps unsure), else `out` (the sight next to it touches the picture edge, or a near player never seen)
    or `gap`."""
    slots = {p: [None] * n_out for p in (1, 2, 3, 4)}
    for end, (frames, tracks, names) in ends.items():
        order = sorted(range(len(tracks)), key=lambda i: (not names[i][1], -len(tracks[i])))
        for i in order:
            p, sure, conf, alt = names[i][:4]; t = tracks[i]
            xy = smooth([frames[k][j]['xy'] for k, j in t])
            for (k, j), q in zip(t, xy):
                d = frames[k][j]
                slot = p if slots[p][k] is None else (alt if slots[alt][k] is None else None)
                if slot is None: continue
                named = sure and slot == p
                e = {'state': ('partly' if d['cut'] else 'seen') if named else 'unsure', 'box': d['box'], 'feet': d['feet'],
                     'feet_est': d['est'], 'court': None if q is None else [round(float(q[0]), 3), round(float(q[1]), 3)],
                     'conf': round(d['score'] * conf, 3), 'track': f'{end}{i}'}
                if not named: e['alt'] = alt if slot == p else p
                slots[slot][k] = e
    for p in (1, 2, 3, 4):
        s = slots[p]; near = p in pairs['near']; seen = [k for k in range(n_out) if s[k]]
        if not seen:
            for k in range(n_out): s[k] = {'state': 'out' if near else 'gap'}
            continue
        k = 0
        while k < n_out:
            if s[k]: k += 1; continue
            a = k - 1; b = k
            while b < n_out and not s[b]: b += 1
            pa = s[a] if a >= 0 else None; pb = s[b] if b < n_out else None
            def taken(m):   # a real entry of another slot (often an unsure piece) covers the box that the fill would draw
                w = (m - a) / (b - a); bx = [u + w * (v - u) for u, v in zip(pa['box'], pb['box'])]
                return any(q != p and slots[q][m] and slots[q][m].get('box') and not slots[q][m].get('interp')
                           and iou(bx, slots[q][m]['box']) > 0.3 for q in (1, 2, 3, 4))
            if pa and pb and b - a - 1 <= INTERP and pa['state'] == pb['state'] == 'seen' and pa.get('track', '')[:1] == pb.get('track', '')[:1] \
                    and pa['court'] is not None and pb['court'] is not None and math.dist(pa['court'], pb['court']) <= INTERP_D \
                    and not any(taken(m) for m in range(a + 1, b)):
                for m in range(a + 1, b):
                    w = (m - a) / (b - a)
                    s[m] = {'state': 'seen', 'box': [round(u + w * (v - u), 1) for u, v in zip(pa['box'], pb['box'])],
                            'feet': [round(u + w * (v - u), 1) for u, v in zip(pa['feet'], pb['feet'])],
                            'feet_est': pa['feet_est'] or pb['feet_est'],
                            'court': [round(u + w * (v - u), 3) for u, v in zip(pa['court'], pb['court'])],
                            'conf': round(0.5 * min(pa['conf'], pb['conf']), 3), 'interp': True}
            else:
                edge = any(x and x.get('box') and cut(x['box']) and not x.get('interp') for x in (pa, pb))
                st = 'out' if edge else 'gap'
                for m in range(a + 1, b): s[m] = {'state': st}
            k = b
    return slots


def jumps(slots, fps, lim=2.5, win=0.2, states=('seen', 'partly')):
    """Steps of more than lim metres within win seconds between measured positions of one player (by default
    between named positions; an unsure slot is not a claim of who it is).
    -> (player, frame before, frame after, metres, feet_est before, feet_est after)."""
    out = []; w = int(round(win * fps))
    for p, s in slots.items():
        pts = [(k, e['court'], e.get('feet_est')) for k, e in enumerate(s) if e.get('court') and e['state'] in states]
        for (k0, a, e0), (k1, b, e1) in zip(pts, pts[1:]):
            if k1 - k0 <= w and math.dist(a, b) > lim: out.append((p, k0, k1, round(math.dist(a, b), 2), bool(e0), bool(e1)))
    return out


# ---------- commands ----------

def mem_ok():
    """memory_pressure says how much memory is free; wait while it is under 30 %."""
    for _ in range(60):
        try:
            t = subprocess.run(['memory_pressure'], capture_output=True, text=True).stdout.strip().splitlines()[-1]
            if int(t.split(':')[-1].strip().rstrip('%')) >= 30: return
        except Exception:
            return
        time.sleep(10)


def count_frames(path):
    """Frames of the first video stream; exits with a message when the file cannot be read or has none."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0: sys.exit(f'{path}: no such video, or it is empty')
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries',
                        'stream=nb_read_packets', '-of', 'csv=p=0', path], capture_output=True, text=True)
    try:
        n = int(r.stdout.strip().strip(',').split(',')[0])
    except ValueError:
        sys.exit(f'{path}: ffprobe cannot read a video stream ({r.stderr.strip()[:200]})')
    if n <= 0: sys.exit(f'{path}: the video has no frames')
    return n


def run(a):
    t0 = time.time()
    n_in = count_frames(a.clip)
    court = Court(a.court); protos = json.load(open(a.gallery))['protos']
    players = json.load(open(a.players)); PR = pairs_of(players)
    clips = json.load(open(a.clips)); c = clips[a.index]; off = c['serve_t'] - 2.0
    fps_in = 30000 / 1001; n_out = (n_in + STEP - 1) // STEP
    near, far = [], []; first = {}
    at = lambda k: court.at(k * STEP / fps_in + off)      # the court of output frame k; None: nobody can be placed
    if court.accuracy == court_file.COARSE: print(f'{a.court}: the court is coarse; the places are rough', file=sys.stderr)
    if a.reuse and os.path.exists(a.dets):   # the detections of an earlier run (to name again without detecting)
        D = json.load(open(a.dets)); first = D.get('run', {})
        near, far = ([[r for r in (again(d, ct) for d in f if ct) if r and r['end'] == e] for f, ct in ((f, at(k)) for k, f in enumerate(D[e]))] for e in ('near', 'far'))
    else:
        eyes = Eyes(); mem_ok()
        for img in read(a.clip, f'{every(STEP)},scale=1920:1080:flags=area', (1920, 1080)):
            ct = at(len(near)); near.append(eyes.near(img, ct) if ct else [])
        mem_ok()
        x, y, w, h = FAR_WIN
        for img in read(a.clip, f'{every(STEP)},crop={w}:{h}:{x}:{y}', (w, h)):
            ct = at(len(far)); far.append(eyes.far(img, ct) if ct else [])
    n_out = min(n_out, len(near), len(far)); near, far = near[:n_out], far[:n_out]
    if n_out == 0: sys.exit(f'{a.clip}: ffmpeg gave no frames')
    t_detect = time.time() - t0
    npair, fpair, m, nv = choose_pair([d for f in near + far for d in f], protos, PR)
    sure_pair = abs(m) >= PAIR_MIN and nv >= 20
    pairs = {'near': npair, 'far': fpair}; dt = STEP / fps_in; ends = {}; summary = []
    for end, frames in (('near', near), ('far', far)):
        raw = link(frames, dt); tr = thin(split_flips(raw, frames, pairs[end], protos), frames)
        names = name_end(tr, frames, pairs[end], protos)
        if not sure_pair: names = [(p, False, cf, alt, dict(inf, by=None)) for p, s, cf, alt, inf in names]
        ends[end] = (frames, tr, names)
        for i, (t, nm) in enumerate(zip(tr, names)):
            summary.append({'track': f'{end}{i}', 'from': t[0][0] * STEP, 'to': t[-1][0] * STEP, 'n': len(t),
                            'player': nm[0], 'sure': nm[1], 'vote_share': nm[2], **nm[4]})
    slots = assemble(n_out, ends, pairs)
    fps = fps_in / STEP; J = jumps(slots, fps)
    out = {'clip': os.path.abspath(a.clip), 'film_offset_s': off, 'serve_t': c['serve_t'], 'dead_t': c['dead_t'],
           'fps_in': round(fps_in, 4), 'step': STEP, 'fps_out': round(fps, 4), 'n_frames_in': n_in,
           'pictures': {'far': f'native 4K crop {FAR_WIN[2]}x{FAR_WIN[3]} at x={FAR_WIN[0]}, y={FAR_WIN[1]}; detector tiles 640x640 at 1:1; raw frames, no JPEG',
                        'near': 'full frame scaled to 1920x1080 (area); detector: whole picture at 640x360 and three 640x640 tiles at 1:1 of the 1080 picture; raw frames, no JPEG'},
           'pair': {'near': list(npair), 'far': list(fpair), 'mean_llr': round(m, 3), 'votes': nv, 'sure': sure_pair},
           'players': {str(p['n']): p['name'] for p in players['players']},
           'pairs_from_players_file': [list(x) for x in PR],
           'tracklets': summary,
           'jumps': [{'player': p, 'end': 'near' if p in npair else 'far', 'from': k0 * STEP, 'to': k1 * STEP, 'm': d,
                      'feet_est': [e0, e1]} for p, k0, k1, d, e0, e1 in J],
           'jumps_with_unsure': len(jumps(slots, fps, states=('seen', 'partly', 'unsure'))),
           'seconds': {'detect': round(t_detect, 1), 'all': round(time.time() - t0, 1)},
           'max_rss_mb': {'self': round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2 ** 20), 'ffmpeg': round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 2 ** 20)},
           'detection_run': first or None,   # with --reuse: the time and memory of the run that detected
           'frames': []}
    if court.accuracy: out['court_accuracy'] = court.accuracy
    if court.doc.get('drift'):
        blind = [k * STEP for k in range(n_out) if at(k) is None]
        if blind: out['no_camera_frames'] = blind; print(f'{a.clip}: no camera at {len(blind)} of {n_out} frames (the phone moved)', file=sys.stderr)
    for k in range(n_out):
        n = k * STEP
        out['frames'].append({'n': n, 't': round(n / fps_in, 3), 'film_t': round(n / fps_in + off, 3),
                              'players': {str(p): slots[p][k] for p in (1, 2, 3, 4)}})
    if a.dets and not a.reuse:
        with open(a.dets, 'w') as fh:
            json.dump({'near': near, 'far': far, 'run': {'seconds': out['seconds'], 'max_rss_mb': out['max_rss_mb']}}, fh, allow_nan=False)
    with open(a.out, 'w') as fh: json.dump(out, fh, indent=0, allow_nan=False)
    print(f'{a.out}: {n_out} frames, pair near={npair} llr={m:.2f} sure={sure_pair}, {len(J)} jumps, {out["seconds"]} s, rss {out["max_rss_mb"]} MB')


def gallery(a):
    """Frames of the film outside the rallies (the same tone curve as the clips), people found as in `run`, and two
    sheets per end of numbered crops to name by eye."""
    import hdr
    os.makedirs(a.dir, exist_ok=True); court = Court(a.court); eyes = Eyes()
    clips = json.load(open(a.clips)); busy = [(c['serve_t'] - 30, c['dead_t'] + 30) for c in clips]
    ts = [t for t in np.arange(a.start, a.end, a.every) if not any(lo <= t <= hi for lo, hi in busy)]
    # hdr.kind() reads "arib-std-b67," (a trailing comma from side data) on this phone's film as "not HDR"
    trc = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_transfer', '-of', 'csv=p=0', a.film],
                         capture_output=True, text=True).stdout.strip().strip(',')
    x, y, w, h = FAR_WIN; items = []
    for t in ts:
        ct = court.at(t)
        if ct is None: continue
        mem_ok()
        fn, ff = f'{a.dir}/n-{t:.0f}.png', f'{a.dir}/f-{t:.0f}.png'
        subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-hwaccel', 'videotoolbox', '-ss', f'{t:.3f}', '-i', a.film, '-frames:v', '1',
                        '-filter_complex', f'[0:v]{hdr.vf(trc)},split=2[a][b];[a]scale=1920:1080:flags=area[n];[b]crop={w}:{h}:{x}:{y}[f]',
                        '-map', '[n]', '-frames:v', '1', fn, '-map', '[f]', '-frames:v', '1', ff], check=True)
        nimg, fimg = cv2.imread(fn), cv2.imread(ff)
        for r in eyes.near(nimg, ct) + eyes.far(fimg, ct):
            r['t'] = float(t); r['id'] = len(items); items.append(r)
    with open(f'{a.dir}/items.json', 'w') as fh: json.dump(items, fh, allow_nan=False)
    sheets(a.dir, items)
    print(f'{len(ts)} frames, {len(items)} people -> {a.dir}')


def sheets(d, items, per=48):
    """Numbered crops for naming by eye: near crops from the 1080 picture, far crops from the native window."""
    for end in ('near', 'far'):
        its = [r for r in items if r['end'] == end]
        for s in range(0, len(its), per):
            tiles_ = []
            for r in its[s:s + per]:
                if end == 'near':
                    img = cv2.imread(f"{d}/n-{r['t']:.0f}.png"); b = np.array(r['box']) / 2
                else:
                    img = cv2.imread(f"{d}/f-{r['t']:.0f}.png"); b = np.array(r['box']) - [FAR_WIN[0], FAR_WIN[1]] * 2
                x0, y0, x1, y1 = [int(v) for v in b]; c = img[max(0, y0):y1, max(0, x0):x1]
                sc = min(150 / max(1, c.shape[1]), 300 / max(1, c.shape[0]))
                c = cv2.resize(c, (max(1, int(c.shape[1] * sc)), max(1, int(c.shape[0] * sc))), interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC)
                tile = np.full((330, 160, 3), 255, np.uint8); tile[:c.shape[0], :c.shape[1]] = c
                cv2.putText(tile, str(r['id']), (4, 322), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
                tiles_.append(tile)
            while len(tiles_) % 12: tiles_.append(np.full((330, 160, 3), 255, np.uint8))
            rows = [np.hstack(tiles_[i:i + 12]) for i in range(0, len(tiles_), 12)]
            cv2.imwrite(f'{d}/sheet-{end}-{s // per}.jpg', np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 95])


def protos(a):
    """labels.json: {"<item id>": player number, ...} -> per-end colour prototypes (median and spread)."""
    items = json.load(open(f'{a.dir}/items.json')); lab = {int(k): v for k, v in json.load(open(a.labels)).items()}
    PR = pairs_of(json.load(open(a.players)))
    out = {'near': {}, 'far': {}}; counts = {}
    for end in ('near', 'far'):
        for p in (1, 2, 3, 4):
            rs = [r for r in items if r['end'] == end and lab.get(r['id']) == p and r['ok'][0]]
            if not rs: sys.exit(f'protos: player {p} has no named sample with a shirt colour at the {end} end; name more gallery crops')
            F = np.array([feat(r['col']) for r in rs]); Fs = np.array([feat(r['col']) for r in rs if r['ok'][1]])
            mu = np.r_[np.median(F[:, :3], 0), np.median(Fs[:, 3:6], 0) if len(Fs) else np.full(3, 0.5)]
            sd = np.r_[1.4826 * np.median(np.abs(F[:, :3] - mu[:3]), 0), 1.4826 * np.median(np.abs(Fs[:, 3:6] - mu[3:]), 0) if len(Fs) else np.full(3, 0.3)]
            out[end][str(p)] = {'mu': [round(float(v), 4) for v in mu], 'sd': [round(float(max(v, SIG_FLOOR)), 4) for v in sd], 'n': len(rs), 'n_shorts': len(Fs)}
            counts[f'{end}-{p}'] = len(rs)
    # in-sample check (the same detections built the prototypes): single detections within the true pair
    right = tot = 0
    for r in items:
        p = lab.get(r['id'])
        if p not in (1, 2, 3, 4) or not r['ok'][0]: continue
        L = lls(r, out)
        if not L: continue
        q = [x for pr in PR if p in pr for x in pr if x != p][0]
        tot += 1; right += L[p] > L[q]
    with open(a.out, 'w') as fh:
        json.dump({'protos': out, 'counts': counts, 'single_detection_right_within_pair_in_sample': [right, tot],
                   'source': os.path.abspath(a.dir)}, fh, indent=1, allow_nan=False)
    print(counts, f'single detections right within the pair (not left out): {right}/{tot}')


def sheet(a):
    """16 tiles evenly over the clip: the whole frame (640x360) with the four boxes and numbers, the time."""
    tr = json.load(open(a.tracks)); fr = tr['frames']; F = len(fr)
    if F == 0: sys.exit(f'{a.tracks}: no frames, no sheet')
    count_frames(a.clip)
    ks = sorted({int((i + 0.5) * F / 16) for i in range(16)}); ns = [fr[k]['n'] for k in ks]   # fewer than 16 when the clip is short
    imgs = list(read(a.clip, f'{pick(ns)},scale=640:360:flags=area', (640, 360)))
    if not imgs: sys.exit(f'{a.clip}: ffmpeg gave none of the sheet frames')
    tiles_ = []
    for img, k in zip(imgs, ks):
        img = img.copy(); f = fr[k]
        for p in ('1', '2', '3', '4'):
            e = f['players'][p]
            if not e.get('box'): continue
            x0, y0, x1, y1 = [int(v / 6) for v in e['box']]; col = COLOURS[int(p)]
            cv2.rectangle(img, (x0, y0), (x1, y1), col, 1 if e['state'] == 'unsure' else 2)
            lab = p + ('?' if e['state'] == 'unsure' else '') + ('~' if e.get('interp') else '')
            cv2.putText(img, lab, (x0, max(12, y0 - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 2)
        st = ' '.join(f"{p}:{f['players'][p]['state'][0]}" for p in ('1', '2', '3', '4'))
        cv2.rectangle(img, (0, 0), (640, 20), (0, 0, 0), -1)
        cv2.putText(img, f"clip {f['t']:.2f}s film {f['film_t']:.2f}s  {st}", (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
        tiles_.append(img)
    while len(tiles_) < 16: tiles_.append(np.zeros((360, 640, 3), np.uint8))   # an empty tile for a missing frame
    rows = [np.hstack(tiles_[i:i + 4]) for i in range(0, 16, 4)]
    cv2.imwrite(a.out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(a.out)


def proof(a):
    """The near pass reads a 1080 picture. On frames spread over the clips, compare its boxes and per-detection names
    with those read from 4K crops around each person (scaled by ffmpeg only if the person is larger than 1920x1080),
    and look for near people that only the 4K crops show (three 1920x1080 crops of the lower half)."""
    court = Court(a.court); protos_ = json.load(open(a.gallery))['protos']; eyes = None; res = []   # the models load at the first frame
    with tempfile.TemporaryDirectory(dir=a.tmp) as tmp:   # removed also when a step fails
        for ci, clip in enumerate(a.clip_list.split(',')):
            tr = json.load(open(f'{a.tracks}/clip-{ci:02d}.json')); npair = tuple(tr['pair']['near']); F = len(tr['frames'])
            if F == 0: print(f'proof: {clip} has no frames; left out', file=sys.stderr); continue
            ns = [tr['frames'][i]['n'] for i in sorted({int((i + 0.5) * F / a.per) for i in range(a.per)})]
            for n in ns:
                mem_ok()
                if eyes is None: eyes = Eyes()
                img = next(read(clip, f'{pick([n])},scale=1920:1080:flags=area', (1920, 1080)), None)
                if img is None:
                    print(f'proof: {clip} frame {n} cannot be read; left out', file=sys.stderr); res.append({'clip': ci, 'n': n, 'unreadable': True}); continue
                d1 = eyes.near(img, court)
                boxes = []
                for d in d1:
                    x0, y0, x1, y1 = d['box']; px, py = 0.15 * (x1 - x0), 0.1 * (y1 - y0)
                    x0, y0, x1, y1 = [int(v) for v in (max(0, x0 - px), max(0, y0 - py), min(W4, x1 + px), min(H4, y1 + py))]
                    x0 -= x0 % 2; y0 -= y0 % 2; w, h = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2
                    s = min(1.0, 1920 / w, 1080 / h); boxes.append((x0, y0, w, h, s))
                boxes += [(x, 1080, 1920, 1080, 1.0) for x in (0, 960, 1920)]
                sizes = [(int(w * s) // 2 * 2, int(h * s) // 2 * 2) for x, y, w, h, s in boxes]
                fc = f"[0:v]{pick([n])},split={len(boxes)}" + ''.join(f'[s{i}]' for i in range(len(boxes))) + ';' + ';'.join(
                    f'[s{i}]crop={w}:{h}:{x}:{y},scale={sw}:{sh}:flags=area[o{i}]' for i, ((x, y, w, h, s), (sw, sh)) in enumerate(zip(boxes, sizes)))
                outs = []
                for i in range(len(boxes)): outs += ['-map', f'[o{i}]', '-fps_mode', 'passthrough', '-frames:v', '1', f'{tmp}/c{i}.png']
                if subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', clip, '-filter_complex', fc, *outs]).returncode != 0:
                    print(f'proof: 4K crops of {clip} frame {n} cannot be cut; left out', file=sys.stderr); res.append({'clip': ci, 'n': n, 'unreadable': True}); continue
                row = {'clip': ci, 'n': n, 'people': []}
                for i, d in enumerate(d1):
                    x, y, w, h, s = boxes[i]; c = cv2.imread(f'{tmp}/c{i}.png')
                    if c is None: row['people'].append({'box_1080': d['box'], 'unreadable_4k': True}); continue
                    dd = detect(eyes.f.det, c, (), MIN_SCORE)
                    rb = np.array([(v - o) * s for v, o in zip(d['box'], (x, y, x, y))])
                    best = max(dd, key=lambda b: iou(b, rb)) if len(dd) else None
                    e = {'box_1080': d['box'], 'name_1080': _name1(d, protos_, npair)}
                    if best is not None and iou(best, rb) > 0.3:
                        p = eyes.people(c, np.array([best]), (x, y), 1 / s)
                        if p:
                            r4 = {'col': [float(v) for v in p[0][2]], 'ok': [int(v) for v in p[0][3]], 'end': 'near'}
                            b4 = [float(v) for v in p[0][0][:4]]
                            e.update({'box_4k': [round(v, 1) for v in b4], 'iou': round(iou(b4, d['box']), 3), 'name_4k': _name1(r4, protos_, npair),
                                      'scale_4k': round(s, 3)})
                    row['people'].append(e)
                extra = []
                for i in range(len(d1), len(boxes)):
                    x, y, w, h, s = boxes[i]; c = cv2.imread(f'{tmp}/c{i}.png')
                    if c is None: continue
                    for b in detect(eyes.f.det, c, (), MIN_SCORE):
                        b4 = [b[0] + x, b[1] + y, b[2] + x, b[3] + y]
                        xy = court.floor([(b4[0] + b4[2]) / 2, b4[3]])[0] if b4[3] < H4 - EDGE else np.array([5.0, 3.0])
                        if not (in_court(xy) and xy[1] < 10) or (b4[3] - b4[1]) < 200: continue
                        if not any(iou(b4, q['box']) > 0.3 or _inside(b4, q['box']) for q in d1): extra.append([round(v, 1) for v in b4])
                row['only_4k'] = extra
                res.append(row)
    P = [p for r in res for p in r.get('people', [])]; M = [p for p in P if 'box_4k' in p]
    summ = {'frames': len(res), 'people_1080': len(P), 'matched_4k': len(M),
            'iou_min': min((p['iou'] for p in M), default=None), 'iou_median': float(np.median([p['iou'] for p in M])) if M else None,
            'iou_ge_0.8': sum(p['iou'] >= 0.8 for p in M),
            'names_equal': sum(p['name_1080'][0] == p['name_4k'][0] for p in M),
            'names_equal_and_sure_equal': sum(p['name_1080'] == p['name_4k'] for p in M),
            'only_in_4k': sum(len(r.get('only_4k', [])) for r in res), 'unreadable_frames': sum(bool(r.get('unreadable')) for r in res)}
    with open(a.out, 'w') as fh: json.dump({'summary': summ, 'frames': res}, fh, indent=1, allow_nan=False)
    print(json.dumps(summ))


def _inside(a, b):
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return iw * ih > 0.6 * (a[2] - a[0]) * (a[3] - a[1])


def _name1(d, protos_, npair):
    """One detection's name within the near pair: (player, sure by itself?)."""
    L = lls(d, protos_)
    if not L: return (None, False)
    A, B = npair; v = L[A] - L[B]
    return (A if v >= 0 else B, abs(v) >= 2 * L_MIN)


# ---------- the ruler ----------

def score_moment(truth, e, others):
    """truth: {state in/out, x, y, hidden}; e: the tool's entry for this player; others: the tool's boxes of the
    other players with their numbers. -> right / wrong-name / misplaced / missed / wrongly-present / unsure."""
    st = e.get('state', 'gap'); has = st in ('seen', 'partly') and e.get('box')
    if truth['state'] == 'out':
        if st in ('out', 'gap'): return 'right'
        return 'unsure' if st == 'unsure' else 'wrongly-present'
    if st == 'unsure': return 'unsure'
    if not has: return 'right' if truth.get('hidden') else 'missed'
    x0, y0, x1, y1 = e['box']; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if abs(truth['x'] - cx) <= (x1 - x0) / 2 and abs(truth['y'] - cy) <= (y1 - y0) / 2: return 'right'
    return 'wrong-name' if any(abs(o['x'] - cx) <= (x1 - x0) / 2 and abs(o['y'] - cy) <= (y1 - y0) / 2 for o in others) else 'misplaced'


def measure(a):
    T = json.load(open(a.truth)); rows = []; whole = {}
    for f in T['frames']:
        ci = f['clip']; tr = json.load(open(f'{a.tracks}/clip-{ci:02d}.json'))
        if tr['frames']:
            k = min(range(len(tr['frames'])), key=lambda i: abs(tr['frames'][i]['n'] - f['frame']))
            out = tr['frames'][k]['players']
        else:
            out = {}   # a clip with no output frames: every player is not measured (a gap)
        for p in ('1', '2', '3', '4'):
            t = f['players'][p]; others = [f['players'][q] for q in ('1', '2', '3', '4') if q != p and f['players'][q]['state'] == 'in']
            res = score_moment(t, out.get(p, {}), others)
            rows.append({'clip': ci, 'frame': f['frame'], 't': round(f['frame'] * 1001 / 30000, 2), 'player': int(p), 'end': t.get('end') if t['state'] == 'in' else 'out',
                         'truth': t['state'], 'tool': out.get(p, {}).get('state', 'gap'), 'result': res})
    cats = ['right', 'wrong-name', 'misplaced', 'missed', 'wrongly-present', 'unsure']
    def table(key):
        g = {}
        for r in rows: g.setdefault(key(r), {c: 0 for c in cats}); g[key(r)][r['result']] += 1
        return g
    for ci in sorted({r['clip'] for r in rows}):
        tr = json.load(open(f'{a.tracks}/clip-{ci:02d}.json')); fr = tr['frames']
        nf = max(len(fr), 1)
        all4 = sum(all(fr_['players'][p]['state'] in ('seen', 'partly') for p in '1234') for fr_ in fr) / nf
        uns = sum(fr_['players'][p]['state'] == 'unsure' for fr_ in fr for p in '1234') / (4 * nf)
        gaps = sum(fr_['players'][p]['state'] == 'gap' for fr_ in fr for p in '1234') / (4 * nf)
        states = {}
        for fr_ in fr:
            for p in '1234': states[fr_['players'][p]['state']] = states.get(fr_['players'][p]['state'], 0) + 1
        whole[ci] = {'frames': len(fr), 'jumps': len(tr['jumps']), 'jump_list': tr['jumps'], 'all_four_seen_or_partly': round(all4, 4),
                     'unsure_share': round(uns, 4), 'gap_share': round(gaps, 4), 'states': states, 'pair': tr['pair'], 'seconds': (tr.get('detection_run') or tr).get('seconds', {}), 'max_rss_mb': (tr.get('detection_run') or tr).get('max_rss_mb', {}), 'jumps_with_unsure': tr.get('jumps_with_unsure')}
    per_clip, per_end = table(lambda r: r['clip']), table(lambda r: r['end'])
    tot = {c: sum(1 for r in rows if r['result'] == c) for c in cats}; n = len(rows)
    if n == 0: sys.exit(f'{a.truth}: no player-moments to measure')
    goal = tot['wrong-name'] == 0 and tot['right'] / n >= 0.95
    res = {'n': n, 'total': tot, 'right_share': round(tot['right'] / n, 4), 'goal_reached': goal, 'per_clip': per_clip, 'per_end': per_end,
           'whole_clips': whole, 'errors': [r for r in rows if r['result'] not in ('right', 'unsure')], 'unsure': [r for r in rows if r['result'] == 'unsure'], 'rows': rows}
    with open(f'{a.out}.json', 'w') as fh: json.dump(res, fh, indent=1, allow_nan=False)
    L = [f'# Player tracks against the truth set ({a.label})', '', f'{n} player-moments ({n // 4} frames x 4 players). Goal: no wrong name and at least 95 % right.', '',
         f"Result: right {tot['right']} ({100 * tot['right'] / n:.1f} %), wrong name {tot['wrong-name']}, misplaced {tot['misplaced']}, missed {tot['missed']}, "
         f"wrongly present {tot['wrongly-present']}, unsure {tot['unsure']}. Goal reached: {'yes' if goal else 'no'}.", '',
         '| | ' + ' | '.join(cats) + ' |', '|---' * (len(cats) + 1) + '|']
    for k, v in list(per_clip.items()) + list(per_end.items()):
        L.append(f'| {"clip " + str(k) if isinstance(k, int) else k} | ' + ' | '.join(str(v[c]) for c in cats) + ' |')
    L += ['', '## Whole clips', '', '| clip | frames | jumps > 2.5 m in 0.2 s | all four seen or partly | unsure share | gap share | pair near (sure) | seconds |', '|---|---|---|---|---|---|---|---|']
    for ci, w in whole.items():
        L.append(f"| {ci} | {w['frames']} | {w['jumps']} | {100 * w['all_four_seen_or_partly']:.1f} % | {100 * w['unsure_share']:.1f} % | {100 * w['gap_share']:.1f} % | {w['pair']['near']} ({w['pair']['sure']}) | {w['seconds'].get('all')} |")
    L += ['', '## Errors', '']
    for r in res['errors']:
        L.append(f"- clip {r['clip']} frame {r['frame']} (clip {r['t']} s), player {r['player']} ({r['end']}): truth {r['truth']}, tool {r['tool']} -> {r['result']}")
    open(f'{a.out}.md', 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L[:12 + len(per_clip) + len(per_end)]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0]); sp = ap.add_subparsers(dest='cmd', required=True)
    film = '/Users/erikverspui/kicksmash/handoff/film-reports'
    COURT = f'{film}/court-repair/IMG_7826/run2/court.json'
    g = sp.add_parser('gallery'); g.add_argument('--film', required=True); g.add_argument('--clips', required=True); g.add_argument('--dir', required=True)
    g.add_argument('--start', type=float, default=960); g.add_argument('--end', type=float, default=5200); g.add_argument('--every', type=float, default=70)
    g.add_argument('--court', default=COURT)
    p = sp.add_parser('protos'); p.add_argument('--dir', required=True); p.add_argument('--labels', required=True); p.add_argument('--out', required=True)
    p.add_argument('--players', default=f'{film}/IMG_7826/players.json')
    r = sp.add_parser('run'); r.add_argument('clip'); r.add_argument('--clips', required=True); r.add_argument('--index', type=int, required=True)
    r.add_argument('--gallery', required=True); r.add_argument('--out', required=True); r.add_argument('--court', default=COURT)
    r.add_argument('--players', default=f'{film}/IMG_7826/players.json'); r.add_argument('--dets', default=''); r.add_argument('--reuse', action='store_true')
    s = sp.add_parser('sheet'); s.add_argument('clip'); s.add_argument('tracks'); s.add_argument('--out', required=True)
    q = sp.add_parser('proof'); q.add_argument('--clip-list', required=True); q.add_argument('--tracks', required=True); q.add_argument('--gallery', required=True)
    q.add_argument('--out', required=True); q.add_argument('--per', type=int, default=8); q.add_argument('--court', default=COURT); q.add_argument('--tmp', default=tempfile.gettempdir())
    m = sp.add_parser('measure'); m.add_argument('--truth', required=True); m.add_argument('--tracks', required=True); m.add_argument('--out', required=True); m.add_argument('--label', default='')
    a = ap.parse_args()
    {'gallery': gallery, 'protos': protos, 'run': run, 'sheet': sheet, 'proof': proof, 'measure': measure}[a.cmd](a)


if __name__ == '__main__':
    main()
