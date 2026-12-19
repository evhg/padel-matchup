"""The court finder: the court lines of one film, found from its frames, not drawn by hand.

usage: court_find.py <frames ...> [--out match/court.json] [--report court-find.json] [--debug court-find.jpg]
       court_find.py --video <film> [same options]       (27 frames read from the film by seeking, 1920 wide, tone-mapped)
       The frames in the order of the film (match/kf/*.jpg; a glob in quotes is fine). Exit 0: sure, 2: not sure.
       --out is written only when the court is sure; --report always.

A player's phone stands behind the back glass, put there by hand, so its height, place and angle change every
match. The lines therefore belong to the film, not to the club. This file finds them from the picture:

1. Backgrounds: the film in three parts (start, middle, end); each part's background is the median of up to 15 of
   its frames, the whole film's of up to 25. The players move and the lines do not, so the players vanish.
2. The lines. The white ones from a white top-hat of the brightness (a thin bright line on a darker floor) where the
   colour is pale; then, by Hough and a fit to the middle of the line in each column or row:
   - the near service line (court Y 3.05 m): the flat white line with the most support in the lower picture;
   - the centre service line (X 5 m): the steep white line up from the service line's T.
   The net (Y 10 m) from the brightness, as lines parallel to the service line over the columns around the centre
   line (find_net):
   - its foot, where the mesh meets the floor: a step up in brightness with the floor's colour under it and the
     mesh's fine texture over it (a shadow's edge has floor on both sides);
   - its band (0.92 m high at the posts, a little lower at the centre), white or black, printed or not: the lowest
     strong bright stripe and the lowest strong dark stripe above the foot (each strong among its own colour).
   Up to three such nets, the clearest foot first. Each gets its camera and its checks; of those that pass, the one
   whose walls fit best is taken, and another that passes with walls nearly as good is a second court.
3. The camera. The service line, the centre line and the band alone agree with a wrong focal length (a 1x camera far
   behind the glass fits a 0.5x film: the film of 14 December 2026 had f 1980 where its lens has about 850). The foot
   closes that: for each focal length the foot and the T give the distance and the band the tilt (cameras_on_net, in
   closed form with camera_for), so one number, f, is left, and the side walls (X 0 and X 10 m) decide it: the camera
   whose two wall feet lie on colour edges with the floor's colour inside wins. Then a least-squares fit of 8 numbers
   (focal length, place, three angles, one lens bend) and the net's sag to every line, the foot and the walls
   included. Where the far service line is seen through the net (clear of the band), it joins the fit. The floor's
   homography H is the camera's.
4. The checks (judge): the error of each line in pixels (the foot too), both walls found and on clear edges
   (MIN_WALL_SCORE: a flat floor or a wrong net puts them on nothing), the far service line where
   the camera puts it (when the band does not hide it), no second court that fits the lines and the walls nearly as
   well (rival_of: then "not sure"), a camera that is a phone behind the back glass, and the three parts' courts
   close to the whole film's.
5. The phone moved: the three parts' backgrounds against each other (phase correlation of the whole picture).

The answer is "ok" with the court.json fields that court.py reads (plus "H", the camera and a confidence), or
"not_sure" with a reason code, never a court that did not pass the checks:
  lines_not_found     the near service line, the centre line or the net (its foot and band) is not in the picture
  walls_not_found     a side wall is not found, so nothing fixes the focal length
  fit_poor            the lines do not agree with one court (line error, the far service line elsewhere, a second
                      court as good, or parts of the film that give different courts)
  camera_implausible  the fitted camera is not a phone behind the back glass (height, distance, angles)
  moved               the phone moved during the film ("do not move the phone")
  too_few_frames      fewer than 9 frames: no median without players, and no part to check another

The court: X 0..10 m across (0 at the picture's left), Y 0 at the near back glass .. 10 at the net .. 20 at the
far back glass, Z up. The same as court_map.py; "H" maps court metres to picture pixels like match/court-H.json.
All pixel numbers are for a 1920x1080 picture; a 4K frame is made small first. Tests: test_court_find.py.

Known limits (two reviews, 20 December 2026). "ok" here is not the last word: film_report.py measures each court
against lines and players it finds itself, and a film is used only after that report.
- A wrong net whose walls still fall on real wall feet can pass the wall check. A wrong band of the other colour 16
  to 18 px off scored 39 to 61 on three films when the true band was taken away, and a strongly textured edge 15 px
  under the true foot gave ok with a lens 17% wrong on a made-up court. On the films the true net ranked first.
- One part of the film of 4 December (night) gave a court 76 px off by itself; the two other parts agreed and the
  consensus of the parts took them. A film whose parts disagree is "not sure".
- A bright strip of far floor less than 10 px over a black band can tie with the band: the floor's lines then stay
  within 3 px, the net's top moves about 5 px.
- The rival between two nets (solve) has no test of its own; a probe with two bands whose walls scored 197 and 194
  gave "not sure".
"""
import json, math, sys
import numpy as np, cv2

W0, H0 = 1920, 1080
SVC_Y, NET_Y, FAR_SVC_Y, FAR_Y = 3.05, 10.0, 16.95, 20.0
NET_POST_Z, NET_MID_Z = 0.92, 0.88
TAPE_DROP = 0.025        # the white band is about 5 cm deep: its middle is this far under the net's top
PERSON = 1.70            # metres: a standing player's box, for FAR_H0 and FAR_H1
# the net from the picture (find_net; pixels of a 1920x1080 picture)
NET_STEP = 6             # rows each side of the foot's step up in brightness (the mesh above, the floor below)
NET_GAP = 15             # the band lies at least this far above the foot (the bottom cord is closer)
NET_UP = 0.25            # share of the picture height: the band lies at most this far above the foot
NET_HALF = 0.2           # share of the picture width each side of the centre line in which the net is searched
FOOT_REL = 0.15          # a foot candidate: a step at least this share of the strongest step above the service line
BAND_REL = 0.35          # a band candidate: a stripe at least this share of the strongest stripe above the foot
MESH_TEX = 1.5           # the foot: the fine texture above it at least this many times that below it (the mesh):
                         # 2.67 to 9.26 on six films (20 December 2026), 1.35 to 2.4 on older stored films (film_report.py);
                         # a wrong foot that passes is refused by its walls (MIN_WALL_SCORE)
NET_TRIES = 3            # net candidates (foot and band) that solve() tries; the walls decide between them
FLOOR_NEAR = 1.5         # the foot: the colour under it within this many floor tolerances of the floor's colour

# the checks (pixels of a 1920x1080 picture)
MAX_RMS = 4.0            # the error of all line samples
MAX_LINE = 7.0           # the error of one line (its mean distance)
MOVED_PX = 8.0           # the picture of one part of the film moved this much against another: the phone moved
MIN_MATCH = 0.08         # or matches another part this badly (phase correlation: 0.4 to 0.8 on films that did not move)
LINE_CONTRAST = 2.0      # the service line against the floor's bright speckles (see find_service_line)
MIN_FRAMES = 9           # frames of the film at the least (three for each part)
RIVAL_SHARE = 0.85       # a second camera with this share of the first's wall score, or more, that puts a key point
RIVAL_PX = 15.0          # more than this far away: the walls do not decide between them ("not sure")
MAX_SPREAD = 40.0        # a court corner of one part's fit this far from the whole film's fit: the fit is not stable
WALL_EDGE = 10           # px: wall points this close to the picture's edge are not scored (the filters' border)
# the walls must be seen (wall_score: the median colour edge under each wall's foot, as fitted). Measured on 20
# December 2026, cameras as fitted: the right court scored 83 to 323 on six films (147 on the made-up court); a flat
# floor with no walls, noise only, 1.3 to 2.9; wrong nets 0.0 to 1.8 (made-up) and 7.5 to 12.2 (real, match2 and
# 7705). 25 is 3.3 times under the weakest right court and over every flat floor and every wrong net that scored
# under 13. A wrong net whose walls happen to fall on real edges scores more (20 to 97 seen); the rival check and
# the line errors are there for those.
MIN_WALL_SCORE = 25.0
MIN_WALL_EDGE = 10.0     # a wall sample's edge at the least: noise on a flat floor 1.6 to 2.9, real wall feet 28.8 and
                         # more (the weakest tenth of the samples of the right court on seven films)
FLOOR_SOFT = 4.0         # a wall's edge counts less when its inner side is not the floor's colour (in floor tolerances)
# a phone behind the back glass: the focal length of a 0.5x or 1x lens (pixels of a 1920 wide picture), and the
# lens's place in metres (Y 0 is the back glass, Z the height). The search keeps to these, and the check too.
PRIOR = {'f': (500.0, 2400.0), 'Y': (-4.0, 1.0), 'Z': (0.4, 4.5)}


# ---------------------------------------------------------------------------------------------------------------
# the camera

def rot(yaw, pitch, roll):
    """World (X right, Y along the court, Z up) to camera (x right, y down, z forward)."""
    R0 = np.array([[1., 0, 0], [0, 0, -1], [0, 1, 0]])
    cy, sy = math.cos(yaw), math.sin(yaw); cp, sp = math.cos(pitch), math.sin(pitch); cr, sr = math.cos(roll), math.sin(roll)
    Ry = np.array([[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]])          # turn left/right
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])          # look down: positive pitch
    Rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    return Rz @ Rx @ Ry @ R0


