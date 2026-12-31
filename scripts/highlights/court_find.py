"""The court finder: the court lines of one film, found from its frames, not drawn by hand.

usage: court_find.py <frames ...> [--out match/court.json] [--report court-find.json] [--debug court-find.jpg]
       court_find.py --video <film> [same options]       (27 frames read from the film by seeking, 1920 wide, tone-mapped)
       court_find.py --video <film> --exact [--work dir] [same options]   (the exact camera and its drift track: see
       "the exact camera" below; env COURT_FF_WRAP: a command put before each ffmpeg, e.g. a lock)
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
import court_file, measured
from court_file import CoarseCourt, CourtError, NoCamera, load_court, turn_at     # one home for who reads a court (court_file.py)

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
FLOOR_STEP = 0.27        # ... or, in a second look (find_court), a floor that changes slowly on its way from the service line up to the foot: from one strip to the next
                         # by no more than this share of the whole change. A share, so the light and the colours are in it. A worn floor is sandy and bright near the
                         # phone and clean and dark at the net. A film from daylight to floodlights: the foot 1.4 to 1.8 tolerances off, the largest step 0.20 to 0.24
                         # of the change; rows of four films with a net's texture that are not the foot, over the net: 0.31 to 1.2. An edge is all of it in one or two
                         # strips. What passes is still judged by its walls
FLOOR_STRIPS = 30        # strips on that way, whatever its length in the picture (each 4 rows at the least, and FLOOR_LEAST strips, or it cannot be followed)
FLOOR_LEAST = 8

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
    """p = [f, X, Y, Z, yaw, pitch, roll, k1(, k2)]: the focal length in pixels, the lens's place in court metres,
    three angles in radians, and one number of barrel distortion (the wide lens), or two (the exact camera). The
    picture's centre is the principal point. nu: the court's own measures of the exact fit (NUISANCE), or None."""

    def __init__(self, p, size=(W0, H0)):
        p = list(p) + [0.0] * (8 - len(p)); self.p = np.asarray(p, float); self.size = size; self.nu = None; self.other = {}
        f, X, Y, Z, ya, pi, ro, self.k1 = self.p[:8]; self.k2 = float(self.p[8]) if len(self.p) > 8 else 0.0
        self.sag = NET_POST_Z - NET_MID_Z
        self.f = f; self.c = np.array([size[0] / 2, size[1] / 2])
        self.R = rot(ya, pi, ro); self.C = np.array([X, Y, Z]); self.t = -self.R @ self.C
        # the lens shows what lies a little beyond the picture's corner (from the picture's size and f, not a fixed
        # field), and never past the fold of a barrel bend (where the picture would turn back inwards)
        rd = math.hypot(size[0] / 2, size[1] / 2) / max(f, 1e-6); r = rd
        for _ in range(20): r = rd / max(1 + self.k1 * r * r + self.k2 * r ** 4, 0.05)
        self.r2_max = (1.15 * r) ** 2
        if self.k2:                                    # the first r^2 where the picture stops growing outwards
            roots = np.roots([5 * self.k2, 3 * self.k1, 1.0]); roots = roots[np.isreal(roots)].real; roots = roots[roots > 0]
            if len(roots): self.r2_max = min(self.r2_max, 0.95 * float(roots.min()))
        elif self.k1 < 0: self.r2_max = min(self.r2_max, 0.95 / (3 * -self.k1))

    def cam(self, P):
        P = np.atleast_2d(np.asarray(P, float))
        if P.shape[1] == 2: P = np.c_[P, np.zeros(len(P))]
        return (self.R @ P.T + self.t[:, None]).T

    def project(self, P, ok=False):
        """Court points (X, Y[, Z]) -> pixels. With ok=True also a mask of the points the lens can show."""
        q = self.cam(P); z = q[:, 2]; zs = np.where(z > 1e-6, z, 1e-6)
        n = q[:, :2] / zs[:, None]; r2 = (n ** 2).sum(1)
        uv = self.f * n * (1 + self.k1 * r2 + self.k2 * r2 * r2)[:, None] + self.c
        return (uv, (z > 0.3) & (r2 < self.r2_max)) if ok else uv

    def H(self):
        """Court metres (X, Y) on the floor -> picture pixels: the homography that is closest to the camera over the
        part of the floor in the picture (exact when k1 is 0)."""
        if self.k1 == 0 and self.k2 == 0:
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


ROUGH_NAMES = dict(service='near service line', centre='centre line', left='left wall foot', right='right wall foot', far_service='far service line', foot="net's foot")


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


PALE_S = [110]
PALE_S_WARM = 150


def white_map(bg, tophat=False):
    """How much each pixel looks like a painted line: bright against its neighbourhood, and pale. With tophat=True
    also the brightness top-hat alone (bright against its neighbourhood, of any colour). -> map or (map, top-hat)"""
    hsv = cv2.cvtColor(bg, cv2.COLOR_BGR2HSV)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
    th = cv2.morphologyEx(hsv[..., 2], cv2.MORPH_TOPHAT, k).astype(np.float32)
    pale = np.clip((PALE_S[0] - hsv[..., 1].astype(np.float32)) / 50, 0, 1)
    return (th * pale, th) if tophat else th * pale


def background(frames):
    a = np.stack([cv2.resize(f, (W0, H0), interpolation=cv2.INTER_AREA) if f.shape[:2] != (H0, W0) else f for f in frames])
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


def find_net(bg, svc, ctr, n=NET_TRIES, follow=False):
    """The net from the picture, with no camera: its foot (where the mesh ends on the floor) and its band (white or
    black, printed or not). Both are lines parallel to the service line on the court; each is searched as one line
    over the columns around the centre line (the median along the line: a post, a bench or printing does not carry
    it). A foot is a step up in brightness with the floor's colour under it and the mesh's fine texture over it
    (a shadow's edge or a floor mark has floor on both sides, an edge in the hall behind has no floor under it); the
    clearest one first. follow: the floor's colour may change on its way from the service line to the foot, a little at a
    time (goes_on, FLOOR_STEP); without it the floor at the foot must look as it does at the service line. Its band is the lowest strong bright stripe and the lowest strong dark stripe (each strong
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

    def goes_on(Y, rows, below):
        """The floor from 4 rows under the foot (its colour there: below) all the way down to where f0 was measured at the service line: no edge on that way."""
        k = min(FLOOR_STRIPS, (rows - 4) // 4)
        if k < FLOOR_LEAST: return False
        cut = np.linspace(4, rows, k + 1).round().astype(int)
        S = np.array([np.median(np.concatenate([lab[Y(d), xs] for d in range(a, b, max(1, (b - a) // 6))]), 0) for a, b in zip(cut, cut[1:])] + [f0])
        return np.linalg.norm(np.diff(S, axis=0), axis=1).max() <= FLOOR_STEP * np.linalg.norm(below - f0)

    def mesh_edge(i):
        """The step times how much finer the texture is above it than below it, when the floor's colour is below it
        (the mesh ends on the floor); else 0. The texture is taken 6 to 18 px from the edge (the bottom cord and the
        edge itself are textured too). A floor mark or a shadow's edge has the floor on both sides; an edge in the
        hall behind the court has no floor under it."""
        Y = lambda d: (yc[i] + d + fm[i] * (xs - xc)).round().astype(int).clip(0, H0 - 1)
        up = np.median([tex[Y(d), xs] for d in range(-18, -6)]); dn = np.median([tex[Y(d), xs] for d in range(4, 16)])
        below = np.median(np.concatenate([lab[Y(d), xs] for d in range(4, 16)]), 0)
        if up < MESH_TEX * dn or np.linalg.norm(below - f0) > FLOOR_NEAR * ftol and not (follow and goes_on(Y, int(T[1]) - 12 - yc[i], below)): return 0.0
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

def find_lines(bg, follow=False):
    """The lines that start everything: the near service line, the centre line, the net's foot and its band ('tape'). follow: as in find_net.
    -> ([lines of each net candidate, the clearest first], white map, threshold) or (reason, ...)"""
    w, th = white_map(bg, tophat=True); t = _thresh(w)
    svc = find_service_line(w, t, near_floor=th)
    if svc is None: return 'service', w, t
    ctr = find_centre_line(w, t, svc['line'])
    if ctr is None: return 'centre', w, t
    nets = find_net(bg, svc['line'], ctr['line'], follow=follow)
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


def solve(bg, follow=False):
    """One background picture -> {'ok', 'reason', 'detail', 'camera', 'samples', 'checks', 'marks'}.
    follow: only for a second look, after the first look of the whole step was refused (find_court, find_court_exact). When the lines give no sure court, the
    net may then stand on a floor that changes on its way there (find_net). That counts only when it passes every check; else the answer is that of the first look."""
    out = _solve(bg)
    if not follow or out['ok'] or out['detail'] in ('no service line', 'no centre line'): return out
    again = _solve(bg, True)
    if not again['ok']: return out
    again['checks']['floor_followed'] = True; return again


def _solve(bg, follow=False):
    if bg.shape[:2] != (H0, W0): bg = background([bg])
    cands, w, t = find_lines(bg, follow)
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
    out.update(camera=best['cam'], samples=best['obs'], marks=line_marks(best['lines']), band_colour=best['lines']['tape'].get('colour'))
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
    if cam.k2: c['camera']['k2'] = round(cam.k2, 6)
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


def find_court(frames, parts=3, per_part=15, follow=True):
    """frames: pictures of one film in its order (paths or BGR arrays, any size of 16:9). Each part of the film gives
    a background (the median of up to per_part of its frames, so the players vanish) and a court; the court of the
    whole film is the median of all of them. -> the report (see the top of this file).
    follow: when that gives no sure court because the lines or the walls were not found, the whole of it again with solve(follow=True): 'floor_followed' in the
    report. A film that the first look is sure of never gets a second one, and neither does a phone that moved or a film whose parts give different courts: a
    second look finds what was not seen, it does not overrule what was."""
    rep = _find_court(frames, parts, per_part, solve)
    if not follow or rep['status'] == 'ok' or rep['reason'] in ('moved', 'too_few_frames') or (rep.get('spread_px') or 0) > MAX_SPREAD: return rep
    again = _find_court(frames, parts, per_part, lambda bg: solve(bg, True))
    return dict(again, floor_followed=True) if again['status'] == 'ok' else rep


def _find_court(frames, parts, per_part, solve):
    """One look of find_court; solve: how one background picture is read."""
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
        report.update(status='ok', confidence=whole['confidence'], court=court_file.coarse(dict(court_fields(whole['camera']), confidence=whole['confidence'])))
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
            r = subprocess.run(_ffwrap() + [_ffbin('ffmpeg'), *measured.ARGS, '-v', 'error', '-nostdin', '-threads', '4', '-ss', f'{s:.3f}', '-i', path, '-map', '0:v:0',
                                '-frames:v', '1', '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, env=measured.env())
            if r.returncode == 0 and len(r.stdout) >= W0 * H0 * 3:
                out.append(np.frombuffer(r.stdout[:W0 * H0 * 3], np.uint8).reshape(H0, W0, 3).copy())
    except OSError as e:
        return [], f'ffmpeg cannot run ({e}); set FFBIN to the folder of ffmpeg and ffprobe'
    if not out:
        err = r.stderr if isinstance(r.stderr, str) else r.stderr.decode(errors='replace')
        return [], f'ffmpeg gave no picture of the film: {err.strip()[:200]}'
    return out, None


# ---------------------------------------------------------------------------------------------------------------
# the exact camera (23 December 2026): native-resolution crops of a steady stretch, more features, a drift track
#
# The court above is found on a 1920 px median of the whole film. That is good to about 4 px at 4K, and 10 to 14 px
# at the far corners, for two reasons that a hand calibration of IMG_7826 measured: a phone on a suction mount
# creeps (6 to 16 px at 4K over 85 minutes, so a median of the whole film smears every edge), and the near lines
# alone leave the focal length and the distance from the glass weakly fixed. find_court_exact():
# 1. samples the film every EX_STEP s at full resolution in a few high, textured, static places (drift_boxes) and
#    registers them (phase correlation of their high-pass picture) against one sample: the usable time (the samples
#    that show the same picture) and its steadiest EX_STRETCH s (steady_stretch). Low sun or a shadow on the lines can spoil
#    a stretch that is steady, so when its camera is not sure the next steadiest is tried (EX_TRIES). Only when none of them gives a camera a second look
#    goes over them again: there the net may stand on a floor that changes its colour on the way (solve, follow), and a white stripe on the net's band
#    is not taken for the far service line behind it (exact_camera, band). A film that the first look is sure of never gets one;
# 2. takes the median of EX_FRAMES frames of that stretch, as tiles of a quarter of the picture each, never a whole
#    frame in Python (median_tiles, TileStore); the court finder above runs again on its 1920 px picture;
# 3. measures every feature at full resolution near where that camera puts it (measure_features): the near and
#    far service lines (the far one through the mesh: a high percentile along the line skips the dark strands),
#    the centre line on both sides of the net, the side-wall feet and the far wall's foot (the edge where the
#    floor's colour ends), the net's foot (the middle of its dark bottom cord) and the top edge of its band (Z 0.92 m
#    at the posts and 0.88 m at the centre, whatever the band's own height), the two far corners (the court side of
#    the dark corner post, X 0 and 10 m at Y 20 m), and vertical edges (posts, glass frames) as plumb lines: each has
#    one free place and no height, so no glass, fence or panel size is assumed;
# 4. fits focal length, place, three angles and one lens bend to them, with the principal point at the centre
#    (fit_exact), twice (measure again at the fitted camera), and sets outliers aside. Each wall foot gets a free inset
#    of up to INSET_MAX: on IMG_7826 the edges found lie 1 to 9 cm off the wall's plane (a kick plate, a frame), and
#    with no inset they pulled the far corners 5 to 7 px off while the fit itself looked better. A real court is not
#    the book's court: its length, width, lines and net (NUISANCE) and a second bend term have a prior each, and one is
#    freed when the film asks for it clearly (EX_FREE);
# 5. states how sure it is (bootstrap, uncertainty): the spread always holds all those measures and the second bend
#    term, a line measured off as a whole or not parallel to itself (LINE_BIAS), and what each family of features moves when it is left out, so
#    not only the noise of the points. floor_px and lines_px say what that means in the picture. Then it says when it
#    failed (exact_judge): a feature group missing (no far corner included), a held-in error or a spread too large, a
#    line off as a whole, families that do not agree, the near half against the far half (split_check: two cameras
#    from no common feature), or a camera off the lines that the whole film's rough court saw, by more than three times what
#    that court is itself (rough_fit), or by more than 15 cm on the floor at one of them (rough_lines). The rough court of the stretch starts
#    the fit, so it proves nothing and is not asked. The whole film's can be wrong itself (it holds the time before play):
#    then a second one, of the times whose picture lies like the stretch's, is the witness (first_camera). Where the net's band covers the far service
#    line, that line proves nothing: the far end must be seen, the length must be the book's, no white line may lie beside the band (open_line), and the file
#    states no error for the floor behind it (hidden_floor). A failure is "not sure", never a confident wrong camera;
# 6. keeps the place and fits a small turn (yaw, pitch, roll) and a small change of the focal length to each sample
#    (Tracker): the shifts of the high, far boxes, and the place of the court's own lines in boxes on the floor
#    (floor_boxes: the service lines and their T, the net's foot and top, the far corner posts; where the exact camera puts
#    them, so no hand marks). A line is measured by its shape, against the same line in the stretch's median, and says
#    something only across itself: more or less light does not move it. The side walls' feet are not used: their edge
#    jumps 2 to 5 px between plate, frame and shadow. The focal length is needed: on three films it rose 0.30 to 0.51% in
#    the first 10 minutes, and turns alone left 1 to 4 px on the near lines. More than EX_F_MAX is not a warm lens: no turn;
# 7. takes the median turn of each EX_BLOCK s block, cut in two where its samples turn more than EX_BLOCK_PX: "drift", and
#    judges the block by agreement (judge_block): one bad near box, or a quarter of them, is dropped; fewer than
#    EX_NEAR_MIN good ones cannot tell a turn from a slide; and the best slide (each way alone, and any direction) that the
#    lines ask for must be small. The block then states its error (err_px): the line error of the largest slide that would still
#    pass, the noise of its rows, and the spread of the camera. It is exact only when that keeps every painted line, across itself, within half
#    its width of where the camera puts it (EX_LINE_CM, 2.5 cm; what that is in px follows from this film's camera: promise_rows). A block that
#    does not pass is halved, and what is left has no camera. A knock is a step: more frames are read until it is known to EX_JUMP_S (locate_jumps), the track
#    is cut there (track_pieces) and nothing is interpolated across it. A piece with fewer than four samples of the regular step is no camera
#    (EX_PIECE_BLOCKS): it does not show that the phone was at rest;
# 8. where the first camera does not hold for longer (a slide), fits the camera again from step 2 on a steady stretch of
#    that time, with the place free (refit): the same exact_judge, and the same lens (same_lens). A fit that does not pass
#    leaves that time without a camera. "cameras" and a block's "cam" say which camera a time has, "pieces" how well each
#    piece's lines agree (rms_px, near_px) and its stated error (the worst block's: err_px, any court line; err_cm at err_at, the worst
#    painted line across itself; err_floor, cm at the places of err_floor_at), "no_camera_s" the times without one and why.
#    camera_at(doc, t) gives the camera of any film time (linear inside a piece, None elsewhere), load_camera and
#    court_file.load_court the same for the readers.
# court.json says "accuracy": "exact" with accuracy_px beside it (the worst err_px; court_file.error_px gives that of a time) and accuracy_cm at
# accuracy_at (the worst err_cm; court_file.floor_error gives the cm at any place and time: what a call of a ball in or out needs), or "coarse" (find_court alone, or the fallback of
# film_report.py), whose confidence is never high. court_file.py is the one reader.
#
# Measured on three films (no hand marks used; points.json of the hand calibration of IMG_7826 for the score only): see
# handoff/film-reports/court-repair/run7-report.md. The far wall's foot is usually set aside (seen through
# the mesh, its edge is not the foot).
#
# Any camera (the owner, 23 December 2026: every match is filmed by another player, phone and place). This part
# finds place, focal length, bend and the picture's size from the picture: the fit's bounds allow any place (inside
# or outside the court, a corner, a side, up to 25 m high), any yaw, pitch from 45 up to 85 down, roll 45; the
# start camera is only a start. The groups are chosen by what this film shows (a group out of the picture or
# without a clear edge is not used, and the report names it: not_used), and the checks ask for kinds of feature
# (lines across at two places, a line along, a corner), not for named near or far parts. camera_support() says
# what the place can support (floor depth per pixel at the service lines and back walls, hidden floor).
# Tests with synthetic cameras far from the present one: test_court_find.AnyCamera and ExactPicture.
# What is still assumed (each a limit of this file, not of the court):
# - the start: find_court() above finds the court only from behind a back glass looking along the court (its line
#   search, its priors PRIOR and camera_check, a 16:9 landscape picture of 1920x1080). From a corner, a side or in
#   portrait it is "not sure", so the exact camera does not run: a clear failure, not a wrong court;
# - the principal point is the picture's centre; one bend term, or two when the film asks for it; a lens
#   wider than EX_MAX_HFOV is "not sure";
# - a court near the standard one (NUISANCE says how near): 10 x 20 m, lines at 3.05 / 10 / 16.95 m, the net 0.92 m
#   at the posts and 0.88 m at the centre. A net some cm off moves f and the height together, and few films can tell:
#   the stated spread holds it. A dark post at each corner whose court side is the corner (no glass, fence or panel
#   size is used);
# - the net's band is taken as its top 5 cm in camera_support (the band's height is not measured);
# - inside a piece the phone holds its place. A slide under about 1 cm can pass for a turn, and the stated error (err_px) holds
#   what it does to the lines: 5 to 9 px (4K) on the near ones, 1 to 2 cm. A slide so large that the rough court of the film's parts moves
#   (find_court: "moved") stops the exact camera before it starts;
# - a far corner is found by one dark edge above the floor (corner posts): another edge there can pass for it;
# - the court looks the same from both ends and in a mirror: X 0 is the picture's left and Y 0 the near end, by
#   agreement, not by measurement. A mirrored film gives a mirrored court;
# - pixel sizes of searches and limits scale with the picture's width against 3840 px.
#
# All pixel numbers of this part are of the film's own size (3840x2160 for a 4K film) unless named otherwise.

import bisect, copy, os, shlex, subprocess, tempfile, shutil
from collections import OrderedDict

EX_STEP = 30.0           # s between drift samples
EX_STRETCH = 300.0       # s: the steady stretch the camera is fitted on
EX_FRAMES = 15           # frames in the stretch's median
EX_BLOCK = 300.0         # s: one block of the drift track
EX_STEADY_PX = 1.0       # the steady stretch moves this much at the most (peak to peak, any box), else a note
EX_MATCH = 0.3           # phase correlation response under this: the sample does not show the same picture
EX_GAP = 3               # samples: a run of samples that do not match, up to this long, does not end the usable time
EX_MAX_RMS = 1.5         # px: the held-in error of all features at the most
EX_MAX_GROUP = 2.5       # px: the held-in error of one feature group at the most
EX_MAX_DROP = 0.35       # share of a needed group's samples that the fit may set aside as outliers
EX_SD = dict(Z=0.03, Y=0.10, f=0.012, pitch=0.19)   # stated spread at the most (bootstrap): metres, share of f, degrees. What
                         # its readers can live with (a body 10 m away: 12 cm), not what a film gives: the spread holds
                         # the court's own tolerances (NUISANCE; a net 2 cm off alone moves f by 0.3%). The pitch: a
                         # camera that looks 17 deg down pays 1.2% of f with 0.19 deg of pitch, and the picture stays
EX_BOOT = 100            # bootstrap fits
EX_MAX_HFOV = 110.0       # deg across the picture: a wider lens is "not sure" (one distortion term, see exact_plausible)
EX_FLOOR_SD = 2.0        # px at 4K: the spread of the painted lines' picture, across the line, at its worst supported
                         # place: half the width of a 5 cm line 15 m away (lines_px of uncertainty)
EX_COARSE_PX = 40.0      # px at 4K: a floor that spreads more than this in the picture is known no better than by a rough court
EX_ROUGH = 3.0           # a rough court that did not start the fit: the exact camera may lie this many times farther off the lines that court saw than the
                         # court itself does, or they are not one court (rough_fit). Right cameras: 1.0 to 1.7 on drawn courts, 1.4 to 2.5 on four
                         # films. Wrong ones that pass every other check: a court 35 cm too narrow 4.3, side walls taken half a metre too wide 4.7
EX_ROUGH_PX = 0.5        # px at 1920: ... whose own distance counts as this at the least: its lines are measured no better
EX_ROUGH_CM = 15.0       # cm on the floor: ... and no line on the floor that court saw may lie farther than this from the camera's, across the line, in the
                         # mean of its samples: a wall's foot is the edge of a plate or a frame up to INSET_MAX off the wall, the other lines less. A rough
                         # court with a lot of noise is no excuse: the noise of 20 to 60 samples leaves their mean alone
EX_ROUGH_LINE_PX = 3.0   # px at 1920: ... where that many cm are less than this, this: an edge of the rough finder's (the net's foot, 0.1 to 0.25 px for a
                         # cm) lies up to 2 px off on four films
EX_GROUP_BIAS = 1.5      # px at 4K: the even part (offset, slope, bow) of one line's error at the most: three times EX_BIAS
EX_LOO_MAX = 3.0         # sigmas: one feature family left out moves the camera more than this: the features do not agree
EX_BLOCK_PX = 1.0        # px at 4K: a drift block whose samples turn more than this from its median is cut in two
EX_BOX_DEPTH = 6.0       # m: the high drift boxes are this far away or more: a slide of the phone moves them little
EX_NEAR_MIN = 2          # near boxes at the least that a drift block must have measured and that agree, or it is not sure
EX_NEAR_CM = 2.0         # px at 4K: a court line is near when a slide of 1 cm moves its picture this much or more (a 4K
                         # 0.5x lens: nearer than 8 m; a longer lens: farther)
EX_NEAR_PX = 1.5         # px at 4K: a near line that stays this far from the block's turn (the median of its samples) is bad: a
                         # shadow, a player, or a slide. One bad box, or a quarter of them, is dropped (judge_block)
EX_SLIDE = (0.01, 0.01, 0.01)   # m: the unit of a slide of the phone (across, along, down). A block whose lines ask for half of
                         # it in one of these ways has no camera. (Along the court it was 2 cm: slides of 9 to 12 mm passed, and
                         # put the near service line up to 6 px off)
EX_UNIT = np.array([1.0, 1.0, 1.0, 1.0, *EX_SLIDE])      # a turn (radians), the share of f, and a slide in its units
EX_SLIDE_ANY = 0.75      # ... or for this much of it in any direction (7.5 mm). Under this lies what still rows read by themselves: up to
                         # 0.69 on the films measured, whose lines then lie right to 1 px. Over it a slide costs the near line 0.6 px per mm
EX_LINE_CM = 2.5         # cm: what "exact" promises: every painted line lies, across itself, within half its width (5 cm) of where the
                         # camera puts it: the drawn line is inside the paint. What that is in px follows from the film's own camera
EX_LINE_PX = 2.6         # px at 4K: ... or within this, where half the paint is less than this in the picture: a far line is a blur, not paint. On two
                         # films whose far service line stands free of the net's band it is 0.9 px of paint and 5.3 to 6.2 px of picture (at half its height)
FLOOR_AT = (tuple(float(x) for x in range(11)), (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 2.8, SVC_Y, 3.5, 4.5, 6.0, 8.0, NET_Y, 13.5, FAR_SVC_Y, FAR_Y))
                         # X and Y (m) of the floor places where a piece of the track states its error in cm (court_file.floor_error reads between them)
EX_NOISE_PX = 0.15       # px at 4K: the noise of a row of a block at the least, however well few rows agree (a line's place in a median of
                         # still samples)
EX_F_SD = 0.003          # the focal length grows by about this share while a phone warms up (0.30 to 0.51% in the first 10 minutes on
                         # three films, near and far alike): a prior of the drift fit, which never counts as an outlier (_robust)
EX_F_MAX = 0.01          # ... and never by more than this from the camera's: another focal length is a zoom, a crop or another lens, not drift. A
                         # plastic lens grows about 0.026% a degree (its index falls 1e-4 and it swells 7e-5 a degree: book values), so
                         # this is 38 degrees; focus from far to 3 m adds 0.1 to 0.2%
EX_TURN_SD = (10.0, 10.0, 10.0, EX_F_SD)   # the prior of a sample's turn (radians: free) and of its share of f
EX_ROW_PX = 0.5          # px at 4K: the noise of one line's place in the drift fit (its softening, and the slide's stated spread)
EX_ROWS = 8              # numbers (a line's place, a high box's x or y) that a drift sample needs at the least
EX_AGREE = 0.65          # share of them within 1.5 EX_DRIFT_FIT of the sample's turn, or the sample is not used
EX_TRIES = 4             # steady stretches at the most that the first camera is tried on, the steadiest first
EX_REFITS = 4            # new fits at the most for the times where the first camera does not hold (a slide)
EX_LENS = 0.004          # a new fit is of the same phone: its focal length within 3 spreads and this share of the first one's
EX_JUMP_PX = 2.0         # px at 4K: neighbour samples whose turns differ by more (at the picture's corners) hold a jump; more
                         # frames are read between them until the step is found (locate_jumps). A creep is under 1 px
EX_JUMP_S = 1.0          # s: a jump is known to this; the film time inside has no camera
EX_JUMP_FRAMES = 80      # frames at the most that locate_jumps reads
EX_JUMP_KEEP = 3         # samples: a last piece after a jump that is shorter is left out of the track
EX_PIECE_BLOCKS = 2      # blocks: a piece of the track holds this many at the least, each of 2 samples of the regular step (the fewest that judge_block takes:
                         # one can hold a person before the lines). A block says where the phone was in the middle of it, not that it stood still; only a
                         # second one shows the same place again. So 4 samples, 90 s from the first to the last at 30 s a step. The samples that locate_jumps
                         # adds do not count: they are there because the phone moved, and they let a phone that slides look like many short rests
EX_DRIFT_FIT = 1.0       # px (of the film in solve_turn and refine_turn, at 4K in Tracker.sample): a drift sample whose boxes do not agree with one rotation within this is not used
EX_PLUMB_RMS = 1.0       # px: a plumb line that fits worse is set aside (it is optional)
TOP_SAG = NET_POST_Z - NET_MID_Z
# what the groups give, whatever the camera's place: lines across the court at known Y (the length's scale), lines
# along it (the direction across), the corners (the width: a wall's foot edge may lie inside its wall)
ACROSS = {'near_service': SVC_Y, 'net_foot': NET_Y, 'net_top': NET_Y, 'far_service': FAR_SVC_Y}
ALONG = ('centre_near', 'centre_far', 'wall_left_near', 'wall_left_far', 'wall_right_near', 'wall_right_far')
PAINT = ('near_service', 'far_service', 'centre_near', 'centre_far')   # painted lines: many outliers here is not sure
FAR_END = ('wall_far', 'corner_left', 'corner_right')        # what shows the court's far end when the net's band hides the far service line ...
EX_FAR_END = 2           # ... so many of them at the least, and then no white line on the floor beside the band (open_line)
EX_LENGTH = 0.10         # m: ... and with the length of the court free in the fit it comes out this near to the book's (asked_length), one sd of what a court may differ
                         # (NUISANCE): without the far line only the net and the far end hold it. A film: 0.06. Drawn courts of 1280 to 3840 px: 0.00 to 0.06 for a right
                         # one; one of 19.8 m 0.11 to 0.14 (at 1280 px 0.06: within its noise, and its lines still within the stated error), of 19.7 or 20.3 m 0.11 to 0.22
EX_BEFORE_PX = 1920      # a wider film got its exact court before anybody asked if the band hides that line: what its first look measures and accepts there stays as it was,
                         # but for a stripe beside the band with all the contrast of paint: that is another line. (Two such films: 0.3 and 0.4, their worst parts 0.8; drawn: 2.4 to 2.9)
EX_SEEN = 10             # places (0.1 m apart) where the far service line should lie free of the band, in the picture: with so many it must be measured there
EX_OPEN_LINE = 0.4       # such a line: a stripe with this share of the contrast that a painted line has at that place, or more. Drawn courts of 1280 to 3840 px in daylight,
                         # dusk and yellow light: 0.0 to 0.2 without a line there, 0.43 to 3 with one; a film with a worn floor 0.2 to 0.35 (night). The measure is the picture's
                         # own paint against its own floor (own_paint), thinner where 5 cm are less than the picture's blur (PAINT_BLUR): no grey levels
OPEN_WIDE = 0.6          # ... that goes over this share of the court's width or more
PAINT_BLUR = (5.0, 1.2)  # px at 4K, and px of the film: the width of a thin line's picture. On two 4K films the far line, 0.9 px of paint, is 5.3 to 6.2 px wide
OPEN_LEVEL = 1.0         # ... and a painted line there must be this many levels of the 8-bit picture over the floor, or the picture cannot show it
OPEN_PLACES = 10         # places across the court, at the least, and rows of floor beside the band (px), or the picture cannot show it either
OPEN_ROWS = 4            # (px of a film of 1920 px or less; of a wider one so many more as it is wider, for its blur is)
OPEN_NEAR = 1.5          # m behind the net: nearer than this the net's own foot and cord lie
BAND_BLUR = 3.0          # px at 4K (and 2 px of the film): a thin line this near the band's edge is one blur with it
EX_TOP_KEEP = 0.5        # the net's top with less of its samples kept than this is set aside (fit_robust)
CORNERS = ('corner_left', 'corner_right', 'corner_near_left', 'corner_near_right')


def _ffwrap():
    """A command that ffmpeg runs under (COURT_FF_WRAP, e.g. a lock so that one 4K decode runs at a time), or none."""
    return shlex.split(os.environ.get('COURT_FF_WRAP', ''))


def kept_frame(folder, t):
    """Where the whole decoded frame at film time t is kept, in a folder that belongs to one film (film_report.py writes it for the steady check, Film4K.grab
    crops it for the drift samples: the same times, so the film is read once). The name is the time as ffmpeg gets it."""
    return os.path.join(folder, f'{max(0.0, t):.3f}.mkv')


class Film4K:
    """A film read at its own size, as crops: ffmpeg crops (and tone-maps an HDR film) and writes small PNGs; no
    whole frame of the film comes into Python. t is the film time in seconds (pts, as ffmpeg seeks).
    kept: a folder with frames of this film that were read before (kept_frame); a time that is not there is read from the film."""

    def __init__(self, path, work, kept=None):
        self.path, self.work, self.kept = path, work, kept; self.reads = 0      # reads: how often grab() read the film itself
        r = subprocess.run([_ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                            'format=duration:stream=width,height,color_transfer', '-of', 'json', path], capture_output=True, text=True)
        info = json.loads(r.stdout or '{}'); st = (info.get('streams') or [{}])[0]
        self.dur = float(info['format']['duration']); self.size = (int(st['width']), int(st['height']))
        trc = st.get('color_transfer'); self.trc = trc if trc in ('arib-std-b67', 'smpte2084') else None
        self.n = 0

    def tone(self):
        return (f',zscale=tin={self.trc}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,{_hdr_tail()},format=yuv420p'
                if self.trc else '')

    def grab(self, t, boxes, keep=False):
        """Crops (x, y, w, h; even numbers) of the frame at t -> [BGR arrays] (or the PNG paths with keep), or None."""
        self.n += 1; tag = f'g{self.n}'; n = len(boxes)
        files = [os.path.join(self.work, f'{tag}_{i}.png') for i in range(n)]
        g = [f'[0:v]split={n}' + ''.join(f'[s{i}]' for i in range(n))]
        for i, (x, y, w, h) in enumerate(boxes):
            g.append(f'[s{i}]crop={w}:{h}:{x}:{y}{self.tone()}[o{i}]')
        film = _ffwrap() + [_ffbin('ffmpeg'), *measured.ARGS, '-v', 'error', '-nostdin', '-y', '-threads', '4', '-ss', f'{max(0.0, t):.3f}', '-i', self.path]
        k = kept_frame(self.kept, t) if self.kept else None; ways = [film]
        if k and os.path.isfile(k): ways.insert(0, [_ffbin('ffmpeg'), *measured.ARGS, '-v', 'error', '-nostdin', '-y', '-threads', '4', '-i', k])      # one frame, not the film: no lock
        for way in ways:
            self.reads += way is film; cmd = way + ['-filter_complex', ';'.join(g)]
            for i, f in enumerate(files): cmd += ['-map', f'[o{i}]', '-frames:v', '1', f]
            r = subprocess.run(cmd, capture_output=True, env=measured.env()); done = r.returncode == 0 and all(os.path.isfile(f) for f in files)
            if done: break
            for f in files:
                if os.path.isfile(f): os.remove(f)
        if not done: return None
        if keep: return files
        out = [cv2.imread(f) for f in files]
        for f in files: os.remove(f)
        return out

    def small(self, t):
        """The frame at t made W0 px wide by ffmpeg (BGR), or None."""
        vf = f'scale={W0}:{H0}:flags=area' + self.tone()
        r = subprocess.run(_ffwrap() + [_ffbin('ffmpeg'), *measured.ARGS, '-v', 'error', '-nostdin', '-threads', '4', '-ss', f'{max(0.0, t):.3f}', '-i', self.path, '-map', '0:v:0',
                                        '-frames:v', '1', '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, env=measured.env())
        return np.frombuffer(r.stdout[:W0 * H0 * 3], np.uint8).reshape(H0, W0, 3).copy() if r.returncode == 0 and len(r.stdout) >= W0 * H0 * 3 else None


class TileStore:
    """A picture kept as tiles on disk (PNG); crop() reads only the tiles it needs and keeps a few in memory."""

    def __init__(self, paths, size, keep=4):
        self.paths = paths; self.size = size; self.rows = len(paths); self.cols = len(paths[0])
        self.xs, self.ys = cuts(size[0], self.cols), cuts(size[1], self.rows); self.cache = OrderedDict(); self.keep = keep
        self.margin = max(8, round(40 * size[0] / 3840.0))          # px: a sample nearer to the picture's edge is not used (_inside)

    def tile(self, r, c):
        k = (r, c)
        if k in self.cache: self.cache.move_to_end(k); return self.cache[k]
        im = self.paths[r][c] if isinstance(self.paths[r][c], np.ndarray) else cv2.imread(self.paths[r][c])
        w, h = self.xs[c + 1] - self.xs[c], self.ys[r + 1] - self.ys[r]          # a film with an odd number of columns or rows: ffmpeg's crop leaves out the last one
        if im.shape[:2] != (h, w): im = cv2.copyMakeBorder(im[:h, :w], 0, max(0, h - im.shape[0]), 0, max(0, w - im.shape[1]), cv2.BORDER_REPLICATE)
        self.cache[k] = im
        while len(self.cache) > self.keep: self.cache.popitem(last=False)
        return im

    def crop(self, x0, y0, w, h):
        """The picture's pixels x0 .. x0+w, y0 .. y0+h (zero outside the picture)."""
        out = np.zeros((h, w, 3), np.uint8)
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(self.size[0], x0 + w), min(self.size[1], y0 + h)
        if X1 <= X0 or Y1 <= Y0: return out
        for r in range(bisect.bisect_right(self.ys, Y0) - 1, bisect.bisect_left(self.ys, Y1)):
            for c in range(bisect.bisect_right(self.xs, X0) - 1, bisect.bisect_left(self.xs, X1)):
                t = self.tile(r, c); tx, ty = self.xs[c], self.ys[r]
                a, b = max(X0, tx), max(Y0, ty); e, d = min(X1, self.xs[c + 1]), min(Y1, self.ys[r + 1])
                out[b - y0:d - y0, a - x0:e - x0] = t[b - ty:d - ty, a - tx:e - tx]
        return out

    def small(self, width=W0):
        """The whole picture made small (width px wide, INTER_AREA), tile by tile; in one piece when its tiles are not all alike. A picture that is 16:9 but
        for a rounded side (1366 x 768, 1920 x 1088; film_report.landscape) gets the rows of 16:9, which the rough finder reads."""
        s = width / self.size[0]; h = self.size[1] * s; near = abs(h / (width * 9 / 16) - 1) <= 0.02; h = int(round(width * 9 / 16 if near else h))
        if len(set(np.diff(self.xs))) > 1 or len(set(np.diff(self.ys))) > 1 or near and int(round(self.ys[1] * s)) * self.rows != h:
            return cv2.resize(self.crop(0, 0, *self.size), (width, h), interpolation=cv2.INTER_AREA)
        tw, th = int(round(self.xs[1] * s)), int(round(self.ys[1] * s))
        out = np.zeros((th * self.rows, tw * self.cols, 3), np.uint8)
        for r in range(self.rows):
            for c in range(self.cols):
                out[r * th:(r + 1) * th, c * tw:(c + 1) * tw] = cv2.resize(self.tile(r, c), (tw, th), interpolation=cv2.INTER_AREA)
        return out


def cuts(n, k):
    """Where k tiles of a side of n px begin, and its end: all of an even width (an ffmpeg crop of a film with halved colour takes no other), the last one with what is
    left over. -> k + 1 numbers"""
    t = n // k // 2 * 2 if k > 1 else n; return [t * i for i in range(k)] + [n]


def tile_boxes(size, grid=4):
    X, Y = cuts(size[0], grid), cuts(size[1], grid); return [[(a, c, b - a, d - c) for a, b in zip(X, X[1:])] for c, d in zip(Y, Y[1:])]


def median_tiles(film, times, work, log=None):
    """The median of the frames at `times`, as a TileStore of grid x grid tiles (PNG files in work/median)."""
    boxes = tile_boxes(film.size); flat = [b for row in boxes for b in row]
    got = []
    for k, t in enumerate(times):
        f = film.grab(t, flat, keep=True)
        if f is not None: got.append(f)
        if log: log(f'median: frame {k + 1}/{len(times)} at {t:.0f} s')
    if len(got) < 3: return None
    os.makedirs(os.path.join(work, 'median'), exist_ok=True)
    paths = [[None] * len(boxes[0]) for _ in boxes]
    for i in range(len(flat)):
        stack = np.stack([cv2.imread(g[i]) for g in got])
        r, c = divmod(i, len(boxes[0])); p = os.path.join(work, 'median', f'r{r}_c{c}.png')
        cv2.imwrite(p, np.median(stack, 0).astype(np.uint8)); paths[r][c] = p
        del stack
        for g in got: os.remove(g[i])
    return TileStore(paths, film.size)


def scaled(cam, size):
    """The same camera for a picture of another size (16:9 both): f scales, nothing else."""
    s = size[0] / cam.size[0]; p = cam.p.copy(); p[0] *= s; c = Camera(p, size); c.sag = cam.sag; c.nu = cam.nu; c.other = {}; return c


# ----- sampling across a line

def _strip(store, c, t, along, half):
    """The picture around the point c: rows across the line (offset -half .. half px along the normal), columns along
    it (-along .. along px along t). The normal is t turned a quarter clockwise: down for a line to the right. Rows
    that leave the picture are cut off (a line near the picture's edge keeps the rows inside).
    -> (O x A x 3 float array, offsets) or None when the point itself is too near the edge"""
    t = np.asarray(t, float); t = t / np.linalg.norm(t); n = np.array([-t[1], t[0]])
    a = np.arange(-along, along + 1, dtype=float); o = np.arange(-half, half + 1, dtype=float)
    X = c[0] + o[:, None] * n[0] + a[None, :] * t[0]; Y = c[1] + o[:, None] * n[1] + a[None, :] * t[1]
    inside = ((X >= 0) & (X <= store.size[0] - 1.001) & (Y >= 0) & (Y <= store.size[1] - 1.001)).all(1)
    if not inside[half]: return None
    lo = half; hi = half
    while lo > 0 and inside[lo - 1]: lo -= 1
    while hi < len(o) - 1 and inside[hi + 1]: hi += 1
    if hi - lo < 6: return None
    X, Y, o = X[lo:hi + 1], Y[lo:hi + 1], o[lo:hi + 1]
    x0, y0 = int(math.floor(X.min())) - 2, int(math.floor(Y.min())) - 2
    x1, y1 = int(math.ceil(X.max())) + 3, int(math.ceil(Y.max())) + 3
    img = store.crop(x0, y0, x1 - x0, y1 - y0)
    out = cv2.remap(img, (X - x0).astype(np.float32), (Y - y0).astype(np.float32), cv2.INTER_LINEAR)
    return out.astype(np.float32), o


def tophat(p, size):
    """A profile less its grey opening: what is left are bright stripes narrower than `size` px."""
    k = max(3, int(round(size)) | 1); q = np.asarray(p, np.float32).reshape(-1, 1)
    return (q - cv2.morphologyEx(q, cv2.MORPH_OPEN, np.ones((k, 1), np.uint8), borderType=cv2.BORDER_REPLICATE)).ravel()


def _gray(s): return s @ np.array([0.114, 0.587, 0.299], np.float32)


def _reduce(v, pct):
    return np.median(v, 1) if pct is None else np.percentile(v, pct, axis=1)


def stripe_at(p, o, lo, hi, bright=True, min_prom=12.0):
    """The middle of the strongest stripe whose peak is in lo..hi (offsets): the two half-maximum crossings.
    -> (offset, width, prominence) or None"""
    q = np.asarray(p, float) * (1 if bright else -1); m = (o >= lo) & (o <= hi)
    if m.sum() < 3: return None
    idx = np.where(m)[0]; i = int(idx[np.argmax(q[m])]); base = float(np.percentile(q, 20)); prom = float(q[i] - base)
    if prom < min_prom: return None
    half = base + prom / 2; li, ri = i, i
    while li > 0 and q[li] > half: li -= 1
    while ri < len(q) - 1 and q[ri] > half: ri += 1
    if li == 0 or ri == len(q) - 1 or q[li] > half or q[ri] > half: return None
    xl = o[li] + (half - q[li]) / max(q[li + 1] - q[li], 1e-9) * (o[li + 1] - o[li])
    xr = o[ri - 1] + (q[ri - 1] - half) / max(q[ri - 1] - q[ri], 1e-9) * (o[ri] - o[ri - 1])
    return 0.5 * (xl + xr), xr - xl, prom


def edge_at(p, o, lo, hi, sign=1, min_step=3.0):
    """The strongest step in lo..hi: sign 1 a rise along the offsets, -1 a fall. Sub-pixel (parabola).
    -> (offset, strength per px) or None"""
    q = cv2.GaussianBlur(np.asarray(p, np.float64).reshape(-1, 1), (1, 5), 0.8).ravel()
    g = np.gradient(q) * sign; m = (o >= lo) & (o <= hi); m[[0, -1]] = False
    if m.sum() < 3: return None
    idx = np.where(m)[0]; i = int(idx[np.argmax(g[m])])
    if g[i] < min_step: return None
    a, b, c = g[i - 1], g[i], g[i + 1]; den = a - 2 * b + c
    d = 0.5 * (a - c) / den if abs(den) > 1e-9 else 0.0
    return float(o[i] + np.clip(d, -0.5, 0.5)), float(g[i])


# ----- the features

def _dir(cam, P, dP):
    """The picture point of P and the unit direction of the picture of the step dP there."""
    q = cam.project(np.array([P, np.add(P, dP)], float)); d = q[1] - q[0]
    return q[0], d / (np.linalg.norm(d) + 1e-12)


def _inside(store, q):
    m = store.margin; return m <= q[0] < store.size[0] - m and m <= q[1] < store.size[1] - m


def _band_rows(cam, x, band_h):
    """The rows of the net's band at column x (its top as the camera puts it, down by band_h)."""
    X = np.linspace(0, 10, 81); Q = cam.project(np.c_[X, np.full(81, NET_Y), NET_POST_Z - TOP_SAG * (1 - ((X - 5) / 5) ** 2)])
    top = np.interp(x, Q[:, 0], Q[:, 1]); return top, top + band_h


def _foot_row(cam, x):
    Q = cam.project(np.c_[np.linspace(-1, 11, 61), np.full(61, NET_Y)]); return np.interp(x, Q[:, 0], Q[:, 1])


def _behind_net(cam, X, Y):
    """A floor point seen through the net's mesh: its ray from the camera crosses the net (Y 10 m, X 0..10) under
    the net's top. Any camera place: the camera on either side of the net, or beside it."""
    C = cam.C; dy = Y - C[1]
    if abs(dy) < 1e-9 or (C[1] - NET_Y) * (Y - NET_Y) >= 0: return False
    a = (NET_Y - C[1]) / dy; x = C[0] + a * (X - C[0]); z = C[2] * (1 - a)
    return 0.0 <= x <= 10.0 and 0.0 <= z <= NET_POST_Z - TOP_SAG * (1 - ((x - 5) / 5) ** 2)


def under_the_top(cam, q):
    """How far (px) under the net's top the net is where the ray of each picture point q (N x 2) meets it: 0 at the top edge, negative over the net. Any
    camera place, and with the lens bend. NaN: the ray does not meet the net between its posts, or the camera stands in the net's plane."""
    q = np.atleast_2d(np.asarray(q, float)); n = (q - cam.c) / cam.f; m = n.copy()
    for _ in range(20): r2 = (m ** 2).sum(1); m = n / np.maximum(1 + cam.k1 * r2 + cam.k2 * r2 * r2, 0.05)[:, None]
    d = np.c_[m, np.ones(len(m))] @ cam.R; out = np.full(len(q), np.nan)
    with np.errstate(divide='ignore', invalid='ignore'): P = cam.C + ((NET_Y - cam.C[1]) / d[:, 1])[:, None] * d
    ok = np.isfinite(P).all(1) & ((NET_Y - cam.C[1]) * d[:, 1] > 0) & (P[:, 0] >= 0) & (P[:, 0] <= 10)
    if not ok.any(): return out
    P = P[ok]; T = P.copy(); T[:, 2] = NET_POST_Z - TOP_SAG * (1 - ((P[:, 0] - 5) / 5) ** 2); out[ok] = np.linalg.norm(cam.project(P) - cam.project(T), axis=1) * np.sign(T[:, 2] - P[:, 2]); return out


def on_the_band(cam, q, band_h, edge=1):
    """Which picture points lie on the net's band (its measured height band_h px), or so near its edge that a thin line there is one blur with it (edge: this
    many times so near). -> mask"""
    u = under_the_top(cam, q); m = edge * (BAND_BLUR * cam.size[0] / 3840.0 + 2); return (u > -m) & (u < band_h + m)          # NaN: False


def far_line_places(cam):
    """The picture of the far service line, every 0.1 m of it that is in the picture. -> N x 2"""
    q, ok = cam.project(np.array([(x, FAR_SVC_Y, 0.0) for x in np.arange(0.2, 9.81, 0.1)]), ok=True); return q[ok & (q >= 0).all(1) & (q < cam.size).all(1)]


def band_hides(cam, band_h):
    """Does this camera put the far service line behind the net's band, in whole or in part? The camera alone decides, not the samples: a stripe that is found there
    is the band's own white, and where none is found (_measure_line leaves out the net's top edge) the line is hidden all the same."""
    return bool(on_the_band(cam, far_line_places(cam), band_h).any())


def hidden_floor(cam, band_h):
    """The floor that the net's band hides around the far service line. -> dict(y: from and to, m from the near end; depth_m: how deep it is at its deepest)"""
    Y = np.arange(NET_Y, FAR_Y + 1e-3, 0.01); D = []; E = []
    for x in np.arange(0, 10.01, 0.5):
        on = on_the_band(cam, cam.project(np.c_[np.full(len(Y), x), Y]), band_h)
        if on.any(): D.append(float(np.ptp(Y[on]))); E += [Y[on][0], Y[on][-1]]
    return dict(y=[round(float(min(E)), 2), round(float(max(E)), 2)], depth_m=round(max(D), 2)) if D else None


def in_hidden_floor(cam, P, band_h):
    """Which places of the floor (N x 3, m) lie in that zone, over the whole width of the court: the file states no error there. The far service line itself always does. -> mask"""
    a, b = (hidden_floor(cam, band_h) or dict(y=(FAR_SVC_Y, FAR_SVC_Y)))['y']; y = np.round(P[:, 1], 2); return (y >= min(a, FAR_SVC_Y)) & (y <= max(b, FAR_SVC_Y))


def behind_the_band(cam, groups, band_h):
    """Which samples of the far service line lie on the net's band, at places where the camera puts the line behind that band. -> mask (empty: no such line)"""
    g = groups.get('far_service'); L, on = cam.project(LINES3['far_service'], ok=True); L = L[on]
    if g is None or len(L) < 2: return np.zeros(0 if g is None else len(g['pts']), bool)
    return on_the_band(cam, g['pts'], band_h) & on_the_band(cam, L[((g['pts'][:, None] - L[None]) ** 2).sum(2).argmin(1)], band_h)


def off_the_band(cam, groups, band_h):
    """The far service line behind the net's band: from some heights of the phone (about 2.1 m) the band covers it from wall to wall, and the stripe that is found
    there is the band's own white. Such samples go out of the groups (behind_the_band). Every other sample stays and is judged, so a line that is seen anywhere else
    still speaks against the camera."""
    go = behind_the_band(cam, groups, band_h)
    if (~go).sum() >= 5: groups['far_service']['pts'] = groups['far_service']['pts'][~go]
    else: groups.pop('far_service', None)


def own_paint(store, cam):
    """The picture's own floor and paint: at places along a painted line of the near half that the camera sees, the colour in the middle of the stripe and beside
    it. -> (paint less floor (BGR), or None: no such stripe)"""
    for P3s, dA, side in (([(x, SVC_Y, 0.0) for x in np.arange(0.6, 9.41, 0.2) if abs(x - 5) > 0.35], (0.1, 0, 0), (0, 0.025, 0)), ([(5.0, y, 0.0) for y in np.arange(3.4, 8.01, 0.2)], (0, 0.1, 0), (0.025, 0, 0))):
        A = []
        for P in P3s:
            q, t = _dir(cam, P, dA)
            if not _inside(store, q): continue
            w = float(np.linalg.norm(np.diff(cam.project(np.array([np.subtract(P, side), np.add(P, side)])), axis=0)))
            S = _strip(store, q, t, 8, int(2.5 * w) + 8)
            if S is None: continue
            v, o = S; p = np.median(v, 1); near = np.abs(o) <= 0.5 * w + 3; i = np.flatnonzero(near)[int(np.argmax(p[near].sum(1)))]; A.append(p[i] - np.median(p[np.abs(o - o[i]) > 1.5 * w + 2], 0))
        if len(A) >= OPEN_PLACES:
            a = np.median(A, 0)
            if a.sum() > 0: return a
    return None


def open_line(store, cam, band_h):
    """Is there a white line across the court where a camera that puts the far service line behind the net's band says there is none? It looks over the net, to half
    a metre from the far wall, and under the band through the mesh, to OPEN_NEAR m behind the net. The rows of the floor are laid on each other over the whole width of
    the court, so sand, a torn mesh and noise average out and a line stays; the strands of the mesh stay too, but they are all alike, and a line stands over them.
    -> (the contrast of the strongest such stripe, 1: as a painted line of 5 cm has at that place in this picture; None, or why the picture cannot say it: that is not a no)"""
    sc = cam.size[0] / 3840.0; m = BAND_BLUR * sc + 2; a = own_paint(store, cam); blur = PAINT_BLUR[0] * sc + PAINT_BLUR[1]; Y = np.arange(NET_Y + 0.2, FAR_Y + 1.0, 0.02); best = 0.0; cannot = None
    if a is None: return best, 'no painted line of the near half shows what paint looks like in this picture'
    P = lambda x, y: cam.project(np.c_[np.full(len(y), x), y]); up = (P(5.0, [FAR_SVC_Y]) - P(5.0, Y))[:, 1]; rise = lambda y: np.interp(y, Y, up)          # px over the line, in the middle of the court
    for end, where in ((FAR_Y - 0.5, 'over the net'), (NET_Y + OPEN_NEAR, 'under the band')):
        lim = float(rise(end)); G = np.arange(0, abs(lim), 0.5) * np.sign(lim); H = []; judged = 0
        for x in np.arange(0.6, 9.41, 0.2):
            e = P(x, [FAR_SVC_Y, end]); q, t = _dir(cam, (x, FAR_SVC_Y, 0.0), (0.1, 0, 0)); n = np.array([-t[1], t[0]])
            S = _strip(store, q, t, 10, int(abs((e[1] - e[0]) @ n)) + 8) if _inside(store, e[0]) and _inside(store, e[1]) else None
            if S is None: continue
            v, o = S; u = under_the_top(cam, q + o[:, None] * n); c = v @ a / (a @ a); p = np.where(u >= band_h + m, _reduce(c, 75), _reduce(c, None)); p[(u > -m) & (u < band_h + m)] = np.nan
            at = (P(x, Y) - q) @ n; k = np.argsort(at); at = np.interp(o, at[k], up[k]); k = np.argsort(at); h = np.interp(G, at[k], p[k], left=np.nan, right=np.nan)
            if np.isfinite(h).sum() >= 2 * OPEN_ROWS: H.append(h - np.nanmedian(h))
        ok = np.isfinite(H).mean(0) >= OPEN_WIDE if len(H) >= OPEN_PLACES else np.zeros(1, bool)
        if ok.sum() < 2 * OPEN_ROWS: return best, f'{where} the floor in the open is too small in the picture ({len(H)} places across the court, {ok.sum() / 2:.0f} px of it)'
        G, M = G[ok], np.nanpercentile(np.array(H)[:, ok], 100 * (1 - OPEN_WIDE), axis=0); y = np.interp(G, up, Y); w = np.abs(rise(y + 0.025) - rise(y - 0.025)); full = np.minimum(1.0, w / blur)
        if np.median(full) * np.abs(a).max() < OPEN_LEVEL: return best, f'{where} a painted line would be {np.median(full) * np.abs(a).max():.1f} levels over the floor, {OPEN_LEVEL:.0f} at the least'
        for g, v, f, wide in zip(G, M, full, w):
            near = 0.7 * (blur + wide); far = near + max(4.0, 12 * sc); d = G - g          # a stripe stands over the rows on both sides of it, the highest of them
            if abs(g) < near: continue                       # the line itself, where the camera puts it: seen at the band's edge
            side = [M[z].max() if z.any() else None for z in ((d <= -near) & (d >= -far), (d >= near) & (d <= far))]
            if None in side:                                 # at the band's edge, or the zone's: there the rows go on as they do on the other side
                if side == [None, None]: continue
                k = np.argsort(d); b1, b2 = np.interp(np.array([near, 2 * near]) * (1 if side[0] is None else -1), d[k], M[k]); side = [side[side[0] is None], 2 * b1 - b2]
            judged += 1; best = max(best, float((v - max(side)) / f))
        if not judged or ok.sum() < 2 * OPEN_ROWS * 2 * sc: cannot = cannot or f'{where} the floor in the open is too narrow in the picture ({ok.sum() / 2:.0f} px of it, {judged} rows of it to compare)'
    return best, cannot


def top_points(n=61):
    """The top edge of the net's band: 0.92 m at the posts, 0.88 m at the centre (a parabola)."""
    X = np.linspace(0, 10, n); return np.c_[X, np.full(n, NET_Y), NET_POST_Z - TOP_SAG * (1 - ((X - 5) / 5) ** 2)]


LINES3 = {   # each line group as a court polyline (a little longer than what is measured)
    'near_service': _seg((-0.5, SVC_Y, 0), (10.5, SVC_Y, 0), 80),
    'far_service': _seg((-0.5, FAR_SVC_Y, 0), (10.5, FAR_SVC_Y, 0), 80),
    'centre_near': _seg((5, 2.5, 0), (5, 10.5, 0), 60),
    'centre_far': _seg((5, 9.5, 0), (5, 17.5, 0), 60),
    'wall_left_near': _seg((0, -0.5, 0), (0, 10.5, 0), 60), 'wall_right_near': _seg((10, -0.5, 0), (10, 10.5, 0), 60),
    'wall_left_far': _seg((0, 9.5, 0), (0, 20.5, 0), 60), 'wall_right_far': _seg((10, 9.5, 0), (10, 20.5, 0), 60),
    'net_foot': _seg((-0.5, NET_Y, 0), (10.5, NET_Y, 0), 80),
    'net_top': top_points(61),
    'wall_far': _seg((-0.5, FAR_Y, 0), (10.5, FAR_Y, 0), 80),
    'corner_left': _seg((0, FAR_Y, -0.5), (0, FAR_Y, 3.5), 40), 'corner_right': _seg((10, FAR_Y, -0.5), (10, FAR_Y, 3.5), 40),
    'corner_near_left': _seg((0, 0, -0.5), (0, 0, 3.5), 40), 'corner_near_right': _seg((10, 0, -0.5), (10, 0, 3.5), 40),
    'wall_near': _seg((-0.5, 0, 0), (10.5, 0, 0), 80),
}


def _smooth(p, sig):
    return cv2.GaussianBlur(np.asarray(p, np.float64).reshape(-1, 1), (1, 2 * int(3 * sig) + 1), sig).ravel() if sig > 0.3 else np.asarray(p, float)


def stripe_cands(p, o, lo, hi, w_lo, w_hi, min_prom, sig=0.8):
    """Bright stripes of a top-hat profile with their peak in lo..hi: the middle of the two half-maximum crossings,
    the width within w_lo..w_hi. -> [(offset, prominence)]"""
    q = _smooth(p, sig); out = []
    for i in range(1, len(q) - 1):
        if not (lo <= o[i] <= hi) or q[i] < min_prom or q[i] < q[i - 1] or q[i] < q[i + 1]: continue
        half = q[i] / 2; li, ri = i, i
        while li > 0 and q[li] > half: li -= 1
        while ri < len(q) - 1 and q[ri] > half: ri += 1
        if q[li] > half or q[ri] > half: continue
        xl = o[li] + (half - q[li]) / max(q[li + 1] - q[li], 1e-9); xr = o[ri - 1] + (q[ri - 1] - half) / max(q[ri - 1] - q[ri], 1e-9)
        if w_lo <= xr - xl <= w_hi: out.append((0.5 * (xl + xr), float(q[i])))
    return out


def edge_cands(p, o, lo, hi, sign, min_step, rel=0.3, sig=0.8):
    """Steps of one sign (1: a rise along the offsets) with their peak in lo..hi, at least rel of the strongest
    there. Sub-pixel (parabola). -> [(offset, strength per px)]"""
    q = _smooth(p, sig); g = np.gradient(q) * sign; m = (o >= lo) & (o <= hi)
    if m.sum() < 3: return []
    lim = max(min_step, rel * float(g[m].max())); out = []
    for i in range(1, len(g) - 1):
        if m[i] and g[i] >= lim and g[i] >= g[i - 1] and g[i] >= g[i + 1]:
            a, b, c = g[i - 1], g[i], g[i + 1]; den = a - 2 * b + c
            d = 0.5 * (a - c) / den if abs(den) > 1e-9 else 0.0
            out.append((float(o[i] + np.clip(d, -0.5, 0.5)), float(g[i])))
    return out


def _may_win(s, O, hyps, tol, span, eps=1e-4):
    """The tracks of pick_track that can be the best one, in their order. It scores all of them at once, a little less
    exactly than pick_track, and leaves out only a track that loses by more than `eps`: pick_track then tries the few that
    are left, and its answer is the same as with all of them. (One by one, this was most of the time of the drift track.)"""
    n = len(s); K = max(len(o) for o in O); Op = np.full((n, K), np.inf)
    for i, o in enumerate(O): Op[i, :len(o)] = o
    H = len(hyps); M = np.zeros((H, n)); far = np.ones(H, bool); sure = np.ones(H, bool); d = np.abs(np.diff(s)).max() if n > 1 else 0.0
    for m in (1, 2, 3):
        at = [k for k, h in enumerate(hyps) if len(h) == m]
        if not at: continue
        at = np.array(at); I = np.array([[i for i, _ in hyps[k]] for k in at]); x = s[I]; y = Op[I, np.array([[a for _, a in hyps[k]] for k in at])]
        if m == 1: M[at] = y; continue
        far[at] = np.ptp(x, 1) >= 0.1 * span                        # the same test as in pick_track, on the same numbers
        gap = np.min([np.abs(x[:, a] - x[:, b]) for a in range(m) for b in range(a)], 0); sure[at] = gap > 1e-3 * (np.abs(s).max() + 1)
        with np.errstate(all='ignore'):
            for a in range(m):
                w = np.ones((len(at), n))
                for b in range(m):
                    if b != a: w = w * (s[None] - x[:, b:b + 1]) / (x[:, a:a + 1] - x[:, b:b + 1])
                M[at] += w * y[:, a:a + 1]
    with np.errstate(all='ignore'):
        long = np.array([len(h) > 1 for h in hyps]); over = np.zeros(H)
        if n > 1: over = np.maximum(np.abs(np.diff(M, axis=1)).max(1) - 0.05 * d - 1e-9, np.ptp(M, 1) - 4 * tol - 0.02 * span)
        over = np.where(long, over, -np.inf); r = np.abs(Op[None] - M[:, :, None]).min(2)
        lo, hi = (r <= tol - eps).sum(1), (r <= tol + eps).sum(1); mean = np.where(r <= tol, np.abs(M), 0).sum(1) / np.maximum(hi, 1)
    good = far & sure & (over < -eps); top = lo[good].max() if good.any() else 0
    first = mean[good & (lo == hi) & (lo == top)].min(initial=np.inf)
    out = far & (~sure | ((over <= eps) & (hi >= top) & ~((lo == hi) & (hi == top) & (mean > first + eps))))
    return [h for h, k in zip(hyps, out) if k]


def pick_track(s, cands, tol, n_hyp=400, seed=0):
    """Of the candidates of each sample (offsets across the predicted line, at places s along it), the ones that
    form one smooth track: the line (offset against s) through two candidates that most samples have a candidate
    within tol of (of equal ones, the one nearest the prediction, offset 0), then a quadratic through those.
    -> per sample the chosen candidate's index, or -1"""
    s = np.asarray(s, float); n = len(s); have = [i for i in range(n) if cands[i]]
    if len(have) < 3: return np.full(n, -1)
    rng = np.random.default_rng(seed); O = [np.array([c[0] for c in cands[i]]) if cands[i] else np.zeros(0) for i in range(n)]

    def score(model):
        r = np.array([np.abs(O[i] - model[i]).min() if len(O[i]) else np.inf for i in range(n)])
        ok = r <= tol; return int(ok.sum()), -float(np.abs(model[ok]).mean()) if ok.any() else 0.0, ok
    best = None
    hyps = [((i, a),) for i in have for a in range(len(O[i]))]                          # flat tracks
    for k in range(n_hyp):
        m = 2 if k % 2 else 3
        if len(have) < m: continue
        pick = rng.choice(have, m, replace=False); hyps.append(tuple((int(i), int(rng.integers(len(O[i])))) for i in pick))
    span = max(np.ptp(s), 1.0)
    for h in _may_win(s, O, hyps, tol, span):
        x = np.array([s[i] for i, _ in h]); y = np.array([O[i][a] for i, a in h])
        if len(h) == 1: model = np.full(n, y[0])
        else:
            if np.ptp(x) < 0.1 * span: continue
            c = np.polyfit(x, y, len(h) - 1); model = np.polyval(c, s)
            if np.abs(np.diff(model)).max() > 0.05 * np.abs(np.diff(s)).max() + 1e-9 or np.ptp(model) > 4 * tol + 0.02 * span: continue
        sc_ = score(model)
        if best is None or sc_[:2] > best[0][:2]: best = (sc_, model)
    if best is None: return np.full(n, -1)
    (_, _, ok), model = best
    for _ in range(2):
        if ok.sum() >= 6:
            idx = np.where(ok)[0]; y = np.array([O[i][np.argmin(np.abs(O[i] - model[i]))] for i in idx])
            c = np.polyfit(s[idx], y, 2 if ok.sum() >= 10 else 1); model = np.polyval(c, s)
        _, _, ok = score(model)
    return np.array([int(np.argmin(np.abs(O[i] - model[i]))) if ok[i] else -1 for i in range(n)])


def _measure_line(store, cam, name, P3s, dPs, kind, search, band_h, sc, colour='bright'):
    """One line group: at each court point of P3s, a strip across the picture of the line (dPs: a court step along
    the line, and one into the side the normal must point to); in each, the candidates (stripes or steps); then the
    candidates that form one track (pick_track). -> (N x 2 points, N strengths)"""
    lab = lambda a: cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    Q, N, C = [], [], []
    for P, (dA, dN) in zip(P3s, dPs):
        q, t = _dir(cam, P, dA)
        if not _inside(store, q): continue
        _, nn = _dir(cam, P, dN); n = np.array([-t[1], t[0]])
        if n @ nn < 0: t = -t; n = -n
        mesh = _behind_net(cam, P[0], P[1]); cands = []
        if kind == 'stripe':
            # the width the paint should have here (5 cm), to know a line from a wider stripe
            q1, q2 = cam.project(np.array([np.add(P, np.multiply(dN, -0.25)), np.add(P, np.multiply(dN, 0.25))]))
            w_exp = float(np.linalg.norm(q2 - q1)); half = int(search + 3 * w_exp + 8)
            S = _strip(store, q, t, int(max(8, min(24, 1.5 * w_exp))), half)
            if S is not None:
                v, o = S; p = tophat(_reduce(_gray(v), 75 if mesh else None), 2.5 * w_exp + 5 * sc + 2)
                if mesh:                                                  # not the band's own top edge
                    pts = q[None, :] + o[:, None] * n[None, :]
                    p = np.where(np.abs(poly_dist(cam.project(LINES3['net_top']), pts)) < 3 * sc + 2, 0.0, p)
                cands = stripe_cands(p, o, -search, search, max(1.0, 0.4 * w_exp - 2), 2.2 * w_exp + 4, 6.0, max(0.7, w_exp / 6))
        elif kind == 'wall':
            S = _strip(store, q, t, 10 if mesh else 6, int(search + 14))
            fq = cam.project([np.add(P, np.multiply(dN, 8.0))])[0]          # the floor 0.8 m inside the wall
            F = _strip(store, fq, t, 4, 4)
            if S is not None and F is not None:
                v, o = S; f0 = np.median(lab(F[0]).reshape(-1, 3), 0)
                p = _reduce(np.linalg.norm(lab(v) - f0, axis=2), 20 if mesh else None)
                cands = edge_cands(p, o, -search, search, -1, 1.5)
        elif kind == 'cord':
            S = _strip(store, q, t, 12, int(search + 12))
            if S is not None:
                v, o = S; p = _reduce(_gray(v), None)
                cands = stripe_cands(tophat(-p, 30 * sc), o, -search, search, 1.0, 26 * sc, 5.0)     # a dark stripe
                # the cord, not the mesh's first strand just over it: of candidates this close, the strongest
                cands = [c for c in cands if not any(abs(c[0] - d[0]) < 3 * sc + 1 and d[1] > c[1] for d in cands)]
        elif kind == 'top':
            S = _strip(store, q, t, 22, int(search + 10))
            if S is not None:
                v, o = S; p = _reduce(_gray(v), 85 if colour == 'bright' else 15)
                cands = edge_cands(p, o, -search, search, 1 if colour == 'bright' else -1, 2.0)
        elif kind == 'corner':      # where two walls meet: the court side of the dark corner post, a rise into the court
            S = _strip(store, q, t, 6, int(search + 6))
            if S is not None:
                v, o = S; p = _reduce(_gray(v), None)
                cands = edge_cands(p, o, -search, search, 1, 2.0)
        else:
            raise ValueError(kind)
        Q.append(q); N.append(n); C.append(cands)
    if not Q: return np.zeros((0, 2)), np.zeros(0)
    Q = np.array(Q); N = np.array(N); d = Q[-1] - Q[0]; d = d / (np.linalg.norm(d) + 1e-9); along = Q @ d
    pick = pick_track(along, C, (2.0 + 0.05 * search / max(sc, 0.5)) * max(sc, 0.5))
    P = np.array([Q[i] + C[i][k][0] * N[i] for i, k in enumerate(pick) if k >= 0]).reshape(-1, 2)
    S = np.array([C[i][k][1] for i, k in enumerate(pick) if k >= 0])
    if len(S) >= 4:                                          # weak samples go: an opening, a shadow, a player's leg
        k = S >= 0.35 * np.median(S); P, S = P[k], S[k]
    return P, S


def band_height(store, cam, colour, sc):
    """The band's height in px near the centre of the net: from its top edge down to where the band's colour ends
    (the most band-like pixel of each row: printing on the band does not end it). -> px"""
    hs = []
    lab = lambda a: cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    for X in np.linspace(2, 8, 13):
        if abs(X - 5) < 0.4: continue
        P = (X, NET_Y, NET_POST_Z - TOP_SAG * (1 - ((X - 5) / 5) ** 2))
        q, t = _dir(cam, P, (0.1, 0, 0))
        if not _inside(store, q): continue
        S = _strip(store, q, t, 22, int(70 * sc))
        if S is None: continue
        v, o = S; p = _reduce(_gray(v), 85 if colour == 'bright' else 15); sg = 1 if colour == 'bright' else -1
        a = edge_at(p, o, -14 * sc, 14 * sc, sg, 2.0)
        if a is None: continue
        L = lab(v); i0 = int(np.argmin(np.abs(o - (a[0] + 3 * sc))))
        f0 = np.median(L[i0:i0 + max(2, int(3 * sc))].reshape(-1, 3), 0)
        D = np.percentile(np.linalg.norm(L - f0, axis=2), 20, axis=1)
        b = edge_at(D, o, a[0] + 4 * sc, a[0] + 60 * sc, 1, 1.0)
        if b is not None: hs.append(b[0] - a[0])
    return float(np.median(hs)) if hs else 12.0 * sc


def find_plumbs(small, cam_small, sc, min_run=40):
    """Vertical edges in the small picture (1920 wide): posts, glass frames, door frames. For each wall (X 0, X 10,
    Y 20) and each place along it, the picture of a vertical line from 0.05 to 4.5 m: the longest run of samples where
    the brightness has a step across it of one sign. No height is used: the run only says where to look.
    -> [{'wall', 's', 'P' (picture points of the run, small picture), 'sign'}]"""
    g = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.0)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 8
    H, W = g.shape; Z = np.linspace(0.05, 4.5, 160); found = []
    for wall, s_rng in (('X0', np.arange(-0.5, 21.0, 0.02)), ('X10', np.arange(-0.5, 21.0, 0.02)), ('Y20', np.arange(-0.5, 10.5, 0.01)),
                        ('Y0', np.arange(-0.5, 10.5, 0.01))):
        for s in s_rng:
            B = _plumb_base(wall, s)
            Q, ok = cam_small.project(np.c_[np.full(len(Z), B[0]), np.full(len(Z), B[1]), Z], ok=True)
            ok &= (Q[:, 0] > 3) & (Q[:, 0] < W - 4) & (Q[:, 1] > 3) & (Q[:, 1] < H - 4)
            if ok.sum() < 10: continue
            Q = Q[ok]; d = np.gradient(Q, axis=0); d /= np.linalg.norm(d, axis=1)[:, None] + 1e-9
            n = np.c_[-d[:, 1], d[:, 0]]; Qi = Q.round().astype(int)
            e = gx[Qi[:, 1], Qi[:, 0]] * n[:, 0] + gy[Qi[:, 1], Qi[:, 0]] * n[:, 1]
            step = np.linalg.norm(Q[-1] - Q[0]) / max(len(Q) - 1, 1)
            for sign in (1, -1):
                on = e * sign > 4.0; best, cur, b0, c0 = 0, 0, 0, 0
                for i, v in enumerate(on):
                    if v: cur += 1; c0 = c0 if cur > 1 else i
                    else: cur = 0
                    if cur > best: best, b0 = cur, c0
                if best * step >= min_run:
                    seg = slice(b0, b0 + best)
                    found.append(dict(wall=wall, s=float(s), P=Q[seg], sign=sign, score=float(best * step * np.median(np.abs(e[seg])))))
    # one candidate per edge in the picture: the best of all that lie within 3 px of each other over their run
    found.sort(key=lambda c: -c['score']); out = []
    for c in found:
        mid = c['P'][len(c['P']) // 2]
        if any(abs(np.interp(mid[1], o['P'][:, 1][::-1] if o['P'][0, 1] > o['P'][-1, 1] else o['P'][:, 1],
                             o['P'][:, 0][::-1] if o['P'][0, 1] > o['P'][-1, 1] else o['P'][:, 0]) - mid[0]) < 4
               and o['P'][:, 1].min() - 5 <= mid[1] <= o['P'][:, 1].max() + 5 for o in out): continue
        out.append(c)
        if len(out) >= 30: break
    return out


def refine_plumb(store, c, sc, search):
    """A plumb candidate at full resolution: the edge position in rows along it every 8 px, then a straight line.
    -> picture points (N x 2) of the edge, or None"""
    P = c['P'] * sc; L = np.linalg.norm(P[-1] - P[0])
    if L < 60 * sc: return None
    k = np.linspace(0, 1, max(8, int(L / (8 * sc))))
    pts = []
    for a in k:
        q = P[0] * (1 - a) + P[-1] * a; t = (P[-1] - P[0]) / L
        S = _strip(store, q, t, 3, int(search + 6))
        if S is None: continue
        v, o = S; p = _reduce(_gray(v), None)
        nrm = np.array([-t[1], t[0]])
        # the sign of the step in the small picture was along its own normal; this one is the same direction
        r = edge_at(p, o, -search, search, c['sign'], 2.0)
        if r is not None: pts.append(q + r[0] * nrm)
    if len(pts) < 8: return None
    pts = np.array(pts); L2, keep = robust_line(pts, 1.0)
    if L2 is None or keep.sum() < 8: return None
    pts = pts[keep]; d = np.abs(pts @ L2[:2] + L2[2])
    if np.sqrt(np.mean(d ** 2)) > 0.6 or np.linalg.norm(pts[-1] - pts[0]) < 60 * sc: return None
    return pts


def measure_features(store, cam, colour='bright', search=None, small=None, band_h=None):
    """Every feature group near where cam (the film's own size) puts it. -> {name: group}; a group is
    {'kind': 'line', 'P3': court polyline, 'pts'} or {'kind': 'plumb', 'wall', 's', 'pts'}."""
    sc = store.size[0] / 3840.0; s = (search if search is not None else 18.0) * sc
    if band_h is None: band_h = band_height(store, cam, colour, sc)
    out = {}
    X = np.arange(0.2, 9.81, 0.1); Xs = X[np.abs(X - 5) > 0.35]
    plan = {
        'near_service': ([(x, SVC_Y, 0.0) for x in np.arange(0.1, 9.91, 0.1) if abs(x - 5) > 0.35], ((0.1, 0, 0), (0, -0.1, 0)), 'stripe'),
        'far_service': ([(x, FAR_SVC_Y, 0.0) for x in Xs], ((0.1, 0, 0), (0, -0.1, 0)), 'stripe'),
        'centre_near': ([(5.0, y, 0.0) for y in np.arange(3.4, 9.61, 0.1)], ((0, 0.1, 0), (0.1, 0, 0)), 'stripe'),
        'centre_far': ([(5.0, y, 0.0) for y in np.arange(10.4, 16.61, 0.15)], ((0, 0.1, 0), (0.1, 0, 0)), 'stripe'),
        'wall_left_near': ([(0.0, y, 0.0) for y in np.arange(0.3, 9.61, 0.2)], ((0, 0.1, 0), (0.1, 0, 0)), 'wall'),
        'wall_right_near': ([(10.0, y, 0.0) for y in np.arange(0.3, 9.61, 0.2)], ((0, 0.1, 0), (-0.1, 0, 0)), 'wall'),
        'wall_left_far': ([(0.0, y, 0.0) for y in np.arange(10.4, 19.71, 0.2)], ((0, 0.1, 0), (0.1, 0, 0)), 'wall'),
        'wall_right_far': ([(10.0, y, 0.0) for y in np.arange(10.4, 19.71, 0.2)], ((0, 0.1, 0), (-0.1, 0, 0)), 'wall'),
        'net_foot': ([(x, NET_Y, 0.0) for x in np.arange(0.3, 9.71, 0.2) if abs(x - 5) > 0.3], ((0.1, 0, 0), (0, -0.1, 0)), 'cord'),
        'net_top': ([(x, NET_Y, NET_POST_Z - TOP_SAG * (1 - ((x - 5) / 5) ** 2)) for x in np.arange(0.3, 9.71, 0.2) if abs(x - 5) > 0.3],
                    ((0.1, 0, 0), (0, 0, -0.1)), 'top'),
        'wall_far': ([(x, FAR_Y, 0.0) for x in np.arange(0.3, 9.71, 0.2)], ((0.1, 0, 0), (0, -0.1, 0)), 'wall'),
        'corner_left': ([(0.0, FAR_Y, z) for z in np.arange(0.1, 1.51, 0.05)], ((0, 0, 0.1), (0.1, 0, 0)), 'corner'),
        'corner_right': ([(10.0, FAR_Y, z) for z in np.arange(0.1, 1.51, 0.05)], ((0, 0, 0.1), (-0.1, 0, 0)), 'corner'),
        'corner_near_left': ([(0.0, 0.0, z) for z in np.arange(0.1, 1.51, 0.05)], ((0, 0, 0.1), (0.1, 0, 0)), 'corner'),
        'corner_near_right': ([(10.0, 0.0, z) for z in np.arange(0.1, 1.51, 0.05)], ((0, 0, 0.1), (-0.1, 0, 0)), 'corner'),
        'wall_near': ([(x, 0.0, 0.0) for x in np.arange(0.3, 9.71, 0.2)], ((0.1, 0, 0), (0, 0.1, 0)), 'wall'),
    }
    for name, (P3s, dP, kind) in plan.items():
        P, S = _measure_line(store, cam, name, P3s, [dP] * len(P3s), kind, s, band_h, sc, colour)
        if len(P) >= 5: out[name] = dict(kind='line', P3=LINES3[name], pts=P)
    if small is not None:
        cs = scaled(cam, (small.shape[1], small.shape[0])); k = 0
        for c in find_plumbs(small, cs, sc):
            pts = refine_plumb(store, c, store.size[0] / small.shape[1], 8.0 * sc)
            if pts is None: continue
            out[f'plumb_{k}'] = dict(kind='plumb', wall=c['wall'], s=c['s'], pts=pts); k += 1
    return out, band_h


# ----- the fit

def _plumb_base(wall, s):
    return (0.0, s) if wall == 'X0' else (10.0, s) if wall == 'X10' else (s, FAR_Y) if wall == 'Y20' else (s, 0.0)


def _plumb3(wall, s):
    Z = np.linspace(-1.0, 6.0, 15)
    B = _plumb_base(wall, s)
    return np.c_[np.full(15, B[0]), np.full(15, B[1]), Z]


WALL_PLANE = {'wall_left_near': 'X0', 'wall_left_far': 'X0', 'wall_right_near': 'X10', 'wall_right_far': 'X10', 'wall_far': 'Y20',
              'wall_near': 'Y0', 'net_foot': 'Z'}    # net_foot: the middle of its cord lies above the floor by its own amount
LIFT_RANGE = (-0.02, 0.04)  # m: the net's cord, its middle above the floor (a few cm; more would trade with the camera)
INSET_MAX = 0.15          # m: a wall's foot edge may lie this far inside (or outside) the wall's plane; a wall group
                          # whose fit wants more is not the wall's foot and is set aside


def _inset(P3, plane, d):
    """A wall's court polyline moved d m into the court (the edge seen at its foot need not be the plane: a kick
    plate, a frame, a gap in the turf)."""
    P3 = np.array(P3, float)
    if plane == 'X0': P3[:, 0] += d
    elif plane == 'X10': P3[:, 0] -= d
    elif plane == 'Y0': P3[:, 1] += d
    elif plane == 'Z': P3[:, 2] += d
    else: P3[:, 1] -= d
    return P3


# The court is not exactly the book's, and a net hung 2 cm off or a court of 19.90 m once gave a confident wrong
# camera (the review of 23 December 2026). So these measures can move in the fit, each held to the book by a prior: a
# measure one sd off costs what one sample 1 px off costs. A measure stays at the book's value until the samples ask
# for it (EX_FREE), because the near floor gets worse when all of them float; but the stated spread has all of them
# open, always. (name: sd)
NUISANCE = {
    'length': 0.10,        # m: the length less 20: the net moves half of it, the far service line and back wall all of it
    'width': 0.05,         # m: the width less 10 (the same share as the length): half of it at each side
    'near_line': 0.015,    # m: the near service line's place from the near glass, less 3.05
    'far_line': 0.02,      # m: the far service line's place from the far glass, less 3.05
    'centre_line': 0.015,  # m: the centre line's place across, off the middle
    'net_height': 0.02,    # m: the net's top, all of it, less 0.92 / 0.88
    'net_sag': 0.015,      # m: the net's sag at the centre, less 0.04
}
K2_SD = 0.005              # the second bend term's prior sd (it is freed when a film asks for more: EX_FREE)
INSET_SD = 0.087           # m: a wall foot edge anywhere within INSET_MAX (the sd of that even spread)
LIFT_SD = 0.015            # m: the net's cord, about the middle of LIFT_RANGE
EX_FREE = 9.0              # a measure is freed when it lowers the fit's error by this much (free_gains; 9: three sigma)
EX_LOO = 2.0               # sigmas: a feature family left out that moves the camera more than this is off (bootstrap)
EX_SIGMA = 1.0             # px at 4K: the noise of one of a group's 20 samples in the fit's balance against the priors;
                           # neighbour samples share their error, so this is more than their scatter (about 0.5 px)


EX_BIAS = 0.5              # px at 4K: a line's edge or middle measured off as a whole (a soft edge, a shadow along it): in
                           # the stated spread, and in what a freed measure must explain
# (offset, slope, bow) of a whole line's error, px at 4K (rms along the line), beside the noise of its samples: how a class of line is weighed by the
# judge and in the stated spread. A wall's offset is its inset's, but its foot edge runs between plate, frame and turf and is not
# parallel to the wall: slope and bow measured on three films (IMG_7826, IMG_7705, IMG_7788; each wall foot against the camera of
# all the other lines, less what chance gives). The other classes show about 0.3 px of each too; they stay at the offset alone, the stricter
# side: with their own slope the near half's check (split_check) no longer sees a near court 4% too large
LINE_BIAS = {'paint': (EX_BIAS, 0.0, 0.0), 'net': (EX_BIAS, 0.0, 0.0), 'corner': (EX_BIAS, 0.0, 0.0), 'wall': (EX_BIAS, 0.40, 0.35)}
FIT_BIAS = 0.25            # px at 4K: the same in the fit itself, where a wall's inset (an offset too) must not be lost in it


def line_class(name): return 'wall' if name.startswith('wall') else 'corner' if name.startswith('corner') else 'net' if name.startswith('net') else 'paint'


def line_shape(pts):
    """The offset, slope and bow of a line's errors as three orthonormal rows over its samples (fewer: zeros). -> 3 x N"""
    d = pts - pts.mean(0); t = d @ np.linalg.svd(d, full_matrices=False)[2][0]; out = np.zeros((3, len(t)))
    for i in range(min(3, len(t))):
        v = t ** i / max(np.abs(t).max(), 1e-9) ** i
        for _ in (0, 1): v = v - (out[:i] @ v) @ out[:i]
        out[i] = v / max(np.linalg.norm(v), 1e-12)
    return out


def _dims(P3, name, nu):
    """A group's court polyline moved to the court of the measures nu ({NUISANCE name: value})."""
    if not nu: return P3
    P3 = np.array(P3, float); L, hw = nu['length'], nu['width'] / 2
    if name == 'near_service': P3[:, 1] += nu['near_line']
    elif name == 'far_service': P3[:, 1] += L - nu['far_line']
    elif name.startswith('centre'): P3[:, 0] += nu['centre_line']
    elif name in ('net_foot', 'net_top'):
        P3[:, 1] += L / 2
        if name == 'net_top': P3[:, 2] += nu['net_height'] - nu['net_sag'] * (1 - ((P3[:, 0] - 5) / 5) ** 2)
    if name.startswith(('wall_left', 'corner_left', 'corner_near_left', 'X0')): P3[:, 0] -= hw
    if name.startswith(('wall_right', 'corner_right', 'corner_near_right', 'X10')): P3[:, 0] += hw
    if name in ('wall_far', 'corner_left', 'corner_right', 'Y20'): P3[:, 1] += L
    return P3


def _resid1(cam, name, g, s=0.0, inset=None):
    """The distances (px) of one group's points to the camera's picture of it."""
    if g['kind'] == 'line':
        P3 = _inset(g['P3'], WALL_PLANE[name], g.get('inset', 0.0) if inset is None else inset) if name in WALL_PLANE else g['P3']
        P3 = _dims(P3, name, cam.nu)
    else: P3 = _dims(_plumb3(g['wall'], s), g['wall'], cam.nu)
    Q, ok = cam.project(P3, ok=True)
    return poly_dist(Q[ok], g['pts']) if ok.sum() >= 2 else np.full(len(g['pts']), 500.0)


def _resid(cam, groups, svals):
    return {name: _resid1(cam, name, g, svals.get(name, 0.0)) for name, g in groups.items()}


class _Problem:
    """The least squares of the exact camera: the unknowns x = [f, place, angles, k1, k2, NUISANCE, each plumb line's
    place, each wall group's inset], the residuals (px, softened: far samples count less; then the priors) and their
    derivatives (numeric; a plumb line's place and an inset move only their own group)."""

    def __init__(self, groups, start, keep=None, bias=None):
        names = sorted(groups); keep = keep or {n: np.ones(len(groups[n]['pts']), bool) for n in names}
        self.G = {n: dict(groups[n], pts=groups[n]['pts'][keep[n]]) for n in names if keep[n].sum() >= 2}
        self.names = sorted(self.G); self.size = start.size; self.sag = start.sag
        self.plumbs = [n for n in self.names if self.G[n]['kind'] == 'plumb']
        self.planes = [n for n in self.names if n in WALL_PLANE]        # each wall group its own inset (its own edge)
        self.w = {n: math.sqrt(min(1.0, (8.0 if n in self.plumbs else 20.0) / len(self.G[n]['pts']))) for n in self.names}
        self.sig = EX_SIGMA * max(0.5, start.size[0] / 3840.0)
        # bias: all samples of a line may be off together (LINE_BIAS), so their common offset, slope and bow weigh less (the noise
        # whitened). The spread and the choice of what to free use it, never under half a pixel of the film itself (drawn 1280 and 1920 px
        # films: a far line thinner than a pixel is measured 0.3 to 0.6 px off as a whole); the fit itself counts the samples plainly
        self.white = {}
        for n in self.names:
            b = np.array((FIT_BIAS, 0.0, 0.0) if bias is None else np.array(bias[line_class(n)]) * EX_SIGMA / self.sig) if n not in self.plumbs else np.zeros(3); u = line_shape(self.G[n]['pts'])
            self.white[n] = (1 - 1 / np.sqrt(1 + len(self.G[n]['pts']) * (self.w[n] * b / EX_SIGMA) ** 2))[:, None] * u, u
        p0 = np.r_[start.p[:8], start.k2]; f0 = p0[0]; nn = len(NUISANCE)
        nu0 = np.array([(start.nu or {}).get(k, 0.0) for k in NUISANCE])
        nusd = np.array(list(NUISANCE.values()))
        isZ = np.array([WALL_PLANE[n] == 'Z' for n in self.planes], bool)
        # wide bounds: the start guess may be left for any place (inside or outside the court, a corner, a side,
        # high), any yaw, a pitch from up 45 to down 85 deg, a roll of 45 deg; f half to twice the start
        self.lo = np.r_[0.5 * f0, -25, -25, 0.1, p0[4] - 2 * math.pi, -0.8, -0.8, -0.5, -0.2, -4 * nusd,
                        np.full(len(self.plumbs), -30.0), np.where(isZ, LIFT_RANGE[0], -INSET_MAX)]
        self.hi = np.r_[2.0 * f0, 35, 45, 25, p0[4] + 2 * math.pi, 1.5, 0.8, 0.5, 0.2, 4 * nusd,
                        np.full(len(self.plumbs), 50.0), np.where(isZ, LIFT_RANGE[1], INSET_MAX)]
        self.x0 = np.clip(np.r_[p0, nu0, [groups[n].get('s', 0.0) for n in self.plumbs], [groups[n].get('inset', 0.0) for n in self.planes]],
                          self.lo + 1e-9, self.hi - 1e-9)
        self.nc = 9 + nn                                                # the unknowns that every group shares
        # the priors: index, mean, sd
        self.pr = [(8, 0.0, K2_SD)] + [(9 + i, 0.0, sd) for i, sd in enumerate(nusd)]
        k0 = self.nc + len(self.plumbs)
        self.pr += [(k0 + i, float(np.mean(LIFT_RANGE)) if z else 0.0, LIFT_SD if z else INSET_SD) for i, z in enumerate(isZ)]
        self.rows = {}; r = 0
        for n in self.names: self.rows[n] = slice(r, r + len(self.G[n]['pts'])); r += len(self.G[n]['pts'])
        self.nr = r
        self.open = {'k2': 8, **{k: 9 + i for i, k in enumerate(NUISANCE)}}      # the unknowns that stay at the book's value unless freed
        self.step = np.r_[1e-6 * f0, 1e-6, 1e-6, 1e-6, 1e-7, 1e-7, 1e-7, 1e-7, 1e-7, np.full(len(self.x0) - 9, 1e-6)]

    def camera(self, x):
        c = Camera(x[:9], self.size); c.sag = self.sag; c.nu = dict(zip(NUISANCE, (float(v) for v in x[9:self.nc]))); return c

    def own(self, n):
        """The index of the group's own unknown, or None."""
        return (self.nc + self.plumbs.index(n) if n in self.plumbs else self.nc + len(self.plumbs) + self.planes.index(n) if n in self.planes else None)

    def group(self, cam, n, x, d=0.0):
        k = self.own(n); v = 0.0 if k is None else x[k] + d
        r = _resid1(cam, n, self.G[n], s=v, inset=v) * self.w[n]
        r = np.sign(r) * np.sqrt(2 * (np.sqrt(1 + r * r) - 1))        # soft_l1: a far sample pulls no more than a near one
        a, u = self.white[n]; return r - (u @ r) @ a

    def prior(self, x): return np.array([self.sig * (x[k] - m) / sd for k, m, sd in self.pr])

    def res(self, x):
        cam = self.camera(x); return np.concatenate([self.group(cam, n, x) for n in self.names] + [self.prior(x)])

    def jac(self, x):
        r0 = self.res(x); J = np.zeros((len(r0), len(x)))
        for k in range(self.nc):
            y = x.copy(); y[k] += self.step[k]; J[:self.nr, k] = (self.res(y)[:self.nr] - r0[:self.nr]) / self.step[k]
        cam = self.camera(x)
        for n in self.names:
            k = self.own(n)
            if k is not None: J[self.rows[n], k] = (self.group(cam, n, x, self.step[k]) - r0[self.rows[n]]) / self.step[k]
        for i, (k, m, sd) in enumerate(self.pr): J[self.nr + i, k] = self.sig / sd
        return J


def fit_exact(groups, start, keep=None, free=(), max_nfev=200):
    """Least squares of f, place, angles, k1, each plumb line's place, and each wall group's inset (its foot edge may
    lie up to INSET_MAX off the wall's plane: no wall build is assumed), on the feature groups, from the camera
    `start` (the film's size). free: which of the court's own measures (NUISANCE) and 'k2' are fitted too; the others
    are the book's. Each group counts as at most 20 samples (a plumb line as 8). keep: {name: mask}.
    -> (camera with nu, {plumb name: s})"""
    from scipy.optimize import least_squares
    q = _Problem(groups, start, keep); x0 = q.x0.copy(); fix = [k for n, k in q.open.items() if n not in free]
    x0[fix] = 0.0; on = np.ones(len(x0), bool); on[fix] = False

    def full(v): x = x0.copy(); x[on] = v; return x
    r = least_squares(lambda v: q.res(full(v)), x0[on], jac=lambda v: q.jac(full(v))[:, on], bounds=(q.lo[on], q.hi[on]), x_scale='jac',
                      max_nfev=max_nfev, xtol=1e-9, ftol=1e-9)
    x = full(r.x); cam = q.camera(x); sv = {n: float(x[q.own(n)]) for n in q.plumbs}
    for n in q.plumbs: groups[n]['s'] = sv[n]
    for n in q.planes: groups[n]['inset'] = float(x[q.own(n)])
    return cam, sv


def asked_length(groups, keep, cam):
    """The court's length less the book's (m) when the samples are asked for it: the fit again from this camera, with the length free next to the measures that are."""
    free = [k for k, v in (cam.nu or {}).items() if v] + (['k2'] if cam.k2 else []); return fit_exact({n: dict(g) for n, g in groups.items()}, cam, keep, [*free, 'length'])[0].nu['length']


def free_gains(groups, keep, cam, free=()):
    """What each measure that is still the book's would gain when it is freed (one Gauss-Newton step): the fall of the
    fit's error, its prior paid, in units of one sample's error squared (9: three sigma). -> {name: gain}"""
    q = _Problem(groups, cam, keep, LINE_BIAS); J = q.jac(q.x0); r = q.res(q.x0); sig2 = max(q.sig ** 2, float(np.mean(r[:q.nr] ** 2)))
    on = np.ones(len(q.x0), bool); on[[k for n, k in q.open.items() if n not in free]] = False
    B = J[:, on]; B = B / np.maximum(np.linalg.norm(B, axis=0), 1e-12); U, sv, _ = np.linalg.svd(B, full_matrices=False); U = U[:, sv > 1e-9 * sv[0]]
    rp = r - U @ (U.T @ r); out = {}
    for n, k in q.open.items():
        if n in free: continue
        j = J[:, k] - U @ (U.T @ J[:, k]); out[n] = float((j @ rp) ** 2 / max(j @ j, 1e-12) / sig2)
    return out


def _families(q):
    """The groups that can be wrong together: each line group; the plumb lines of one wall (their places are free)."""
    fam = {}
    for n in q.names: fam.setdefault(n if n not in q.plumbs else 'plumbs_' + q.G[n]['wall'], []).append(n)
    return fam


def spread_parts(groups, keep, cam):
    """How far the camera can be off, from the fit's derivatives at its answer, with every measure of NUISANCE and k2
    open (within its prior), whether the fit freed it or not:
    - the covariance of the unknowns given the samples and the priors (EX_SIGMA px a sample, or the fit's own error
      when that is larger): what the film does not fix (the net's height, the court's length) is open in it;
    - 'open': the step from the fitted camera to the one with all measures open;
    - 'or_...': the step to the fit with another measure freed, when it explained the samples nearly as well (fit_robust);
    - for each family of groups, the step when the family is left out: a feature measured with a bias (a line seen
      through the mesh) shows here.
    -> (covariance of all shared unknowns [f, place, angles, k1, k2, NUISANCE], {name: step of the same}, {family: its
    step in sigmas of what leaving it out must give})"""
    q = _Problem(groups, cam, keep, LINE_BIAS); J = q.jac(q.x0); r = q.res(q.x0); nc = q.nc
    sig = max(q.sig, float(np.sqrt(np.mean(r[:q.nr] ** 2))))
    A = J.T @ J; b = J.T @ r; D = 1 / np.sqrt(np.maximum(np.diag(A), 1e-30))
    inv = lambda M: D[:, None] * np.linalg.pinv(M * D[:, None] * D[None], rcond=1e-13, hermitian=True) * D[None]
    cov = inv(A)[:nc, :nc] * sig ** 2; full = -(inv(A) @ b); steps = {'open': full[:nc]}; excess = {}
    for fam, ns in _families(q).items():
        rows = np.concatenate([np.arange(q.rows[n].start, q.rows[n].stop) for n in ns]); Jg = J[rows]
        Ai = inv(A - Jg.T @ Jg); st = (-(Ai @ (b - Jg.T @ r[rows])) - full)[:nc]; steps[fam] = st
        # is the step larger than what leaving the family out must give? (its own covariance is the difference of the two)
        d = (Ai - inv(A))[:nc, :nc] * sig ** 2 * np.outer(D[:nc], D[:nc]); w, V = np.linalg.eigh(d); on = w > 1e-6 * max(w.max(), 1e-30)
        excess[fam] = float(np.sqrt(np.sum((V[:, on].T @ (st * D[:nc])) ** 2 / w[on]) / max(on.sum(), 1)))
    vec = lambda c: np.r_[c.p[:8], c.k2, [(c.nu or {}).get(k, 0.0) for k in NUISANCE]]
    for k, c in cam.other.items(): steps[k] = vec(c) - vec(cam)
    return cov, steps, excess


def fit_robust(groups, start):
    """fit_exact, then the samples more than 3 robust sigmas (2.5 px at the least) away go, twice; a plumb line that
    still fits worse than EX_PLUMB_RMS goes, and so does a wall group whose inset is at INSET_MAX, and the net's top
    when less than EX_TOP_KEEP of it fits. Then the measure of the court (NUISANCE) or k2 that the samples ask for
    most is freed, when it gains more than EX_FREE, and all of it again. -> (camera, keep masks, residuals)"""
    groups = dict(groups); keep = {n: np.ones(len(g['pts']), bool) for n, g in groups.items()}
    cam = start; free = []; other = []
    while True:
        for it in range(4):
            cam, sv = fit_exact(groups, cam, keep, free)
            e = _resid(cam, groups, {n: g.get('s', 0.0) for n, g in groups.items()})
            allk = np.concatenate([e[n][keep[n]] for n in groups])
            sig = 1.4826 * float(np.median(np.abs(allk))) if len(allk) else 1.0
            thr = max(2.5 * (cam.size[0] / 3840.0), 3 * sig)
            new = {n: np.abs(e[n]) < thr for n in groups}
            bad = [n for n in groups if groups[n]['kind'] == 'plumb' and (new[n].sum() < 6 or np.sqrt(np.mean(e[n][new[n]] ** 2)) > EX_PLUMB_RMS * cam.size[0] / 3840.0)]
            bad += [n for n in groups if n in WALL_PLANE and WALL_PLANE[n] != 'Z' and abs(groups[n].get('inset', 0.0)) >= 0.98 * INSET_MAX]
            for n in bad: groups.pop(n); new.pop(n)
            if not bad and all(np.array_equal(new[n], keep[n]) for n in groups): keep = new; break
            keep = new
        gain = free_gains(groups, keep, cam, free) if len(free) < len(NUISANCE) + 1 else {}
        best = max(gain, key=gain.get, default=None)
        if best is None or gain[best] <= EX_FREE: break
        # another measure that would do as well (a court 15 cm narrow looks much like a net 1.4 cm high) is not ruled out
        other += [free + [k] for k, v in gain.items() if k != best and v > EX_FREE]
        free.append(best)
    # the net's top is the one feature with a height (0.92 m at the posts): a net hung lower or higher, or a band
    # edge that is not its top, disagrees with the floor as a whole. Then it is set aside (and named), not trusted.
    if 'net_top' in groups and keep['net_top'].mean() < EX_TOP_KEEP and len(groups) > 1:
        groups.pop('net_top'); keep.pop('net_top')
    alt = [fit_exact({n: dict(g) for n, g in groups.items()}, cam, keep, o)[0] for o in other if set(o) - set(free)]
    cam, sv = fit_exact(groups, cam, keep, free); cam.other = {'or_' + '+'.join(o): a for o, a in zip([o for o in other if set(o) - set(free)], alt)}
    e = _resid(cam, groups, {n: g.get('s', 0.0) for n, g in groups.items()})
    return cam, groups, keep, e


def bootstrap(groups, keep, cam, n=EX_BOOT, seed=0, skip=()):
    """n models as likely as the fitted one, with the spread of spread_parts. (It was a bootstrap over the samples,
    which knows nothing of a net 2 cm low or of a line measured with a bias.) -> n x (9 + NUISANCE): the camera's nine
    numbers, then the court's measures. skip: families whose own step does not count (own_draws)"""
    cov, steps, excess = spread_parts(groups, keep, cam); steps = {k: v for k, v in steps.items() if k not in skip}
    rng = np.random.default_rng(seed); sd = np.sqrt(np.diag(cov))
    w, V = np.linalg.eigh(cov / np.outer(sd, sd)); L = sd[:, None] * V * np.sqrt(np.maximum(w, 0))
    # a family's step up to 2 sigmas is chance; what is over that is a bias of that family (or of the rest) and counts
    S = np.array([v * math.sqrt(max(0.0, 1 - (EX_LOO / max(excess.get(k, 1e9), 1e-9)) ** 2)) for k, v in steps.items()])
    M = np.c_[L, S.T]; Z = rng.normal(size=(n, M.shape[1]))
    Z = (Z - Z.mean(0)) / np.maximum(Z.std(0, ddof=1), 1e-9)                  # few draws still give the right spread
    return np.r_[cam.p[:8], cam.k2, [(cam.nu or {}).get(k, 0.0) for k in NUISANCE]] + Z @ M.T


def own_draws(groups, keep, cam, n=EX_BOOT):
    """{painted line: the models of bootstrap() without the step that leaves this very line out}. For the line's own
    picture that step asks the other features where the line is, while its samples lie on it (a line measured off as a
    whole is EX_BIAS and the check of its even part). The camera's numbers and floor_px keep every step."""
    return {k: bootstrap(groups, keep, cam, n, skip=(k,)) for k in PAINT if k in groups and keep[k].sum() >= 5}


def exact_stats(cam, groups, keep, e):
    sc = cam.size[0] / 3840.0
    per = {}
    for n in sorted(groups):
        k = keep[n]; v = e[n][k]
        per[n] = dict(n=int(len(k)), kept=int(k.sum()), rms_px=round(float(np.sqrt(np.mean(v ** 2))) if len(v) else 0.0, 3),
                      even_px=round(even_part(groups[n]['pts'][k], v), 3))
    allv = np.concatenate([e[n][keep[n]] for n in groups]) if groups else np.zeros(1)
    return dict(rms_px=round(float(np.sqrt(np.mean(allv ** 2))), 3), max_px=round(float(np.abs(allv).max()), 2),
                n=int(sum(len(k) for k in keep.values())), kept=int(sum(k.sum() for k in keep.values())),
                plumb_lines=sum(1 for g in groups.values() if g['kind'] == 'plumb'), groups=per, px_scale_to_4k=round(1 / sc, 3))


def even_part(pts, e):
    """The part of one group's errors that is not noise: the RMS of its offset, slope and bow along the line (px)."""
    if len(e) < 6: return 0.0
    d = pts - pts.mean(0); t = d @ np.linalg.svd(d, full_matrices=False)[2][0]; t = t / max(np.abs(t).max(), 1e-9)
    A = np.c_[np.ones(len(t)), t, t * t]
    return float(np.sqrt(np.mean((A @ np.linalg.lstsq(A, e, rcond=None)[0]) ** 2)))


def feature_points(groups, keep):
    """All kept samples of all groups (picture points). -> N x 2"""
    v = [g['pts'][keep[n]] for n, g in groups.items() if n in keep and keep[n].any()]
    return np.concatenate(v) if v else np.zeros((0, 2))


def supported(cam, P, feats, near=0.05):
    """Which of the court points P the camera's picture of them is backed by: in the picture, and within `near`
    of the picture's width of a measured sample. Beyond that the camera extrapolates (the lens bend most of all),
    and no accuracy is claimed there. -> (picture points, mask)"""
    q, ok = cam.project(P, ok=True); W, H = cam.size
    ok &= (q[:, 0] >= 0) & (q[:, 0] < W) & (q[:, 1] >= 0) & (q[:, 1] < H)
    if feats is not None and len(feats) and ok.any():
        from scipy.spatial import cKDTree
        d, _ = cKDTree(feats).query(q[ok]); m = ok.copy(); m[ok] = d <= near * W; ok = m
    return q, ok


def uncertainty(boot, cam, feats=None, own=None, band_h=None):
    """The stated spread (one standard deviation) of the camera's numbers and of its picture of the court:
    floor_px: the court's lines at the book's places (floor_spread); lines_px: the painted lines where they really are.
    band_h: the height of the net's band (px) when it hides the far service line: nothing is stated behind it."""
    if boot is None or not len(boot): return None
    sd = boot.std(0, ddof=1); d = np.degrees; nu = cam.nu or {}
    out = dict(n_boot=int(len(boot)), f_px=dict(val=round(cam.f, 2), sd=round(float(sd[0]), 3)),
               X_m=dict(val=round(cam.C[0], 4), sd=round(float(sd[1]), 4)), Y_m=dict(val=round(cam.C[1], 4), sd=round(float(sd[2]), 4)),
               Z_m=dict(val=round(cam.C[2], 4), sd=round(float(sd[3]), 4)),
               yaw_deg=dict(val=round(float(d(cam.p[4])), 4), sd=round(float(d(sd[4])), 4)),
               pitch_deg=dict(val=round(float(d(cam.p[5])), 4), sd=round(float(d(sd[5])), 4)),
               roll_deg=dict(val=round(float(d(cam.p[6])), 4), sd=round(float(d(sd[6])), 4)),
               k1=dict(val=round(float(cam.k1), 6), sd=round(float(sd[7]), 6)), size=list(cam.size),
               floor_px=floor_spread(boot, cam, feats), lines_px=lines_spread(boot, cam, feats, own, band_h), floor_cm=place_spread(boot, cam, band_h))
    if boot.shape[1] > 8: out['k2'] = dict(val=round(float(cam.k2), 6), sd=round(float(sd[8]), 6))
    if boot.shape[1] >= 9 + len(NUISANCE):
        out['court_m'] = {k: dict(val=round(float(nu.get(k, 0.0)), 4), sd=round(float(sd[9 + i]), 4)) for i, k in enumerate(NUISANCE)}
    return out


def floor_spread(boot, cam, feats=None):
    """The spread of the court's lines in the picture (px, the picture's own size), the court being the book's: per
    point of the court's floor lines and walls' feet in the picture (every 0.25 m) that measured samples back
    (supported), the RMS distance of the drawn cameras' picture points from their mean; the largest and the median.
    Close to the phone a centimetre is many pixels, so this is large there: how far a real court may lie from the
    book's, seen by this camera."""
    P = court_lines3(); q, inp = supported(cam, P, feats)
    if inp.sum() < 3: return None
    Q = np.array([Camera(b[:9], cam.size).project(P[inp]) for b in boot])
    sd = np.sqrt(((Q - Q.mean(0)) ** 2).sum(2).mean(0))
    return dict(sd_max=round(float(sd.max()), 3), sd_median=round(float(np.median(sd)), 3))


def lines_spread(boot, cam, feats=None, own=None, band_h=None):
    """The spread of the painted lines' picture across the line (px, the picture's own size), each drawn camera with
    its own court: how well the film says where its own lines lie. That decides a ball in or out. own: own_draws(). band_h: the far service
    line counts only where the net's band does not hide it: the samples beside it in the picture are of the net, metres nearer, and back nothing there. -> dict (lines: the largest of each line) or None"""
    sd, per = [], {}
    for n in PAINT:
        P = LINES3[n]; q, ok = supported(cam, _dims(P, n, cam.nu), feats)
        if band_h is not None: ok &= ~in_hidden_floor(cam, P, band_h)
        if ok.sum() < 2: continue
        u = (P[-1] - P[0]) / (len(P) - 1); L = np.r_[[P[0] - 4 * u], P, [P[-1] + 4 * u]]     # longer: a point at its end has a line beside it
        D = []
        for b in (own or {}).get(n, boot):
            nu = dict(zip(NUISANCE, b[9:])) if len(b) >= 9 + len(NUISANCE) else None
            S, on = Camera(b[:9], cam.size).project(_dims(L, n, nu), ok=True); D.append(poly_dist(S[on], q[ok]) if on.sum() > 1 else np.full(ok.sum(), 500.0))
        sd.append(np.sqrt(np.mean(np.square(D), 0))); per[n] = round(float(sd[-1].max()), 3)
    if not sd: return None
    v = np.concatenate(sd); return dict(sd_max=round(float(v.max()), 3), sd_median=round(float(np.median(v)), 3), lines=per)


def floor_places():
    """The places of FLOOR_AT. -> (len(Y) x len(X)) x 3"""
    X, Y = np.meshgrid(*FLOOR_AT); return np.c_[X.ravel(), Y.ravel(), np.zeros(X.size)]


def floor_scale(cam, P):
    """At each floor point P (N x 3): how far the floor (m, X and Y) goes for one px of the picture. NaN where the camera does not see it:
    outside its picture, behind it, and where its lens bend turns back. -> N x 2 x 2"""
    P = np.asarray(P, float); h = 1e-3; q = [cam.project(P + s * h * np.eye(3)[a], ok=True) for a in (0, 1) for s in (1, -1)]
    B = np.stack([(q[0][0] - q[1][0]) / (2 * h), (q[2][0] - q[3][0]) / (2 * h)], 2); r2 = ((q[0][0] - cam.c) ** 2).sum(1) / cam.f ** 2
    p = np.stack([v for v, _ in q]).mean(0); ok = np.all([o for _, o in q], 0) & (p >= 0).all(1) & (p < cam.size).all(1) & (1 + 3 * cam.k1 * r2 + 5 * cam.k2 * r2 ** 2 > 0.1) & (np.abs(np.linalg.det(B)) > 1e-6); out = np.full(B.shape, np.nan)
    out[ok] = np.linalg.inv(B[ok]); return out


def place_spread(boot, cam, band_h=None):
    """The spread (one standard deviation, cm along X and along Y) of a place of the floor against the court's own lines: each drawn camera
    with its own court, whose lines carry the floor between them. The places: FLOOR_AT. -> [Y][X][x, y], None where the camera does not see it, and
    with band_h where the net's band hides it: what lies there nobody measured"""
    P = floor_places(); nu0 = cam.nu or {}; Q = []

    def carried(nu):
        L = nu.get('length', 0.0); y = np.interp(P[:, 1], (0.0, SVC_Y, NET_Y, FAR_SVC_Y, FAR_Y), (0.0, nu.get('near_line', 0.0), L / 2, L - nu.get('far_line', 0.0), L))
        x = np.interp(P[:, 0], (0.0, 5.0, 10.0), (-nu.get('width', 0.0) / 2, nu.get('centre_line', 0.0), nu.get('width', 0.0) / 2)); return P + np.c_[x, y, 0 * x]
    for b in boot: Q.append(Camera(b[:9], cam.size).project(carried(dict(zip(NUISANCE, b[9:])) if len(b) >= 9 + len(NUISANCE) else nu0)))
    d = np.einsum('nij,bnj->bni', floor_scale(cam, P), np.array(Q) - np.mean(Q, 0)); sd = np.sqrt((d ** 2).mean(0)) * 100
    if band_h is not None: sd[in_hidden_floor(cam, P, band_h)] = np.nan
    return _grid(sd)


def _grid(v):
    """Numbers at the places of FLOOR_AT (N x 2) as nested lists, None where they are not known."""
    v = np.round(np.asarray(v, float), 2).reshape(len(FLOOR_AT[1]), len(FLOOR_AT[0]), 2)
    return [[None if np.isnan(c).any() else [float(x) for x in c] for c in row] for row in v]


def court_lines3(step=0.25):
    """Points of the court's lines on the floor (service lines, centre line, net foot, the four walls' feet) every
    `step` m: where a ball is called in or out. -> N x 3"""
    X = np.arange(0, 10.001, step); Y = np.arange(0, 20.001, step); Yc = np.arange(SVC_Y, FAR_SVC_Y + 1e-3, step)
    pts = [np.c_[X, np.full(len(X), y), np.zeros(len(X))] for y in (0.0, SVC_Y, NET_Y, FAR_SVC_Y, FAR_Y)]
    pts += [np.c_[np.full(len(Y), x), Y, np.zeros(len(Y))] for x in (0.0, 10.0)] + [np.c_[np.full(len(Yc), 5.0), Yc, np.zeros(len(Yc))]]
    return np.concatenate(pts)


def court_grid(step=0.5):
    """Floor points of the court every `step` m (cell centres). -> N x 3"""
    X, Y = np.meshgrid(np.arange(step / 2, 10, step), np.arange(step / 2, 20, step))
    return np.c_[X.ravel(), Y.ravel(), np.zeros(X.size)]


def exact_plausible(cam):
    """Only what any camera must be, wherever it stands and whatever its lens: above the floor, with part of the
    court in front of it and in its picture, and a lens bend that keeps the picture in order (the projection still
    grows outwards at the picture's corners). -> [reasons]"""
    bad = []
    if cam.C[2] < 0.1: bad.append(f'height {cam.C[2]:.2f} m')
    q, ok = cam.project(court_grid(1.0), ok=True); W, H = cam.size
    inpic = ok & (q[:, 0] >= 0) & (q[:, 0] < W) & (q[:, 1] >= 0) & (q[:, 1] < H)
    if inpic.sum() < 10: bad.append('the court is not in the picture')
    r2 = ((W / 2) ** 2 + (H / 2) ** 2) / cam.f ** 2 * 1.2
    if 1 + 3 * cam.k1 * r2 <= 0.05: bad.append(f'lens bend {cam.k1:.3f} folds the picture at its corners')
    hfov = 2 * math.degrees(math.atan(W / 2 / cam.f))
    if hfov > EX_MAX_HFOV:
        bad.append(f'the lens sees {hfov:.0f} deg across, more than {EX_MAX_HFOV:.0f}: one bend term is not shown to hold there '
                   '(a drawn 120 deg court came out 3 px wrong while every check passed)')
    return bad


def exact_judge(cam, groups, keep, e, unc, coarse=None, info=None, hidden=None, band_h=None):
    """Is the exact camera sure? -> (ok, [reasons]). Too few kinds of feature (ACROSS, ALONG, CORNERS), a held-in
    error or a stated spread over its limit, a painted line with too many outliers, errors with a pattern (one line
    off as a whole, one family of features that pulls the camera away from the others, the near and the far features
    that give two cameras), an impossible camera, or a camera that is off the lines a rough court saw: not sure.
    coarse: a camera or a list, each a rough court with its samples (rough_court) that this fit did NOT start from (agreement with its
    own start proves nothing); it must agree with every one (rough_fit). Nothing here assumes where the camera stands.
    info: a dict that gets 'split_check': its numbers, or why there was none (a check that did not run is said).
    hidden: the net's band hides the far service line, in whole or in part (band_hides), so that line can say little or nothing about the far half: open_line()'s
    answer. Then the far end itself (FAR_END) must be seen, the court must have the book's length (EX_LENGTH), and the picture must agree that no such line lies beside the band; a picture that cannot say it does not agree.
    band_h: the height of the band (px). The far service line is measured where the camera puts it free of the band (EX_SEEN), or it is hidden, or the court is not sure."""
    sc = cam.size[0] / 3840.0; why = []
    have = {n for n in groups if keep[n].sum() >= 5}
    miss = []
    ys = sorted({ACROSS[n] for n in have if n in ACROSS})
    if len(ys) < 2: miss.append('lines across the court at two places along it (service lines, the net) for the length')
    if not any(n in have for n in ALONG): miss.append('a line along the court (centre line or a wall foot) for the direction')
    if not any(n in have for n in CORNERS):
        miss.append('a corner (the court is 10 m wide there; a wall foot edge may lie inside its wall, so the walls alone do not give the width)')
    if miss: why.append('features not found: ' + '; '.join(miss))
    if hidden is not None:
        far = [n for n in FAR_END if n in have]
        if len(far) < EX_FAR_END: why.append(f"the net's band hides the far service line, and of the far end only {', '.join(far) or 'nothing'} is seen: {EX_FAR_END} of {', '.join(FAR_END)} at the least")
        long = asked_length(groups, keep, cam) if len(ys) >= 2 else 0.0          # (else it is refused above)
        if abs(long) > EX_LENGTH: why.append(f"the net's band hides the far service line, and the court comes out {abs(long) * 100:.0f} cm too {'long' if long > 0 else 'short'}, limit {EX_LENGTH * 100:.0f}")
        seen, cannot = hidden
        if cannot: why.append(f"the net's band hides the far service line, and the picture cannot say that no line lies beside it: {cannot}")
        if seen >= EX_OPEN_LINE: why.append(f"the camera puts the far service line behind the net's band, but a white line lies on the floor beside it ({seen:.0%} of the contrast of paint there)")
    if band_h is not None:
        q = far_line_places(cam); free = int((~on_the_band(cam, q, band_h)).sum()) if hidden is None else int((~on_the_band(cam, q, band_h, 2)).sum()); go = behind_the_band(cam, groups, band_h)
        if free >= EX_SEEN and ('far_service' not in have or (keep['far_service'] & ~go).sum() < 5): why.append(f'the far service line is not found, and {free / 10:.1f} m of it should lie in the open in the picture')
        elif go.any() and (~go).sum() >= 5 and 1 - keep['far_service'][~go].mean() > EX_MAX_DROP: why.append(f"far_service: {int((~keep['far_service'][~go]).sum())} of the {int((~go).sum())} samples beside the net's band set aside")
    st = exact_stats(cam, groups, keep, e)
    if st['rms_px'] > EX_MAX_RMS * sc: why.append(f"held-in error {st['rms_px'] / sc:.2f} px (4K), limit {EX_MAX_RMS}")
    for n, g in st['groups'].items():
        if groups[n]['kind'] == 'line' and g['rms_px'] > EX_MAX_GROUP * sc:
            why.append(f"{n}: held-in error {g['rms_px'] / sc:.2f} px (4K), limit {EX_MAX_GROUP}")
        if groups[n]['kind'] == 'line' and g['even_px'] > EX_GROUP_BIAS * sc:
            why.append(f"{n}: off as a whole by {g['even_px'] / sc:.2f} px (4K), limit {EX_GROUP_BIAS}: the court or the lens is not as assumed")
        if n in PAINT and g['n'] and 1 - g['kept'] / g['n'] > EX_MAX_DROP:
            why.append(f"{n}: {g['n'] - g['kept']} of {g['n']} samples set aside")
    for n, v in spread_parts(groups, keep, cam)[2].items():
        if v > EX_LOO_MAX: why.append(f'{n}: without it the camera is {v:.1f} sigma elsewhere, limit {EX_LOO_MAX:.0f}')
    sp = split_check(groups, keep, cam)
    if info is not None: info['split_check'] = sp or 'not possible: ' + split_missing(groups, keep)
    if sp and sp['sigmas'] > EX_LOO_MAX: why.append(f"the near and the far features give two cameras, {sp['px'] / sc:.0f} px (4K) apart on the floor ({sp['sigmas']:.1f} sigma)")
    if unc is None: why.append('no bootstrap spread')
    else:
        if unc['Z_m']['sd'] > EX_SD['Z']: why.append(f"height spread {unc['Z_m']['sd'] * 100:.1f} cm, limit {EX_SD['Z'] * 100:.0f}")
        if unc['Y_m']['sd'] > EX_SD['Y']: why.append(f"place along the court spread {unc['Y_m']['sd'] * 100:.0f} cm, limit {EX_SD['Y'] * 100:.0f}")
        if unc['f_px']['sd'] > EX_SD['f'] * cam.f: why.append(f"focal length spread {unc['f_px']['sd'] / cam.f:.2%}, limit {EX_SD['f']:.1%}")
        if unc['pitch_deg']['sd'] > EX_SD['pitch']: why.append(f"pitch spread {unc['pitch_deg']['sd']:.3f} deg, limit {EX_SD['pitch']}")
        ln = unc.get('lines_px')
        if unc.get('floor_px') is None: why.append('the court floor is not in the picture')
        elif unc['floor_px']['sd_max'] > EX_COARSE_PX * sc: why.append(f"the floor spreads {unc['floor_px']['sd_max'] / sc:.0f} px (4K): no better than a rough court ({EX_COARSE_PX:.0f})")
        if ln is None: why.append('no painted line is backed by samples')
        elif ln['sd_max'] > EX_FLOOR_SD * sc: why.append(f"the court lines' picture spreads {ln['sd_max'] / sc:.2f} px (4K), limit {EX_FLOOR_SD}")
    bad = exact_plausible(cam)
    if bad: why.append('camera not possible: ' + '; '.join(bad))
    for c in (coarse if isinstance(coarse, (list, tuple)) else [coarse] if coarse is not None else []):
        w = rough_off(cam, c)
        if w: why.append(f'not the same court as a coarse court saw: {w}')
    return not why, why


def rough_court(sol, size):
    """The camera of a rough court (solve(), or find_court()'s '_whole') for a film of this size, with the samples of the lines it was found by."""
    c = scaled(sol['camera'], size); c.samples = {k: v for k, v in (sol.get('samples') or {}).items() if v is not None and len(v)}
    if c.samples: c.feats = np.concatenate([np.asarray(v, float).reshape(-1, 2) for v in c.samples.values()]) * size[0] / W0
    return c


def rough_fit(cam, rough):
    """Is the exact camera the court that a rough one saw? The RMS distance of the rough court's line samples (px at 1920) from this camera's lines, and
    from the rough court's own: how good that court is. A place on the floor far from its samples says nothing: there a rough court is only
    a guess (20 to 60 px at 4K off on four films, however well its lines fit). -> (this camera's, the rough court's own); no samples: inf"""
    S = getattr(rough, 'samples', None)
    if not S: return np.inf, 0.0
    return tuple(rms_of(line_errors(scaled(c, (W0, H0)), S)) for c in (cam, rough))


def rough_lines(cam, rough):
    """How far each line on the floor (the painted ones, the net's foot, the side walls' feet) that a rough court saw lies from this camera's,
    across the line: the mean of its samples, so the noise of the single ones counts little. -> {line: (px at 1920, cm on the floor)}"""
    c = scaled(cam, (W0, H0)); out = {}
    for k, S in (getattr(rough, 'samples', None) or {}).items():
        if k == 'tape' or k not in MODEL: continue               # the net's band is not on the floor
        Q, ok = c.project(MODEL[k], ok=True)
        if ok.sum() < 2: out[k] = (np.inf, np.inf); continue
        Q, P, S = Q[ok], MODEL[k][ok], np.asarray(S, float); h = np.zeros(3); h[int(np.ptp(P[:, 0]) > np.ptp(P[:, 1]))] = 0.01
        cm = np.abs(poly_dist(Q, c.project(P + h)))[((S[:, None] - Q[None]) ** 2).sum(2).argmin(1)]          # px for a cm across the line, at each sample
        px = abs(float(poly_dist(Q, S).mean())); out[k] = (px, px / max(float(cm.mean()), 1e-9))
    return out


def rough_off(cam, rough):
    """Why this camera's court is not the one that a rough court saw, or None. Two limits, because each has a blind side: the distance from all its lines
    against the rough court's own (EX_ROUGH), which a rough court with much noise makes wide; and each line on the floor by itself (EX_ROUGH_CM)."""
    d, own = rough_fit(cam, rough)
    if d > EX_ROUGH * max(own, EX_ROUGH_PX): return f'{d:.1f} px (1920) off the lines that it saw, which lie {own:.1f} px off that court itself: more than {EX_ROUGH:.0f} times as far'
    far = {k: v for k, v in rough_lines(cam, rough).items() if v[0] > EX_ROUGH_LINE_PX and v[1] > EX_ROUGH_CM}
    if not far: return None
    k = max(far, key=lambda k: far[k][1]); return f'its {ROUGH_NAMES[k]} lies {far[k][1]:.0f} cm ({far[k][0]:.1f} px at 1920) away, limit {EX_ROUGH_CM:.0f} cm'


def floor_apart(a, b, feats=None):
    """The largest distance (px) between two cameras' pictures of the floor, in a's picture. feats: b's own samples
    (points of its picture, a's size): only within a tenth of the picture's width of them. inf: nothing to compare."""
    P = court_grid(1.0); q1, o1 = a.project(P, ok=True); q2, o2 = supported(b, P, feats, 0.1) if feats is not None else b.project(P, ok=True)
    ok = o1 & o2 & (q1[:, 0] >= 0) & (q1[:, 0] < a.size[0]) & (q1[:, 1] >= 0) & (q1[:, 1] < a.size[1])
    return float(np.abs(q1[ok] - q2[ok]).max()) if ok.any() else np.inf


NEAR_HALF = ('near_service', 'centre_near', 'wall_left_near', 'wall_right_near', 'wall_near', 'net_foot', 'corner_near_left', 'corner_near_right')


def _halves(groups, keep):
    return [{k: dict(v) for k, v in groups.items() if (k in NEAR_HALF) == near and keep[k].sum() >= 5} for near in (True, False)]


def split_missing(groups, keep):
    """Why split_check gives None, in words for the report."""
    few = [f"the {w} half has {k} of the 3 lines it needs" for w, k in zip(('near', 'far'), (sum(v['kind'] == 'line' for v in g.values()) for g in _halves(groups, keep))) if k < 3]
    return ' and '.join(few) or 'too little of the floor lies near the samples'


def split_check(groups, keep, cam, n=40):
    """Two solves that share no feature: the near half's lines (NEAR_HALF) and all the others. Each has its own fit
    and spread; where they give the floor further apart than chance allows, one of them is not this court.
    -> dict(px, sigmas) at the worst floor point, or None (a half has too few lines)"""
    out = []; P = court_grid(1.0); _, ok = supported(cam, P, feature_points(groups, keep))
    if ok.sum() < 3: return None
    for g in _halves(groups, keep):
        if sum(v['kind'] == 'line' for v in g.values()) < 3: return None
        kp = {k: keep[k] for k in g}; c, _ = fit_exact(g, cam, kp)
        q = c.project(P[ok]); Q = np.array([Camera(b[:9], cam.size).project(P[ok]) for b in bootstrap(g, kp, c, n)])
        out.append((q, ((Q - Q.mean(0)) ** 2).sum(2).mean(0)))
    d = np.linalg.norm(out[0][0] - out[1][0], axis=1); z = d / np.sqrt(out[0][1] + out[1][1]); i = int(np.argmax(z))
    return dict(px=round(float(d[i]), 2), sigmas=round(float(z[i]), 2))


def exact_camera(store, cam0, colour='bright', small=None, boot=EX_BOOT, log=None, coarse=None, band=False):
    """The exact camera from a median picture (TileStore) and a coarse camera of its size: measure, fit, measure
    again at the fitted camera, fit, bootstrap, judge. coarse: rough cameras to check against; cam0, the start, is
    not one of them. -> dict(camera, ok, why, stats, uncertainty, groups, keep)
    band: for a second look (find_court_exact): no stripe that lies on the net's band is taken for the far service line behind it (off_the_band).
    hidden: with either look, the camera puts the far service line behind the band, in whole or in part (band_hides), and the checks for that ran; near_band: the
    start or the fitted camera does, so that a look with `band` can give another answer. band_read: a first look that is not ok because samples of the band were read as that line."""
    groups, bh = measure_features(store, cam0, colour, 18.0, small); near = band_hides(cam0, bh)
    if band: off_the_band(cam0, groups, bh)
    if log: log(f'exact: pass 1, {len(groups)} groups, band {bh:.1f} px')
    if sum(g['kind'] == 'line' for g in groups.values()) < 4:
        return dict(camera=None, ok=False, why=['fewer than 4 court lines found in pass 1: ' + (', '.join(sorted(groups)) or 'none')],
                    stats=None, uncertainty=None, not_used=not_used(cam0, {}, {}, store.size), hidden=False, near_band=near)
    cam, groups, keep, e = fit_robust(groups, cam0)
    groups2, bh = measure_features(store, cam, colour, 6.0, small, None); measured = set(groups2)
    if band: off_the_band(cam, groups2, bh)
    if log: log(f'exact: pass 2, {len(groups2)} groups')
    cam, groups2, keep, e = fit_robust(groups2, cam)
    bs = bootstrap(groups2, keep, cam, boot) if boot else None; hid = band_hides(cam, bh); as_before = hid and not band and store.size[0] > EX_BEFORE_PX and 'far_service' in groups2 and keep['far_service'].sum() >= 5
    beside = open_line(store, cam, bh) if hid else None
    if as_before:
        hid = False
        if log: log(f'exact: the band covers the far service line, and the stripe there is read as that line, as ever on a film of this size (beside it: {beside[0]:.0%} of paint{", " + beside[1] if beside[1] else ""})')
    unc = uncertainty(bs, cam, feature_points(groups2, keep), own_draws(groups2, keep, cam, boot) if boot else None, bh if hid else None)
    info = {}; ok, why = exact_judge(cam, groups2, keep, e, unc, [c for c in coarse or [] if c is not cam0], info, hidden=beside if hid else None, band_h=None if as_before else bh)
    if as_before and beside[0] >= 1: ok = False; why.append(f"the net's band covers the far service line, and a white line as bright as paint lies on the floor beside it ({beside[0]:.0%} of the contrast of paint there)")
    read = bool(hid and not band and behind_the_band(cam, groups2, bh).any())
    if read: ok = False; why.append("the net's band covers the far service line, and its own white was read as that line")
    unused = not_used(cam, groups2, keep, store.size, measured)
    if hid: info['hidden_floor'] = z = hidden_floor(cam, bh)
    if hid and 'far_service' in unused: unused['far_service'] = f"behind the net's band{', in part' if (~on_the_band(cam, far_line_places(cam), bh)).any() else ''}: the floor from {z['y'][0]} to {z['y'][1]} m is not seen, and no error is stated there"
    return dict(camera=cam, ok=ok, why=why, stats=exact_stats(cam, groups2, keep, e), uncertainty=unc, groups=groups2, keep=keep,
                band_px=round(bh, 1), not_used=unused, hidden=hid, near_band=near or hid or as_before, band_read=read, support=camera_support(cam), **info)


def not_used(cam, groups, keep, size, measured=()):
    """The court parts this film could not give, and why: not in the picture (where the camera puts them), not
    found (in the picture but no clear edge or stripe there), or set aside by the fit. -> {name: why}"""
    out = {}; W, H = size
    for n, P3 in LINES3.items():
        if n in groups and keep[n].sum() >= 5: continue
        q, ok = cam.project(P3, ok=True); inpic = ok & (q[:, 0] >= 0) & (q[:, 0] < W) & (q[:, 1] >= 0) & (q[:, 1] < H)
        out[n] = ('set aside by the fit' if n in groups or n in measured else 'not found' if inpic.sum() >= 5 else 'not in the picture')
    return out


def camera_support(cam, band=0.05):
    """What this camera place can support, from the camera alone: on the floor at the centre line (X 5 m) of each
    service line and each back wall, the floor's metres per pixel along the court (depth) and across it; and the
    floor's share hidden: outside the picture (also under or behind the camera), behind the net's band (its top
    `band` m, an assumption: the band's height is not measured); and whether the floor is seen through a wall's plane (the camera is outside the court:
    glass or fence, clear or not). Numbers for the picture's own size."""
    W, H = cam.size; res = {}
    for name, Y in (('near_back_wall', 0.0), ('near_service', SVC_Y), ('far_service', FAR_SVC_Y), ('far_back_wall', FAR_Y)):
        P = np.array([[5.0, Y, 0.0], [5.0, Y + 0.01, 0.0], [5.01, Y, 0.0]])
        q, ok = cam.project(P, ok=True)
        if not ok.all() or not (0 <= q[0, 0] < W and 0 <= q[0, 1] < H): res[name] = None; continue
        dy, dx = np.linalg.norm(q[1] - q[0]) / 0.01, np.linalg.norm(q[2] - q[0]) / 0.01
        res[name] = dict(depth_m_per_px=round(1 / max(dy, 1e-9), 4), across_m_per_px=round(1 / max(dx, 1e-9), 4))
    G = court_grid(0.25); q, ok = cam.project(G, ok=True)
    inpic = ok & (q[:, 0] >= 0) & (q[:, 0] < W) & (q[:, 1] >= 0) & (q[:, 1] < H)
    C = cam.C; band_hit = np.zeros(len(G), bool)
    for i, P in enumerate(G):
        if (C[1] - NET_Y) * (P[1] - NET_Y) < 0:
            a = (NET_Y - C[1]) / (P[1] - C[1]); x = C[0] + a * (P[0] - C[0]); z = C[2] * (1 - a)
            top = NET_POST_Z - TOP_SAG * (1 - ((x - 5) / 5) ** 2)
            band_hit[i] = 0 <= x <= 10 and top - band <= z <= top
    outside = not (-0.3 <= C[0] <= 10.3 and -0.3 <= C[1] <= FAR_Y + 0.3)     # a phone against the glass is at it
    hidden = dict(outside_the_picture=~inpic, behind_the_net_band=inpic & band_hit)
    half = dict(near=G[:, 1] < NET_Y, far=G[:, 1] >= NET_Y)
    share = {k: {h: round(float((v & m).sum() / m.sum()), 3) for h, m in half.items()} for k, v in hidden.items()}
    return dict(floor_resolution=res, hidden_floor_share=share, seen_through_a_wall=bool(outside),
                camera_place=dict(X=round(float(C[0]), 2), Y=round(float(C[1]), 2), Z=round(float(C[2]), 2),
                                  inside_the_court=not outside), hfov_deg=round(2 * math.degrees(math.atan(W / 2 / cam.f)), 1))


# ----- the drift

def drift_boxes(cam, small, n_zone=2, box=None):
    """Places for the drift samples (boxes of the film's size): high in the court (what a ray there meets first,
    a wall or nothing, is 2.5 m up or more, so no player stands in it; and EX_BOX_DEPTH m away or more, so a move
    of the phone by a few millimetres does not shift it as a turn would), much texture, two in each third of the
    picture. -> [(x, y, w, h)]"""
    box = box or (int(round(cam.size[0] / 8)) // 2 * 2, int(round(cam.size[0] / 16)) // 2 * 2)
    S = small.shape[1] / cam.size[0]; cs = scaled(cam, (small.shape[1], small.shape[0]))
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    tex = np.abs(g - cv2.GaussianBlur(g, (0, 0), 3.0))
    H, W = g.shape; bw, bh = int(box[0] * S), int(box[1] * S)
    v, u = np.mgrid[0:H:4, 0:W:4]
    d = np.stack([(u + 0.5 - W / 2) / cs.f, (v + 0.5 - H / 2) / cs.f, np.ones_like(u, float)], -1) @ cs.R
    C = cs.C; zhit = np.full(u.shape, np.inf)
    with np.errstate(divide='ignore', invalid='ignore'):
        cands = []
        for ax, val in ((0, 0.0), (0, 10.0), (1, FAR_Y), (1, 0.0)):
            t = (val - C[ax]) / d[..., ax]; Pt = C + t[..., None] * d
            inb = (t > 0) & (Pt[..., 0] >= -0.01) & (Pt[..., 0] <= 10.01) & (Pt[..., 1] >= -0.5) & (Pt[..., 1] <= 20.01)
            cands.append(np.where(inb, t, np.inf))
        # the walls are glass or fence: what a ray shows is where it leaves the court (from a camera outside the
        # court a ray meets two walls; the first is only seen through)
        cands = [np.where(np.isfinite(c), c, -np.inf) for c in cands]
        tmin = np.max(cands, 0); tmin = np.where(np.isfinite(tmin), tmin, np.inf)
        zhit = np.where(np.isfinite(tmin), C[2] + tmin * d[..., 2], np.where(d[..., 2] > 0, 99.0, -1.0))
    far = ~np.isfinite(tmin) | (tmin >= EX_BOX_DEPTH)
    allowed = cv2.resize(((zhit >= 2.5) & far).astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST).astype(bool)
    allowed[:int(0.02 * H)] = False
    out = []
    for z0, z1 in ((0, W / 3), (W / 3, 2 * W / 3), (2 * W / 3, W)):
        sc_ = []
        for y in range(0, H - bh, 30):
            for x in range(int(z0), int(z1) - bw + 1, 30):
                if allowed[y:y + bh, x:x + bw].mean() < 0.97: continue
                sc_.append((float(tex[y:y + bh, x:x + bw].mean()), x, y))
        sc_.sort(reverse=True); got = []
        for s, x, y in sc_:
            if any(abs(x - a) < bw and abs(y - b) < bh for _, a, b in got): continue
            got.append((s, x, y))
            if len(got) == n_zone: break
        for s, x, y in got:
            X, Y = int(round(x / S)) // 2 * 2, int(round(y / S)) // 2 * 2
            out.append((X, Y, box[0], box[1]))
    return out


# Places of the court to watch: where painted lines meet, points of them between, the net's foot and the corners. The
# court is the same from both ends, so no place is "near" by its name: line_rows measures what the picture shows there.
FLOOR_PLACES = [(5, SVC_Y), (5, FAR_SVC_Y), (0, FAR_Y), (10, FAR_Y), (0, 0), (10, 0), (2.5, SVC_Y), (7.5, SVC_Y), (2.5, FAR_SVC_Y), (7.5, FAR_SVC_Y),
                (5, 4.3), (5, 6.5), (5, 15.7), (5, 13.5), (0, NET_Y), (10, NET_Y), (5, NET_Y)]


def floor_boxes(cam, box=None, overlap=0.5):
    """Boxes of the film for the drift samples at the court's own lines (FLOOR_PLACES), from the solved camera and not
    from the texture there: a line stays a line when the light changes. A place out of the picture has none, and a
    place whose box is mostly inside another's (`overlap`) neither. -> [(x, y, w, h)]"""
    W, H = cam.size; w, h = box or (int(round(W / 8)) // 2 * 2, int(round(W / 16)) // 2 * 2); out = []; m = 0.01 * W
    for X, Y in FLOOR_PLACES:
        (q,), (ok,) = cam.project([[X, Y, 0.0]], ok=True)
        if not ok or not (m <= q[0] < W - m and m <= q[1] < H - m): continue
        x, y = (int(np.clip(v - d / 2, 0, D - d)) // 2 * 2 for v, d, D in ((q[0], w, W), (q[1], h, H)))
        if any(max(0, w - abs(x - a)) * max(0, h - abs(y - b)) > overlap * w * h for a, b, *_ in out): continue
        out.append((x, y, w, h))
    return out


# the lines a drift sample is measured on: {name: (kind of _measure_line, point at s, s from, s to, step along, step to its side)}.
# The painted lines, the net's foot and top and the corner posts. Not the walls' feet: on IMG_7826 the edge found there
# jumps by 2 to 5 px between the turf, the plate and the frame when the light changes
TRACK_LINES = {
    'near_service': ('stripe', lambda s: (s, SVC_Y, 0), 0.1, 9.9, (0.1, 0, 0), (0, -0.1, 0)),
    'far_service': ('stripe', lambda s: (s, FAR_SVC_Y, 0), 0.1, 9.9, (0.1, 0, 0), (0, -0.1, 0)),
    'centre_near': ('stripe', lambda s: (5, s, 0), SVC_Y + 0.2, NET_Y - 0.3, (0, 0.1, 0), (0.1, 0, 0)),
    'centre_far': ('stripe', lambda s: (5, s, 0), NET_Y + 0.3, FAR_SVC_Y - 0.2, (0, 0.1, 0), (0.1, 0, 0)),
    'net_foot': ('cord', lambda s: (s, NET_Y, 0), 0.2, 9.8, (0.1, 0, 0), (0, -0.1, 0)),
    'net_top': ('top', lambda s: (s, NET_Y, NET_POST_Z - TOP_SAG * (1 - ((s - 5) / 5) ** 2)), 0.2, 9.8, (0.1, 0, 0), (0, 0, -0.1)),
    'corner_left': ('corner', lambda s: (0, FAR_Y, s), 0.1, 2.0, (0, 0, 0.1), (0.1, 0, 0)),
    'corner_right': ('corner', lambda s: (10, FAR_Y, s), 0.1, 2.0, (0, 0, 0.1), (-0.1, 0, 0)),
    'corner_near_left': ('corner', lambda s: (0, 0, s), 0.1, 2.0, (0, 0, 0.1), (0.1, 0, 0)),
    'corner_near_right': ('corner', lambda s: (10, 0, s), 0.1, 2.0, (0, 0, 0.1), (-0.1, 0, 0)),
}


class BoxStore:
    """One crop of the film as a small picture that _measure_line can read (as TileStore; its whole area counts)."""
    margin = 4

    def __init__(self, img): self.img = img; self.size = (img.shape[1], img.shape[0])

    def crop(self, x0, y0, w, h):
        out = np.zeros((h, w, 3), np.uint8); X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(self.size[0], x0 + w), min(self.size[1], y0 + h)
        if X1 > X0 and Y1 > Y0: out[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0] = self.img[Y0:Y1, X0:X1]
        return out


def line_rows(img, box, cam, colour='bright', search=10.0):
    """How far the court's lines in one crop (BGR; box: its place in the film) lie off the camera's picture of them. A
    line gives one number, across itself: along itself it cannot be seen to move. Edges and stripes are found by their
    shape, so brighter or darker light, or a shadow across the line, is not read as a move.
    -> {line: (P the court point, u its picture point, n the unit direction across, px off along n)}"""
    sc = cam.size[0] / 3840.0; c = copy.copy(cam); c.c = cam.c - np.array(box[:2], float); store = BoxStore(img); out = {}; W, H = store.size
    for name, (kind, at, a, b, dA, dN) in TRACK_LINES.items():
        P = np.array([at(v) for v in np.linspace(a, b, 300)], float); q, ok = c.project(P, ok=True)
        ok &= (q[:, 0] > 5) & (q[:, 0] < W - 5) & (q[:, 1] > 5) & (q[:, 1] < H - 5)
        if abs(P[0, 0] - P[-1, 0]) > 1: ok &= np.abs(P[:, 0] - 5) > (0.3 if kind == 'stripe' else 0.35)    # not where the centre line crosses it
        if ok.sum() < 2: continue
        P, q = P[ok], q[ok]; L = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        if L[-1] < 60 * sc: continue
        k = np.unique(np.searchsorted(L, np.linspace(0, L[-1], int(np.clip(L[-1] / (12 * sc), 8, 24))))); k = k[k < len(P)]
        X, _ = _measure_line(store, c, name, P[k], [(dA, dN)] * len(k), kind, search * sc, 0, sc, colour)
        if len(X) < max(5, 0.4 * len(k)): continue
        line = c.project(LINES3[name]); e = poly_dist(line, X); m = np.median(e); g = np.abs(e - m) <= max(1.5 * sc, 4 * np.median(np.abs(e - m)))
        i = int(np.argmin(np.linalg.norm(q - X[g].mean(0), axis=1))); t = c.project([P[i], np.add(P[i], dA)]); t = t[1] - t[0]; t = t / np.linalg.norm(t)
        if t @ (line[-1] - line[0]) < 0: t = -t                      # poly_dist counts from the line's own direction
        out[name] = (P[i], q[i] + box[:2], np.array([-t[1], t[0]]), float(e[g].mean()))
    return out


def _hp(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) if img.ndim == 3 else img.astype(np.float32)
    return g - cv2.GaussianBlur(g, (0, 0), 9.0)


def phase_shift(ref, img):
    """How far img moved against ref (px; +x right, +y down) and how well they match (0..1): phase correlation of
    the high-pass pictures (the light of the sun and the lamps changes; the edges do not)."""
    a, b = _hp(ref), _hp(img); win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    (dx, dy), r = cv2.phaseCorrelate(a, b, win)
    # phase correlation's sub-pixel peak is biased by up to 0.3 px; an ECC step from it is not (0.05 px on a test texture)
    if r >= EX_MATCH:
        W = np.float32([[1, 0, dx], [0, 1, dy]])
        try:
            _, W = cv2.findTransformECC(cv2.GaussianBlur(a, (0, 0), 1.0), cv2.GaussianBlur(b, (0, 0), 1.0), W, cv2.MOTION_TRANSLATION,
                                        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-4), None, 1)
            if math.hypot(W[0, 2] - dx, W[1, 2] - dy) < 2.0: dx, dy = float(W[0, 2]), float(W[1, 2])
        except cv2.error:
            pass
    return float(dx), float(dy), float(r)


def rotation_jacobian(cam, boxes, eps=1e-4):
    """For each box centre: d(picture point) / d(yaw, pitch, roll). A pure turn moves a picture point the same at any
    depth, so a point 10 m out along its ray will do. -> boxes x 2 x 3"""
    J = []
    for (x, y, w, h) in boxes:
        u = np.array([x + w / 2, y + h / 2]); nx, ny = (u - cam.c) / cam.f
        dirc = np.array([nx, ny, 1.0]); P = cam.C + 10.0 * (cam.R.T @ dirc) / np.linalg.norm(dirc)
        q0 = cam.project([P])[0]; Jb = np.zeros((2, 3))
        for k in range(3):
            p = cam.p.copy(); p[4 + k] += eps; Jb[:, k] = (Camera(p, cam.size).project([P])[0] - q0) / eps
        J.append(Jb)
    return np.array(J)


def box_points(cam, boxes):
    """For each box centre: a point 10 m out along its ray, and its picture point. -> (boxes x 3, boxes x 2)"""
    P = []
    for (x, y, w, h) in boxes:
        u = np.array([x + w / 2, y + h / 2]); nx, ny = (u - cam.c) / cam.f
        dirc = np.array([nx, ny, 1.0]); P.append(cam.C + 10.0 * (cam.R.T @ dirc) / np.linalg.norm(dirc))
    P = np.array(P); return P, cam.project(P)


def refine_turn(cam, P, q0, d, ok, x, it=3):
    """The turn x (radians) made exact: Gauss-Newton on the boxes' moves with the full projection, not the linear
    Jacobian (a turn of a degree bends the linear answer by a pixel at the picture's corners). As in solve_turn a
    quarter of the boxes at the most may be off it (by more than EX_DRIFT_FIT). -> turn or None"""
    if x is None: return None
    x = np.array(x, float); ok = np.array(ok, bool); use = ok.copy(); tgt = q0 + d
    def at(v):
        p = cam.p.copy(); p[4:7] += v; return Camera(p, cam.size).project(P)
    for i in range(it + 1):
        r = np.linalg.norm(at(x) - tgt, axis=1); use = ok & (r <= EX_DRIFT_FIT * 1.5)
        if use.sum() < 2 or ok.sum() - use.sum() > ok.sum() // 4: return None
        if i == it: return x
        q = at(x); r = (q - tgt)[use].reshape(-1); A = np.zeros((len(r), 3))
        for k in range(3):
            e = np.zeros(3); e[k] = 1e-5; A[:, k] = ((at(x + e) - q) / 1e-5)[use].reshape(-1)
        x = x - np.linalg.lstsq(A, r, rcond=None)[0]


def solve_turn(J, d, resp, min_resp=EX_MATCH):
    """The small turn (yaw, pitch, roll in radians) that moves the boxes by d (boxes x 2). A turn moves near and far
    alike, so it must explain the boxes that match (resp) together: a quarter of them at the most is left out (a
    player stands there), each other within EX_DRIFT_FIT. More would let a slide pass as a turn of the boxes that
    are far away. -> (turn, rms px, boxes used) or (None, ...)"""
    use = np.asarray(resp) >= min_resp; drop = int(use.sum()) // 4
    while True:
        if use.sum() < 2: return None, None, int(use.sum())
        A = J[use].reshape(-1, 3); b = d[use].reshape(-1)
        x, *_ = np.linalg.lstsq(A, b, rcond=None); r = np.linalg.norm((J @ x) - d, axis=1)
        worst = int(np.argmax(np.where(use, r, -1)))
        if r[worst] <= EX_DRIFT_FIT or drop == 0: break
        use[worst] = False; drop -= 1
    rms = float(np.sqrt(np.mean(r[use] ** 2)))
    return (x if r[worst] <= EX_DRIFT_FIT else None), rms, int(use.sum())


def register_samples(crops, lags=(1, 2, 3, 5, 8, 13, 21)):
    """The boxes of every sample registered against their neighbours `lags` samples on (the light changes slowly
    over a match, and one far reference stops matching), then each box's place solved by least squares over all
    links, with links that disagree by more than 3 robust sigmas (0.5 px at the least) left out.
    The samples linked (half the boxes or more matching) to one another form groups; the group of the longest time
    is the film's own picture (a phone that fell films a still picture of its own, linked only to itself).
    -> dict(member: bool per sample, shifts: samples x boxes x 2 (px, against the group's middle sample; NaN where a
    box has no link), ref: that sample, links: number of links)"""
    n = len(crops); idx = [i for i in range(n) if crops[i] is not None]
    nb = len(crops[idx[0]]) if idx else 0; links = []
    for i in idx:
        for L in lags:
            j = i + L
            if j >= n or crops[j] is None: continue
            for b in range(nb):
                dx, dy, r = phase_shift(crops[i][b], crops[j][b])
                if r >= EX_MATCH: links.append((i, j, b, dx, dy, r))
    parent = list(range(n))

    def root(a):
        while parent[a] != a: parent[a] = parent[parent[a]]; a = parent[a]
        return a
    cnt = {}
    for i, j, b, *_ in links: cnt[(i, j)] = cnt.get((i, j), 0) + 1
    for (i, j), c in cnt.items():
        if c >= max(2, (nb + 1) // 2): parent[root(i)] = root(j)
    comps = {}
    for i in idx: comps.setdefault(root(i), []).append(i)
    if not comps: return dict(member=np.zeros(n, bool), shifts=np.full((n, nb, 2), np.nan), ref=None, links=0)
    comp = max(comps.values(), key=lambda c: (c[-1] - c[0], len(c)))
    member = np.zeros(n, bool); member[comp] = True; ref = comp[len(comp) // 2]
    col = {s: k for k, s in enumerate(comp)}; out = np.full((n, nb, 2), np.nan)
    for b in range(nb):
        E = [(col[i], col[j], dx, dy, r) for i, j, bb, dx, dy, r in links if bb == b and i in col and j in col]
        if not E: continue
        E = np.array(E); use = np.ones(len(E), bool)
        for _ in range(4):
            A = np.zeros((use.sum() + 1, len(comp))); w = np.sqrt(E[use, 4])
            A[np.arange(use.sum()), E[use, 1].astype(int)] = w; A[np.arange(use.sum()), E[use, 0].astype(int)] = -w
            A[-1, col[ref]] = 100.0
            S = np.linalg.lstsq(A, np.r_[E[use, 2:4] * w[:, None], [[0.0, 0.0]]], rcond=None)[0]
            r = np.linalg.norm(S[E[:, 1].astype(int)] - S[E[:, 0].astype(int)] - E[:, 2:4], axis=1)
            sig = 1.4826 * float(np.median(r[use])); new = r <= max(0.5, 3 * sig)
            if np.array_equal(new, use): break
            use = new
        seen = np.zeros(len(comp), bool); seen[E[use, 0].astype(int)] = True; seen[E[use, 1].astype(int)] = True; seen[col[ref]] = True
        for k, s in enumerate(comp):
            if seen[k]: out[s, b] = S[k]
    return dict(member=member, shifts=out, ref=ref, links=len(links))


def turns_of(J, shifts, member):
    """Each member sample's turn (radians) from its boxes' shifts; None where the boxes do not agree."""
    out = [None] * len(shifts)
    for j in np.where(member)[0]:
        d = shifts[j]; ok = ~np.isnan(d[:, 0])
        x, rms, nb = solve_turn(J, np.nan_to_num(d), ok.astype(float))
        out[j] = x
    return out


def motion_of(cam, turns, pts=((0.2, 0.3), (0.8, 0.3), (0.2, 0.7), (0.8, 0.7))):
    """The picture's motion (px) at a few places for each turn (yaw, pitch, roll[, share of f]): samples x places x 2
    (NaN where no turn)."""
    W, H = cam.size; P = np.array([(a * W, b * H) for a, b in pts]); out = np.full((len(turns), len(P), 2), np.nan)
    J = np.concatenate([rotation_jacobian(cam, [(x - 1, y - 1, 2, 2) for x, y in P]), (P - cam.c)[:, :, None]], 2)
    for j, x in enumerate(turns):
        if x is not None: out[j] = J[:, :, :len(x)] @ x
    return out


def usable_runs(good, gap=EX_GAP):
    """Index runs of good samples, a gap of up to `gap` bad ones inside a run. -> [(i0, i1)]"""
    runs, i, n = [], 0, len(good)
    while i < n:
        if not good[i]: i += 1; continue
        j = i; bad = 0; k = i
        while k + 1 < n:
            k += 1
            if good[k]: j = k; bad = 0
            else:
                bad += 1
                if bad > gap: break
        runs.append((i, j)); i = j + 1
    return runs


def steady_stretch(times, shifts, good, length=EX_STRETCH, slack=0.25):
    """The window of `length` s inside the usable samples whose picture moves least (peak to peak of each place's
    dx and dy); of those within `slack` px of the least, the one nearest the middle of the usable time (the median
    of a stretch with play in it has no players: before play they may stand still). shifts: samples x places x 2
    (NaN where not measured). -> (t0, t1, peak to peak px) or None"""
    times = np.asarray(times, float); idx = np.where(good)[0]
    if len(idx) < 3: return None
    mid = 0.5 * (times[idx[0]] + times[idx[-1]]); cands = []
    for i in idx:
        w = idx[(times[idx] >= times[i]) & (times[idx] <= times[i] + length)]
        if len(w) < 3 or times[w[-1]] - times[i] < 0.6 * length: continue
        S = shifts[w]
        if np.isnan(S).all(): continue
        with np.errstate(all='ignore'):
            p2p = float(np.nanmax(np.nanmax(S, 0) - np.nanmin(S, 0)))
        if np.isfinite(p2p): cands.append((p2p, abs(0.5 * (times[i] + times[w[-1]]) - mid), float(times[i]), float(times[w[-1]])))
    if not cands: return None
    least = min(c[0] for c in cands)
    p2p, _, t0, t1 = min((c for c in cands if c[0] <= least + slack), key=lambda c: c[1])
    return t0, t1, round(p2p, 2)


def _turn_fields(x, end=''):
    """A turn as a court file writes it: degrees, and the focal length against the camera's (f_scale) when it was fitted.
    end '_t0' or '_t1': the turn at a piece's end."""
    out = {'ypr' + (end or '_delta'): [round(float(np.degrees(v)), 5) for v in x[:3]]}
    if len(x) > 3: out['f_scale' + end] = round(1.0 + float(x[3]), 6)
    return out


def drift_blocks(times, turns, t0, t1, block=EX_BLOCK, far=None, min_n=2):
    """The turns of the samples (radians, None where not measured) -> blocks of `block` s over t0..t1 with the median
    turn of their samples: [{'t0', 't1', 't', 'ypr_delta' (degrees), 'n'}]. far(median, turn): True when a sample lies too
    far from its block's median; such a block is cut in two, down to `min_n` samples (the phone turns, or its focal length
    changes, fast there)."""
    times = np.asarray(times, float); nb = max(1, int(round((t1 - t0) / block))); edges = np.linspace(t0, t1, nb + 1); out = []

    def one(a, b, last):
        k = [i for i, t in enumerate(times) if a <= t < b or (last and t == b)]
        v = np.array([turns[i] for i in k if turns[i] is not None])
        if not len(v): return
        med = np.median(v, 0)
        if far is not None and len(v) >= 2 * min_n and any(far(med, x) for x in v):
            m = 0.5 * (a + b); one(a, m, False); one(m, b, last); return
        out.append(dict(t0=round(float(a), 1), t1=round(float(b), 1), t=round(float(np.median(times[k])), 1), **_turn_fields(med), n=int(len(v))))
    for a, b in zip(edges[:-1], edges[1:]): one(a, b, b == t1)
    return out


def corner_move(cam, a, b):
    """The largest move (px) of the picture's corner places between two turns (radians)."""
    m = motion_of(cam, [a, b]); return float(np.linalg.norm(m[1] - m[0], axis=1).max())


def locate_jumps(cam, samples, measure):
    """More samples where the phone was knocked. samples: [dict(t, turn, ...)] in time order, all with a turn;
    measure(a, b, t): the sample of film time t, from its neighbours a and b, or None (no picture, no turn). Two
    neighbours more than EX_JUMP_PX apart get one between them, again and again, until they agree (a creep) or the
    step lies within EX_JUMP_S. A single sample that both its neighbours contradict goes. -> the longer list"""
    far = lambda a, b: corner_move(cam, a['turn'], b['turn']) > EX_JUMP_PX * cam.size[0] / 3840.0; left = [EX_JUMP_FRAMES]; v = list(samples)
    v = [s for i, s in enumerate(v) if not (0 < i < len(v) - 1 and far(v[i - 1], s) and far(s, v[i + 1]) and not far(v[i - 1], v[i + 1]))]

    def between(a, b):
        if not far(a, b) or b['t'] - a['t'] <= EX_JUMP_S: return []
        for k in (0.5, 0.25, 0.75):
            if left[0] <= 0: return []
            left[0] -= 1; m = measure(a, b, a['t'] + k * (b['t'] - a['t']))
            if m is not None: return between(a, m) + [m] + between(m, b)
        return []
    out = v[:1]
    for a, b in zip(v[:-1], v[1:]): out += between(a, b) + [b]
    return out


def track_pieces(cam, times, turns, usable, judge=None, max_gap=None, step=None):
    """The drift blocks of the samples' turns (radians, None where not measured; turns is changed in place).
    A jump (neighbour samples whose turns differ by more than EX_JUMP_PX at the picture's corners: the phone knocked,
    or falling) cuts the track into pieces: no block and no interpolation crosses it, and the time between the two
    samples has no camera. So does a time of more than max_gap s without a sample. A last piece of fewer than
    EX_JUMP_KEEP samples is not a camera that holds still, so the track ends before it.
    judge(indices of samples) -> (why, {numbers for the block}): a block that is not a proven turn (why: see
    judge_block) is cut in two and each half judged again, down to 2 samples, and is then taken out.
    step: s between the regular samples; a piece with too few of them (EX_PIECE_BLOCKS) is taken out. None: not asked.
    -> (blocks, usable [t0, t1], [[t0, t1, why]]: times taken out)"""
    good = [j for j in range(len(times)) if turns[j] is not None]; u0, u1 = usable; none = []; sc = cam.size[0] / 3840.0
    if not good: return [], list(usable), none
    pieces, cur, cuts = [], [good[0]], []
    for a, b in zip(good[:-1], good[1:]):
        gap = max_gap is not None and times[b] - times[a] > max_gap
        if gap or corner_move(cam, turns[a], turns[b]) > EX_JUMP_PX * sc:
            pieces.append(cur); cur = []; cuts.append('not measured' if gap else 'the phone was knocked')
        cur.append(b)
    pieces.append(cur); cut_end = False
    while len(pieces) > 1 and len(pieces[-1]) < EX_JUMP_KEEP:
        cut_end = True
        for j in pieces.pop(): turns[j] = None
    if cut_end: u1 = min(u1, round(float(times[pieces[-1][-1]]), 1))
    drift, piece = [], 0

    def judged(b, pc, last):
        """The block, or the parts of it that hold. -> [(block, None) or ((t0, t1), why)]"""
        js = [j for j in pc if b['t0'] <= times[j] < b['t1'] or (last and times[j] == b['t1'])]
        why, facts = judge(js) if js else ('not measured', {})
        if not why: b.update(facts); return [(b, None)]
        m = round(0.5 * (b['t0'] + b['t1']), 1); parts = [[j for j in js if times[j] < m], [j for j in js if times[j] >= m]]
        if len(js) < 4 or min(map(len, parts)) < 2: return [((b['t0'], b['t1']), why)]
        out = []
        for (p, q), k in zip(((b['t0'], m), (m, b['t1'])), parts):
            x = np.median([turns[j] for j in k], 0)
            out += judged(dict(t0=p, t1=q, t=round(float(np.median([times[j] for j in k])), 1), **_turn_fields(x), n=len(k)), pc, last and q == b['t1'])
        return out
    for k, pc in enumerate(pieces):
        t0 = u0 if k == 0 else round(float(times[pc[0]]), 1); t1 = u1 if k == len(pieces) - 1 else round(float(times[pc[-1]]), 1)
        if k: none.append([round(float(times[pieces[k - 1][-1]]), 1), t0, cuts[k - 1]])
        blocks = drift_blocks([times[j] for j in pc], [turns[j] for j in pc], t0, t1, far=lambda m, x: corner_move(cam, m, x) > EX_BLOCK_PX * sc); runs = [[]]
        for i, b in enumerate(blocks):
            for v, why in ([(b, None)] if judge is None else judged(b, pc, i == len(blocks) - 1)):
                if why: none.append([v[0], v[1], why]); runs.append([])
                else: runs[-1].append(v)
        for i, r in enumerate(runs):
            if not r: continue
            js = [j for j in pc if r[0]['t0'] <= times[j] <= r[-1]['t1']]
            apart = [times[js[0]]]
            for j in js[1:]: apart += [times[j]] if step and times[j] - apart[-1] >= 0.9 * step else []
            if step and len(apart) < 2 * EX_PIECE_BLOCKS:
                none.append([round(float(times[js[0]]), 1), round(float(times[js[-1]]), 1), f'too short to tell a phone at rest from one that still moves: {len(apart)} of {2 * EX_PIECE_BLOCKS} samples {step:.0f} s apart']); continue
            # next to a time without a camera the piece reaches to its last sample, not to the block's edge
            if i: r[0]['t0'] = round(float(times[js[0]]), 1)
            if i < len(runs) - 1: r[-1]['t1'] = round(float(times[js[-1]]), 1)
            r[0].update(_turn_fields(turns[js[0]], '_t0')); r[-1].update(_turn_fields(turns[js[-1]], '_t1'))   # the piece's ends, not only its blocks' middles
            for b in r: b['piece'] = piece
            drift += r; piece += 1
    if drift: u0, u1 = max(u0, drift[0]['t0']), min(u1, drift[-1]['t1'])
    return drift, [u0, u1], sorted(none)


def track_blocks(cam, times, turns, usable):
    """track_pieces for turns alone. -> (blocks, usable [t0, t1])"""
    return track_pieces(cam, times, turns, usable)[:2]


def camera_of(c):
    """A court file's camera (f, C, ypr in degrees, k1(, k2), size) -> Camera."""
    p = [c['f'], *c['C'], *[math.radians(v) for v in c['ypr']], c.get('k1', 0.0)] + ([c['k2']] if c.get('k2') else [])
    return Camera(p, tuple(c.get('size') or (W0, H0)))


def camera_at(doc, t=None, size=None):
    """court.json (a doc) -> the camera at film time t (Camera; the size of doc['camera'], or `size`). Without a drift
    track, or t None: the camera as it is. Where the court has no camera (court_file.NoCamera): None."""
    try: c = court_file.camera_at(doc, t)
    except NoCamera: return None
    big = doc.get('camera_4k')
    if t is None and size and big and size[0] == (big.get('size') or [0])[0]: c = big        # not the rounded small one
    cam = camera_of(c)
    return scaled(cam, size) if size else cam


def load_camera(path, t=None, need_exact=False, size=None):
    """The loader for a reader that wants the camera: court.json (a path or the doc) -> the Camera of film time t.
    CoarseCourt: need_exact and the court is coarse. NoCamera: no camera at t. A file without drift and accuracy (all
    files before 23 December 2026) gives its camera at any t."""
    doc = load_court(path, None, need_exact); court_file.camera_at(doc, t)
    return camera_at(doc, t, size)


def court_at(doc, t):
    """A court.json for film time t: the fields and the camera of that time, for readers that know no drift
    (court_file.load_court). None outside the drift track's time."""
    cam = camera_at(doc, t)
    if cam is None: return None
    out = dict(doc); out.update(court_fields(cam)); out['t'] = t
    if 'accuracy_px' in doc: out['accuracy_px'] = court_file.error_px(doc, t)
    [out.pop(k, None) for k in ('drift', 'camera_4k', 'cameras', 'pieces')]
    return out


def turned(cam, x):
    """The camera turned by x (yaw, pitch, roll in radians[, the change of its focal length as a share])."""
    p = cam.p.copy(); p[4:7] += x[:3]
    if len(x) > 3: p[0] *= 1 + x[3]
    c = Camera(p, cam.size); c.sag = cam.sag; c.nu = cam.nu; return c


def _move_jac(cam, P):
    """d(picture of P) / d(yaw, pitch, roll, share of f, X, Y, Z of the phone). P: one point (-> 2 x 7) or N (-> N x 2 x 7)"""
    P = np.asarray(P, float); out = np.zeros((*np.atleast_2d(P).shape[:-1], 2, 7))
    for k, (i, e) in enumerate(((4, 1e-5), (5, 1e-5), (6, 1e-5), (0, cam.f * 1e-5), (1, 1e-5), (2, 1e-5), (3, 1e-5))):
        for s in (1, -1): p = cam.p.copy(); p[i] += s * e; out[:, :, k] += s * Camera(p, cam.size).project(np.atleast_2d(P)) / 2e-5
    return out if P.ndim > 1 else out[0]


def _robust(A, b, soft, prior=None, mean=0.0, it=30):
    """Least squares in which a row far off counts little (first as |r|, then as a Cauchy weight). prior: sd of each unknown
    about its mean; it always counts in full, however far the rows pull. -> (unknowns, errors b - A x, weights)"""
    n = A.shape[1]; Q = np.zeros((0, n)) if prior is None else np.diag(soft / np.asarray(prior, float)); w = np.ones(len(b)); q = Q @ np.broadcast_to(np.asarray(mean, float), n)
    for i in range(it):
        x = np.linalg.lstsq(np.r_[A * w[:, None], Q], np.r_[b * w, q], rcond=None)[0]; r = b - A @ x
        w = 1 / np.sqrt(np.maximum(np.abs(r) / soft, 1.0)) if i < 8 else 1 / np.sqrt(1 + (r / soft) ** 2)
    return x, r, w


class Tracker:
    """One exact camera, and what the median of its steady stretch shows in the sample boxes: the zero of the drift.
    high: boxes that are matched as pictures (drift_boxes), floor: boxes whose court lines are measured (floor_boxes).
    A sample's turn (and the small change of the focal length of a warm or refocused lens) must explain both."""

    def __init__(self, cam, high, floor, median, colour='bright', stretch=(0.0, 0.0), spread=0.0, unc=None, band_h=None):
        """unc: the camera's own spread (uncertainty()); spread: that of its painted lines (one standard deviation, px), when there is no unc.
        band_h: the height of the net's band (px) when it hides the far service line: a stripe on it is not that line, and neither is one measured from a place
        on it, so such a row is not kept."""
        if unc: spread = (unc.get('lines_px') or {}).get('sd_max', EX_FLOOR_SD * cam.size[0] / 3840.0)
        self.cam, self.high, self.floor, self.colour, self.stretch = cam, high, floor, colour, stretch; self.sc = cam.size[0] / 3840.0; self.spread = spread
        L = court_lines3(); q, ok = cam.project(L, ok=True); self.L = _move_jac(cam, L[ok & (q >= 0).all(1) & (q < cam.size).all(1)]); self.promise = promise_rows(cam, unc, band_h)
        self.med = [cv2.cvtColor(median.crop(*b), cv2.COLOR_BGR2GRAY) for b in high]
        self.J = rotation_jacobian(cam, high); self.P, self.q0 = box_points(cam, high); self.zero, self.G, self.near = {}, {}, {}
        for k, b in enumerate(floor):
            for name, (P, u, n, d) in line_rows(median.crop(*b), b, cam, colour).items():
                if name == 'far_service' and band_h is not None and on_the_band(cam, [u, u + d * n], band_h).any(): continue
                self.zero[(k, name)] = d; self.G[(k, name)] = n @ _move_jac(cam, P)
                self.near[(k, name)] = np.linalg.norm(self.G[(k, name)][4:]) * 0.01 >= EX_NEAR_CM * self.sc
        for k in range(len(high)):                 # what a high box shows stands where its ray leaves the court's walls, or behind
            d = self.P[k] - cam.C; t = min((max(-cam.C[a] / d[a], (S - cam.C[a]) / d[a]) for a, S in ((0, 10.0), (1, FAR_Y)) if abs(d[a]) > 1e-9), default=2.0); t = t if t > 0 else 2.0
            for a in (0, 1): self.G[('high', k, a)] = _move_jac(cam, cam.C + t * d)[a]; self.near[('high', k, a)] = False

    def rows(self, imgs, x, search):
        """The lines of one sample's floor crops, measured near where the turn x puts them. -> [(key, P, n, px, where the turn x puts P)]"""
        c = turned(self.cam, x); out = []
        for k, (b, im) in enumerate(zip(self.floor, imgs)):
            for name, (P, u, n, d) in line_rows(im, b, c, self.colour, search).items():
                if (k, name) in self.zero: out.append(((k, name), P, n, d - self.zero[(k, name)], c.project([P])[0]))
        return out

    def errors(self, x, d, rows):
        """{key: px off} at the turn x, of the high boxes' shifts d (boxes x 2, NaN: none) and the lines' rows."""
        c = turned(self.cam, x); out = {}
        if rows:
            Q = c.project(np.array([r[1] for r in rows]))
            out = {key: v - float(n @ (q - qm)) for (key, P, n, v, qm), q in zip(rows, Q)}
        r = d - (c.project(self.P) - self.q0)
        for k in np.where(~np.isnan(d[:, 0]))[0]: out[('high', int(k), 0)], out[('high', int(k), 1)] = float(r[k, 0]), float(r[k, 1])
        return out

    def solve(self, x, d, rows):
        """The turn that explains the high boxes and the lines together, from the turn x. -> (turn, errors) or (None, ...)"""
        x = np.r_[x, np.zeros(4 - len(x))]
        for _ in range(3):
            e = self.errors(x, d, rows)
            if len(e) < EX_ROWS: return None, e
            keys = list(e); A = np.array([self.G[k][:4] for k in keys]); b = np.array([e[k] for k in keys])
            dx, _, _ = _robust(A, b, EX_ROW_PX * self.sc, EX_TURN_SD, -x); x = x + dx
            if np.abs(self._px(dx)).max() < 0.02 * self.sc: break
        return x, self.errors(x, d, rows)

    def _px(self, x): return motion_of(self.cam, [x])[0]

    def sample(self, t, d, imgs, starts, g=None):
        """One frame's turn. d: the high boxes' shifts against the median; imgs: the floor crops (BGR); starts: turns to look
        near, the high boxes' own is tried first. -> dict(t, turn (4), e, rows, d, g) or None (no turn explains the frame, or
        only one with more change of the focal length than EX_F_MAX: that is not a warm lens)"""
        ok = ~np.isnan(d[:, 0]); d0 = np.nan_to_num(d); x, _, _ = solve_turn(self.J, d0, ok.astype(float)); x = refine_turn(self.cam, self.P, self.q0, d0, ok, x)
        best = None
        for x0 in ([] if x is None else [x]) + [v for v in starts if v is not None]:
            x1 = np.r_[x0, np.zeros(4 - len(x0))]
            for search in (12.0, 7.0):
                rows = self.rows(imgs, x1, search); x2, e = self.solve(x1, d, rows)
                if x2 is None: break
                moved = np.abs(self._px(x2 - x1)).max(); x1 = x2
                if moved < 2.0 * self.sc: break
            if x2 is None or abs(x2[3]) > EX_F_MAX: continue
            v = np.abs(np.array(list(e.values()))) <= 1.5 * EX_DRIFT_FIT * self.sc
            if v.mean() >= EX_AGREE and sum(k[0] != 'high' for k in e) >= 3 and (best is None or v.sum() > best[0]): best = (v.sum(), x2, e, rows)
            if best is not None and v.mean() > 0.85: break
        return None if best is None else dict(t=float(t), turn=best[1], e=best[2], rows=best[3], d=d, g=g)

    def judge(self, es):
        return judge_block(es, self.G, self.near, self.L, self.sc, self.spread, self.promise)


def _slide_fit(B, r, soft, prior):
    """The whole slide (the last three unknowns, in units of EX_SLIDE) that explains the errors best with a turn. Rows can
    disagree in two ways, so it starts from all rows alike, slowly harder (16 .. 1 times soft), and from _robust. Two
    answers that explain the rows about as well (2 in the cost): the longer slide, because it is not ruled out. -> 3 numbers"""
    P = np.asarray(prior, float); fits = []
    for how in (0, 1):
        x, e, w = _robust(B, r, soft, P)
        if how:
            w = np.ones(len(r))
            for s in np.repeat([16, 8, 4, 2, 1], 20):
                x = np.linalg.lstsq(np.r_[B * w[:, None], np.diag(soft / P)], np.r_[r * w, np.zeros(len(P))], rcond=None)[0]; e = r - B @ x; w = 1 / np.sqrt(1 + (e / (s * soft)) ** 2)
        fits.append((float(np.log1p((e / soft) ** 2).sum() + ((x / P) ** 2).sum()), x[-3:]))
    return max((x for v, x in fits if v <= min(f[0] for f in fits) + 2.0), key=np.linalg.norm)


def _hidden(D, near, noise):
    """What a block that passes judge_block can still hide, for block_error and row_error: how the turn follows a unit slide (all rows, or only the
    far ones when it sets the near ones aside), and the covariance of a turn and a slide that rows of this noise leave."""
    D = D * EX_UNIT; P = np.array(EX_TURN_SD); K = []
    for A in (D, D[~near]): K.append(np.linalg.solve(A[:, :4].T @ A[:, :4] + np.diag((noise / P) ** 2), A[:, :4].T @ A[:, 4:]))
    return K, np.linalg.inv(D.T @ D + np.diag((noise / np.r_[P, 9, 9, 9]) ** 2)) * noise ** 2


def block_error(D, near, noise, L):
    """How far off a line of the court (px, its worst place in the picture, any direction) a block may be that passes judge_block: a slide
    of EX_SLIDE_ANY in the worst direction, taken for a turn, and two standard deviations of the rows' noise beside it.
    A slid block's turn follows all rows, or only the far ones when it sets the near ones aside: the worse of the two. The two add up (not in
    quadrature): the limit holds for the slide that the rows show, so a larger one passes when their noise hides the rest.
    D: the derivatives of the rows that agree; L: those of the court's lines (places x 2 x 7). -> (slide px, noise px)"""
    K, C = _hidden(D, near, noise); L = L * EX_UNIT; slide = [np.linalg.norm(L[:, :, 4:] - L[:, :, :4] @ k, 2, (1, 2)).max() for k in K]
    return EX_SLIDE_ANY * float(max(slide)), 2 * float(np.sqrt(np.linalg.eigvalsh(L @ C @ L.transpose(0, 2, 1))[:, -1].max()))


def row_error(D, near, noise, R):
    """block_error for numbers (px across a line, m on the floor) instead of picture points. R: their derivatives (... x 7). -> the two together"""
    K, C = _hidden(D, near, noise); R = R * EX_UNIT; slide = np.max([np.linalg.norm(R[..., 4:] - R[..., :4] @ k, axis=-1) for k in K], 0)
    return EX_SLIDE_ANY * slide + 2 * np.sqrt(np.maximum(((R @ C) * R).sum(-1), 0))


def promise_rows(cam, unc=None, band_h=None):
    """What judge_block needs to hold a block to the promise of "exact" (EX_LINE_CM), from the film's own camera.
    -> dict(lines={painted line: (places (N x 2, m), derivatives of the px across the line (N x 7), px that EX_LINE_CM is there, the
    camera's own spread (px, one sd))}, floor=(derivatives of m on the floor (places of FLOOR_AT x 2 x 7), the camera's own spread there (m)))
    A line that the camera does not use (no spread stated) is not in it, and neither is the far service line where the net's band (band_h px) hides it."""
    own = ((unc or {}).get('lines_px') or {}).get('lines') or {}; every = ((unc or {}).get('lines_px') or {}).get('sd_max', 0.0); lines = {}
    for n in PAINT:
        P = np.clip(_seg(LINES3[n][0], LINES3[n][-1], 60), (0, SVC_Y, 0), (10, FAR_SVC_Y, 0)); q, ok = cam.project(P, ok=True); ok &= (q >= 0).all(1) & (q < cam.size).all(1)
        if band_h is not None: ok &= ~in_hidden_floor(cam, P, band_h)
        P = P[ok]
        if len(P) < 2 or (own and n not in own): continue
        d = (P[-1] - P[0])[:2]; d = d / np.linalg.norm(d); side = np.array([-d[1], d[0]]); B = floor_scale(cam, P); P, B = P[~np.isnan(B[:, 0, 0])], B[~np.isnan(B[:, 0, 0])]
        m = side @ B; k = np.linalg.norm(m, axis=1)          # m of floor across the line for a px straight across its picture
        lines[n] = P[:, :2], np.einsum('ni,nij->nj', m / k[:, None], _move_jac(cam, P)), EX_LINE_CM / 100 / k, own.get(n, every)
    P = floor_places(); sd = (unc or {}).get('floor_cm'); sd = np.zeros((len(P), 2)) if sd is None else np.array([[np.nan] * 2 if c is None else c for row in sd for c in row]) / 100
    return dict(lines=lines, floor=(floor_scale(cam, P) @ _move_jac(cam, P), sd))


def judge_block(es, G, near, L, sc=1.0, spread=0.0, promise=None):
    """Is a block of samples a turn of the phone? es: each sample's errors {key: px} at its own turn; G: {key: its
    derivative by (yaw, pitch, roll, share of f, X, Y, Z)}; near: {key: bool}. The block's errors are the medians of its
    samples (a player does not stand still). It is judged by agreement:
    - one bad near box (over EX_NEAR_PX), or a quarter of them, is dropped; more, or fewer than EX_NEAR_MIN good ones:
      not a proven turn;
    - for each way a phone can slide (EX_SLIDE: across, along, down) the best slide with all the boxes, the dropped ones
      too: a block that asks for half of it slid;
    - the best slide in any direction (_slide_fit), as long as EX_SLIDE_ANY units, slid too: back and up along the line of
      sight to a near line moves that line little, and no single way shows it;
    - the stated error: what a passing block can still hide (block_error; L: the derivatives of the court's lines), and with it, in quadrature, two
      standard deviations of the camera itself (spread). The fewer lines, or the more they disagree, the larger;
    - the promise (promise_rows): the same error across each painted line, against half the line's width there (EX_LINE_CM, EX_LINE_PX).
      A block that may put one of them farther off is not exact.
    -> (why or None, dict(rms_px, near_px: what the lines measured show; err_px: how far off a line of the court may be; all px at 4K.
    err_share: how much of what exact allows the worst painted line takes; err_cm, err_at: how far off that line may be, across itself, and its place
    (m), where half the paint is EX_LINE_PX or more (thinner lines, the far ones: err_lines, {painted line: cm}); err_floor: cm along X and Y
    at the places of FLOOR_AT; slide_mm, slide_any, dropped))"""
    n = {}; [n.__setitem__(k, n.get(k, 0) + 1) for e in es for k in e]
    keys = [k for k in n if n[k] >= max(1, len(es) / 3)]; soft = EX_ROW_PX * sc
    if len(keys) < EX_ROWS: return 'too little of the court was seen', {}
    r = np.array([np.median([e[k] for e in es if k in e]) for k in keys]); D = np.array([G[k] for k in keys]); A = D[:, :4]; P0 = EX_TURN_SD
    _, e, w = _robust(A, r, soft, P0); off = {}
    for k, v in zip(keys, e):
        if near[k]: off[k[0]] = max(off.get(k[0], 0.0), abs(float(v)))
    bad = [b for b, v in off.items() if v > EX_NEAR_PX * sc]; good = len(off) - len(bad); kept = np.abs(e) <= 3 * soft
    facts = dict(rms_px=round(float(np.sqrt(np.mean(e[kept] ** 2))) / sc if kept.any() else 99.0, 2), near_px=round(max([v for b, v in off.items() if b not in bad], default=0.0) / sc, 2))
    if bad: facts['dropped'] = len(bad)
    if len(off) < EX_NEAR_MIN: return 'the near floor was not seen, so a slide is not ruled out', facts
    T = []
    for a, unit in enumerate(EX_SLIDE):
        x, _, _ = _robust(np.c_[A, D[:, 4 + a]], r, soft, [*P0, 1.0]); T.append(float(x[4]) / unit)
    facts['slide_mm'] = [round(t * u * 1000, 1) for t, u in zip(T, EX_SLIDE)]; a = int(np.argmax(np.abs(T)))
    if abs(T[a]) >= 0.5: return f"near and far do not turn together: the phone slid ({abs(facts['slide_mm'][a]):.0f} mm {('across', 'along', 'up or down')[a]})", facts
    v = _slide_fit(np.c_[A, D[:, 4:] * np.array(EX_SLIDE)], r, soft, [*P0, 9.0, 9.0, 9.0]); facts['slide_any'] = round(float(np.linalg.norm(v)), 2)
    if facts['slide_any'] >= EX_SLIDE_ANY: return f'near and far do not turn together: the phone slid ({np.linalg.norm(v * np.array(EX_SLIDE)) * 1000:.0f} mm)', facts
    if good < EX_NEAR_MIN or len(bad) > max(1, len(off) // 4): return f'near and far do not turn together ({max(off.values()) / sc:.1f} px): the phone slid', facts
    noise = max(EX_NOISE_PX * sc, math.sqrt(float(np.sum(e[kept] ** 2)) / max(1, kept.sum() - 7)))         # 7: a turn, f, a slide
    A = D[kept], np.array([near[k] for k in keys])[kept], noise; facts['err_px'] = round(math.hypot(sum(block_error(*A, L)), 2 * spread) / sc, 2)
    if promise is None: return None, facts
    at = []; facts['err_lines'] = {}
    for n, (P, R, half, sd) in promise['lines'].items():
        v = np.hypot(row_error(*A, R), 2 * sd); cm = v / half * EX_LINE_CM; share = v / np.maximum(half, EX_LINE_PX * sc); facts['err_lines'][n] = round(float(cm.max()), 1)
        at += [(h >= EX_LINE_PX * sc, float(q), float(c), float(x) / sc, n, xy) for h, q, c, x, xy in zip(half, share, cm, v, P)]
    R, sd = promise['floor']; facts['err_floor'] = _grid(np.hypot(row_error(*A, np.nan_to_num(R)), 2 * sd) * 100 + 0 * R[:, :, 0])
    if not at: return 'no painted line to hold the camera to', facts
    b = max(at, key=lambda v: v[1]); a = max(at, key=lambda v: v[:2])
    facts.update(err_cm=round(a[2], 2), err_at=[round(float(v), 2) for v in a[5]], err_share=round(b[1], 2))
    if b[1] > 1: return f"a slide that the lines seen cannot show may put the line {b[4]} {b[2]:.1f} cm off ({b[3]:.1f} px at 4K), more than exact allows (half its width, {EX_LINE_CM} cm, or {EX_LINE_PX} px)", facts
    return None, facts


def sample_film(film, high, floor, step=EX_STEP, log=None):
    """The drift boxes of a frame every `step` s of the film: the high ones grey, the floor ones in colour (kept as PNG
    in memory). -> (times, [high boxes' crops or None], [floor boxes' PNGs or None])"""
    times = list(np.arange(step / 2, film.dur - 0.5, step)); crops, lines = [], []; nh = len(high)
    for i, t in enumerate(times):
        g = film.grab(t, high + floor)
        crops.append(None if g is None else [cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) for x in g[:nh]])
        lines.append(None if g is None else [cv2.imencode('.png', x)[1] for x in g[nh:]])
        if log and i % 20 == 0: log(f'exact: drift sample {i + 1}/{len(times)} at {t:.0f} s')
    return times, crops, lines


def timeline(times, crops, cam, boxes, step, dur):
    """The samples registered by the high boxes (register_samples), each one's turn by the coarse camera, the longest run
    of the film's own picture and the steady stretch in it. -> dict (with 'why' when there is none)"""
    reg = register_samples(crops); member = reg['member']
    out = dict(reg=reg)
    if member.sum() < 3: out['why'] = 'no usable time: the samples do not show one picture'; return out
    turns = turns_of(rotation_jacobian(cam, boxes), reg['shifts'], member)
    good = np.array([t is not None for t in turns]) & member
    runs = usable_runs(good)
    if not runs: out['why'] = 'no usable time'; return out
    i0, i1 = max(runs, key=lambda r: times[r[1]] - times[r[0]])
    inrun = np.zeros(len(times), bool); inrun[i0:i1 + 1] = good[i0:i1 + 1]
    out.update(i0=i0, i1=i1, good=inrun, usable_s=[round(float(times[i0]) if i0 else 0.0, 1), round(float(times[i1]) if i1 < len(times) - 1 else float(dur), 1)],
               not_a_turn_s=[[round(float(times[i]), 1), round(float(times[j]), 1)] for i, j in usable_runs(member & ~good, 0)])
    st = steady_stretch(times, motion_of(cam, turns), inrun)
    if st is None: out['why'] = 'no steady stretch'; return out
    out.update(stretch_s=[st[0], st[1]], stretch_p2p_px=st[2])
    return out


def drift_track(tr, times, crops, lines, shifts, span, dur, film=None, log=None):
    """The track of one exact camera (Tracker) over the samples of the film time span [t0, t1]: outwards from its steady
    stretch, each sample's turn by tr.sample, more samples at a jump (film: Film4K, see locate_jumps), then the blocks
    (track_pieces, judged by judge_block). shifts: the high boxes' places in the registration (samples x boxes x 2).
    -> (drift blocks, samples, usable [t0, t1], times without a camera)"""
    nb = len(tr.high); a, b = tr.stretch; off = np.full((nb, 2), np.nan); gray = lambda im: cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    ref = [j for j, t in enumerate(times) if a <= t <= b and crops[j] is not None]
    for k in range(nb):                  # the median's place in the registration's frame, from the stretch's samples
        v = []
        for j in ref:
            if not np.isnan(shifts[j, k, 0]):
                dx, dy, r = phase_shift(tr.med[k], crops[j][k])
                if r >= EX_MATCH: v.append(shifts[j, k] - (dx, dy))
        if v: off[k] = np.median(v, 0)
    got = {}; mid = min(ref, key=lambda j: abs(times[j] - (a + b) / 2)) if ref else 0
    idx = [j for j, t in enumerate(times) if span[0] <= t <= span[1] and crops[j] is not None and lines[j] is not None]      # each was read on its own
    for order in ([j for j in idx if j >= mid], [j for j in idx if j < mid][::-1]):
        last = np.zeros(4)
        for j in order:
            s = tr.sample(times[j], shifts[j] - off, [cv2.imdecode(v, 1) for v in lines[j]], [last], crops[j])
            if s is not None: got[j] = s; last = s['turn']

    def measure(a_, b_, t):
        im = film.grab(t, tr.high + tr.floor)
        if im is None: return None
        g = [gray(x) for x in im[:nb]]; out = []
        for n in (a_, b_):               # against the neighbour before; after a knock the one behind may match better
            d = np.full((nb, 2), np.nan)
            for k in range(nb):
                dx, dy, r = phase_shift(n['g'][k], g[k])
                if r >= EX_MATCH: d[k] = n['d'][k] + (dx, dy)
            out.append(tr.sample(t, d, im[nb:], [n['turn']], g))
        out = [o for o in out if o is not None]
        return min(out, key=lambda o: np.median(np.abs(list(o['e'].values())))) if out else None
    good = [got[j] for j in sorted(got)]
    if film is not None and good:
        n = len(good); good = locate_jumps(tr.cam, good, measure)
        if log and len(good) > n: log(f'exact: a jump of the phone; {len(good) - n} more samples to find it')
    for s in good: s.pop('g'); s.pop('rows')
    turns = [s['turn'] for s in good]; ts = [s['t'] for s in good]; step = float(np.median(np.diff(times))) if len(times) > 1 else EX_STEP
    if not good: return [], [], list(span), [[*span, 'not measured']]
    # the track reaches the film's own ends when the sample next to them was measured; anywhere else it ends at a sample
    # (between two cameras lies the slide)
    u = [0.0 if ts[0] <= step else ts[0], float(dur) if dur - ts[-1] <= step else ts[-1]]
    drift, usable, none = track_pieces(tr.cam, ts, turns, u, lambda js: tr.judge([good[j]['e'] for j in js]), (EX_GAP + 1.5) * step, step)
    at = {t: x for t, x in zip(ts, turns) if x is not None}
    return drift, [dict(t=round(t, 1), **_turn_fields(x)) for t, x in sorted(at.items())], usable, none


def open_times(drift, times, lo, hi, least=0.6 * EX_STRETCH):
    """The film times lo..hi without a camera that are `least` s or longer, longest first. -> [[t0, t1]]"""
    P = sorted((min(b['t0'] for b in B), max(b['t1'] for b in B)) for B in court_file._pieces(drift)); t = lo; out = []
    for a, b in P + [(hi, hi)]:
        if a - t >= least: out.append([t, a])
        t = max(t, b)
    return sorted(out, key=lambda g: g[0] - g[1])


def same_lens(cam, unc, cam0, unc0):
    """Why a new fit is not of the first camera's phone (the focal length is the lens's, wherever the phone stands), or None."""
    d = abs(cam.f - cam0.f); lim = 3 * math.hypot(unc['f_px']['sd'], unc0['f_px']['sd']) if unc and unc0 else 0.0; lim = min(lim, 0.02 * cam0.f) + EX_LENS * cam0.f
    return f'the focal length is {d:.0f} px off the first camera\'s, limit {lim:.0f}: not the same lens' if d > lim else None


def refit(film, tr0, unc0, run, times, crops, shifts, work, log, boot, second=False):
    """The exact fit again, on a steady stretch of the film time run [t0, t1] where the first camera (tr0) does not hold: the
    phone's place is free. The first camera starts it (when the features are near enough), then the stretch's own rough
    court; that rough court checks the first start, and the lens (same_lens) checks both. The same exact_judge as the
    first fit. second: the film's camera came from a second look (find_court_exact), so this fit may use the same; a first look that read the net's band as the far service line gets one here. -> (dict of exact_camera with 'stretch_s', Tracker) or (dict(ok False, why), None)"""
    idx = [j for j, t in enumerate(times) if run[0] <= t <= run[1] and crops[j] is not None]; use = np.zeros(len(times), bool); use[idx] = True
    S = np.array(shifts, float); use &= (~np.isnan(S[:, :, 0])).sum(1) >= 2
    st = steady_stretch(times, S, use, min(EX_STRETCH, run[1] - run[0]))
    if st is None: return dict(ok=False, why=['no steady stretch in it']), None
    a, b, p2p = st; log(f'exact: a new fit for {run[0]:.0f}..{run[1]:.0f} s on {a:.0f}..{b:.0f} s ({p2p} px peak to peak)')
    store = median_tiles(film, list(np.linspace(a, b, EX_FRAMES)), work, None)
    if store is None: return dict(ok=False, why=['the stretch gives no median'], stretch_s=[a, b]), None
    small = store.small(W0); sol = solve(small, second)
    if not sol.get('ok'):
        prev = PALE_S[0]; PALE_S[0] = PALE_S_WARM
        try: sol = solve(small, second); log(f"exact: the rough court again, for paint under yellow lamps: {sol.get('ok')}")
        finally: PALE_S[0] = prev
    colour = sol.get('band_colour') or tr0.colour
    if not sol.get('ok'): return dict(ok=False, why=[f"no rough court of the stretch ({sol.get('reason')}): nothing independent to check the fit against"], stretch_s=[a, b]), None
    rough = rough_court(sol, film.size); mid = shifts[idx[np.argmin([abs(times[j] - (a + b) / 2) for j in idx])]]
    known = [j for j, t in enumerate(times) if tr0.stretch[0] <= t <= tr0.stretch[1]]; why = []
    d = mid - np.nanmedian(np.array([shifts[j] for j in known]), 0) if known else np.full_like(mid, np.nan); ok = ~np.isnan(d[:, 0])
    x, _, _ = solve_turn(tr0.J, np.nan_to_num(d), ok.astype(float)); start = tr0.cam if x is None else turned(tr0.cam, x)
    for cam0, check in ((start, [rough]), (rough, [])):
        r = exact_camera(store, cam0, colour, small, boot, None, coarse=check, band=second)
        if r.get('band_read'): r = exact_camera(store, cam0, colour, small, boot, None, coarse=check, band=True)          # as the film itself gets it
        lens = same_lens(r['camera'], r['uncertainty'], tr0.cam, unc0) if r['camera'] is not None else None
        if lens: r['ok'] = False; r['why'].append(lens)
        if r['ok']:
            r.update(stretch_s=[a, b], stretch_p2p_px=p2p); return r, Tracker(r['camera'], tr0.high, tr0.floor, store, colour, (a, b), unc=r['uncertainty'], band_h=r['band_px'] if r['hidden'] else None)
        why.append('; '.join(r['why']))
    return dict(ok=False, why=why, stretch_s=[a, b]), None


def _cam_doc(cam):
    c = dict(f=round(cam.f, 3), C=[round(float(v), 4) for v in cam.C], ypr=[round(math.degrees(v), 5) for v in cam.p[4:7]], k1=round(float(cam.k1), 6), size=list(cam.size))
    if cam.k2: c['k2'] = round(float(cam.k2), 7)
    return c


def find_court_exact(path, frames=None, work=None, log=None, boot=EX_BOOT, step=EX_STEP, kept=None):
    """The court of a film at its own resolution (see the top of this part). frames: the coarse finder's frames
    (1920 px, film order); without them they are read from the film. -> the report of find_court(), with 'exact'
    (what was measured and why it is sure or not), and, when sure, the court of the exact camera with 'camera_4k',
    'uncertainty', 'drift' and 'usable_s' in it. kept: a folder with whole frames of this film (kept_frame). When the exact camera is not sure the report is "not sure"
    (reason exact_failed) and has no court."""
    log = log or (lambda *a: None)
    own = work is None; work = work or tempfile.mkdtemp(prefix='court_exact_')
    os.makedirs(work, exist_ok=True)
    try:
        return _find_court_exact(path, frames, work, log, boot, step, kept)
    finally:
        if own: shutil.rmtree(work, ignore_errors=True)
        else: shutil.rmtree(os.path.join(work, 'median'), ignore_errors=True)


def boxes_off(cam, floor):
    """How far the places of FLOOR_PLACES lie from the middle of their boxes (the box is 1 wide and 1 high), the worst one
    that a box should hold; 9 when the camera asks for more boxes than there are."""
    want = floor_boxes(cam)
    if len(want) > len(floor): return 9.0
    return max((min(max(abs(x - a) / w, abs(y - b) / h) for a, b, *_ in floor) for x, y, w, h in want), default=9.0)


def first_camera(film, store, cam_c, whole, times, moves, good, stretch, boot, log, second=False):
    """The exact camera of one steady stretch's median, checked by a rough court that it did not start from: the whole
    film's (three parts that agree), where it saw lines. The stretch's own rough court starts the fit, so it says nothing
    about it. When the two do not agree, one of them is wrong, and the film's may be: it holds the time before play and
    after a knock. Then the finder runs again, by all its own checks, on frames outside the stretch that show the picture
    where the stretch has it (moves: each sample's, in px); it is the witness instead. second: a second look (find_court_exact).
    -> the dict of exact_camera, with 'colour', 'rough_px' (how far apart on the floor: a fact, not a limit), 'rough_fit', 'rough_cm' (rough_lines), 'witness'"""
    size = film.size; small = store.small(W0); sol = solve(small, second); own = bool(sol.get('ok'))
    colour = sol.get('band_colour') or whole.get('band_colour') or 'bright'; a, b = stretch
    far = lambda c, k: dict(rough_px=round(floor_apart(c, k, getattr(k, 'feats', None)) * 3840 / size[0], 1), rough_fit=[round(float(v), 2) for v in rough_fit(c, k)],
                            rough_cm={n: round(v[1], 1) for n, v in rough_lines(c, k).items()})
    r = exact_camera(store, rough_court(sol, size) if own else cam_c, colour, small, boot, log, coarse=[cam_c], band=second)
    r.update(colour=colour, coarse_on_stretch=dict(ok=own, reason=sol.get('reason')))
    if r['camera'] is not None: r.update(far(r['camera'], cam_c))
    if not own: r['ok'] = False; r['why'].append('no rough court of the steady stretch: nothing independent to check the fit against')
    elif r['camera'] is not None and len(r['why']) == 1 and rough_off(r['camera'], cam_c):
        log(f"exact: not the whole film's rough court ({rough_off(r['camera'], cam_c)}); a second rough court, of the times like the stretch")
        T = np.asarray(times); on = good & (T >= a) & (T <= b); ref = np.nanmedian(moves[on], 0)
        near = good & ~on & (np.abs(moves - ref).max((1, 2)) <= EX_JUMP_PX * size[0] / 3840.0); ts = list(T[near]); ts = [ts[i] for i in np.unique(np.linspace(0, len(ts) - 1, min(27, len(ts))).astype(int))] if ts else []
        w = find_court([f for f in (film.small(t) for t in ts) if f is not None], follow=second); k = (w.get('_whole') or {}).get('camera') if w['status'] == 'ok' else None
        if k is None: r['witness'] = dict(status=w['status'], reason=w.get('reason'))
        else:
            k = rough_court(w['_whole'], size); r['witness'] = dict(status='ok', **far(r['camera'], k)); w = rough_off(r['camera'], k)
            if not w: r['ok'] = True; r['why'] = []
            else: r['why'].append(f'nor as the rough court of the times like the stretch: {w}')
    return r


def _find_court_exact(path, frames, work, log, boot, step, kept=None):
    if frames is None:
        frames, why = video_frames(path)
        if why: return dict(status='not_sure', reason='too_few_frames', detail=why, confidence=0.0, _whole=dict(camera=None))
    rep = find_court(frames)
    whole = rep.get('_whole') or {}
    if rep['status'] != 'ok' or whole.get('camera') is None:
        rep['exact'] = dict(status='not_run', why='the coarse court is not sure'); return rep
    film = Film4K(path, work, kept); size = film.size
    cam_c = rough_court(whole, size)
    small0 = background([_load(f) for f in frames[:: max(1, len(frames) // 15)]])
    high, floor = drift_boxes(cam_c, small0), floor_boxes(cam_c)
    ex = dict(status='failed', why=[], boxes=high, floor_boxes=floor, size=list(size))
    rep['exact'] = ex
    if len(high) < 3 or len(floor) < 3:
        ex['why'] = [f'{len(high)} high and {len(floor)} floor places for the drift samples, 3 of each at the least']; return _not_sure(rep)
    # 1. samples over the whole film, registered: the usable time and the steady stretch
    times, crops, lines = sample_film(film, high, floor, step, log)
    if sum(c is not None for c in crops) < 5: ex['why'] = ['the film gives too few frames at its own size']; return _not_sure(rep)
    tl = timeline(times, crops, cam_c, high, step, film.dur)
    ex.update({k: tl[k] for k in ('usable_s', 'stretch_s', 'stretch_p2p_px', 'not_a_turn_s') if k in tl})
    log(f'exact: {film.reads} of the {len(times)} drift samples were read from the film, the others were kept')
    if tl.get('why'): ex['why'] = [tl['why']]; return _not_sure(rep)
    # 2-5. the median of the stretch, features, fit, bootstrap, judge. A stretch whose picture does not give a sure camera
    #      (low sun on the lines, a wall in shadow) says nothing about the others: the next steadiest is tried
    #      The first look tries all of them. Only when it has no camera a second look tries them again: there the net's foot may stand on a floor that changes on
    #      its way (solve, follow) and the band is not read as the far service line (exact_camera, band). A film whose rough court came from a second look starts there
    ex['tried'] = []; r = None; moves = motion_of(cam_c, turns_of(rotation_jacobian(cam_c, high), tl['reg']['shifts'], tl['reg']['member'])); stores = {}; same = set()
    for second in [True] if rep.get('floor_followed') else [False, True]:
        left = tl['good'].copy(); n = 0
        while n < EX_TRIES and not (r and r['ok']):
            st = steady_stretch(times, moves, left)
            if st is None: break
            a, b, p2p = st; left &= ~((np.asarray(times) >= a) & (np.asarray(times) <= b)); n += 1
            if (a, b) in same: continue                  # a second look would see nothing else there
            log(f"exact: usable {tl['usable_s'][0]:.0f}..{tl['usable_s'][1]:.0f} s, steady stretch {a:.0f}..{b:.0f} s ({p2p} px peak to peak){', a second look' if second else ''}")
            if (a, b) not in stores: stores[a, b] = median_tiles(film, list(np.linspace(a, b, EX_FRAMES)), os.path.join(work, 'median', str(len(stores))), log)
            store = stores[a, b]; said = dict(look=2) if second else {}
            if store is None: ex['tried'].append(dict(stretch_s=[a, b], why=['the stretch gives no median'], **said)); same.add((a, b)); continue
            v = first_camera(film, store, cam_c, whole, times, moves, tl['good'], (a, b), boot, log, second)
            if v['coarse_on_stretch']['ok'] and not v['near_band']: same.add((a, b))
            ex['tried'].append(dict(stretch_s=[a, b], why=v['why'], **({'witness': v['witness']} if v.get('witness') else {}), **said))
            if r is None or v['ok']: r = v; ex['stretch_s'], ex['stretch_p2p_px'] = [a, b], p2p; first = (a, b); looked = second
    if r is None: ex['why'] = ['the stretch gives no median']; return _not_sure(rep)
    ex.update(stats=r['stats'], uncertainty=r['uncertainty'], why=r['why'], band_px=r.get('band_px'), not_used=r.get('not_used'),
              support=r.get('support'), split_check=r.get('split_check'), coarse_on_stretch=r['coarse_on_stretch'], witness=r.get('witness'), rough_px=r.get('rough_px'), rough_fit=r.get('rough_fit'), rough_cm=r.get('rough_cm'))
    if r['camera'] is None: return _not_sure(rep)
    cam = r['camera']; ex['camera'] = _cam_doc(cam); a, b = first; p2p = ex['stretch_p2p_px']; colour = r['colour']
    ex['features'] = {n: dict(kind=g['kind'], pts=np.round(g['pts'][r['keep'][n]], 2).tolist(), **({'wall': g['wall'], 's': round(float(g['s']), 4)} if g['kind'] == 'plumb' else {}),
                           **({'inset_m': round(float(g['inset']), 4)} if 'inset' in g else {}))
                      for n, g in r['groups'].items()}
    if r['ok'] and boxes_off(cam, floor) > 0.25:        # the rough camera put the floor boxes beside the lines: read them again
        floor = floor_boxes(cam); ex['floor_boxes'] = floor; log('exact: the floor boxes again, at the exact camera'); lines = sample_film(film, [], floor, step, log)[2]
    # 6. the drift: each sample against the stretch's median, as a turn of the exact camera; then, where the place of the
    #    phone changed, the exact fit again (refit) and its own track
    drift, cams, none = [], [ex['camera']], []; samples = []; ex['refits'] = []
    if r['ok']:
        tr = Tracker(cam, high, floor, store, colour, (a, b), unc=r['uncertainty'], band_h=r['band_px'] if r['hidden'] else None)
        if looked: ex['second_look'] = True
        drift, samples, _, none = drift_track(tr, times, crops, lines, tl['reg']['shifts'], (0.0, float(film.dur)), film.dur, film, log)
        failed = []
        while drift and len(ex['refits']) < EX_REFITS:
            todo = [g for g in open_times(drift, times, 0.0, float(film.dur)) if not any(f[0] <= g[0] + 1 and g[1] - 1 <= f[1] for f in failed)]
            if not todo: break
            g = todo[0]; r2, tr2 = refit(film, tr, r['uncertainty'], g, times, crops, tl['reg']['shifts'], work, log, boot, looked); more = []
            if tr2 is not None:
                more, s2, _, none2 = drift_track(tr2, times, crops, lines, tl['reg']['shifts'], g, film.dur, film, log)
            ex['refits'].append(dict(run_s=g, stretch_s=r2.get('stretch_s'), ok=bool(more), why=r2['why'] if tr2 is None else [] if more else ['no block of it holds'],
                                     **({'camera': _cam_doc(tr2.cam), 'stats': r2['stats'], 'uncertainty': r2['uncertainty'], 'split_check': r2.get('split_check')} if tr2 is not None else {}),
                                     **({'not_used': r2['not_used'], 'hidden_floor': r2['hidden_floor']} if tr2 is not None and r2['hidden'] else {})))
            if not more: failed.append(g); continue
            np_ = 1 + max(b['piece'] for b in drift)
            for blk in more: blk['cam'] = len(cams); blk['piece'] += np_
            cams.append(ex['refits'][-1]['camera']); drift += more; samples += s2; none += none2
        drift, none = join_track(drift, none); samples.sort(key=lambda s: s['t'])
        if drift: tl['usable_s'] = [drift[0]['t0'], drift[-1]['t1']]
    ex['no_camera_s'] = none; ex['drift_samples'] = samples; ex['usable_s'] = tl['usable_s']
    if not drift and r['ok']: r['why'].append('no drift block measured'); r['ok'] = False
    if p2p > EX_STEADY_PX * size[0] / 3840.0: ex.setdefault('notes', []).append(f'the steadiest stretch moves {p2p} px peak to peak (more than {EX_STEADY_PX * size[0] / 3840.0:g})')
    ex['status'] = 'ok' if r['ok'] else 'failed'; ex['why'] = r['why']
    if not r['ok']: return _not_sure(rep)
    small_cam = scaled(cam, (W0, H0))
    court = court_fields(small_cam)
    court['camera_4k'] = ex['camera']; court['uncertainty'] = r['uncertainty']; court['drift'] = drift
    court['drift_ref_s'] = [a, b]; court['usable_s'] = tl['usable_s']; court['no_camera_s'] = none
    if len(cams) > 1: court['cameras'] = cams
    court['pieces'] = [piece_doc(B) for B in court_file._pieces(drift)]; court['err_floor_at'] = [list(v) for v in FLOOR_AT]
    worst = max(court['pieces'], key=lambda p: p['err_cm'])
    court.update(accuracy=court_file.EXACT, accuracy_px=max(p['err_px'] for p in court['pieces']), accuracy_cm=worst['err_cm'], accuracy_at=worst['err_at'], confidence=rep['confidence'])
    court['exact'] = dict(rms_px=r['stats']['rms_px'], groups=len(r['groups']), plumb_lines=r['stats']['plumb_lines'],
                          used=sorted(n for n in r['groups'] if not n.startswith('plumb') and not (n == 'far_service' and n in (r.get('not_used') or {}))), not_used=r.get('not_used'), split_check=r.get('split_check'))
    zones = [r.get('hidden_floor')] + [f.get('hidden_floor') for f in ex['refits'] if f['ok']]          # what no camera of the film sees: only there it is true at every time (a piece of the track says its own in err_floor)
    if all(zones): court['hidden_floor'] = dict(y=[max(z['y'][0] for z in zones), min(z['y'][1] for z in zones)], depth_m=min(z['depth_m'] for z in zones), why="the net's band hides it: no error is stated there")
    court['support'] = r.get('support')
    rep['court'] = court; whole = dict(whole, camera=small_cam); rep['_whole'] = whole
    return rep


def piece_doc(B):
    """What one piece of the track (its blocks) says of itself: the time, the camera, and the worst of its blocks' numbers (judge_block)."""
    w = max(B, key=lambda b: b['err_cm']); most = lambda k: max(b[k] for b in B)
    F = np.array([[[np.nan] * 2 if c is None else c for c in row] for b in B for row in b.pop('err_floor')], float).reshape(len(B), len(FLOOR_AT[1]), len(FLOOR_AT[0]), 2)
    return dict(piece=B[0]['piece'], t0=B[0]['t0'], t1=B[-1]['t1'], cam=B[0].get('cam', 0), rms_px=most('rms_px'), near_px=most('near_px'), err_px=most('err_px'),
                err_cm=w['err_cm'], err_at=w['err_at'], err_share=most('err_share'), err_lines={n: max(b['err_lines'][n] for b in B) for n in B[0]['err_lines']}, err_floor=_grid(F.max(0)))


def join_track(drift, none):
    """The pieces of all cameras in film order, numbered anew, and the times between them without a camera, each with
    what was found there (of `none`: what one camera could not do another may have). -> (drift, [[t0, t1, why]])"""
    P = sorted(court_file._pieces(drift), key=lambda B: B[0]['t0']); out, gaps = [], []
    for k, B in enumerate(P):
        if k and B[0]['t0'] > P[k - 1][-1]['t1']:
            a, b = P[k - 1][-1]['t1'], B[0]['t0']; w = [n[2] for n in none if n[0] < b and a < n[1]]
            gaps.append([a, b, w[0] if w else 'the phone slid: the camera was fitted again' if B[0].get('cam', 0) != P[k - 1][0].get('cam', 0) else 'not measured'])
        for b in B: b['piece'] = k
        out += B
    return out, gaps


def _not_sure(rep):
    """The exact camera is not sure: the report is "not sure" (reason exact_failed) and has no court. The coarse
    court (find_court's, which passed its own checks) stays in it as 'coarse_court', for a caller that wants to fall
    back to it knowingly (film_report.py does, as WARN)."""
    ex = rep['exact']; rep['status'] = 'not_sure'; rep['reason'] = 'exact_failed'
    rep['detail'] = 'the exact camera is not sure: ' + '; '.join(ex.get('why') or ['unknown'])
    rep['confidence'] = 0.0
    if 'court' in rep: rep['coarse_court'] = rep.pop('court')
    return rep


def main(argv):
    import argparse, glob
    ap = argparse.ArgumentParser(description='Find the court lines of one film from its frames.')
    ap.add_argument('frames', nargs='*', help='frames in film order (a glob is fine)')
    ap.add_argument('--video', help='a film: frames are read from it by seeking')
    ap.add_argument('--out', help='court.json to write when the court is sure')
    ap.add_argument('--report', help='the whole report (always written)')
    ap.add_argument('--debug', help='a picture of the fitted court over the background')
    ap.add_argument('--exact', action='store_true', help='with --video: the exact camera at the film\'s own size and its '
                    'drift track (find_court_exact; ffmpeg crops only, about 6 to 10 minutes for a 90 to 120 minute 4K film)')
    ap.add_argument('--work', help='with --exact: a folder for the median tiles (default: a temporary one)')
    a = ap.parse_args(argv)
    files = sorted(sum((glob.glob(f) or [f] for f in a.frames), []))
    frames, why = video_frames(a.video) if a.video else (files, None)
    if a.exact:
        if not a.video: ap.error('--exact needs --video')
        log = lambda m: print(f'court_find: {m}', file=sys.stderr, flush=True)
        rep = find_court_exact(a.video, frames if not why else None, a.work, log)
    else:
        rep = find_court(frames)
    whole = rep.pop('_whole', None) or {}
    if why:                                   # the film could not be read: say why, not only "too few frames"
        rep['detail'] = why; print(f'court_find: {why}', file=sys.stderr)
    if a.debug and whole.get('camera') is not None:
        idx = np.linspace(0, len(frames) - 1, min(15, len(frames))).astype(int)
        cv2.imwrite(a.debug, cv2.resize(draw(background([_load(frames[i]) for i in idx]), whole['camera'], whole.get('samples')), (960, 540)))
    if a.report: json.dump(rep, open(a.report, 'w'), indent=1, default=float)
    if a.out and rep['status'] == 'ok': json.dump(rep['court'], open(a.out, 'w'), default=float)
    print(json.dumps({k: rep.get(k) for k in ('status', 'reason', 'detail', 'confidence', 'moved_px')}, default=float))
    return 0 if rep['status'] == 'ok' else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))