class Camera:
    """p = [f, X, Y, Z, yaw, pitch, roll, k1]: the focal length in pixels, the lens's place in court metres, three
    angles in radians, and one number of barrel distortion (the wide lens). The picture's centre is the principal point."""

    def __init__(self, p, size=(W0, H0)):
        p = list(p) + [0.0] * (8 - len(p)); self.p = np.asarray(p, float); self.size = size
        f, X, Y, Z, ya, pi, ro, self.k1 = self.p
        self.sag = NET_POST_Z - NET_MID_Z
        self.f = f; self.c = np.array([size[0] / 2, size[1] / 2])
        self.R = rot(ya, pi, ro); self.C = np.array([X, Y, Z]); self.t = -self.R @ self.C

    def cam(self, P):
        P = np.atleast_2d(np.asarray(P, float))
        if P.shape[1] == 2: P = np.c_[P, np.zeros(len(P))]
        return (self.R @ P.T + self.t[:, None]).T

    def project(self, P, ok=False):
        """Court points (X, Y[, Z]) -> pixels. With ok=True also a mask of the points the lens can show."""
        q = self.cam(P); z = q[:, 2]; zs = np.where(z > 1e-6, z, 1e-6)
        n = q[:, :2] / zs[:, None]; r2 = (n ** 2).sum(1)
        uv = self.f * n * (1 + self.k1 * r2)[:, None] + self.c
        return (uv, (z > 0.3) & (r2 < 2.2)) if ok else uv

    def H(self):
        """Court metres (X, Y) on the floor -> picture pixels: the homography that is closest to the camera over the
        part of the floor in the picture (exact when k1 is 0)."""
        if self.k1 == 0:
            M = np.array([[self.f, 0, self.c[0]], [0, self.f, self.c[1]], [0, 0, 1]]) @ np.c_[self.R[:, 0], self.R[:, 1], self.t]
            return M / M[2, 2]
        g = np.array([(x, y) for x in np.linspace(0, 10, 11) for y in np.linspace(0, 20, 21)])
        uv, ok = self.project(g, ok=True)
        ok &= (uv[:, 0] > -50) & (uv[:, 0] < self.size[0] + 50) & (uv[:, 1] > -50) & (uv[:, 1] < self.size[1] + 50)
        Hm, _ = cv2.findHomography(g[ok], uv[ok], 0)
        return Hm / Hm[2, 2]


def tape_points(n=41, sag=NET_POST_Z - NET_MID_Z):
    """The middle of the net's white band, from the left post to the right post: it hangs "sag" metres lower at
    the centre than at the posts (a parabola; the rules give 4 cm, a slack net more, so the fit takes its own)."""
    X = np.linspace(0, 10, n)
    Z = NET_POST_Z - TAPE_DROP - sag * (1 - ((X - 5) / 5) ** 2)
    return np.c_[X, np.full(n, NET_Y), Z]


def _seg(a, b, n=60):
    k = np.linspace(0, 1, n)[:, None]; return np.asarray(a, float) * (1 - k) + np.asarray(b, float) * k


# each line that is looked for, as court points along it (a little longer than the paint: the ends are not used)
MODEL = {
    'service': _seg((-1, SVC_Y, 0), (11, SVC_Y, 0)),
    'centre': _seg((5, SVC_Y - 0.5, 0), (5, FAR_SVC_Y, 0)),     # seen through the net beyond it
    'tape': tape_points(41),                                    # model_of() uses the camera's own sag
    'left': _seg((0, -1, 0), (0, NET_Y, 0)),
    'right': _seg((10, -1, 0), (10, NET_Y, 0)),
    'far_service': _seg((0, FAR_SVC_Y, 0), (10, FAR_SVC_Y, 0)),
    'foot': _seg((-3, NET_Y, 0), (13, NET_Y, 0)),               # the net's foot: where its mesh meets the floor
}


def poly_dist(Q, S):
    """Signed distance of the points S to the polyline Q (both in pixels)."""
    a, b = Q[:-1], Q[1:]; d = b - a; L2 = np.maximum((d ** 2).sum(1), 1e-9)
    k = np.clip(((S[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0, 1)
    P = a[None] + k[..., None] * d[None]; e = S[:, None, :] - P; dist = np.sqrt((e ** 2).sum(2))
    j = dist.argmin(1); i = np.arange(len(S))
    sgn = np.sign(d[j, 0] * e[i, j, 1] - d[j, 1] * e[i, j, 0])
    return dist[i, j] * np.where(sgn == 0, 1, sgn)


def model_of(k, cam):
    return tape_points(41, cam.sag) if k == 'tape' else MODEL[k]


def tape_inside(cam, S, margin=10):
    """The samples of the band between the camera's two posts (the band's run often goes on past a post, along the
    rail of the side wall or the net of the next court)."""
    q = cam.project(tape_points(2, cam.sag)); return (S[:, 0] > q[0, 0] + margin) & (S[:, 0] < q[1, 0] - margin)


def line_errors(cam, obs):
    """{line: distances of its samples to the camera's picture of the line}, in pixels. The band's samples outside
    the posts count as 0 (and a camera that keeps fewer than 40% of them gets 50 px for each one it drops)."""
    out = {}
    for k, S in obs.items():
        if S is None or k not in MODEL: continue
        Q, ok = cam.project(model_of(k, cam), ok=True)
        if ok.sum() < 2: out[k] = np.full(len(S), 500.0); continue
        if k == 'tape':
            m = tape_inside(cam, S); e = np.zeros(len(S))
            if m.sum() >= 2: e[m] = poly_dist(Q[ok], S[m])
            if m.mean() < 0.4: e[~m] = 50.0
            out[k] = e
        else:
            out[k] = poly_dist(Q[ok], S)
    return out


def rms_of(errs, keys=None):
    v = np.concatenate([e[e != 0] if k == 'tape' else e for k, e in errs.items() if keys is None or k in keys] or [np.zeros(1)])
    return float(np.sqrt(np.mean(v ** 2))) if len(v) else 0.0


def angles(R):
    """The inverse of rot(): R -> (yaw, pitch, roll)."""
    M = R @ np.array([[1., 0, 0], [0, 0, -1], [0, 1, 0]]).T
    pitch = math.asin(max(-1.0, min(1.0, M[2, 1]))); yaw = math.atan2(M[2, 0], M[2, 2])
    cp, sp, cy, sy = math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
    A = np.array([[cy, 0, -sy], [-sp * sy, cp, -sp * cy], [cp * sy, sp, cp * cy]])
    Z = M @ A.T; return yaw, pitch, math.atan2(Z[1, 0], Z[0, 0])


def camera_for(f, tilt, svc, ctr, tape, size=(W0, H0), z=NET_MID_Z - TAPE_DROP):
    """The camera with focal length f whose view along the court rises `tilt` radians above its axis (about the
    pitch), and that puts the service line, the centre line and a flat line of the net where they are seen. The
    court's Y direction lies in the plane of the centre line at that tilt; its X direction is square to it and lies in
    the plane of the service line; the distance comes from the T of the service line and the net's line at the centre
    line: `tape` at the height z there (the band's middle by default; the net's foot with z=0).
    The centre line cannot give the tilt by itself: from a phone in the middle of the back glass its plane holds the
    camera's own axis. So f is searched (find_camera), the band gives the tilt for each f, and the side walls decide."""
    K = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1]]); Ki = np.linalg.inv(K)
    nc = K.T @ ctr; ns = K.T @ svc
    if abs(nc[0]) < 1e-9: return None
    dy = np.array([(nc[1] * math.sin(tilt) - nc[2] * math.cos(tilt)) / nc[0], -math.sin(tilt), math.cos(tilt)])
    dy /= np.linalg.norm(dy)
    dx = np.cross(ns, dy); dx /= np.linalg.norm(dx)
    if dx[0] < 0: dx = -dx
    dz = np.cross(dx, dy); R = np.c_[dx, dy, dz]
    T = _cross(svc, ctr); Tn = _cross(tape, ctr)
    wT = R.T @ Ki @ np.r_[T, 1]; wN = R.T @ Ki @ np.r_[Tn, 1]
    A = np.array([5, SVC_Y, 0.0]); Bp = np.array([5, NET_Y, z])
    (s, u), *_ = np.linalg.lstsq(np.c_[-wT, wN], Bp - A, rcond=None)
    if s <= 0 or u <= 0: return None
    C = A - s * wT
    return Camera([f, *C, *angles(R), 0.0], size)


LO = np.array([300, -3, -10, 0.2, -0.7, -0.35, -0.35, -0.6])
HI = np.array([4000, 13, 4, 8, 0.7, 1.3, 0.35, 0.3])


def fit_camera(obs, start, free=None):
    """Least squares of the camera on the observed lines, each line counting as much as 30 samples, from the camera
    `start`. The band is cut to the start's posts first. free: a mask of the 8 numbers to fit; the net's sag is
    fitted too (0 to 15 cm)."""
    from scipy.optimize import least_squares
    free = np.ones(8, bool) if free is None else np.asarray(free, bool)
    obs = {k: S for k, S in obs.items() if S is not None and k in MODEL}
    if 'tape' in obs:
        m = tape_inside(start, obs['tape']); obs['tape'] = obs['tape'][m] if m.sum() >= 10 else obs['tape']
    wts = {k: math.sqrt(30.0 / max(len(S), 1)) for k, S in obs.items()}
    p0 = np.clip(start.p.copy(), LO + 1e-6, HI - 1e-6)

    def cam_of(q):
        p = p0.copy(); p[free] = q[:-1]; cam = Camera(p, start.size); cam.sag = q[-1]; return cam

    def res(q):
        cam = cam_of(q); e = {}
        for k, S in obs.items():
            Q, ok = cam.project(model_of(k, cam), ok=True)
            e[k] = poly_dist(Q[ok], S) if ok.sum() >= 2 else np.full(len(S), 500.0)
        return np.concatenate([e[k] * wts[k] for k in sorted(e)])
    q0 = np.r_[p0[free], np.clip(start.sag, 0.001, 0.149)]
    r = least_squares(res, q0, bounds=(np.r_[LO[free], 0.0], np.r_[HI[free], 0.15]), loss='soft_l1', f_scale=3.0, max_nfev=300)
    return cam_of(r.x)


# ---------------------------------------------------------------------------------------------------------------
# lines in the picture

def fit_line(pts):
    """Total least squares: (a, b, c) with a x + b y + c = 0 and a^2 + b^2 = 1."""
    pts = np.asarray(pts, float); m = pts.mean(0); u, s, vt = np.linalg.svd(pts - m)
    n = vt[1]; return np.array([n[0], n[1], -n @ m])


def robust_line(pts, tol=3.0, iters=4):
    pts = np.asarray(pts, float); keep = np.ones(len(pts), bool)
    for _ in range(iters):
        if keep.sum() < 5: return None, keep
        L = fit_line(pts[keep]); d = np.abs(pts @ L[:2] + L[2])
        keep = d < max(tol, 2.5 * np.median(d[keep]))
    return fit_line(pts[keep]), keep


def white_map(bg, tophat=False):
    """How much each pixel looks like a painted line: bright against its neighbourhood, and pale. With tophat=True
    also the brightness top-hat alone (bright against its neighbourhood, of any colour). -> map or (map, top-hat)"""
    hsv = cv2.cvtColor(bg, cv2.COLOR_BGR2HSV)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
    th = cv2.morphologyEx(hsv[..., 2], cv2.MORPH_TOPHAT, k).astype(np.float32)
    pale = np.clip((110 - hsv[..., 1].astype(np.float32)) / 50, 0, 1)
    return (th * pale, th) if tophat else th * pale


def background(frames):
    a = np.stack([cv2.resize(f, (W0, H0), interpolation=cv2.INTER_AREA) if f.shape[1] != W0 else f for f in frames])
    return np.median(a, 0).astype(np.uint8)


def _thresh(w):
    return max(15.0, 0.4 * float(np.percentile(w[int(0.4 * H0):], 99.5)))


def _hough(mask, lo, hi, votes, n=8):
    L = cv2.HoughLines(mask, 2, np.pi / 720, votes, min_theta=lo, max_theta=hi)
    return [] if L is None else [np.array([math.cos(th), math.sin(th), -rho]) for rho, th in L[:n, 0]]


def _y_at(L, x): return -(L[0] * x + L[2]) / L[1]
def _x_at(L, y): return -(L[1] * y + L[2]) / L[0]


def _cross(L1, L2):
    p = np.cross(L1, L2); return p[:2] / p[2]


def _samples(w, L, t, along, rng, step=6, half=12, skip=()):
    """The centre of the white line near L, every `step` pixels: along 'x' (a flat line) or 'y' (a steep one)."""
    out = []
    for s in range(int(rng[0]), int(rng[1]), step):
        if any(abs(s - k) < 22 for k in skip): continue
        if along == 'x':
            if not 0 <= s < W0: continue
            c = int(round(_y_at(L, s))); idx = np.arange(c - half, c + half + 1); idx = idx[(idx >= 0) & (idx < H0)]
            v = w[idx, s] if len(idx) else np.zeros(0)
        else:
            if not 0 <= s < H0: continue
            c = int(round(_x_at(L, s))); idx = np.arange(c - half, c + half + 1); idx = idx[(idx >= 0) & (idx < W0)]
            v = w[s, idx] if len(idx) else np.zeros(0)
        if len(v) < half or v.max() < t: continue
        k = v >= 0.5 * v.max(); m = float((idx[k] * v[k]).sum() / v[k].sum())
        out.append((s, m) if along == 'x' else (m, s))
    return np.array(out, float).reshape(-1, 2)


def find_service_line(w, t, near_floor=None):
    """The near service line: the flat white line with the most support in the lower part of the picture.
    near_floor: the brightness top-hat (white_map(bg, tophat=True)[1]); then the line is compared with the floor 12 to
    60 px each side of it, not with the whole lower half of the picture (a low phone has the net, its band and the
    posts in the lower half: brighter than any floor). The top-hat, not the white map: on a saturated blue floor the
    white map is 0 and so would be the reference. The court finder uses it; film_report.py keeps the default."""
    m = (w > t).astype(np.uint8); m[:int(0.4 * H0)] = 0
    best = None
    for L in _hough(m, math.radians(75), math.radians(105), int(0.2 * W0)):
        pts = _samples(w, L, t, 'x', (0, W0), step=8, half=14)
        if len(pts) < 40: continue
        L2, keep = robust_line(pts, 2.5)
        if L2 is None: continue
        span = np.ptp(pts[keep, 0])
        if best is None or span > best['span']: best = dict(line=L2, pts=pts[keep], span=span)
    if not best or best['span'] <= 0.45 * W0: return None
    # a painted line stands out of the floor: its middle is far brighter than the floor's bright speckles (3.7 to 4.1
    # times their 90th percentile on the stored films, 0.7 on a picture of noise)
    P = best['pts'].round().astype(int); on = float(np.median(w[P[:, 1].clip(0, H0 - 1), P[:, 0].clip(0, W0 - 1)]))
    if near_floor is not None:
        xs = np.arange(0, W0, 4); ys = _y_at(best['line'], xs)
        Y = (ys[None, :] + np.r_[np.arange(-60, -12), np.arange(13, 61)][:, None]).round().astype(int); X = np.broadcast_to(xs, Y.shape)
        ok = (Y >= 0) & (Y < H0); ref = float(np.percentile(near_floor[Y[ok], X[ok]], 90))
    else:
        ref = float(np.percentile(w[int(0.5 * H0):], 90))
    return best if on >= LINE_CONTRAST * ref else None


def find_centre_line(w, t, svc):
    """The centre service line: steep, white, from the service line's T up towards the net (fainter as it goes: the
    samples take a lower threshold). Of the candidates the longest wins, a little less so the further its T is from
    the middle of the picture (a reflection in the glass also makes a steep white streak)."""
    m = (w > 0.6 * t).astype(np.uint8); yy = np.arange(H0)[:, None]; xx = np.arange(W0)[None, :]
    m[yy > _y_at(svc, xx) - 8] = 0; m[:, :int(0.2 * W0)] = 0; m[:, int(0.8 * W0):] = 0
    best = None
    for L in _hough(m, 0, math.radians(25), 60) + _hough(m, math.radians(155), math.pi - 1e-4, 60):
        T = _cross(svc, L)
        if not 0.2 * W0 < T[0] < 0.8 * W0: continue
        pts = _samples(w, L, 0.5 * t, 'y', (int(0.05 * H0), int(T[1]) - 10), step=6, half=10)
        if len(pts) < 8: continue
        pts = pts[np.argsort(-pts[:, 1])]          # from the service line upwards
        run = [pts[0]]
        if pts[0][1] < T[1] - 40: continue
        for p in pts[1:]:
            if run[-1][1] - p[1] > 70: break
            run.append(p)
        run = np.array(run); L2, keep = robust_line(run, 2.0)
        if L2 is None: continue
        span = T[1] - run[keep, 1].min(); score = span * (1 - 0.5 * abs(T[0] - W0 / 2) / (W0 / 2))
        if best is None or score > best['score']: best = dict(line=L2, pts=run[keep], span=span, score=score)
    return best if best and best['span'] > 0.08 * H0 else None


def net_maps(gray):
    """Three maps of a grey picture for the net (float, the picture's size):
    U: a step up in brightness from above to below (the mesh, darker, ends on the floor: the net's foot);
    B, D: a flat bright or dark stripe, 5 to 23 px high, darker or brighter on both sides (the net's band, white or
    black; a step alone is no stripe)."""
    H = gray.shape[0]
    cs = np.vstack([np.zeros((1, gray.shape[1]), np.float32), np.cumsum(gray, 0, dtype=np.float32)])
    y = np.arange(H)

    def mean(a, b):                   # the mean of the rows a .. b-1 under each row y
        a = np.clip(a, 0, H - 1); b = np.clip(b, a + 1, H); return (cs[b] - cs[a]) / (b - a)[:, None]
    k = NET_STEP
    U = mean(y + 2, y + 2 + k) - mean(y - 1 - k, y - 1)
    B = np.full(gray.shape, -1e9, np.float32); D = np.full(gray.shape, -1e9, np.float32)
    for h in (2, 3, 5, 8, 11):
        mid = mean(y - h, y + h + 1); up = mean(y - h - 7, y - h - 1); dn = mean(y + h + 2, y + h + 8)
        B = np.maximum(B, np.minimum(mid - up, mid - dn)); D = np.maximum(D, np.minimum(up - mid, dn - mid))
    return U, B, D


def _family(mp, yc, xs, xc, m0):
    """For each row yc: the best median of the map along a line through (xc, yc), its slope within 0.03 of m0 (the
    net's lines are parallel to the service line on the court, so nearly parallel to it in the picture).
    -> (score per row, slope per row)"""
    best = np.full(len(yc), -1e9); bm = np.zeros(len(yc))
    for m in m0 + np.linspace(-0.03, 0.03, 13):
        Y = (yc[:, None] + np.round(m * (xs - xc))[None, :]).astype(int).clip(0, mp.shape[0] - 1)
        v = np.median(mp[Y, xs[None, :]], 1)
        bm = np.where(v > best, m, bm); best = np.maximum(best, v)
    return best, bm


def _row_peaks(v, rel):
    """Local maxima of a profile at least rel of its maximum: indices."""
    if not len(v) or v.max() <= 0: return []
    lim = max(1e-6, rel * float(v.max()))
    return [i for i in range(1, len(v) - 1) if v[i] >= lim and v[i] >= v[i - 1] and v[i] >= v[i + 1]]


def _line_through(xc, y, m):
    """The line y' = y + m (x - xc) as (a, b, c) with a^2 + b^2 = 1."""
    L = np.array([m, -1.0, y - m * xc]); return L / math.hypot(m, 1.0)


def _refine(mp, L, xs, half=4, frac=0.35):
    """The map's peak within `half` px of the line in each column (its centre of mass over the three best rows),
    where the peak is at least frac of the median peak. -> points (x, y)"""
    out = []
    for x in xs:
        c = int(round(_y_at(L, x))); ys = np.arange(c - half, c + half + 1); ys = ys[(ys >= 1) & (ys < mp.shape[0] - 1)]
        if len(ys) < 3: continue
        col = mp[ys, x]; i = int(col.argmax())
        if col[i] <= 0: continue
        j = np.clip([i - 1, i, i + 1], 0, len(ys) - 1); c3 = np.maximum(col[j], 0)
        out.append((x, float((ys[j] * c3).sum() / max(c3.sum(), 1e-6)), float(col[i])))
    P = np.array(out, float).reshape(-1, 3)
    if not len(P): return P[:, :2]
    return P[P[:, 2] >= frac * np.median(P[:, 2]), :2]


def find_net(bg, svc, ctr, n=NET_TRIES):
    """The net from the picture, with no camera: its foot (where the mesh ends on the floor) and its band (white or
    black, printed or not). Both are lines parallel to the service line on the court; each is searched as one line
    over the columns around the centre line (the median along the line: a post, a bench or printing does not carry
    it). A foot is a step up in brightness with the floor's colour under it and the mesh's fine texture over it
    (a shadow's edge or a floor mark has floor on both sides, an edge in the hall behind has no floor under it); the
    clearest one first. Its band is the lowest strong bright stripe and the lowest strong dark stripe (each strong
    among the stripes of its colour), NET_GAP px or more above it, with a mesh darker than the floor between them.
    -> up to n candidates [{'foot': {line, pts}, 'band': {line, pts, colour}}], the clearest foot first (solve()
    tries each, and the walls decide)"""
    g0 = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray = cv2.GaussianBlur(g0, (0, 0), 1.0)
    tex = np.abs(g0 - cv2.GaussianBlur(g0, (0, 0), 1.5))        # fine texture: the mesh has much, the floor little
    U, B, D = net_maps(gray)
    T = _cross(svc, ctr); xc = T[0]
    y0, y1 = max(NET_STEP + 2, int(T[1] - 0.62 * H0)), int(T[1] - 0.05 * H0)
    if y1 - y0 < 3 * NET_GAP: return []
    xs = np.arange(int(max(4, xc - NET_HALF * W0)), int(min(W0 - 4, xc + NET_HALF * W0)), 3)
    xs = xs[np.abs(xs - _x_at(ctr, (y0 + y1) / 2)) > 30]        # not on the centre line's paint
    if len(xs) < 10: return []
    yc = np.arange(y0, y1); m0 = -svc[0] / svc[1]
    fv, fm = _family(U, yc, xs, xc, m0)
    stripes = [(c, *_family(mp, yc, xs, xc, m0)) for c, mp in (('bright', B), ('dark', D))]
    sp = [(yc[i], v[i], m[i], c) for c, v, m in stripes for i in _row_peaks(v, 0.05)]

    # the floor's colour beside the centre line just above the service line, and how much it varies
    lab = cv2.cvtColor(cv2.medianBlur(bg, 5), cv2.COLOR_BGR2LAB).astype(np.float32)
    ref = np.array([lab[y, int(np.clip(_x_at(ctr, y) + dx, 0, W0 - 1))]
                    for y in range(max(0, int(T[1] - 0.08 * H0)), min(H0, int(T[1] - 12)), 3)
                    for dx in np.r_[np.arange(-200, -24, 8), np.arange(24, 200, 8)]]).reshape(-1, 3)
    if len(ref) < 20: return []
    f0 = np.median(ref, 0); ftol = max(8.0, 2.0 * float(np.percentile(np.linalg.norm(ref - f0, axis=1), 80)))

    def mesh_edge(i):
        """The step times how much finer the texture is above it than below it, when the floor's colour is below it
        (the mesh ends on the floor); else 0. The texture is taken 6 to 18 px from the edge (the bottom cord and the
        edge itself are textured too). A floor mark or a shadow's edge has the floor on both sides; an edge in the
        hall behind the court has no floor under it."""
        Y = lambda d: (yc[i] + d + fm[i] * (xs - xc)).round().astype(int).clip(0, H0 - 1)
        up = np.median([tex[Y(d), xs] for d in range(-18, -6)]); dn = np.median([tex[Y(d), xs] for d in range(4, 16)])
        below = np.median(np.concatenate([lab[Y(d), xs] for d in range(4, 16)]), 0)
        if np.linalg.norm(below - f0) > FLOOR_NEAR * ftol or up < MESH_TEX * dn: return 0.0
        return float(fv[i] * min(up / max(dn, 1e-3), 6.0))
    feet = [(mesh_edge(i), i) for i in _row_peaks(fv, FOOT_REL)]; nets = []
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    for score, i in sorted(feet, reverse=True):                               # the clearest end of a mesh first
        if score <= 0: break
        yf = yc[i]
        cand = [s for s in sp if yf - NET_UP * H0 <= s[0] <= yf - NET_GAP]
        # the lowest strong stripe of each colour (strong against the stripes of its own colour: a black band over a
        # dark mesh is a weak dark stripe beside the bright floor seen over it), the lower first; the camera and the
        # walls decide between them
        bands = []
        for c in ('bright', 'dark'):
            cc = [s for s in cand if s[3] == c]
            if cc:
                smax = max(s[1] for s in cc); bands.append(max((s for s in cc if s[1] >= BAND_REL * smax), key=lambda s: s[0]))
        for yb, _, mb, colour in sorted(bands, key=lambda s: -s[0]):
            # the mesh between them is darker than the floor right under the foot
            g = yf - yb; Lf = _line_through(xc, yf, fm[i]); Lb = _line_through(xc, yb, mb); diffs = []
            for x in xs[::2]:
                a, b = _y_at(Lb, x), _y_at(Lf, x)
                m_ = gray[int(a + 0.3 * g):int(b - 3), x]; f_ = gray[int(b + 4):int(b + 4 + 0.4 * g), x]
                if len(m_) >= 2 and len(f_) >= 2: diffs.append(float(f_.mean() - m_.mean()))
            if not diffs or np.median(diffs) < 3: continue
            # to the pixel: the foot at the strongest dark-to-bright edge near the line, the band at its stripe's middle
            out = {}
            for k, mp, L, reach in (('foot', gy, Lf, NET_HALF + 0.08), ('band', B if colour == 'bright' else D, Lb, 0.45)):
                P = _refine(mp, L, np.arange(int(max(4, xc - reach * W0)), int(min(W0 - 4, xc + reach * W0)), 4))
                if k == 'foot': P = P + [0, 0.5]                    # the Sobel peak lies between two rows
                L2, keep = robust_line(P, 2.0) if len(P) >= 20 else (None, None)
                if L2 is None or keep.sum() < 20 or np.ptp(P[keep, 0]) < 0.12 * W0: break
                out[k] = dict(line=L2, pts=P[keep])
            if len(out) < 2: continue
            out['band']['colour'] = colour
            same = lambda o, k: abs(_y_at(o[k]['line'], xc) - _y_at(out[k]['line'], xc)) < 4
            if any(same(o, 'foot') and same(o, 'band') for o in nets): continue      # the same net once
            nets.append(out)
            if len(nets) >= n: return nets
    return nets


# ---------------------------------------------------------------------------------------------------------------
# the side walls decide the camera

def floor_map(bg, svc, ctr, tape):
    """The floor's colour, taken beside the centre line between the service line and the net, and for each pixel
    how far its colour is from it (Lab units), plus the colour gradients. -> dict or None"""
    lab = cv2.cvtColor(cv2.medianBlur(bg, 5), cv2.COLOR_BGR2LAB).astype(np.float32)
    T = _cross(svc, ctr); ty = _y_at(tape, T[0]); ys = np.arange(int(ty + 0.35 * (T[1] - ty)), int(T[1] - 14), 3)
    xs = np.r_[np.arange(-200, -24, 6), np.arange(24, 200, 6)]
    if len(ys) < 3: return None
    smp = np.array([lab[y, int(np.clip(_x_at(ctr, y) + dx, 0, bg.shape[1] - 1))] for y in ys for dx in xs])
    f0 = np.median(smp, 0); tol = max(8.0, 2.0 * float(np.percentile(np.linalg.norm(smp - f0, axis=1), 80)))
    g = cv2.GaussianBlur(lab, (0, 0), 1.2)
    return dict(D=np.linalg.norm(lab - f0, axis=2), tol=tol,
                gx=cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), gy=cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))


def _wall_points(cam, side, top):
    """The camera's picture of one wall's foot (court Y 0.3 .. 9.5), inside the picture and below the band, with
    the normal that points into the court."""
    Y = np.linspace(0.3, 9.5, 48); X = 0.0 if side == 'left' else 10.0
    Q, ok = cam.project(np.c_[np.full(len(Y), X), Y], ok=True)
    In = cam.project(np.c_[np.full(len(Y), 5.0), Y])
    ok &= (Q[:, 0] > WALL_EDGE) & (Q[:, 0] < cam.size[0] - WALL_EDGE) & (Q[:, 1] > top) & (Q[:, 1] < cam.size[1] - WALL_EDGE)
    if ok.sum() < 2: return np.zeros((0, 2)), np.zeros((0, 2))
    d = np.gradient(Q, axis=0); n = np.c_[-d[:, 1], d[:, 0]]; n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
    n *= np.sign(((In - Q) * n).sum(1))[:, None]
    return Q[ok], n[ok]


def _at(D, P):
    H, W = D.shape; P = np.round(P).astype(int); return D[P[:, 1].clip(0, H - 1), P[:, 0].clip(0, W - 1)]


def _at(A, P):
    H, W = A.shape[:2]; P = np.round(P).astype(int); return A[P[:, 1].clip(0, H - 1), P[:, 0].clip(0, W - 1)]


def _edge(fm, Q, n, o):
    """The colour edge across the line moved by o pixels along n, if the floor is on its inner side."""
    P = Q + o * n
    e = np.abs(_at(fm['gx'], P) * n[:, :1] + _at(fm['gy'], P) * n[:, 1:]).sum(1)
    din = sum(_at(fm['D'], Q + (o + k) * n) for k in (4, 8, 12)) / 3
    return e * np.exp(-(din / (FLOOR_SOFT * fm['tol'])) ** 2)


def _best_edge(fm, Q, n, reach, step=1):
    best = np.full(len(Q), -1.0); at = np.zeros(len(Q))
    for o in range(-reach, reach + 1, step):
        v = _edge(fm, Q, n, o); at = np.where(v > best, o, at); best = np.maximum(best, v)
    return best, at


def wall_score(cam, fm, top, reach, both=False):
    """How well the camera's two wall feet sit on colour edges with the floor inside them (both in the picture).
    both: each wall by itself must reach MIN_WALL_SCORE, or the score is 0. Without it, one strong wall hides a wall
    that falls on no edge: a made-up court with a left wall of 256 and a right wall of 12 gave ok with a lens 32% wrong
    (review of 20 December 2026). On seven films the weaker wall of the right court scored 47 to 312."""
    s = []
    for side in ('left', 'right'):
        Q, n = _wall_points(cam, side, top)
        if len(Q) < 8: return 0.0
        s.append(float(np.median(_best_edge(fm, Q, n, reach, 2 if reach > 3 else 1)[0])))
    if both and min(s) < MIN_WALL_SCORE: return 0.0
    return float(np.mean(s))


def wall_samples(cam, fm, top, reach=20):
    """The wall feet near where the camera puts them: the strongest such edge along each normal, then a line."""
    out = {}
    for side in ('left', 'right'):
        Q, n = _wall_points(cam, side, top)
        if len(Q) < 8: out[side] = None; continue
        best, at = _best_edge(fm, Q, n, reach); P = Q + at[:, None] * n
        keep = best > max(MIN_WALL_EDGE, 0.35 * np.median(best))         # noise on a flat floor gives no samples
        L, k2 = robust_line(P[keep], 2.5) if keep.sum() >= 8 else (None, None)
        out[side] = P[keep][k2] if L is not None and k2.sum() >= 8 else None
    return out


def _thin(S, n=60):
    return S if S is None or len(S) <= n else S[np.linspace(0, len(S) - 1, n).astype(int)]


def cameras_on_net(f, svc, ctr, foot, band, size=(W0, H0)):
    """The cameras with focal length f that put the service line, the centre line and the net's foot where they are
    seen, and the band's middle (at its height by the rules) where it crosses the centre line: one for each tilt that
    does it. With the foot, the band and the service line, one number is left open, and f is that number.
    -> [(tilt, camera)]"""
    def gap(tilt):
        cam = camera_for(f, tilt, svc, ctr, foot, size, z=0.0)
        if cam is None: return None, None
        q, ok = cam.project([(5, NET_Y, NET_MID_Z - TAPE_DROP)], ok=True)
        return (float(q[0, 1] - _y_at(band, q[0, 0])) if ok[0] else None), cam
    tilts = np.radians(np.arange(-6, 52.01, 0.5)); vals = [gap(t)[0] for t in tilts]; out = []
    for i in range(len(tilts) - 1):
        a, b = vals[i], vals[i + 1]
        if a is None or b is None or (a > 0) == (b > 0): continue
        lo, hi, flo = tilts[i], tilts[i + 1], a
        for _ in range(25):
            mid = (lo + hi) / 2; v, _ = gap(mid)
            if v is None: break
            if (v > 0) == (flo > 0): lo, flo = mid, v
            else: hi = mid
        v, cam = gap((lo + hi) / 2)
        if v is not None and abs(v) < 1.0: out.append(((lo + hi) / 2, cam))
    return out


def find_camera(lines, fm):
    """Search the focal length (the number the service line, the centre line, the net's foot and its band leave
    open) for the camera whose walls fall on colour edges with the floor inside; then fit everything, walls included.
    The search keeps to a phone behind the back glass (PRIOR). -> [(rms ok, wall score, camera, samples)], best first;
    the checks of solve() say whether the first is sure."""
    svc, ctr, tape, foot = (lines[k]['line'] for k in ('service', 'centre', 'tape', 'foot'))
    obs = {k: _thin(lines[k]['pts']) for k in ('service', 'centre', 'tape', 'foot')}
    top = _y_at(tape, W0 / 2) + 4
    plausible = lambda cam: PRIOR['Z'][0] < cam.C[2] < PRIOR['Z'][1] and PRIOR['Y'][0] < cam.C[1] < PRIOR['Y'][1]
    cells = []
    for f in np.geomspace(PRIOR['f'][0], PRIOR['f'][1], 60):
        for tilt, cam in cameras_on_net(f, svc, ctr, foot, tape):
            if not plausible(cam): continue
            e = line_errors(cam, obs)
            if max(rms_of(e, (k,)) for k in e) > 8: continue
            s = wall_score(cam, fm, top, 8)
            if s > 0: cells.append((s, f, tilt))
    if not cells: return []
    cells.sort(reverse=True); seeds = []
    for s, f, tilt in cells:
        if all(abs(math.log(f / f2)) > 0.08 or abs(tilt - t2) > math.radians(2.5) for _, f2, t2 in seeds): seeds.append((s, f, tilt))
        if len(seeds) == 4: break
    tried = []
    for _, f0, t0 in seeds:
        fine = [(wall_score(cam, fm, top, 2), cam) for f in f0 * np.geomspace(0.94, 1.06, 13)
                for tilt, cam in cameras_on_net(f, svc, ctr, foot, tape) if abs(tilt - t0) < math.radians(3) and plausible(cam)]
        if not fine: continue
        s, cam = max(fine, key=lambda r: r[0])
        o = dict(obs)
        for it in range(2):
            o.update(wall_samples(cam, fm, top, 20 if it == 0 else 6))
            o['left'], o['right'] = _thin(o['left'], 40), _thin(o['right'], 40)
            if o['left'] is None and o['right'] is None: break
            cam = fit_camera(o, cam)
        # the score of the camera as fitted (the fit moved it onto the wall samples): it ranks, and decides the rival
        s = wall_score(cam, fm, top, 2, both=True)
        r = rms_of(line_errors(cam, o)); tried.append((r <= MAX_RMS and s >= MIN_WALL_SCORE, s, cam, o))
    tried.sort(key=lambda c: (c[0], c[1]), reverse=True)
    return tried


# ---------------------------------------------------------------------------------------------------------------
# one background -> one court, or a reason

def find_lines(bg):
    """The lines that start everything: the near service line, the centre line, the net's foot and its band ('tape').
    -> ([lines of each net candidate, the clearest first], white map, threshold) or (reason, ...)"""
    w, th = white_map(bg, tophat=True); t = _thresh(w)
    svc = find_service_line(w, t, near_floor=th)
    if svc is None: return 'service', w, t
    ctr = find_centre_line(w, t, svc['line'])
    if ctr is None: return 'centre', w, t
    nets = find_net(bg, svc['line'], ctr['line'])
    if not nets: return 'net', w, t
    out = []
    for net in nets:
        # the centre line from its T to the net's foot only (beyond it the mesh lies over it, and above the band it
        # runs into whatever is behind the court)
        near = ctr['pts'][ctr['pts'][:, 1] > _y_at(net['foot']['line'], ctr['pts'][:, 0]) + 6]
        L, keep = robust_line(near, 2.0) if len(near) >= 6 else (None, None)
        if L is None or keep.sum() < 6: continue
        out.append({'service': svc, 'centre': dict(ctr, line=L, pts=near[keep]), 'tape': net['band'], 'foot': net['foot']})
    if not out: return 'centre', w, t
    return out, w, t


def key_points(cam):
    """Court points the pipeline leans on: the net's foot at the posts and the centre, the service line's T, the far
    corners and the service line at the walls."""
    return cam.project(np.array([(0, NET_Y), (10, NET_Y), (5, NET_Y), (5, SVC_Y), (0, FAR_Y), (10, FAR_Y),
                                 (0, SVC_Y), (10, SVC_Y)], float))


def far_service_check(cam, w, t, band_line=None):
    """The far service line where the camera puts it: seen or not, and how far off. It is seen through the net, and
    from a high phone it hides behind the net's band (where the camera puts the band); then there is no verdict. The
    search in each column leaves out the rows within 12 px of the band where it was found (band_line): the white of
    the band itself is no service line."""
    X = np.r_[np.linspace(0.6, 4.4, 14), np.linspace(5.6, 9.4, 14)]
    Q, ok = cam.project(np.c_[X, np.full(len(X), FAR_SVC_Y)], ok=True)
    tq = cam.project(tape_points(41, cam.sag)); band = np.interp(Q[:, 0], tq[:, 0], tq[:, 1])
    vis = ok & (np.abs(Q[:, 1] - band) > 12) & (Q[:, 0] > 0) & (Q[:, 0] < w.shape[1] - 1)
    offs, pts = [], []
    for (x, y) in Q[vis]:
        ys = np.arange(int(y) - 15, int(y) + 16); ys = ys[(ys >= 0) & (ys < w.shape[0])]
        if not len(ys): continue
        col = w[ys, int(x)].copy()
        if band_line is not None: col[np.abs(ys - _y_at(band_line, x)) <= 12] = 0      # not the band's own white
        pk = [i for i in range(1, len(col) - 1) if col[i] > 0.5 * t and col[i] >= col[i - 1] and col[i] >= col[i + 1]]
        if pk:                                # the white line nearest to the place (the far glass's foot is near too)
            i = min(pk, key=lambda i: abs(ys[i] - y)); offs.append(float(ys[i] - y)); pts.append((x, float(ys[i])))
    nv = int(vis.sum()); out = dict(visible=nv, seen=len(offs), offset=None, ratio=None, verdict='hidden' if nv < 6 else 'not_seen')
    if nv >= 6 and len(offs) >= max(5, 0.4 * nv):
        o = np.array(offs); med = float(np.median(o))
        if np.median(np.abs(o - med)) <= 3.0:
            out['pts'] = np.array(pts)[np.abs(o - med) <= 4.0]
            ny = cam.project([(5, NET_Y)])[0][1]; fy = cam.project([(5, FAR_SVC_Y)])[0][1]
            out.update(offset=round(med, 1), ratio=round((ny - (fy + med)) / max(ny - fy, 1e-6), 3))
            out['verdict'] = 'agrees' if abs(med) <= max(4.0, 0.25 * abs(ny - fy)) else 'disagrees'
    return out


def camera_check(cam):
    f, X, Y, Z = cam.p[:4]; yaw, pitch, roll = np.degrees(cam.p[4:7])
    bad = []
    if not PRIOR['f'][0] <= f <= PRIOR['f'][1]: bad.append(f'focal length {f:.0f} px')
    if not PRIOR['Z'][0] <= Z <= PRIOR['Z'][1]: bad.append(f'height {Z:.2f} m')
    if not PRIOR['Y'][0] <= Y <= PRIOR['Y'][1]: bad.append(f'{-Y:.2f} m behind the back glass')
    if abs(X - 5) > 3.0: bad.append(f'{X - 5:+.2f} m from the centre line')
    if abs(roll) > 8 or abs(yaw) > 15 or not -3 <= pitch <= 50: bad.append(f'angles {yaw:.1f}/{pitch:.1f}/{roll:.1f} deg')
    if abs(cam.k1) > 0.25: bad.append(f'lens bend {cam.k1:.3f}')
    return bad


def line_marks(lines):
    """What the picture itself says, before any camera: the service line's T, the band at the centre line, and the
    service line's angle. A phone that moved changes these."""
    svc, ctr, tape = (lines[k]['line'] for k in ('service', 'centre', 'tape'))
    ang = lambda L: math.atan(-L[0] / L[1]) if abs(L[1]) > 1e-9 else math.pi / 2      # the slope's angle, sign-free
    return dict(T=_cross(svc, ctr), N=_cross(tape, ctr), a_svc=ang(svc))


def picture_shift(a, b):
    """How far the whole picture moved between two backgrounds (phase correlation), and how well they match (0..1)."""
    ga, gb = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY).astype(np.float32) for x in (a, b))
    win = cv2.createHanningWindow(ga.shape[::-1], cv2.CV_32F)
    (dx, dy), r = cv2.phaseCorrelate(ga, gb, win)
    return float(math.hypot(dx, dy)), float(r)


def marks_moved(m1, m2):
    """Pixels between two sets of marks (the service line's angle counts as its shift at the picture's edge)."""
    return float(max(np.abs(m1['T'] - m2['T']).max(), np.abs(m1['N'] - m2['N']).max(),
                     abs(m1['a_svc'] - m2['a_svc']) * W0 / 2))


def rival_of(tried):
    """The wall score of the best second camera, as a share of the first's, when it also fits the lines and puts
    the court elsewhere (a key point more than RIVAL_PX away) with a score of RIVAL_SHARE or more; else None."""
    if not tried: return None
    _, s, cam, _ = tried[0]; k0 = key_points(cam)[:6]
    if s <= 0: return None                    # no walls at all: judge() refuses it (walls_not_found), not a rival
    for g2, s2, c2, _ in tried[1:]:
        if g2 and s2 >= RIVAL_SHARE * s and np.abs(key_points(c2)[:6] - k0).max() > RIVAL_PX: return round(s2 / s, 2)
    return None


def solve(bg):
    """One background picture -> {'ok', 'reason', 'detail', 'camera', 'samples', 'checks', 'marks'}."""
    cands, w, t = find_lines(bg)
    if isinstance(cands, str):
        return dict(ok=False, reason='lines_not_found', detail=f'no {cands} line', camera=None, marks=None)
    # every net candidate (a wrong foot or band gives no camera that is a phone behind the glass, or one whose walls
    # fall on nothing): the best camera of each, checked on its own; of those that pass, the walls decide
    runs = []
    for lines in cands:
        fm = floor_map(bg, lines['service']['line'], lines['centre']['line'], lines['tape']['line'])
        tried = find_camera(lines, fm) if fm is not None else []
        if not tried: continue
        good, s, cam, obs = tried[0]; key = key_points(cam)[:6]       # the camera as the search left it
        band = lines['tape']['line']
        far = far_service_check(cam, w, t, band)
        if far['verdict'] == 'agrees':           # seen where it should be: let it sharpen the depth, then check again
            obs = dict(obs, far_service=_thin(far['pts'], 30)); cam = fit_camera(obs, cam)
        far = far_service_check(cam, w, t, band); far.pop('pts', None)
        runs.append(dict(lines=lines, tried=tried, s=s, cam=cam, obs=obs, far=far, key=key,
                         ok=judge(cam, obs, far, None, s)['ok']))
    if not runs:
        return dict(ok=False, reason='walls_not_found', detail='no camera puts both walls on an edge', camera=None,
                    marks=line_marks(cands[0]))
    passing = [r for r in runs if r['ok']]
    best = max(passing or runs, key=lambda r: r['s'])
    # a second camera that fits as well but puts the court elsewhere: the walls do not decide. The cameras are
    # compared as the search left them (before the far service line moves them): another of the same net's search,
    # or the camera of another net candidate that passes its checks too
    rival = rival_of(best['tried'])
    for r in passing:
        if r is not best and r['s'] >= RIVAL_SHARE * best['s'] and np.abs(r['key'] - best['key']).max() > RIVAL_PX:
            rival = max(rival or 0.0, round(r['s'] / best['s'], 2))
    out = judge(best['cam'], best['obs'], best['far'], rival, best['s'])
    out.update(camera=best['cam'], samples=best['obs'], marks=line_marks(best['lines']))
    out['checks']['wall_score'] = round(best['s'], 1)
    return out


def judge(cam, obs, far=None, rival=None, wall=None):
    """The checks of one fitted camera: is this court sure? -> {'ok', 'reason', 'detail', 'confidence', 'checks'}
    obs: the samples of each line; far: far_service_check's answer; rival: the score share of a second court;
    wall: the camera's wall score (None: not checked)."""
    far = far or dict(verdict='hidden')
    walls = {k: (0 if obs.get(k) is None else len(obs[k])) for k in ('left', 'right')}
    e = line_errors(cam, obs)
    per = {k: round(float(np.mean(np.abs(v[v != 0] if k == 'tape' else v))), 2) for k, v in e.items() if len(v)}
    rms = rms_of(e); bad = camera_check(cam)
    checks = dict(rms=round(rms, 2), lines=per, walls=walls, rival=rival, far_service=far,
                  camera=dict(f=round(cam.f, 1), X=round(cam.C[0], 2), Y=round(cam.C[1], 2), Z=round(cam.C[2], 2),
                              yaw=round(math.degrees(cam.p[4]), 2), pitch=round(math.degrees(cam.p[5]), 2),
                              roll=round(math.degrees(cam.p[6]), 2), k1=round(cam.k1, 4), sag=round(cam.sag, 3)))
    out = dict(ok=False, checks=checks, reason=None, detail='')
    if min(walls.values()) == 0:
        out.update(reason='walls_not_found', detail='left' if walls['left'] == 0 else 'right')
    elif wall is not None and wall < MIN_WALL_SCORE:
        out.update(reason='walls_not_found', detail=f'the walls fall on no edge (score {wall:.1f}, {MIN_WALL_SCORE:.0f} at the least)')
    elif rms > MAX_RMS or max(per.values()) > MAX_LINE:
        out.update(reason='fit_poor', detail=f'line error {rms:.1f} px')
    elif far.get('verdict') == 'disagrees':
        out.update(reason='fit_poor', detail=f'far service line {far["offset"]} px from its place')
    elif rival is not None:
        out.update(reason='fit_poor', detail=f'a second court fits as well ({rival})')
    elif bad:
        out.update(reason='camera_implausible', detail='; '.join(bad))
    else:
        out['ok'] = True
    conf = max(0.0, 1 - rms / (2 * MAX_RMS)) * (0.6 + 0.4 * min(1.0, sum(walls.values()) / 40))
    conf *= 1.0 if far.get('verdict') == 'agrees' else 0.9
    out['confidence'] = round(conf if out['ok'] else 0.0, 2)
    return out


# ---------------------------------------------------------------------------------------------------------------
# the court.json fields

def court_fields(cam):
    """The numbers court.py reads, from the camera (pixels of a 1920x1080 picture), plus H and the camera."""
    P = lambda X, Y, Z=0.0: cam.project([(X, Y, Z)])[0]
    nf, pl, pr = P(5, NET_Y), P(0, NET_Y), P(10, NET_Y)
    ft, fl, fr = P(5, FAR_Y), P(0, FAR_Y), P(10, FAR_Y)

    def slope(X):
        a, b = P(X, NET_Y), P(X, 4.0); return abs((b[1] - a[1]) / (b[0] - a[0] + 1e-9))

    def leaves(X, edge):
        Ys = np.linspace(NET_Y, -2, 600); Q, ok = cam.project(np.c_[np.full(len(Ys), X), Ys], ok=True)
        hit = np.where(ok & ((Q[:, 0] <= 0) if edge == 0 else (Q[:, 0] >= edge)))[0]
        return float(Q[hit[0], 1]) if len(hit) else float(cam.size[1])
    side = (slope(0) + slope(10)) / 2
    wall_out = (leaves(0, 0) + leaves(10, cam.size[0])) / 2
    h0 = P(5, FAR_Y)[1] - P(5, FAR_Y, PERSON)[1]; h1 = P(5, NET_Y)[1] - P(5, NET_Y, PERSON)[1]
    c = dict(NET_FOOT_Y=round(nf[1]), FAR_TOP_Y=round(ft[1]), FAR_L0=round(fl[0]), FAR_R0=round(fr[0]),
             POST_L=round(pl[0]), POST_R=round(pr[0]), SIDE_SLOPE=round(side, 3), WALL_OUT_Y=round(min(wall_out, cam.size[1])),
             FAR_H0=round(h0), FAR_H1=round(h1))
    # the detector's tiles: two 640x400 over the far half (a far player's head at the far glass to the net), and two
    # 640x640 at the sides of the near half
    W, H = cam.size; cx = (c['POST_L'] + c['POST_R']) / 2
    fy = int(np.clip((c['FAR_TOP_Y'] - 1.3 * c['FAR_H0'] + c['NET_FOOT_Y'] + 40) / 2 - 200, 0, H - 400))
    ny = int(np.clip(c['NET_FOOT_Y'] - c['FAR_H1'], 0, H - 640))
    c['TILES'] = [[int(np.clip(cx - 480, 0, W - 640)), fy, 640, 400], [int(np.clip(cx - 160, 0, W - 640)), fy, 640, 400],
                  [0, ny, 640, 640], [W - 640, ny, 640, 640]]
    c['H'] = [[round(float(v), 8) for v in row] for row in cam.H()]
    c['camera'] = dict(f=round(cam.f, 1), C=[round(float(v), 3) for v in cam.C],
                       ypr=[round(math.degrees(v), 3) for v in cam.p[4:7]], k1=round(cam.k1, 5), size=list(cam.size))
    return c


# ---------------------------------------------------------------------------------------------------------------
# the film: three parts, the phone that moved, the answer

def _load(f):
    img = cv2.imread(f) if isinstance(f, str) else f
    if img is None: return None
    return cv2.resize(img, (W0, H0), interpolation=cv2.INTER_AREA) if img.shape[:2] != (H0, W0) else img


def _majority_consensus(part_keys, max_spread=MAX_SPREAD / 2.0):
    """Return sorted indices of a strict majority of parts whose 6 court key points pairwise agree within max_spread."""
    total = len(part_keys)
    if total < 3:
        return []
    valid = [(i, k) for i, k in part_keys if k is not None]
    if len(valid) * 2 <= total:
        return []
    best = []
    best_spread = float('inf')
    for _, ki in valid:
        grp = [(j, kj) for j, kj in valid if float(np.abs(kj - ki).max()) <= max_spread]
        if len(grp) * 2 <= total:
            continue
        pair_max = max(
            (float(np.abs(a - b).max()) for p, (_, a) in enumerate(grp) for _, b in grp[p + 1:]),
            default=0.0,
        )
        if pair_max <= max_spread and (len(grp) > len(best) or (len(grp) == len(best) and pair_max < best_spread)):
            best = [j for j, _ in grp]
            best_spread = pair_max
    return sorted(best)


def find_court(frames, parts=3, per_part=15):
    """frames: pictures of one film in its order (paths or BGR arrays, any size of 16:9). Each part of the film gives
    a background (the median of up to per_part of its frames, so the players vanish) and a court; the court of the
    whole film is the median of all of them. -> the report (see the top of this file)."""
    n = len(frames)
    if n < MIN_FRAMES:          # one picture keeps its players, and a part of the film cannot be checked by another
        return dict(status='not_sure', reason='too_few_frames', detail=f'{n} frames, {MIN_FRAMES} at the least',
                    confidence=0.0, _whole=dict(camera=None))
    groups = [g for g in np.array_split(np.arange(n), parts) if len(g)]
    pick = lambda g: [g[int(i)] for i in np.unique(np.linspace(0, len(g) - 1, min(per_part, len(g))).round())]
    imgs = {}
    for g in groups:
        for i in pick(g):
            im = _load(frames[i])
            if im is not None: imgs[int(i)] = im
    res, bgs = [], []
    for g in groups:
        ims = [imgs[int(i)] for i in pick(g) if int(i) in imgs]
        bgs.append(background(ims) if ims else None)
        res.append(solve(bgs[-1]) if ims else dict(ok=False, reason='lines_not_found', detail='no frames', camera=None))
    allidx = sorted(imgs)[:: max(1, len(imgs) // 25)]
    whole = solve(background([imgs[i] for i in allidx])) if len(groups) > 1 else res[0]
    part_info = []
    for g, r in zip(groups, res):
        part_info.append(dict(frames=[int(g[0]), int(g[-1])], ok=r['ok'], reason=r.get('reason'), detail=r.get('detail'),
                              key=None if r.get('camera') is None else key_points(r['camera'])[:6].round(1).tolist()))
    # moved: the parts' pictures against each other (the phone moved, the whole picture shifts); the lines and the
    # fitted courts of the parts are reported too (they say how stable the finder is, not that the phone moved)
    seen = [b for b, r in zip(bgs, res) if b is not None and r.get('camera') is not None]    # parts that show a court
    shifts = [picture_shift(a, b) for i, a in enumerate(seen) for b in seen[i + 1:]]
    moved = max([d for d, _ in shifts] or [0.0]); changed = min([r for _, r in shifts] or [1.0])
    mk = [r['marks'] for r in res if r.get('marks') is not None]
    lines_moved = max([marks_moved(a, b) for i, a in enumerate(mk) for b in mk[i + 1:]] or [0.0])
    oks = [r for r in res if r['ok']]
    spread = None
    if oks and whole.get('camera') is not None:
        spread = max(float(np.abs(key_points(r['camera'])[:6] - key_points(whole['camera'])[:6]).max()) for r in oks)
    consensus_parts = None
    consensus_spread = None
    if (
        moved <= MOVED_PX
        and changed >= MIN_MATCH
        and len(groups) >= 3
        and (not whole['ok'] or (spread is not None and spread > MAX_SPREAD))
    ):
        cons_limit = MAX_SPREAD / 2.0
        part_keys = [
            (i, key_points(r['camera'])[:6] if r.get('ok') and r.get('camera') is not None else None)
            for i, r in enumerate(res)
        ]
        cluster = _majority_consensus(part_keys, max_spread=cons_limit)
        if cluster:
            c_idx = sorted({int(i) for p in cluster for i in pick(groups[p]) if int(i) in imgs})
            c_idx = c_idx[:: max(1, len(c_idx) // 25)]
            cons = solve(background([imgs[i] for i in c_idx])) if c_idx else dict(ok=False, camera=None)
            if cons.get('ok') and cons.get('camera') is not None:
                c_spread = max(
                    float(np.abs(key_points(res[p]['camera'])[:6] - key_points(cons['camera'])[:6]).max())
                    for p in cluster
                )
                if c_spread <= cons_limit:
                    whole = cons
                    spread = c_spread
                    consensus_parts = cluster
                    consensus_spread = round(c_spread, 1)
    report = dict(status='not_sure', reason=None, detail='', confidence=0.0, checks=whole.get('checks'),
                  parts=part_info, moved_px=round(moved, 1), picture_match=round(changed, 2),
                  lines_moved_px=round(lines_moved, 1), spread_px=None if spread is None else round(spread, 1))
    if consensus_parts is not None:
        report.update(consensus_parts=consensus_parts, consensus_spread_px=consensus_spread)
    if moved > MOVED_PX or changed < MIN_MATCH:
        report.update(reason='moved', detail=f'the picture moved {moved:.0f} px between parts of the film' if moved > MOVED_PX
                      else f'the parts of the film do not show the same picture (match {changed:.2f})')
    elif not whole['ok']:
        report.update(reason=whole['reason'], detail=whole['detail'])
    elif len(groups) > 1 and len(mk) < 2:
        report.update(reason='lines_not_found', detail='the lines are seen in one part of the film only')
    elif spread is not None and spread > MAX_SPREAD:
        report.update(reason='fit_poor', detail=f'the parts of the film give courts {spread:.0f} px apart')
    else:
        report.update(status='ok', confidence=whole['confidence'], court=court_fields(whole['camera']))
        report['court']['confidence'] = whole['confidence']
    report['_whole'] = whole
    return report


def draw(bg, cam, samples=None):
    """The fitted court over the picture: red floor lines, yellow net band, blue samples."""
    out = bg.copy()
    for a, b in [((0, 0), (0, 20)), ((10, 0), (10, 20)), ((-1, SVC_Y), (11, SVC_Y)), ((5, SVC_Y), (5, FAR_SVC_Y)),
                 ((0, FAR_SVC_Y), (10, FAR_SVC_Y)), ((0, FAR_Y), (10, FAR_Y)), ((0, NET_Y), (10, NET_Y))]:
        q, ok = cam.project(_seg(a, b, 120), ok=True)
        if ok.sum() > 1: cv2.polylines(out, [q[ok].astype(np.int32)], False, (0, 0, 255), 2)
    cv2.polylines(out, [cam.project(tape_points(41, cam.sag)).astype(np.int32)], False, (0, 255, 255), 2)
    for S in (samples or {}).values():
        if S is not None:
            for p in S: cv2.circle(out, (int(p[0]), int(p[1])), 3, (255, 0, 0), -1)
    return out


def _ffbin(name):
    """ffmpeg or ffprobe: from FFBIN, else the Mac's ffmpeg-full (it has zscale, for the tone curve), else the PATH."""
    import os, shutil
    for d in (os.environ.get('FFBIN'), '/opt/homebrew/opt/ffmpeg-full/bin'):
        if d and os.path.isfile(os.path.join(d, name)): return os.path.join(d, name)
    return shutil.which(name) or name


def _hdr_tail():
    """The pipeline's tone curve (hdr.py beside this file), whether this file runs as a script or from a package."""
    import importlib.util, os
    spec = importlib.util.spec_from_file_location('_kicksmash_hdr', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hdr.py'))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod._TAIL


def video_frames(path, n=27):
    """n pictures spread over a film, read by seeking (the film is not decoded from the start). ffmpeg makes each one
    1920x1080 (no 4K picture comes into Python) and puts an HDR film through the pipeline's tone curve (hdr.py), as the
    job's frames and film_report.py's are: read as it is, an HDR film is grey and flat, and its white lines are weak.
    -> (frames, None), or ([], why) when the film cannot be read as it must be"""
    import subprocess
    try:
        r = subprocess.run([_ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                            'format=duration:stream=color_transfer', '-of', 'json', path], capture_output=True, text=True)
    except OSError as e:
        return [], f'ffprobe cannot run ({e}); set FFBIN to the folder of ffmpeg and ffprobe'
    try:
        info = json.loads(r.stdout); dur = float(info['format']['duration'])
    except (ValueError, KeyError, TypeError):
        return [], f'ffprobe cannot read the film: {r.stderr.strip()[:200]}'
    if not (math.isfinite(dur) and dur > 0):
        return [], f'the film has no length ({dur})'
    trc = ((info.get('streams') or [{}])[0]).get('color_transfer')
    vf = f'scale={W0}:{H0}:flags=area'
    try:
        if trc in ('arib-std-b67', 'smpte2084'):
            have = subprocess.run([_ffbin('ffmpeg'), '-hide_banner', '-filters'], capture_output=True, text=True).stdout
            if ' zscale ' not in have:
                return [], (f'the film is HDR ({trc}) and {_ffbin("ffmpeg")} has no zscale for the tone curve; '
                            'set FFBIN to an ffmpeg that has it (on the Mac: /opt/homebrew/opt/ffmpeg-full/bin)')
            vf += f',zscale=tin={trc}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,{_hdr_tail()},format=yuv420p'
        out = []
        for s in np.linspace(0.03, 0.97, n) * dur:
            r = subprocess.run([_ffbin('ffmpeg'), '-v', 'error', '-nostdin', '-threads', '4', '-ss', f'{s:.3f}', '-i', path, '-map', '0:v:0',
                                '-frames:v', '1', '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True)
            if r.returncode == 0 and len(r.stdout) >= W0 * H0 * 3:
                out.append(np.frombuffer(r.stdout[:W0 * H0 * 3], np.uint8).reshape(H0, W0, 3).copy())
    except OSError as e:
        return [], f'ffmpeg cannot run ({e}); set FFBIN to the folder of ffmpeg and ffprobe'
    if not out:
        err = r.stderr if isinstance(r.stderr, str) else r.stderr.decode(errors='replace')
        return [], f'ffmpeg gave no picture of the film: {err.strip()[:200]}'
    return out, None


def main(argv):
    import argparse, glob
    ap = argparse.ArgumentParser(description='Find the court lines of one film from its frames.')
    ap.add_argument('frames', nargs='*', help='frames in film order (a glob is fine)')
    ap.add_argument('--video', help='a film: frames are read from it by seeking')
    ap.add_argument('--out', help='court.json to write when the court is sure')
    ap.add_argument('--report', help='the whole report (always written)')
    ap.add_argument('--debug', help='a picture of the fitted court over the background')
    a = ap.parse_args(argv)
    files = sorted(sum((glob.glob(f) or [f] for f in a.frames), []))
    frames, why = video_frames(a.video) if a.video else (files, None)
    rep = find_court(frames)
    whole = rep.pop('_whole')
    if why:                                   # the film could not be read: say why, not only "too few frames"
        rep['detail'] = why; print(f'court_find: {why}', file=sys.stderr)
    if a.debug and whole.get('camera') is not None:
        idx = np.linspace(0, len(frames) - 1, min(15, len(frames))).astype(int)
        cv2.imwrite(a.debug, cv2.resize(draw(background([_load(frames[i]) for i in idx]), whole['camera'], whole.get('samples')), (960, 540)))
    if a.report: json.dump(rep, open(a.report, 'w'), indent=1)
    if a.out and rep['status'] == 'ok': json.dump(rep['court'], open(a.out, 'w'))
    print(json.dumps({k: rep.get(k) for k in ('status', 'reason', 'detail', 'confidence', 'moved_px')}))
    return 0 if rep['status'] == 'ok' else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))


