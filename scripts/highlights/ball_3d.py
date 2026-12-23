"""v9 3D Padel Ball Physics Trajectory Solver and Millisecond Flight Reconstructor.

Builds a calibrated 3D pinhole+radial camera from `court.json` (using `court_find.py`'s exact
world coordinate frame: X in [0, 10] m left-to-right, Y in [0, 20] m near-to-far glass, Z up),
fits gravity + quadratic aerodynamic drag 3D ballistic arcs to 4K 60 fps 2D ball flights,
detects & stitches floor/glass bounces and occlusion gaps, and outputs:
  - `match/ball3d/<clip>.json`: continuous millisecond-queryable 3D `(X, Y, Z, Vx, Vy, Vz)` arcs,
    bounces, net crossings, and court-wide verified shot speeds (`km/h`).
  - `match/ball3d/<clip>.npz`: upgraded 60 fps 2D track with physics-bridged occlusion gaps and
    `b3d_verified` flags for high-precision v9 slow-mo replay comet trails.

Core math is 100% pure Python stdlib so every solver, projector, bounce stitcher, and speed
gate runs in CI without numpy/cv2/scipy (`scripts/highlights/test_ball_3d.py`).
"""
import json
import math
import os
import re
import sys

W0, H0 = 1920.0, 1080.0
COURT_W = 10.0          # X: 0 = left glass wall, 10 = right glass wall (m)
COURT_L = 20.0          # Y: 0 = near back glass, 10 = net, 20 = far back glass (m)
NET_Y = 10.0
NET_MID_Z = 0.88        # m at centre
NET_POST_Z = 0.92       # m at posts
BALL_R = 0.033          # standard padel ball radius (m)
PERSON_H = 1.70         # court_find.py standing reference height (m)

GRAVITY = 9.81          # m/s^2 downward (-Z)
DRAG_K = 0.0197         # 0.5 * rho(1.20) * Cd(0.55) * pi * r^2 / m(0.0575) [1/m]
COR_FLOOR = 0.72        # vertical restitution on turf floor
COR_FLOOR_T = 0.82      # tangential velocity retention on turf bounce
COR_GLASS = 0.70        # normal restitution on tempered glass wall
COR_GLASS_T = 0.88      # tangential retention on glass bounce

MIN_ARC_PTS = 6
MIN_ARC_PTS_30FPS = 4
MIN_VERIFIED_PTS = 8
MIN_VERIFIED_SPAN_S = 0.14
MAX_REPROJ_PX = 7.0             # 1080p px max RMS for observed 3D tracking (handles spin/Magnus + TrackNet quantization)
MAX_VERIFIED_REPROJ_PX = 3.5    # 1080p px max RMS for v9 verified trail / stats (strict honesty gate)
MIN_SPEED_KMH = 10.0
MAX_SPEED_KMH = 175.0
MAX_SIM_Z_M = 5.8               # hard court canopy ceiling for normal simulated bridges (never roof truss!)
MAX_SIM_LOB_Z_M = 6.2           # ceiling when flanking real arcs show a steep high lob
MAX_SIM_LEG_S = 1.05            # max single uninterrupted simulated ballistic leg (prevents parabolic roof arcs)
SIM_VERSION = 13                # v13: v12 proven 3D physics + audio-hit-anchored multi-leg blind-gap bridges (AH129)


# ---------------------------------------------------------------------------
# Pure-Python small-matrix linear algebra (3x3 and NxN Gaussian elimination)
# ---------------------------------------------------------------------------

def _mat3_mul(A, B):
    return [
        [sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)]
        for i in range(3)
    ]


def _mat3_vec(A, v):
    return (
        A[0][0] * v[0] + A[0][1] * v[1] + A[0][2] * v[2],
        A[1][0] * v[0] + A[1][1] * v[1] + A[1][2] * v[2],
        A[2][0] * v[0] + A[2][1] * v[1] + A[2][2] * v[2],
    )


def _mat3_T_vec(A, v):
    return (
        A[0][0] * v[0] + A[1][0] * v[1] + A[2][0] * v[2],
        A[0][1] * v[0] + A[1][1] * v[1] + A[2][1] * v[2],
        A[0][2] * v[0] + A[1][2] * v[1] + A[2][2] * v[2],
    )


def _solve_linear(A, b):
    """Solve dense n x n linear system A x = b with partial pivoting. Returns list or None."""
    n = len(b)
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        if piv != col:
            M[col], M[piv] = M[piv], M[col]
        d = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= d
        for r in range(n):
            if r == col:
                continue
            f = M[r][col]
            if f != 0.0:
                for j in range(col, n + 1):
                    M[r][j] -= f * M[col][j]
    return [M[i][n] for i in range(n)]


def _rot_matrix(yaw, pitch, roll):
    """Exact match to `court_find.rot(yaw, pitch, roll)`: world (X,Y,Z) -> cam (x,y,z)."""
    R0 = [[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]]
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    Ry = [[cy, 0.0, -sy], [0.0, 1.0, 0.0], [sy, 0.0, cy]]
    Rx = [[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]]
    Rz = [[cr, -sr, 0.0], [sr, cr, 0.0], [0.0, 0.0, 1.0]]
    return _mat3_mul(Rz, _mat3_mul(Rx, _mat3_mul(Ry, R0)))


# ---------------------------------------------------------------------------
# 3D Camera Model (exact match to court_find.Camera)
# ---------------------------------------------------------------------------

class Camera3D:
    """Calibrated pinhole + radial distortion camera in `court_find.py`'s world frame."""

    def __init__(self, f, C, ypr_rad, k1=0.0, size=(W0, H0), k2=0.0):
        self.f = float(f)
        self.C = (float(C[0]), float(C[1]), float(C[2]))
        self.ypr = (float(ypr_rad[0]), float(ypr_rad[1]), float(ypr_rad[2]))
        self.k1 = float(k1)
        self.k2 = float(k2)
        self.size = (float(size[0]), float(size[1]))
        self.cx = self.size[0] * 0.5
        self.cy = self.size[1] * 0.5
        self.R = _rot_matrix(self.ypr[0], self.ypr[1], self.ypr[2])
        rc = _mat3_vec(self.R, self.C)
        self.t = (-rc[0], -rc[1], -rc[2])
        self.g_cam = _mat3_vec(self.R, (0.0, 0.0, -GRAVITY))

    def to_cam(self, P):
        q = _mat3_vec(self.R, P)
        return (q[0] + self.t[0], q[1] + self.t[1], q[2] + self.t[2])

    def to_world(self, q):
        d = (q[0] - self.t[0], q[1] - self.t[1], q[2] - self.t[2])
        return _mat3_T_vec(self.R, d)

    def project(self, P):
        """World (X, Y, Z) -> (u, v) in 1080p pixels, or None if behind camera."""
        qx, qy, qz = self.to_cam(P)
        if qz <= 0.15:
            return None
        nx, ny = qx / qz, qy / qz
        r2 = nx * nx + ny * ny
        if r2 > 3.5:
            return None
        d = 1.0 + self.k1 * r2 + self.k2 * r2 * r2
        return (self.f * nx * d + self.cx, self.f * ny * d + self.cy)

    def undistort_norm(self, u, v):
        """1080p pixel (u, v) -> undistorted normalized camera coordinates (nx, ny)."""
        xd = (float(u) - self.cx) / self.f
        yd = (float(v) - self.cy) / self.f
        if abs(self.k1) < 1e-9 and self.k2 == 0.0:
            return (xd, yd)
        rd = math.hypot(xd, yd)
        if rd < 1e-9:
            return (0.0, 0.0)
        r = rd
        for _ in range(6):
            f_val = r * (1.0 + self.k1 * r * r + self.k2 * r ** 4) - rd
            df = 1.0 + 3.0 * self.k1 * r * r + 5.0 * self.k2 * r ** 4
            if abs(df) < 1e-9:
                break
            step = f_val / df
            r -= step
            if abs(step) < 1e-9:
                break
        scale = r / rd
        return (xd * scale, yd * scale)

    def ray(self, u, v):
        """1080p pixel (u, v) -> unit 3D world ray `(origin_C, dir_unit)`."""
        nx, ny = self.undistort_norm(u, v)
        dw = _mat3_T_vec(self.R, (nx, ny, 1.0))
        norm = math.sqrt(dw[0] * dw[0] + dw[1] * dw[1] + dw[2] * dw[2])
        return self.C, (dw[0] / norm, dw[1] / norm, dw[2] / norm)

    def intersect_z(self, u, v, z_plane=0.0):
        """Intersect pixel ray with horizontal plane Z = z_plane -> (X, Y, z_plane) or None."""
        C, d = self.ray(u, v)
        if abs(d[2]) < 1e-7:
            return None
        s = (float(z_plane) - C[2]) / d[2]
        if s <= 0.1:
            return None
        return (C[0] + s * d[0], C[1] + s * d[1], float(z_plane))

    def to_dict(self):
        return {
            'f': round(self.f, 2),
            'C': [round(v, 4) for v in self.C],
            'ypr': [round(math.degrees(v), 4) for v in self.ypr],
            'k1': round(self.k1, 6),
            **({'k2': round(self.k2, 7)} if self.k2 else {}),
            'size': [int(round(self.size[0])), int(round(self.size[1]))],
        }


def camera_from_court_json(court_doc):
    """Build a calibrated `Camera3D` from `court.json`.

    1. Uses `court_doc['camera']` directly when written by `court_find.py` (exact 8-DOF calibration).
    2. Otherwise fits a 6-DOF pinhole camera `[f, Cx, Cy, Cz, yaw, pitch]` via damped Gauss-Newton
       directly from `court.json`'s 6 calibrated court landmarks (`FAR_L0/R0/TOP_Y`, `POST_L/R`,
       `NET_FOOT_Y`, `FAR_H0`, `FAR_H1`).
    Returns `(Camera3D, source, rms_px)` or `(None, None, None)`. Pure stdlib.
    """
    if not isinstance(court_doc, dict):
        return None, None, None

    cam_d = court_doc.get('camera')
    if isinstance(cam_d, dict) and all(k in cam_d for k in ('f', 'C', 'ypr')):
        ypr_deg = cam_d['ypr']
        ypr_rad = [math.radians(float(a)) for a in ypr_deg]
        sz = cam_d.get('size') or [W0, H0]
        cam = Camera3D(float(cam_d['f']), cam_d['C'], ypr_rad, k1=float(cam_d.get('k1', 0.0)), size=sz, k2=float(cam_d.get('k2') or 0.0))
        return cam, 'court.json:camera', 0.0

    need = ('FAR_L0', 'FAR_R0', 'FAR_TOP_Y', 'POST_L', 'POST_R', 'NET_FOOT_Y')
    if not all(k in court_doc for k in need):
        return None, None, None

    far_l = float(court_doc['FAR_L0'])
    far_r = float(court_doc['FAR_R0'])
    far_y = float(court_doc['FAR_TOP_Y'])
    post_l = float(court_doc['POST_L'])
    post_r = float(court_doc['POST_R'])
    net_y = float(court_doc['NET_FOOT_Y'])
    far_h0 = float(court_doc.get('FAR_H0') or 0.0)
    far_h1 = float(court_doc.get('FAR_H1') or 0.0)

    # 3D world landmarks -> 2D 1080p observations
    obs = [
        ((0.0, COURT_L, 0.0), (far_l, far_y)),
        ((COURT_W, COURT_L, 0.0), (far_r, far_y)),
        ((0.0, NET_Y, 0.0), (post_l, net_y)),
        ((COURT_W, NET_Y, 0.0), (post_r, net_y)),
    ]
    mid_far = 0.5 * (far_l + far_r)
    mid_net = 0.5 * (post_l + post_r)
    if far_h0 >= 25.0:
        obs.append(((5.0, COURT_L, PERSON_H), (mid_far, far_y - far_h0)))
    if far_h1 >= 45.0:
        obs.append(((5.0, NET_Y, PERSON_H), (mid_net, net_y - far_h1)))
    if 'SIDE_SLOPE' in court_doc and float(court_doc['SIDE_SLOPE']) > 0.05:
        slope = float(court_doc['SIDE_SLOPE'])
        wall_y = float(court_doc.get('WALL_OUT_Y') or (net_y + 120.0))
        dy = max(40.0, min(180.0, wall_y - net_y))
        # Near side wall direction gives focal/depth leverage along Y=5 m
        obs.append(((0.0, 5.0, 0.0), (post_l - dy / slope, net_y + dy)))
        obs.append(((COURT_W, 5.0, 0.0), (post_r + dy / slope, net_y + dy)))

    # Initial guess from typical back-glass phone geometry: ratio of net width to far width fixes Cy
    w_net = max(100.0, post_r - post_l)
    w_far = max(60.0, far_r - far_l)
    ratio = max(1.25, min(3.5, w_net / w_far))
    # (20 - Cy) / (10 - Cy) = ratio -> Cy = (10*ratio - 20) / (ratio - 1)
    cy0 = max(-4.0, min(1.5, (10.0 * ratio - 20.0) / (ratio - 1.0)))
    f0 = max(600.0, min(2200.0, w_net * (10.0 - cy0) / COURT_W))
    # Approximate pitch & Cz from net_y and far_y
    cz0 = 2.4
    pitch0 = math.atan2(cz0, 14.0 - cy0)
    yaw0 = math.atan2((mid_net - W0 * 0.5), f0)
    # Only optimize 6 parameters: [f, Cx, Cy, Cz, yaw, pitch] (roll=0, k1=0)
    # Wait: if we only have the 4 floor points (no heights), keep Cz=2.5 fixed or weakly regularized.
    p = [f0, 5.0, cy0, cz0, yaw0, pitch0]

    # Drop the approximate Y=5.0 points from obs if they don't correspond to exact Y=5.0!
    # Wait: SIDE_SLOPE defines a line in pixel space, not specifically Y=5.0 m. Use only the exact 4..6 landmarks!
    obs = obs[: (6 if (far_h0 >= 25.0 and far_h1 >= 45.0) else (5 if (far_h0 >= 25.0 or far_h1 >= 45.0) else 4))]

    def _residuals(pv):
        cam = Camera3D(pv[0], (pv[1], pv[2], pv[3]), (pv[4], pv[5], 0.0), k1=0.0)
        res = []
        for P, (tu, tv) in obs:
            pr = cam.project(P)
            if pr is None:
                return None
            res.append(pr[0] - tu)
            res.append(pr[1] - tv)
        # Weak physical priors so 4-point case stays well-conditioned
        res.append(0.35 * (pv[1] - 5.0))       # Cx near centre
        res.append(0.40 * (pv[2] - (-0.4)))    # Cy just behind back glass
        res.append(0.25 * (pv[3] - 2.3))       # Cz phone height ~1.5..3.5 m
        return res

    lam = 1e-2
    eps = [1.0, 1e-3, 1e-3, 1e-3, 1e-4, 1e-4]
    r0 = _residuals(p)
    if r0 is None:
        return None, None, None
    cost = sum(v * v for v in r0)
    for _ in range(40):
        m = len(r0)
        J = [[0.0] * 6 for _ in range(m)]
        ok_j = True
        for j in range(6):
            pj = list(p)
            pj[j] += eps[j]
            rj = _residuals(pj)
            if rj is None:
                ok_j = False
                break
            inv_e = 1.0 / eps[j]
            for i in range(m):
                J[i][j] = (rj[i] - r0[i]) * inv_e
        if not ok_j:
            break
        JTJ = [[sum(J[i][a] * J[i][b] for i in range(m)) for b in range(6)] for a in range(6)]
        JTr = [-sum(J[i][a] * r0[i] for i in range(m)) for a in range(6)]
        for a in range(6):
            JTJ[a][a] += lam * max(1.0, JTJ[a][a])
        dp = _solve_linear(JTJ, JTr)
        if dp is None:
            lam *= 10.0
            continue
        pn = [
            max(450.0, min(2600.0, p[0] + dp[0])),
            max(1.5, min(8.5, p[1] + dp[1])),
            max(-5.0, min(1.5, p[2] + dp[2])),
            max(0.6, min(5.5, p[3] + dp[3])),
            max(-0.5, min(0.5, p[4] + dp[4])),
            max(-0.3, min(0.8, p[5] + dp[5])),
        ]
        rn = _residuals(pn)
        if rn is not None:
            cn = sum(v * v for v in rn)
            if cn < cost:
                p, r0, cost = pn, rn, cn
                lam = max(1e-5, lam * 0.4)
                if sum(d * d for d in dp) < 1e-10:
                    break
                continue
        lam = min(1e6, lam * 5.0)

    cam = Camera3D(p[0], (p[1], p[2], p[3]), (p[4], p[5], 0.0), k1=0.0)
    n_obs = len(obs)
    sq = 0.0
    for P, (tu, tv) in obs:
        pr = cam.project(P)
        if pr is None:
            return None, None, None
        sq += (pr[0] - tu) ** 2 + (pr[1] - tv) ** 2
    rms = math.sqrt(sq / max(1, n_obs))
    if rms > 12.0:
        return None, None, None
    return cam, 'court.json:landmarks', round(rms, 3)


# ---------------------------------------------------------------------------
# Ballistic Physics Propagator (Gravity + Quadratic Aerodynamic Drag)
# ---------------------------------------------------------------------------

def _accel(vx, vy, vz, drag_k=DRAG_K):
    sp = math.sqrt(vx * vx + vy * vy + vz * vz)
    c = -drag_k * sp
    return (c * vx, c * vy, c * vz - GRAVITY)


def propagate_state(p0, v0, dt, drag_k=DRAG_K, max_step=0.005):
    """Integrate 3D ballistic state `(p0, v0)` over signed `dt` seconds via RK4. Pure."""
    x, y, z = float(p0[0]), float(p0[1]), float(p0[2])
    vx, vy, vz = float(v0[0]), float(v0[1]), float(v0[2])
    dt = float(dt)
    if abs(dt) < 1e-9:
        return (x, y, z), (vx, vy, vz)
    if drag_k <= 0.0:
        return (
            (x + vx * dt, y + vy * dt, z + vz * dt - 0.5 * GRAVITY * dt * dt),
            (vx, vy, vz - GRAVITY * dt),
        )
    steps = max(1, int(math.ceil(abs(dt) / max_step)))
    h = dt / steps
    for _ in range(steps):
        ax1, ay1, az1 = _accel(vx, vy, vz, drag_k)
        vx2, vy2, vz2 = vx + 0.5 * h * ax1, vy + 0.5 * h * ay1, vz + 0.5 * h * az1
        ax2, ay2, az2 = _accel(vx2, vy2, vz2, drag_k)
        vx3, vy3, vz3 = vx + 0.5 * h * ax2, vy + 0.5 * h * ay2, vz + 0.5 * h * az2
        ax3, ay3, az3 = _accel(vx3, vy3, vz3, drag_k)
        vx4, vy4, vz4 = vx + h * ax3, vy + h * ay3, vz + h * az3
        ax4, ay4, az4 = _accel(vx4, vy4, vz4, drag_k)
        x += (h / 6.0) * (vx + 2.0 * vx2 + 2.0 * vx3 + vx4)
        y += (h / 6.0) * (vy + 2.0 * vy2 + 2.0 * vy3 + vy4)
        z += (h / 6.0) * (vz + 2.0 * vz2 + 2.0 * vz3 + vz4)
        vx += (h / 6.0) * (ax1 + 2.0 * ax2 + 2.0 * ax3 + ax4)
        vy += (h / 6.0) * (ay1 + 2.0 * ay2 + 2.0 * ay3 + ay4)
        vz += (h / 6.0) * (az1 + 2.0 * az2 + 2.0 * az3 + az4)
    return (x, y, z), (vx, vy, vz)


def propagate_with_bounces(p0, v0, dt, drag_k=DRAG_K, step=0.004):
    """Forward-integrate `(p0, v0)` for `dt >= 0` handling padel floor (`Z=BALL_R`) & glass bounces.

    Returns `(p, v, events)` where `events` lists `{dt, kind, pos}` for floor/glass bounces. Pure.
    """
    x, y, z = float(p0[0]), float(p0[1]), float(p0[2])
    vx, vy, vz = float(v0[0]), float(v0[1]), float(v0[2])
    dt = float(dt)
    if dt <= 0.0:
        return (x, y, z), (vx, vy, vz), []
    steps = max(1, int(math.ceil(dt / step)))
    h = dt / steps
    events = []
    t_cur = 0.0
    for _ in range(steps):
        (nx, ny, nz), (nvx, nvy, nvz) = propagate_state((x, y, z), (vx, vy, vz), h, drag_k=drag_k, max_step=h)
        t_cur += h
        # Floor bounce
        if nz < BALL_R and nvz < 0.0:
            nz = BALL_R + (BALL_R - nz) * COR_FLOOR
            nvz = -nvz * COR_FLOOR
            nvx *= COR_FLOOR_T
            nvy *= COR_FLOOR_T
            events.append({'dt': round(t_cur, 4), 'kind': 'floor', 'pos': [round(nx, 3), round(ny, 3), round(BALL_R, 3)]})
        # Side glass bounces (X = 0 and X = 10, up to 3.0 m)
        if nx < BALL_R and nvx < 0.0 and nz <= 3.3:
            nx = BALL_R
            nvx = -nvx * COR_GLASS
            nvy *= COR_GLASS_T
            events.append({'dt': round(t_cur, 4), 'kind': 'glass_left', 'pos': [round(nx, 3), round(ny, 3), round(nz, 3)]})
        elif nx > COURT_W - BALL_R and nvx > 0.0 and nz <= 3.3:
            nx = COURT_W - BALL_R
            nvx = -nvx * COR_GLASS
            nvy *= COR_GLASS_T
            events.append({'dt': round(t_cur, 4), 'kind': 'glass_right', 'pos': [round(nx, 3), round(ny, 3), round(nz, 3)]})
        # Back glass bounces (Y = 0 and Y = 20, up to 4.0 m)
        if ny < BALL_R and nvy < 0.0 and nz <= 4.2:
            ny = BALL_R
            nvy = -nvy * COR_GLASS
            nvx *= COR_GLASS_T
            events.append({'dt': round(t_cur, 4), 'kind': 'glass_near', 'pos': [round(nx, 3), round(ny, 3), round(nz, 3)]})
        elif ny > COURT_L - BALL_R and nvy > 0.0 and nz <= 4.2:
            ny = COURT_L - BALL_R
            nvy = -nvy * COR_GLASS
            nvx *= COR_GLASS_T
            events.append({'dt': round(t_cur, 4), 'kind': 'glass_far', 'pos': [round(nx, 3), round(ny, 3), round(nz, 3)]})
        x, y, z, vx, vy, vz = nx, ny, nz, nvx, nvy, nvz
    return (x, y, z), (vx, vy, vz), events


# ---------------------------------------------------------------------------
# Closed-Form Gravity-Locked 3D Arc Solver + Drag Gauss-Newton Refinement
# ---------------------------------------------------------------------------

def _split_2d_kinks(obs, min_len=MIN_ARC_PTS, angle_deg=42.0, speed_ratio=2.4):
    """Split a 2D flight `[(t, u, v), ...]` at sharp velocity kinks (bounces or hits).

    Scales speed thresholds by image vertical position `v` so small far-court bounces and hits
    at 30 fps (`v < 540`) are split just as reliably as near-court drives. Pure.
    """
    n = len(obs)
    min_len = max(3, int(min_len))
    if n < 2 * min_len:
        return [obs]
    # Compute local smoothed velocities on 1-2 step windows (step=1 for short 30fps arcs, step=2 for longer/60fps)
    dt_med = (obs[-1][0] - obs[0][0]) / max(1, n - 1)
    win = 1 if dt_med >= 0.025 else 2
    cuts = []
    for i in range(min_len, n - min_len + 1):
        i0 = max(0, i - win)
        i1 = min(n - 1, i + win)
        dt1 = obs[i][0] - obs[i0][0]
        dt2 = obs[i1][0] - obs[i][0]
        if dt1 <= 1e-4 or dt2 <= 1e-4:
            continue
        vx1 = (obs[i][1] - obs[i0][1]) / dt1
        vy1 = (obs[i][2] - obs[i0][2]) / dt1
        vx2 = (obs[i1][1] - obs[i][1]) / dt2
        vy2 = (obs[i1][2] - obs[i][2]) / dt2
        s1 = math.hypot(vx1, vy1)
        s2 = math.hypot(vx2, vy2)
        v_y = float(obs[i][2])
        # Perspective-scaled thresholds: far court (v < 540) has ~2.5-3x smaller px/m than near court
        far_s = 0.40 if v_y < 540.0 else (0.70 if v_y < 680.0 else 1.0)
        min_s = 55.0 * far_s
        if s1 < min_s or s2 < min_s:
            continue
        cos_a = max(-1.0, min(1.0, (vx1 * vx2 + vy1 * vy2) / (s1 * s2)))
        ang = math.degrees(math.acos(cos_a))
        vy_thr = 75.0 * far_s
        # Upward reversal in image y (vy1 downward -> vy2 upward) is a classic floor bounce!
        floor_kink = (vy1 > vy_thr and vy2 < -vy_thr)
        # Sideways reversal is a wall bounce or racket return!
        hx_thr = (75.0 * far_s) ** 2
        horiz_kink = (vx1 * vx2 < -hx_thr and ang >= 50.0)
        big_turn = (ang >= angle_deg and max(s1, s2) > 135.0 * far_s) or (
            max(s1, s2) / max(1.0, min(s1, s2)) > speed_ratio and ang >= 24.0
        )
        if floor_kink or horiz_kink or big_turn:
            score_c = ang + (100.0 if floor_kink else 0.0)
            if not cuts or i - cuts[-1][0] >= min_len:
                cuts.append((i, score_c))
            elif score_c > cuts[-1][1]:
                cuts[-1] = (i, score_c)
    if not cuts:
        return [obs]
    segs = []
    start = 0
    for idx, _ in cuts:
        if idx - start >= min_len:
            segs.append(obs[start:idx + 1])
            start = idx
    if n - start >= min_len:
        segs.append(obs[start:])
    return segs if segs else [obs]


def _linear_gravity_init(cam, obs):
    """Exact closed-form 6-DOF zero-drag ballistic solution from pixel rays + known gravity `g`.

    In camera space: `q(t) = q0 + w0*t + 0.5*g_cam*t^2`.
    Perspective equations `q_x - nx*q_z = 0` and `q_y - ny*q_z = 0` are strictly linear in
    `[q0x, q0y, q0z, w0x, w0y, w0z]`, with gravity `0.5*g_cam*t^2` supplying absolute metre scale!
    Returns `(p0_world, v0_world)` or None. Pure stdlib.
    """
    t0 = obs[0][0]
    gx, gy, gz = cam.g_cam
    ATA = [[0.0] * 6 for _ in range(6)]
    ATb = [0.0] * 6
    for ti, u, v in obs:
        dt = ti - t0
        nx, ny = cam.undistort_norm(u, v)
        ht2 = 0.5 * dt * dt
        # Row 1: q0x + dt*w0x - nx*q0z - nx*dt*w0z = -ht2*(gx - nx*gz)
        r1 = [1.0, 0.0, -nx, dt, 0.0, -nx * dt]
        b1 = -ht2 * (gx - nx * gz)
        # Row 2: q0y + dt*w0y - ny*q0z - ny*dt*w0z = -ht2*(gy - ny*gz)
        r2 = [0.0, 1.0, -ny, 0.0, dt, -ny * dt]
        b2 = -ht2 * (gy - ny * gz)
        for row, rhs in ((r1, b1), (r2, b2)):
            for a in range(6):
                ra = row[a]
                if ra == 0.0:
                    continue
                ATb[a] += ra * rhs
                for b in range(6):
                    ATA[a][b] += ra * row[b]
    # Tiny ridge for numerical safety
    for a in range(6):
        ATA[a][a] += 1e-9
    sol = _solve_linear(ATA, ATb)
    if sol is None:
        return None
    q0 = (sol[0], sol[1], sol[2])
    w0 = (sol[3], sol[4], sol[5])
    if q0[2] <= 0.3 or q0[2] > 45.0:
        return None
    p0 = cam.to_world(q0)
    v0 = _mat3_T_vec(cam.R, w0)
    return p0, v0


def _in_court_bounds(p, margin_xy=0.9, z_lo=-0.25, z_hi=13.0):
    return (
        -margin_xy <= p[0] <= COURT_W + margin_xy
        and -margin_xy <= p[1] <= COURT_L + margin_xy
        and z_lo <= p[2] <= z_hi
    )


def _point_in_court_2d(cam, u, v, pad_px=42.0):
    """True if `(u, v)` falls inside the 2D projected padel court cage envelope `(X in [-0.4,10.4], Y in [0,20.3], Z in [0,7.5])`.

    Rejects stray balls behind the left/right side fences (`c0 29.79` AH107) and outer-court foliage. Pure.
    """
    if cam is None:
        return True
    # Project court floor & fence envelope points at the far wall and net to get clean trapezoid bounds
    far_l_lo = cam.project((-0.4, COURT_L + 0.2, 0.0))
    far_r_lo = cam.project((COURT_W + 0.4, COURT_L + 0.2, 0.0))
    far_l_hi = cam.project((-0.4, COURT_L + 0.2, 4.2))
    far_r_hi = cam.project((COURT_W + 0.4, COURT_L + 0.2, 4.2))
    net_l_lo = cam.project((-0.4, NET_Y, 0.0))
    net_r_lo = cam.project((COURT_W + 0.4, NET_Y, 0.0))
    if not all((far_l_lo, far_r_lo, far_l_hi, far_r_hi, net_l_lo, net_r_lo)):
        return True
    # Below the far wall floor line, interpolate X bounds linearly from far wall to near net/edges
    y_far = 0.5 * (far_l_lo[1] + far_r_lo[1])
    y_net = 0.5 * (net_l_lo[1] + net_r_lo[1])
    if y_net <= y_far + 15.0:
        return True
    if v >= y_far - 10.0:
        # Linearly interpolate left/right fence x along floor depth
        alpha = max(0.0, (v - y_far) / (y_net - y_far))
        x_lo = far_l_lo[0] + alpha * (net_l_lo[0] - far_l_lo[0]) - pad_px
        x_hi = far_r_lo[0] + alpha * (net_r_lo[0] - far_r_lo[0]) + pad_px
        return x_lo <= u <= x_hi
    # Above the far-wall floor (lobs / high glass): allow full width of the side-wall vertical envelope
    # (near high lobs can span wide in X, so only reject extreme low-corner outside-fence pixels)
    y_top = 0.5 * (far_l_hi[1] + far_r_hi[1])
    if v >= y_top:
        x_lo = min(far_l_lo[0], far_l_hi[0], net_l_lo[0]) - pad_px * 2.5
        x_hi = max(far_r_lo[0], far_r_hi[0], net_r_lo[0]) + pad_px * 2.5
        return x_lo <= u <= x_hi
    return True


def _ray_intersect_y(cam, u, v, y_plane):
    """Intersect pixel ray `(u, v)` with vertical plane `Y = y_plane` -> `(X, y_plane, Z)` or None. Pure."""
    C, d = cam.ray(u, v)
    if abs(d[1]) < 1e-6:
        return None
    s = (float(y_plane) - C[1]) / d[1]
    if s <= 0.35 or s > 35.0:
        return None
    return (C[0] + s * d[0], float(y_plane), C[2] + s * d[2])


def fit_ballistic_arc(
    cam,
    obs,
    drag_k=DRAG_K,
    anchor_p0=None,
    anchor_weight=0.0,
    min_pts=None,
    max_reproj_px=None,
    allow_outlier_trim=True,
):
    """Fit a court-constrained 3D ballistic arc `(p0, v0)` with gravity + drag to 2D observations `[(t, u, v), ...]`.

    v3 upgrades (Step AH107 root causes):
      1. Multi-depth court-plane initializations (`Y = 3.5, 8.5, 13.5, 18.0 m`) alongside closed-form
         gravity init and player anchor so short/far flat drives never collapse to `Y = 300 m` or `Y = -2 m`.
      2. Smooth court-volume barrier penalties inside Levenberg-Marquardt (`X in [-0.35, 10.35]`,
         `Y in [-0.35, 20.35]`, `Z in [0.0, 6.5]`, `speed <= 165 km/h`) preventing monocular depth drift.
      3. Optional 1-2 frame outlier trim when a single noisy detection spoils an otherwise clean arc.
      4. Strict false-positive guards (far-glass foliage, outside-fence balls, far-floor rolling `b3d_verified` cap).
    Returns arc dict or None. Pure stdlib.
    """
    req_pts = MIN_ARC_PTS if min_pts is None else max(3, int(min_pts))
    lim_reproj = MAX_REPROJ_PX if max_reproj_px is None else float(max_reproj_px)
    if len(obs) < req_pts:
        return None
    t0 = float(obs[0][0])
    t1 = float(obs[-1][0])
    span = t1 - t0
    if span < 0.06:
        return None

    # Compute 2D screen travel once for false-positive / far-court depth conditioning guards
    us_all = [float(o[1]) for o in obs]
    vs_all = [float(o[2]) for o in obs]
    trv_2d = math.hypot(max(us_all) - min(us_all), max(vs_all) - min(vs_all))
    v_mean_2d = sum(vs_all) / float(len(vs_all))
    min_trv = 14.0 if v_mean_2d < 580.0 else 20.0
    if trv_2d < min_trv:
        return None
    # Reject trajectories completely outside the 2D court cage envelope (e.g., stray ball behind right fence)
    in_env = sum(1 for o in obs if _point_in_court_2d(cam, o[1], o[2]))
    if in_env < max(2, int(math.ceil(0.65 * len(obs)))):
        return None

    # Candidate initializations: (1) closed-form gravity-locked linear solve, (2) optional anchor,
    # (3) multi-depth court plane intersections (ALWAYS included as constrained fallback!)
    inits = []
    lin = _linear_gravity_init(cam, obs)
    if lin is not None:
        lp0, lv0 = lin
        lsp = math.sqrt(lv0[0] ** 2 + lv0[1] ** 2 + lv0[2] ** 2) * 3.6
        if _in_court_bounds(lp0, margin_xy=1.8, z_lo=-0.6, z_hi=10.0) and lsp <= 210.0:
            inits.append((lp0, lv0, 'gravity'))
        elif len(obs) >= 7 and span >= 0.18 and 15.0 <= lsp <= 155.0 and 0.0 <= lp0[2] <= 6.5 and 1.0 <= lp0[1] <= 38.0:
            # If closed-form gravity cleanly fits a real ball on an ADJACENT court (outside fences), reject immediately!
            lp1, _ = propagate_state(lp0, lv0, span, drag_k=0.0, max_step=0.02)
            outside_x = (lp0[0] > COURT_W + 1.8 and lp1[0] > COURT_W + 1.8) or (lp0[0] < -1.8 and lp1[0] < -1.8)
            outside_y = (lp0[1] > COURT_L + 3.0 and lp1[1] > COURT_L + 3.0)
            if outside_x or outside_y:
                sq_l = 0.0
                ok_l = True
                for ti, u, vv in obs:
                    pt_l, _ = propagate_state(lp0, lv0, ti - t0, drag_k=0.0, max_step=0.02)
                    pr_l = cam.project(pt_l)
                    if pr_l is None:
                        ok_l = False
                        break
                    sq_l += (pr_l[0] - u) ** 2 + (pr_l[1] - vv) ** 2
                if ok_l and math.sqrt(sq_l / len(obs)) <= 2.2:
                    return None

    if anchor_p0 is not None:
        _, d_end = cam.ray(obs[-1][1], obs[-1][2])
        C0 = cam.C
        s_anc = max(1.5, math.sqrt((anchor_p0[0] - C0[0]) ** 2 + (anchor_p0[1] - C0[1]) ** 2 + (anchor_p0[2] - C0[2]) ** 2))
        pe = (C0[0] + s_anc * d_end[0], C0[1] + s_anc * d_end[1], C0[2] + s_anc * d_end[2])
        v_guess = (
            (pe[0] - anchor_p0[0]) / span,
            (pe[1] - anchor_p0[1]) / span,
            (pe[2] - anchor_p0[2] + 0.5 * GRAVITY * span * span) / span,
        )
        inits.append((tuple(anchor_p0), v_guess, 'anchor'))

    # Court-plane multi-depth initializations: intersect start & end rays with Y = 3.5, 8.5, 13.5, 18.0 m
    for y_try in (3.5, 8.5, 13.5, 18.0):
        p_try = _ray_intersect_y(cam, obs[0][1], obs[0][2], y_try)
        pe_try = _ray_intersect_y(cam, obs[-1][1], obs[-1][2], y_try)
        if p_try is None or pe_try is None:
            continue
        p_try = (
            max(-0.2, min(COURT_W + 0.2, p_try[0])),
            y_try,
            max(0.10, min(5.5, p_try[2])),
        )
        pe_try = (
            max(-0.2, min(COURT_W + 0.2, pe_try[0])),
            y_try,
            max(0.10, min(5.5, pe_try[2])),
        )
        v_try = (
            (pe_try[0] - p_try[0]) / span,
            (pe_try[1] - p_try[1]) / span,
            (pe_try[2] - p_try[2] + 0.5 * GRAVITY * span * span) / span,
        )
        inits.append((p_try, v_try, 'court_plane'))

    if not inits:
        return None

    # Sample up to 24 evenly spaced observations for fast LM iterations
    if len(obs) > 24:
        step = (len(obs) - 1) / 23.0
        fit_obs = [obs[int(round(i * step))] for i in range(24)]
    else:
        fit_obs = obs

    def _box_barrier(pt, res):
        # Smooth court-volume barrier keeping LM from sliding down monocular depth degeneracy to Y=200m or Z=-5m
        bx, by, bz = pt[0], pt[1], pt[2]
        res.append(45.0 * max(0.0, -0.35 - bx))
        res.append(45.0 * max(0.0, bx - (COURT_W + 0.35)))
        res.append(45.0 * max(0.0, -0.35 - by))
        res.append(45.0 * max(0.0, by - (COURT_L + 0.35)))
        res.append(55.0 * max(0.0, 0.0 - bz))
        res.append(25.0 * max(0.0, bz - 6.8))

    def _res_vec(state):
        p = (state[0], state[1], state[2])
        v = (state[3], state[4], state[5])
        res = []
        p_end_c = p
        p_mid_c = p
        mid_idx = len(fit_obs) // 2
        for idx_o, (ti, u, vv) in enumerate(fit_obs):
            pt, _ = propagate_state(p, v, ti - t0, drag_k=drag_k, max_step=0.012)
            pr = cam.project(pt)
            if pr is None:
                return None
            res.append(pr[0] - u)
            res.append(pr[1] - vv)
            if idx_o == mid_idx:
                p_mid_c = pt
            p_end_c = pt
        _box_barrier(p, res)
        _box_barrier(p_mid_c, res)
        _box_barrier(p_end_c, res)
        sp_c = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) * 3.6
        res.append(2.5 * max(0.0, sp_c - 165.0))
        if anchor_p0 is not None and anchor_weight > 0.0:
            res.append(anchor_weight * (p[0] - anchor_p0[0]))
            res.append(anchor_weight * (p[1] - anchor_p0[1]))
            res.append(anchor_weight * 0.5 * (p[2] - anchor_p0[2]))
        return res

    best = None
    best_errs = None
    eps = [1e-3, 1e-3, 1e-3, 5e-3, 5e-3, 5e-3]
    for p_init, v_init, init_src in inits:
        # If gravity already gave an ultra-clean in-court fit (< 1.8 px), skip extra court_plane sweeps for speed
        if init_src == 'court_plane' and best is not None and best['reproj_px'] <= 1.8 and best['init_src'] == 'gravity':
            break
        st = [p_init[0], p_init[1], p_init[2], v_init[0], v_init[1], v_init[2]]
        r0 = _res_vec(st)
        if r0 is None:
            continue
        cost = sum(x * x for x in r0)
        lam = 1e-2
        for _ in range(18):
            m = len(r0)
            J = [[0.0] * 6 for _ in range(m)]
            ok_j = True
            for j in range(6):
                sj = list(st)
                sj[j] += eps[j]
                rj = _res_vec(sj)
                if rj is None:
                    ok_j = False
                    break
                inv_e = 1.0 / eps[j]
                for i in range(m):
                    J[i][j] = (rj[i] - r0[i]) * inv_e
            if not ok_j:
                break
            JTJ = [[sum(J[i][a] * J[i][b] for i in range(m)) for b in range(6)] for a in range(6)]
            JTr = [-sum(J[i][a] * r0[i] for i in range(m)) for a in range(6)]
            for a in range(6):
                JTJ[a][a] += lam * max(1.0, JTJ[a][a])
            dp = _solve_linear(JTJ, JTr)
            if dp is None:
                lam *= 10.0
                continue
            sn = [st[a] + dp[a] for a in range(6)]
            rn = _res_vec(sn)
            if rn is not None:
                cn = sum(x * x for x in rn)
                if cn < cost:
                    st, r0, cost = sn, rn, cn
                    lam = max(1e-5, lam * 0.4)
                    if sum(d * d for d in dp) < 1e-9:
                        break
                    continue
            lam = min(1e6, lam * 6.0)

        p_fin = (st[0], st[1], st[2])
        v_fin = (st[3], st[4], st[5])
        p_end, v_end = propagate_state(p_fin, v_fin, span, drag_k=drag_k, max_step=0.008)
        p_mid, _ = propagate_state(p_fin, v_fin, span * 0.5, drag_k=drag_k, max_step=0.008)
        # Strict physical court volume: reject arcs wholly behind far glass or outside side fences
        if not (
            _in_court_bounds(p_fin, margin_xy=0.65, z_lo=-0.18, z_hi=9.0)
            and _in_court_bounds(p_mid, margin_xy=0.65, z_lo=-0.18, z_hi=9.0)
            and _in_court_bounds(p_end, margin_xy=0.65, z_lo=-0.18, z_hi=9.0)
        ):
            continue
        if min(p_fin[1], p_end[1]) > COURT_L + 0.10:
            continue
        if max(p_fin[0], p_end[0]) < -0.25 or min(p_fin[0], p_end[0]) > COURT_W + 0.25:
            continue

        # Evaluate full RMS on ALL observations
        errs = []
        ok_all = True
        for ti, u, vv in obs:
            pt, _ = propagate_state(p_fin, v_fin, ti - t0, drag_k=drag_k, max_step=0.01)
            pr = cam.project(pt)
            if pr is None:
                ok_all = False
                break
            errs.append(math.hypot(pr[0] - u, pr[1] - vv))
        if not ok_all:
            continue
        rms = math.sqrt(sum(e * e for e in errs) / len(obs))
        sp0 = math.sqrt(v_fin[0] ** 2 + v_fin[1] ** 2 + v_fin[2] ** 2) * 3.6
        if not (MIN_SPEED_KMH <= sp0 <= MAX_SPEED_KMH):
            continue
        # Reject slow swaying foliage / noise behind/near far glass (AH107: c2 87.31, c2 98.43, c3 115.93)
        y_avg_3d = (p_fin[1] + p_mid[1] + p_end[1]) / 3.0
        if y_avg_3d >= 16.5 and sp0 < 20.0 and trv_2d < 50.0:
            continue
        if init_src != 'gravity' and sp0 < 18.0 and trv_2d < 42.0:
            continue
        if init_src != 'gravity' and y_avg_3d >= 15.0 and trv_2d < 36.0 and abs(v_fin[1]) > 10.0:
            continue
        # Reject court_plane monocular degeneracy inventing >115 km/h ray-aligned speed for tiny 2D screen motion
        if init_src == 'court_plane' and sp0 > 115.0 and trv_2d < 45.0:
            continue

        if rms > lim_reproj:
            # Keep track of closest candidate for outlier trimming fallback below
            if best_errs is None or rms < best_errs[0]:
                best_errs = (rms, errs)
            continue

        # Compute max height and net clearance (if arc crosses Y = NET_Y)
        max_z = max(p_fin[2], p_mid[2], p_end[2])
        net_clear = None
        if (p_fin[1] - NET_Y) * (p_end[1] - NET_Y) <= 0.0 and abs(p_end[1] - p_fin[1]) > 0.1:
            lo_t, hi_t = 0.0, span
            s_lo = p_fin[1] - NET_Y
            for _ in range(14):
                mt = 0.5 * (lo_t + hi_t)
                pm, _ = propagate_state(p_fin, v_fin, mt, drag_k=drag_k, max_step=0.01)
                if (pm[1] - NET_Y) * s_lo <= 0.0:
                    hi_t = mt
                else:
                    lo_t = mt
            pn, _ = propagate_state(p_fin, v_fin, 0.5 * (lo_t + hi_t), drag_k=drag_k, max_step=0.01)
            sag_frac = ((pn[0] - 5.0) / 5.0) ** 2
            net_h = NET_MID_Z + (NET_POST_Z - NET_MID_Z) * min(1.0, sag_frac)
            net_clear = round(pn[2] - net_h, 3)

        if net_clear is not None and net_clear < -0.15:
            continue

        # Far-court depth conditioning guard (AH107 c4 148.24: slow ball rolling along far glass base
        # must NEVER be marked b3d_verified=True at 72 km/h!)
        far_roll_suspicious = (y_avg_3d > 14.0 and sp0 > 45.0 and (trv_2d < 45.0 or max_z < 0.35))
        verified = (
            rms <= MAX_VERIFIED_REPROJ_PX
            and len(obs) >= MIN_VERIFIED_PTS
            and span >= MIN_VERIFIED_SPAN_S
            and init_src in ('gravity', 'anchor')
            and (net_clear is None or net_clear >= -0.05)
            and not far_roll_suspicious
        )
        # Reject short unverified non-gravity arcs parked on the 165 km/h LM speed barrier (AH114 c2 86.54 / c4 150.90 / c5 193.07)
        if not verified and init_src != 'gravity' and len(obs) <= 9 and sp0 >= 158.0:
            continue
        cand = {
            't0': round(t0, 4),
            't1': round(t1, 4),
            'p0': [round(x, 4) for x in p_fin],
            'v0': [round(x, 4) for x in v_fin],
            'p1': [round(x, 4) for x in p_end],
            'v1': [round(x, 4) for x in v_end],
            'drag_k': round(drag_k, 5),
            'n_obs': len(obs),
            'reproj_px': round(rms, 3),
            'speed_kmh': round(sp0, 1),
            'max_z_m': round(max_z, 3),
            'net_clear_m': net_clear,
            'init_src': init_src,
            'travel_2d': round(trv_2d, 1),
            'b3d_verified': bool(verified),
            'obs_uv': [[round(float(ti), 4), round(float(u), 2), round(float(vv), 2)] for ti, u, vv in obs],
        }
        # Prefer gravity init when reproj is comparable (within 0.6 px)
        if best is None:
            best = cand
        else:
            b_adj = best['reproj_px'] - (0.5 if best['init_src'] == 'gravity' else 0.0)
            c_adj = cand['reproj_px'] - (0.5 if cand['init_src'] == 'gravity' else 0.0)
            if c_adj < b_adj:
                best = cand

    # 1-2 frame outlier trim recovery when a single glitch frame spoiled an otherwise clean arc
    if best is None and allow_outlier_trim and best_errs is not None and len(obs) >= max(req_pts + 1, 5):
        _, errs = best_errs
        n_drop = min(2, max(1, len(obs) // 6))
        drop_idx = set(sorted(range(len(errs)), key=lambda i: errs[i], reverse=True)[:n_drop])
        trimmed = [o for i, o in enumerate(obs) if i not in drop_idx]
        if len(trimmed) >= req_pts and (trimmed[-1][0] - trimmed[0][0]) >= 0.06:
            return fit_ballistic_arc(
                cam,
                trimmed,
                drag_k=drag_k,
                anchor_p0=anchor_p0,
                anchor_weight=anchor_weight,
                min_pts=req_pts,
                max_reproj_px=lim_reproj,
                allow_outlier_trim=False,
            )
    return best


def _fit_quad_1d(ts, vals):
    """Fit a 1D quadratic c0 + c1*t + c2*t^2 by 3x3 normal equations. Pure stdlib."""
    n = len(ts)
    if n < 3 or len(vals) != n:
        return None
    s0 = float(n)
    s1 = sum(ts)
    s2 = sum(x * x for x in ts)
    s3 = sum(x * x * x for x in ts)
    s4 = sum(x * x * x * x for x in ts)
    A = [[s0, s1, s2], [s1, s2, s3], [s2, s3, s4]]
    b = [
        sum(vals),
        sum(x * y for x, y in zip(ts, vals)),
        sum(x * x * y for x, y in zip(ts, vals)),
    ]
    return _solve_linear(A, b)


def _best_2d_split_index(obs, min_len, track_frames=None, track_t0=0.0, track_fps=30.0):
    """Find the strongest interior bounce/strike/curvature split index in `obs`. Pure stdlib."""
    n = len(obs)
    if n < 2 * min_len:
        return None
    # Fit a single 2D quadratic u(t), v(t) via simple normal equations (3x3) to expose bounce/hit residual peak
    t0 = obs[0][0]
    ts = [o[0] - t0 for o in obs]
    cu = _fit_quad_1d(ts, [o[1] for o in obs])
    cv = _fit_quad_1d(ts, [o[2] for o in obs])

    best_idx = None
    best_sc = -1.0
    for i in range(min_len, n - min_len + 1):
        dt1 = obs[i][0] - obs[i - 1][0]
        dt2 = obs[i + 1][0] - obs[i][0] if i + 1 < n else 0.0
        ang = 0.0
        bounce_bonus = 0.0
        if dt1 > 1e-4 and dt2 > 1e-4:
            vx1, vy1 = (obs[i][1] - obs[i - 1][1]) / dt1, (obs[i][2] - obs[i - 1][2]) / dt1
            vx2, vy2 = (obs[i + 1][1] - obs[i][1]) / dt2, (obs[i + 1][2] - obs[i][2]) / dt2
            n1, n2 = math.hypot(vx1, vy1), math.hypot(vx2, vy2)
            if n1 > 10.0 and n2 > 10.0:
                c = max(-1.0, min(1.0, (vx1 * vx2 + vy1 * vy2) / (n1 * n2)))
                ang = math.degrees(math.acos(c))
            if vy1 > 20.0 and vy2 < -20.0:
                bounce_bonus = 60.0
        res2d = 0.0
        if cu is not None and cv is not None:
            ti = ts[i]
            pu = cu[0] + cu[1] * ti + cu[2] * ti * ti
            pv = cv[0] + cv[1] * ti + cv[2] * ti * ti
            res2d = math.hypot(obs[i][1] - pu, obs[i][2] - pv)
        pl_bonus = 0.0
        if track_frames and _point_in_player_box(obs[i][1], obs[i][2], obs[i][0], track_frames, track_t0, track_fps, pad_frac=0.22):
            pl_bonus = 35.0
        sc = ang + 2.2 * res2d + bounce_bonus + pl_bonus
        if sc > best_sc:
            best_sc = sc
            best_idx = i
    return best_idx


def _fit_2d_anchored_3d_arc(
    cam,
    obs,
    min_pts=4,
    anchor_p0=None,
    source='observed',
    hitter=None,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
):
    """Recover a genuine smooth 2D flight (`res_2d <= 3.0 px`) that failed unconstrained 6-DOF LM due to
    Magnus spin curvature or monocular depth degeneracy. Rejects body/racket overlap (`>= 0.40`) and
    verifies honest 3D residual (`rms <= 9.0 px`, `median <= 6.5 px`). Never marks `b3d_verified=True`. Pure."""
    if len(obs) < max(3, int(min_pts)):
        return None
    t0, t1 = float(obs[0][0]), float(obs[-1][0])
    span = t1 - t0
    if span < 0.08 or span > 1.80:
        return None
    us = [float(o[1]) for o in obs]
    vs = [float(o[2]) for o in obs]
    trv_2d = math.hypot(max(us) - min(us), max(vs) - min(vs))
    v_mean_a = sum(vs) / float(len(vs))
    min_trv_a = 16.0 if v_mean_a < 560.0 else 22.0
    if trv_2d < min_trv_a:
        return None
    in_env = sum(1 for o in obs if _point_in_court_2d(cam, o[1], o[2]))
    if in_env < max(3, int(math.ceil(0.75 * len(obs)))):
        return None
    # Verify genuine smooth ballistic/spin curve in 2D image space (rejects jagged clutter / rackets / unsplit bounces)
    ts = [float(o[0]) - t0 for o in obs]
    cu = _fit_quad_1d(ts, us)
    cv = _fit_quad_1d(ts, vs)
    if cu is None or cv is None:
        return None
    sq_2d = 0.0
    for k_i in range(len(obs)):
        tk = ts[k_i]
        pu = cu[0] + cu[1] * tk + cu[2] * tk * tk
        pv = cv[0] + cv[1] * tk + cv[2] * tk * tk
        sq_2d += (us[k_i] - pu) ** 2 + (vs[k_i] - pv) ** 2
    res_2d = math.sqrt(sq_2d / float(len(obs)))
    if res_2d > 3.0:
        return None

    # Search both constant-Y lateral flights and near<->far depth-crossing flights
    cands_yy = []
    if anchor_p0 is not None and 0.5 <= float(anchor_p0[1]) <= COURT_L - 0.5:
        ya = float(anchor_p0[1])
        cands_yy.extend([(ya, ya), (ya, 10.5), (ya, 16.0 if ya < 10.0 else 4.5)])
    cands_yy.extend([
        (5.5, 5.5), (10.5, 10.5), (15.0, 15.0), (17.5, 17.5),
        (4.0, 14.0), (14.0, 4.0), (6.5, 16.5), (16.5, 6.5),
    ])
    C0, d0 = cam.ray(us[0], vs[0])
    _, d1 = cam.ray(us[-1], vs[-1])

    best_arc = None
    best_err = 1e9
    for y0_pl, y1_pl in cands_yy:
        if abs(d0[1]) < 1e-4 or abs(d1[1]) < 1e-4:
            continue
        s0 = (y0_pl - C0[1]) / d0[1]
        s1 = (y1_pl - C0[1]) / d1[1]
        if not (2.0 <= s0 <= 26.0 and 2.0 <= s1 <= 26.0):
            continue
        p0_g = _clamp_court_point((C0[0] + s0 * d0[0], C0[1] + s0 * d0[1], C0[2] + s0 * d0[2]), z_min=BALL_R, z_max=5.5)
        p1_g = _clamp_court_point((C0[0] + s1 * d1[0], C0[1] + s1 * d1[1], C0[2] + s1 * d1[2]), z_min=BALL_R, z_max=5.5)
        v0_g, _, mz_g, sp_g, nc_g, _ = solve_bvp_ballistic(p0_g, p1_g, span, drag_k=DRAG_K)
        if not (MIN_SPEED_KMH <= sp_g <= 158.0 and mz_g <= MAX_SIM_Z_M):
            continue
        if nc_g is not None and nc_g < -0.15:
            continue
        # Reject slow far-glass foliage
        y_avg_g = 0.5 * (y0_pl + y1_pl)
        if y_avg_g >= 16.0 and sp_g < 20.0 and trv_2d < 50.0:
            continue
        errs_p = []
        ok_p = True
        for ti, u, vv in obs:
            pt, _ = propagate_state(p0_g, v0_g, float(ti) - t0, drag_k=DRAG_K, max_step=0.015)
            pr = cam.project(pt)
            if pr is None:
                ok_p = False
                break
            errs_p.append(math.hypot(pr[0] - u, pr[1] - vv))
        if not ok_p or not errs_p:
            continue
        err_p = math.sqrt(sum(e * e for e in errs_p) / float(len(errs_p)))
        errs_s = sorted(errs_p)
        med_p = errs_s[len(errs_s) // 2]
        if err_p <= 9.0 and med_p <= 6.5 and err_p < best_err:
            p1_end, v1_end = propagate_state(p0_g, v0_g, span, drag_k=DRAG_K, max_step=0.01)
            cand_arc = {
                't0': round(t0, 4), 't1': round(t1, 4),
                'p0': [round(c, 4) for c in p0_g], 'v0': [round(c, 4) for c in v0_g],
                'p1': [round(c, 4) for c in p1_end], 'v1': [round(c, 4) for c in v1_end],
                'drag_k': round(DRAG_K, 5),
                'n_obs': len(obs),
                'reproj_px': round(err_p, 3),
                'speed_kmh': round(sp_g, 1),
                'max_z_m': round(mz_g, 3),
                'net_clear_m': round(nc_g, 3) if nc_g is not None else None,
                'init_src': 'anchored_2d',
                'source': str(source),
                'travel_2d': round(trv_2d, 1),
                'b3d_verified': False,
                'hitter': hitter,
                'obs_uv': [[round(float(ti), 4), round(float(u), 2), round(float(vv), 2)] for ti, u, vv in obs],
            }
            if track_frames and _arc_body_overlap_frac(cam, cand_arc, track_frames, track_t0, track_fps) >= 0.40:
                continue
            best_err = err_p
            best_arc = cand_arc
    return best_arc


def _fit_flight_recursive(
    cam,
    obs,
    min_pts,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    depth=0,
    max_depth=4,
    source='observed',
    seq_anchor_p0=None,
):
    """Fit a 2D observation sequence into 1+ clean 3D ballistic arcs, splitting recursively at missed hits/bounces. Pure."""
    if len(obs) < min_pts:
        return []
    pid, anc_p = _nearest_player_anchor(cam, obs[0][0], obs[0][1], obs[0][2], track_frames, track_t0, track_fps)
    use_anc = anc_p if anc_p is not None else seq_anchor_p0
    anc_w = (0.0 if len(obs) >= 10 else 0.6) if anc_p is not None else (0.45 if seq_anchor_p0 is not None else 0.0)
    arc = fit_ballistic_arc(
        cam, obs, anchor_p0=use_anc, anchor_weight=anc_w, min_pts=min_pts,
    )
    if arc is None and use_anc is not None:
        arc = fit_ballistic_arc(cam, obs, anchor_p0=use_anc, anchor_weight=1.6, min_pts=min_pts)

    # Accept directly when fit is tight AND doesn't span a suspicious multi-shot duration (> 0.85 s with mediocre rms)
    span = float(obs[-1][0]) - float(obs[0][0])
    if arc is not None and not (depth < max_depth and len(obs) >= 2 * min_pts and span > 0.85 and float(arc['reproj_px']) > 3.6):
        arc['hitter'] = pid
        arc['source'] = source
        return [arc]

    # Try recursive bounce/hit/residual split!
    if depth < max_depth and len(obs) >= 2 * min_pts:
        k_sp = _best_2d_split_index(obs, min_pts, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps)
        if k_sp is not None and min_pts <= k_sp <= len(obs) - min_pts:
            left = _fit_flight_recursive(
                cam, obs[:k_sp + 1], min_pts, track_frames, track_t0, track_fps,
                depth=depth + 1, max_depth=max_depth, source=source, seq_anchor_p0=seq_anchor_p0,
            )
            r_anc = tuple(left[-1]['p1']) if left else None
            right = _fit_flight_recursive(
                cam, obs[k_sp:], min_pts, track_frames, track_t0, track_fps,
                depth=depth + 1, max_depth=max_depth, source=source, seq_anchor_p0=r_anc,
            )
            both = left + right
            if both:
                if arc is None:
                    return both
                mean_r = sum(float(a['reproj_px']) for a in both) / len(both)
                if mean_r < float(arc['reproj_px']) - 0.6:
                    return both
    if arc is not None:
        arc['hitter'] = pid
        arc['source'] = source
        return [arc]
    # Last-resort recovery for smooth spin-curved / depth-ambiguous real 2D flights (never marks b3d_verified)
    fb_arc = _fit_2d_anchored_3d_arc(
        cam, obs, min_pts=min_pts, anchor_p0=use_anc, source=source, hitter=pid,
        track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
    )
    if fb_arc is not None:
        return [fb_arc]
    return []


# ---------------------------------------------------------------------------
# Continuous Millisecond Query & Bounce/Occlusion Stitching
# ---------------------------------------------------------------------------

def evaluate_arc(arc, t):
    """Evaluate a fitted 3D arc at exact timestamp `t` (seconds, millisecond precision). Pure."""
    dt = float(t) - float(arc['t0'])
    p, v = propagate_state(arc['p0'], arc['v0'], dt, drag_k=float(arc.get('drag_k', DRAG_K)))
    return {
        't': round(float(t), 4),
        'pos': [round(x, 4) for x in p],
        'vel': [round(x, 4) for x in v],
        'speed_kmh': round(math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) * 3.6, 1),
    }


def evaluate_arc_2d(cam, arc, t, max_corr_px=22.0):
    """Project `arc` at exact timestamp `t` into `1920x1080`, overlaying smoothed 2D observed residual when present.

    Eliminates 15-35 px Magnus-spin / lens-distortion drift on real observed arcs while preserving exact
    sub-frame 3D parabolic curvature between 30 fps frames and smooth continuity into adjacent physics bridges. Pure.
    """
    ev = evaluate_arc(arc, t)
    uv3 = cam.project(ev['pos'])
    if uv3 is None:
        return None
    obs_uv = arc.get('obs_uv')
    if not obs_uv or len(obs_uv) < 2:
        return uv3
    t_f = float(t)
    if t_f < float(obs_uv[0][0]) - 0.04 or t_f > float(obs_uv[-1][0]) + 0.04:
        return uv3

    # Compute 3D->2D residuals at observed frames and apply 3-point median smoothing to reject 1-frame detector jitter
    n_o = len(obs_uv)
    res_list = []
    for ti, uo, vo in obs_uv:
        ev_i = evaluate_arc(arc, ti)
        pr_i = cam.project(ev_i['pos'])
        if pr_i is None:
            res_list.append((float(ti), 0.0, 0.0))
        else:
            du = max(-float(max_corr_px), min(float(max_corr_px), float(uo) - pr_i[0]))
            dv = max(-float(max_corr_px), min(float(max_corr_px), float(vo) - pr_i[1]))
            res_list.append((float(ti), du, dv))

    def _med3(vals):
        s = sorted(vals)
        return s[len(s) // 2]

    sm = []
    for i in range(n_o):
        lo = max(0, i - 1)
        hi = min(n_o, i + 2)
        sm.append((
            res_list[i][0],
            _med3([res_list[j][1] for j in range(lo, hi)]),
            _med3([res_list[j][2] for j in range(lo, hi)]),
        ))

    # Linearly interpolate smoothed residual at exact millisecond `t`
    if t_f <= sm[0][0]:
        du_t, dv_t = sm[0][1], sm[0][2]
    elif t_f >= sm[-1][0]:
        du_t, dv_t = sm[-1][1], sm[-1][2]
    else:
        du_t, dv_t = 0.0, 0.0
        for i in range(n_o - 1):
            t_a, t_b = sm[i][0], sm[i + 1][0]
            if t_a - 1e-6 <= t_f <= t_b + 1e-6:
                w = (t_f - t_a) / max(1e-5, t_b - t_a)
                du_t = (1.0 - w) * sm[i][1] + w * sm[i + 1][1]
                dv_t = (1.0 - w) * sm[i][2] + w * sm[i + 1][2]
                break
    return (uv3[0] + du_t, uv3[1] + dv_t)


def evaluate_3d(arcs, t):
    """Query continuous 3D `(X, Y, Z, Vx, Vy, Vz)` at any millisecond `t` across stitched arcs. Pure."""
    t = float(t)
    for arc in arcs:
        if float(arc['t0']) - 1e-4 <= t <= float(arc['t1']) + 1e-4:
            return evaluate_arc(arc, t)
    return None


def stitch_arcs(cam, arcs, max_gap_s=2.00, fps=60.0):
    """Stitch consecutive 3D arcs across short occlusions, sun glare, floor/glass bounces, or hits.

    When Arc A ends at `tA1` and Arc B starts at `tB0` with `0 < tB0 - tA1 <= max_gap_s`:
      - Case 1 (Single free-flight continuation across sun glare / net tape): forward propagation of
        Arc A matches Arc B's start within `< 1.35 m` -> bridge directly!
      - Case 2 (Bounce or strike during occlusion): forward propagation of Arc A (with floor & glass
        bounces) meets backward propagation of Arc B at `t_meet in [tA1, tB0]` within `< 2.40 m` ->
        emit exact bounce/hit event + two continuous stitched sub-arcs bridging the gap!
    Returns `(stitched_arcs, bridge_flights, events)`. Pure stdlib.
    """
    if not arcs:
        return [], [], []
    ordered = sorted(arcs, key=lambda a: (float(a['t0']), float(a['t1'])))
    out_arcs = [ordered[0]]
    bridges = []
    events = []

    for nxt in ordered[1:]:
        prev = out_arcs[-1]
        t_a = float(prev['t1'])
        t_b = float(nxt['t0'])
        gap = t_b - t_a
        if gap <= 0.005 or gap > max_gap_s:
            out_arcs.append(nxt)
            continue

        # Case 1: smooth uninterrupted flight across glare / net / player occlusion
        p_fwd, v_fwd = propagate_state(prev['p1'], prev['v1'], gap, drag_k=float(prev.get('drag_k', DRAG_K)))
        dist_direct = math.sqrt(sum((p_fwd[i] - nxt['p0'][i]) ** 2 for i in range(3)))
        if dist_direct <= 1.35 and _in_court_bounds(p_fwd):
            b_pts = _sample_bridge_2d(cam, prev['p1'], prev['v1'], t_a, t_b, fps, drag_k=float(prev.get('drag_k', DRAG_K)))
            if b_pts:
                bridges.append({
                    'pts': b_pts,
                    'kind': 'physics_bridge',
                    'b3d_verified': bool(prev.get('b3d_verified') and nxt.get('b3d_verified')),
                })
                out_arcs.append({
                    't0': round(t_a, 4),
                    't1': round(t_b, 4),
                    'p0': list(prev['p1']),
                    'v0': list(prev['v1']),
                    'p1': [round(x, 4) for x in p_fwd],
                    'v1': [round(x, 4) for x in v_fwd],
                    'drag_k': float(prev.get('drag_k', DRAG_K)),
                    'n_obs': 0,
                    'reproj_px': round(max(float(prev['reproj_px']), float(nxt['reproj_px'])), 3),
                    'speed_kmh': prev['speed_kmh'],
                    'max_z_m': round(max(prev['p1'][2], p_fwd[2]), 3),
                    'net_clear_m': None,
                    'init_src': 'bridge_direct',
                    'b3d_verified': bool(prev.get('b3d_verified') and nxt.get('b3d_verified')),
                })
                events.append({'t': round(0.5 * (t_a + t_b), 4), 'kind': 'occlusion_bridge', 'miss_m': round(dist_direct, 3)})
            out_arcs.append(nxt)
            continue

        # Case 2: bounce or strike between prev and nxt
        best_meet = None
        n_steps = max(8, int(round(gap / 0.015)))
        for k in range(1, n_steps):
            dt1 = gap * k / n_steps
            dt2 = gap - dt1
            pf, vf, evs = propagate_with_bounces(prev['p1'], prev['v1'], dt1, drag_k=float(prev.get('drag_k', DRAG_K)))
            pb, vb = propagate_state(nxt['p0'], nxt['v0'], -dt2, drag_k=float(nxt.get('drag_k', DRAG_K)))
            if not (_in_court_bounds(pf) and _in_court_bounds(pb)):
                continue
            d = math.sqrt(sum((pf[i] - pb[i]) ** 2 for i in range(3)))
            if best_meet is None or d < best_meet[0]:
                best_meet = (d, dt1, dt2, pf, pb, evs)

        if best_meet is not None and best_meet[0] <= 2.40:
            d, dt1, dt2, pf, pb, evs = best_meet
            t_meet = t_a + dt1
            mid_p = [round(0.5 * (pf[i] + pb[i]), 3) for i in range(3)]
            kind = evs[-1]['kind'] if evs else ('floor' if mid_p[2] <= 0.22 else ('glass' if (mid_p[0] <= 0.35 or mid_p[0] >= 9.65 or mid_p[1] <= 0.35 or mid_p[1] >= 19.65) else 'strike'))
            b1 = _sample_bridge_2d(cam, prev['p1'], prev['v1'], t_a, t_meet, fps, drag_k=float(prev.get('drag_k', DRAG_K)), with_bounces=True)
            b2 = _sample_bridge_2d(cam, nxt['p0'], nxt['v0'], t_meet, t_b, fps, drag_k=float(nxt.get('drag_k', DRAG_K)), reverse_from_end=True)
            pts_all = b1 + b2
            if pts_all:
                bridges.append({
                    'pts': pts_all,
                    'kind': f'bridge_{kind}',
                    'b3d_verified': False,  # bridged bounce segment helps pan, never painted as replay trail
                })
                events.append({'t': round(t_meet, 4), 'kind': kind, 'pos': mid_p, 'miss_m': round(d, 3)})
        out_arcs.append(nxt)

    return out_arcs, bridges, events


def _sample_bridge_2d(cam, p_ref, v_ref, t_start, t_end, fps, drag_k=DRAG_K, with_bounces=False, reverse_from_end=False):
    """Project a 3D physics bridge onto 1080p frames `[t_start..t_end]` at `fps`."""
    if t_end <= t_start + 0.005:
        return []
    n = max(1, int(round((t_end - t_start) * fps)))
    pts = []
    for k in range(1, n):
        tk = t_start + (t_end - t_start) * k / n
        if reverse_from_end:
            pt, _ = propagate_state(p_ref, v_ref, tk - t_end, drag_k=drag_k)
        elif with_bounces:
            pt, _, _ = propagate_with_bounces(p_ref, v_ref, tk - t_start, drag_k=drag_k)
        else:
            pt, _ = propagate_state(p_ref, v_ref, tk - t_start, drag_k=drag_k)
        if not _in_court_bounds(pt, margin_xy=0.8):
            if reverse_from_end:
                continue
            break
        pr = cam.project(pt)
        if pr is None:
            continue
        u, v = pr
        if 40.0 <= u <= (W0 - 40.0) and 45.0 <= v <= (H0 - 45.0):
            pts.append((round(tk, 4), round(u, 2), round(v, 2), round(pt[2], 3)))
    return pts


def _point_in_player_box(u, v, t_s, track_frames, track_t0, track_fps=30.0, pad_frac=0.14):
    """True when `(u, v)` falls inside any tracked player's padded bounding box at `t_s` (prevents false body overlap). Pure."""
    if not track_frames:
        return False
    fi = int(round((float(t_s) - float(track_t0)) * float(track_fps)))
    if not (0 <= fi < len(track_frames)):
        return False
    fr = track_frames[fi]
    if not isinstance(fr, dict):
        return False
    for box in fr.values():
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            continue
        x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
        pw = max(6.0, float(pad_frac) * (x1 - x0))
        ph = max(6.0, float(pad_frac) * (y1 - y0))
        if (x0 - pw) <= u <= (x1 + pw) and (y0 - ph) <= v <= (y1 + ph):
            return True
    return False


def _flight_stuck_in_body(pts, bt0, bfps, track_frames, track_t0, track_fps=30.0):
    """True when a short/stationary 2D flight has >=68% of its detections inside player boxes (matches reel_qa). Pure."""
    if not track_frames or len(pts) < 3:
        return False
    xs = [float(p[1]) for p in pts]
    ys = [float(p[2]) for p in pts]
    x_span = max(xs) - min(xs)
    trv = math.hypot(x_span, max(ys) - min(ys))
    if trv >= 260.0 and x_span >= 180.0:
        return False
    in_cnt = 0
    chk_cnt = 0
    for p in pts:
        t_s = float(bt0) + float(p[0]) / max(1.0, float(bfps))
        fi = int(round((t_s - float(track_t0)) * float(track_fps)))
        if not (0 <= fi < len(track_frames)):
            continue
        fr = track_frames[fi]
        if not fr:
            continue
        chk_cnt += 1
        if _point_in_player_box(float(p[1]), float(p[2]), t_s, track_frames, track_t0, track_fps, pad_frac=0.14):
            in_cnt += 1
    return chk_cnt >= 3 and (in_cnt / float(chk_cnt)) >= 0.68


def _extrapolate_arc_edges(cam, arcs, fps=60.0, fwd_max_s=0.90, bwd_max_s=0.55, max_reproj=8.5, post_bounce_s=0.45):
    """Propagate clean fitted 3D arcs forward/backward across brief glare/net/racket gaps (v9 real 3D lift).

    Stops strictly before adjacent arcs, outside court bounds, or after a bounce continuation so only physically
    valid open-air extensions are emitted. Pure stdlib.
    """
    if not arcs:
        return []
    ordered = sorted(arcs, key=lambda a: (float(a['t0']), float(a['t1'])))
    out_ext = []
    for idx, arc in enumerate(ordered):
        if float(arc.get('reproj_px', 99.0)) > float(max_reproj) or int(arc.get('n_obs', 0)) < MIN_ARC_PTS:
            continue
        t0 = float(arc['t0'])
        t1 = float(arc['t1'])
        dk = float(arc.get('drag_k', DRAG_K))
        prev_t1 = float(ordered[idx - 1]['t1']) if idx > 0 else -1e9
        next_t0 = float(ordered[idx + 1]['t0']) if idx + 1 < len(ordered) else 1e9

        # Forward propagation across glare/bounce up to fwd_max_s (stops on 2nd bounce or post_bounce_s after 1st bounce)
        fwd_span = min(float(fwd_max_s), max(0.0, (next_t0 - 0.025) - t1))
        if fwd_span >= 0.07:
            fpts = []
            n_f = max(2, int(round(fwd_span * fps)))
            bounced_at = None
            for k in range(1, n_f + 1):
                dt_k = fwd_span * k / float(n_f)
                pt, _vt, evs = propagate_with_bounces(arc['p1'], arc['v1'], dt_k, drag_k=dk)
                if not _in_court_bounds(pt, margin_xy=0.6):
                    break
                if len(evs) >= 2:
                    break
                if evs and bounced_at is None:
                    bounced_at = dt_k
                if bounced_at is not None and (dt_k - bounced_at) > float(post_bounce_s):
                    break
                pr = cam.project(pt)
                if pr is None:
                    break
                u, v = pr
                if not (45.0 <= u <= (W0 - 45.0) and 45.0 <= v <= (H0 - 45.0)):
                    break
                fpts.append((round(t1 + dt_k, 4), round(u, 2), round(v, 2), round(pt[2], 3)))
            if len(fpts) >= 4:
                out_ext.append({'pts': fpts, 'kind': 'physics_fwd', 'b3d_verified': False})

        # Backward propagation toward strike/bounce up to bwd_max_s (stops at floor z <= 0.12 m)
        bwd_span = min(float(bwd_max_s), max(0.0, t0 - (prev_t1 + 0.025)))
        if bwd_span >= 0.07:
            bpts = []
            n_b = max(2, int(round(bwd_span * fps)))
            for k in range(1, n_b + 1):
                dt_k = bwd_span * k / float(n_b)
                pt, _vt = propagate_state(arc['p0'], arc['v0'], -dt_k, drag_k=dk)
                if pt[2] <= 0.12 or not _in_court_bounds(pt, margin_xy=0.6):
                    break
                pr = cam.project(pt)
                if pr is None:
                    break
                u, v = pr
                if not (45.0 <= u <= (W0 - 45.0) and 45.0 <= v <= (H0 - 45.0)):
                    break
                bpts.append((round(t0 - dt_k, 4), round(u, 2), round(v, 2), round(pt[2], 3)))
            if len(bpts) >= 4:
                bpts.reverse()
                out_ext.append({'pts': bpts, 'kind': 'physics_bwd', 'b3d_verified': False})
    return out_ext


# ---------------------------------------------------------------------------
# Clip-Level 3D Physics Solver & Stats Attribution
# ---------------------------------------------------------------------------

def _nearest_player_anchor(cam, t_hit, u_hit, v_hit, track_frames, track_t0, track_fps=30.0):
    """Find the closest tracked player's 3D court position if the ball starts near that player. Pure."""
    if not track_frames:
        return None, None
    fi = int(round((t_hit - track_t0) * track_fps))
    if fi < 0 or fi >= len(track_frames):
        return None, None
    fr = track_frames[fi]
    if not isinstance(fr, dict):
        return None, None
    best_pid = None
    best_d = 1e9
    best_p = None
    for pid, box in fr.items():
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            continue
        x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        bw, bh = max(20.0, x1 - x0), max(40.0, y1 - y0)
        d = math.hypot(u_hit - cx, v_hit - cy)
        if d <= max(130.0, 1.3 * bh) and d < best_d:
            foot = cam.intersect_z(cx, y1, z_plane=0.0)
            if foot is not None and _in_court_bounds(foot, margin_xy=1.2):
                # Estimate contact height Z from relative vertical height in player box
                frac_up = max(0.15, min(1.45, (y1 - v_hit) / bh))
                z_est = max(0.25, min(2.75, frac_up * PERSON_H))
                best_d = d
                best_pid = int(pid) if str(pid).lstrip('-').isdigit() else pid
                best_p = (foot[0], foot[1], z_est)
    return best_pid, best_p


# ---------------------------------------------------------------------------
# Continuous 3D Ball Trajectory Simulation & Single-Ball Fusion (v9 SIM_VERSION=2)
# ---------------------------------------------------------------------------

def solve_bvp_ballistic(p_start, p_end, dt, drag_k=DRAG_K, iters=6):
    """Exact 2-point boundary-value shooting solver for 3D ballistic flight with gravity + quadratic drag.

    Finds initial velocity `v0` such that `propagate_state(p_start, v0, dt, drag_k)` lands on `p_end`
    within `< 1 mm`. Returns `(v0, v1, max_z, speed_kmh, net_clear_m, miss_m)`. Pure stdlib.
    """
    dt = max(1e-4, float(dt))
    p0 = (float(p_start[0]), float(p_start[1]), float(p_start[2]))
    p1 = (float(p_end[0]), float(p_end[1]), float(p_end[2]))
    v = [
        (p1[0] - p0[0]) / dt,
        (p1[1] - p0[1]) / dt,
        (p1[2] - p0[2] + 0.5 * GRAVITY * dt * dt) / dt,
    ]
    step_h = min(0.012, max(0.004, dt / 10.0))
    p_sim, v_end = p1, tuple(v)
    miss = 0.0
    for _ in range(max(1, int(iters))):
        p_sim, v_end = propagate_state(p0, v, dt, drag_k=drag_k, max_step=step_h)
        ex, ey, ez = p1[0] - p_sim[0], p1[1] - p_sim[1], p1[2] - p_sim[2]
        miss = math.sqrt(ex * ex + ey * ey + ez * ez)
        if miss < 5e-4:
            break
        # Damped shooting step accounts for drag sensitivity cleanly
        v[0] += (ex / dt) * 1.05
        v[1] += (ey / dt) * 1.05
        v[2] += (ez / dt) * 1.05

    v0 = (v[0], v[1], v[2])
    sp0 = math.sqrt(v0[0] ** 2 + v0[1] ** 2 + v0[2] ** 2) * 3.6
    # Estimate apex max_z and net clearance along the solved arc
    max_z = max(p0[2], p1[2])
    n_chk = max(4, min(16, int(math.ceil(dt / 0.06))))
    net_clear = None
    prev_p = p0
    for k in range(1, n_chk + 1):
        tk = dt * k / float(n_chk)
        pk, _ = propagate_state(p0, v0, tk, drag_k=drag_k, max_step=0.015)
        if pk[2] > max_z:
            max_z = pk[2]
        if net_clear is None and (prev_p[1] - NET_Y) * (pk[1] - NET_Y) <= 0.0 and abs(pk[1] - prev_p[1]) > 1e-4:
            w = abs(NET_Y - prev_p[1]) / abs(pk[1] - prev_p[1])
            nx = prev_p[0] + w * (pk[0] - prev_p[0])
            nz = prev_p[2] + w * (pk[2] - prev_p[2])
            sag = ((nx - 5.0) / 5.0) ** 2
            net_h = NET_MID_Z + (NET_POST_Z - NET_MID_Z) * min(1.0, sag)
            net_clear = round(nz - net_h, 3)
        prev_p = pk
    return v0, v_end, round(max_z, 3), round(sp0, 1), net_clear, round(miss, 5)


def _players_3d_at(cam, t_s, track_frames, track_t0, track_fps=30.0):
    """Return list of `(pid, X, Y, z_lo, z_hi)` for all tracked players on the 3D court at time `t_s`. Pure."""
    if not track_frames or cam is None:
        return []
    fi = int(round((float(t_s) - float(track_t0)) * float(track_fps)))
    fi = max(0, min(len(track_frames) - 1, fi))
    fr = track_frames[fi]
    if not isinstance(fr, dict):
        return []
    out = []
    for pid, box in fr.items():
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            continue
        x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
        cx = 0.5 * (x0 + x1)
        foot = cam.intersect_z(cx, y1, z_plane=0.0)
        if foot is not None and _in_court_bounds(foot, margin_xy=1.5):
            pid_i = int(pid) if str(pid).lstrip('-').isdigit() else pid
            out.append((pid_i, float(foot[0]), float(foot[1]), 0.35, 2.45))
    return out


def _arc_body_overlap_frac(cam, arc, track_frames, track_t0, track_fps=30.0):
    """Fraction of sampled points along `arc` whose 2D projection lies inside any player box. Pure."""
    if not track_frames or cam is None:
        return 0.0
    t0, t1 = float(arc['t0']), float(arc['t1'])
    n_s = max(4, min(14, int(round((t1 - t0) * 15.0)) + 1))
    inside = 0
    checked = 0
    for k in range(n_s):
        tk = t0 + (t1 - t0) * k / float(max(1, n_s - 1))
        pt, _ = propagate_state(arc['p0'], arc['v0'], tk - t0, drag_k=float(arc.get('drag_k', DRAG_K)))
        pr = cam.project(pt)
        if pr is None:
            continue
        checked += 1
        if _point_in_player_box(pr[0], pr[1], tk, track_frames, track_t0, track_fps, pad_frac=0.10):
            inside += 1
    return (inside / float(checked)) if checked > 0 else 0.0


def _arc_transition_score(a, b, cam=None, track_frames=None, track_t0=0.0, track_fps=30.0):
    """Physics plausibility score for transitioning from arc `a` to later arc `b` on a single ball.

    Gates hard impossibility in 2D projected screen space (where TrackNet detections are exact to ~3 px)
    so consecutive real arcs with slightly different monocular 3D depth estimates are NEVER falsely dropped.
    Returns `None` only on true overlaps or impossible screen teleports. Pure stdlib.
    """
    ta, tb = float(a['t1']), float(b['t0'])
    gap = tb - ta
    if gap < -0.06:
        return None
    dist = math.sqrt(sum((float(a['p1'][k]) - float(b['p0'][k])) ** 2 for k in range(3)))
    uv_a = cam.project(a['p1']) if cam is not None else None
    uv_b = cam.project(b['p0']) if cam is not None else None
    if uv_a is not None and uv_b is not None:
        d2d = math.hypot(uv_b[0] - uv_a[0], uv_b[1] - uv_a[1])
        if gap <= 0.05:
            if d2d > 320.0:
                return None
            return 52.0 - 0.12 * d2d - 3.5 * min(6.0, dist)
        if gap < 0.25 and (d2d / max(0.05, gap)) > 4800.0:
            return None
    else:
        if gap <= 0.05:
            if dist > 2.2:
                return None
            return 50.0 - 12.0 * dist
        avg_sp_kmh = (dist / max(0.05, gap)) * 3.6
        if gap < 0.35 and avg_sp_kmh > 185.0:
            return None
        if avg_sp_kmh > 195.0:
            return None

    dk_a = float(a.get('drag_k', DRAG_K))
    dk_b = float(b.get('drag_k', DRAG_K))
    # Direct free-flight check
    if gap <= 1.4:
        pf, vf = propagate_state(a['p1'], a['v1'], gap, drag_k=dk_a, max_step=0.015)
        d_dir = math.sqrt(sum((pf[k] - float(b['p0'][k])) ** 2 for k in range(3)))
        if d_dir <= 1.8 and _in_court_bounds(pf):
            return 48.0 - 15.0 * d_dir
    # Bounce or strike meeting check (coarse 7-point check, fast)
    if gap <= 2.8:
        best_d = 1e9
        best_t = ta + 0.5 * gap
        best_p = None
        for k in range(1, 8):
            dt1 = gap * k / 8.0
            dt2 = gap - dt1
            pf, _, _ = propagate_with_bounces(a['p1'], a['v1'], dt1, drag_k=dk_a, step=0.012)
            pb, _ = propagate_state(b['p0'], b['v0'], -dt2, drag_k=dk_b, max_step=0.015)
            if not (_in_court_bounds(pf, margin_xy=1.2) and _in_court_bounds(pb, margin_xy=1.2)):
                continue
            d = math.sqrt(sum((pf[j] - pb[j]) ** 2 for j in range(3)))
            if d < best_d:
                best_d = d
                best_t = ta + dt1
                best_p = (0.5 * (pf[0] + pb[0]), 0.5 * (pf[1] + pb[1]), 0.5 * (pf[2] + pb[2]))
        if best_d <= 2.4:
            bonus = 32.0 - 8.0 * best_d
            if best_p is not None and track_frames and cam is not None:
                pls = _players_3d_at(cam, best_t, track_frames, track_t0, track_fps)
                if any(math.hypot(px - best_p[0], py - best_p[1]) <= 2.2 for _, px, py, _, _ in pls):
                    bonus += 10.0
            return bonus
    # Longer valid gap (multi-shot rally blackout): mild neutral transition
    return max(-10.0, 6.0 - 2.0 * gap)


def select_single_ball_arcs(
    cam,
    raw_arcs,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    play_t0=None,
    play_t1=None,
):
    """Global Single-Ball 3D Dynamic Programming selector.

    Eliminates overlapping false-positive clutter flights (adjacent courts, reflections, body parts)
    and returns a strictly non-overlapping, physically reachable single-ball chain of real 3D arcs. Pure.
    """
    if not raw_arcs:
        return []
    cands = []
    for arc in raw_arcs:
        t0, t1 = float(arc['t0']), float(arc['t1'])
        if play_t0 is not None and t1 < float(play_t0) - 0.65:
            continue
        if play_t1 is not None and t0 > float(play_t1) + 0.65:
            continue
        body_f = _arc_body_overlap_frac(cam, arc, track_frames, track_t0, track_fps)
        # Drop short unverified arcs buried inside a player silhouette
        dist_3d = math.sqrt(sum((float(arc['p1'][k]) - float(arc['p0'][k])) ** 2 for k in range(3)))
        if body_f >= 0.72 and dist_3d < 2.2 and not arc.get('b3d_verified'):
            continue
        n_obs = int(arc.get('n_obs') or 0)
        rms = float(arc.get('reproj_px') if arc.get('reproj_px') is not None else 4.0)
        nc = arc.get('net_clear_m')
        sc = (
            10.0 * min(35, n_obs)
            + (42.0 if arc.get('b3d_verified') else 0.0)
            + (18.0 if arc.get('source') in ('guided_4k', 'guided_tracknet') else 0.0)
            - 9.0 * rms
            + (22.0 if (nc is not None and float(nc) >= -0.05) else 0.0)
            + min(20.0, 2.5 * dist_3d)
            - 45.0 * max(0.0, body_f - 0.55)
        )
        c_arc = dict(arc)
        c_arc.setdefault('source', 'observed')
        cands.append((t0, t1, sc, c_arc))

    if not cands:
        return []
    cands.sort(key=lambda r: (r[0], r[1]))
    m = len(cands)
    dp = [cands[i][2] for i in range(m)]
    parent = [-1] * m
    for j in range(m):
        for i in range(j):
            tr_sc = _arc_transition_score(
                cands[i][3], cands[j][3], cam=cam, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps
            )
            if tr_sc is None:
                continue
            cand_v = dp[i] + tr_sc + cands[j][2]
            if cand_v > dp[j]:
                dp[j] = cand_v
                parent[j] = i

    best_end = max(range(m), key=lambda i: dp[i])
    chain = []
    cur = best_end
    while cur >= 0:
        chain.append(cands[cur][3])
        cur = parent[cur]
    chain.reverse()

    # Cleanly trim any tiny <= 0.05 s boundary overlaps at midpoint so chain is strictly non-overlapping
    clean = []
    for arc in chain:
        a = dict(arc)
        if clean and float(a['t0']) < float(clean[-1]['t1']):
            t_mid = 0.5 * (float(clean[-1]['t1']) + float(a['t0']))
            prev = clean[-1]
            if t_mid > float(prev['t0']) + 0.02 and t_mid < float(a['t1']) - 0.02:
                p_p1, v_p1 = propagate_state(prev['p0'], prev['v0'], t_mid - float(prev['t0']), drag_k=float(prev.get('drag_k', DRAG_K)))
                prev['t1'] = round(t_mid, 4)
                prev['p1'] = [round(x, 4) for x in p_p1]
                prev['v1'] = [round(x, 4) for x in v_p1]
                p_a0, v_a0 = propagate_state(a['p0'], a['v0'], t_mid - float(a['t0']), drag_k=float(a.get('drag_k', DRAG_K)))
                a['t0'] = round(t_mid, 4)
                a['p0'] = [round(x, 4) for x in p_a0]
                a['v0'] = [round(x, 4) for x in v_a0]
            else:
                continue
        clean.append(a)
    return clean


def _make_sim_arc(t0, t1, p0, p1, source, drag_k=DRAG_K, hitter=None, sim_confident=True):
    """Build an exact-seam simulated 3D ballistic arc from `(t0, p0)` to `(t1, p1)` via BVP shooting. Pure."""
    dt = float(t1) - float(t0)
    if dt <= 1e-4:
        return None
    v0, v1, max_z, sp_kmh, net_clear, _miss = solve_bvp_ballistic(p0, p1, dt, drag_k=drag_k)
    return {
        't0': round(float(t0), 4),
        't1': round(float(t1), 4),
        'p0': [round(float(x), 4) for x in p0],
        'v0': [round(float(x), 4) for x in v0],
        'p1': [round(float(x), 4) for x in p1],
        'v1': [round(float(x), 4) for x in v1],
        'drag_k': round(float(drag_k), 5),
        'n_obs': 0,
        'reproj_px': None,
        'speed_kmh': sp_kmh,
        'max_z_m': max_z,
        'net_clear_m': net_clear,
        'init_src': str(source),
        'source': str(source),
        'b3d_verified': False,
        'sim_confident': bool(sim_confident),
        'hitter': hitter,
    }


def _clamp_court_point(p, z_min=BALL_R, z_max=5.5):
    return (
        max(BALL_R, min(COURT_W - BALL_R, float(p[0]))),
        max(BALL_R, min(COURT_L - BALL_R, float(p[1]))),
        max(float(z_min), min(float(z_max), float(p[2]))),
    )


def _sim_arc_valid(arc, max_sp=168.0, max_z=MAX_SIM_Z_M):
    if arc is None:
        return False
    if float(arc['speed_kmh']) > float(max_sp) or float(arc['max_z_m']) > float(max_z):
        return False
    nc = arc.get('net_clear_m')
    if nc is not None and float(nc) < -0.25:
        return False
    return True


def _vec_angle_deg(v1, v2):
    n1 = math.sqrt(v1[0] ** 2 + v1[1] ** 2 + v1[2] ** 2)
    n2 = math.sqrt(v2[0] ** 2 + v2[1] ** 2 + v2[2] ** 2)
    if n1 < 1e-4 or n2 < 1e-4:
        return 0.0
    c = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]) / (n1 * n2)))
    return math.degrees(math.acos(c))


def _bridge_multi_legs(cam, t_a, p_a, t_b, p_b, dk, track_frames=None, track_t0=0.0, track_fps=30.0, hits_s=None):
    """Build exact-seam, canopy-safe (`max_z <= 5.8 m`) multi-leg rally bridge for long blind gaps.

    When `hits_s` (real audio hit timestamps in match seconds) contains hits inside `(t_a + 0.14, t_b - 0.14)`,
    anchors intermediate strike knots onto those exact audio hits + tracked player 3D positions (inserting floor
    bounce midpoints whenever an inter-hit span exceeds 1.02 s so every arc remains canopy-safe). Marks legs
    `sim_confident=False, source='sim_blind'` for honest confidence accounting. Pure stdlib.
    """
    t_a_f = float(t_a)
    t_b_f = float(t_b)
    gap = t_b_f - t_a_f

    # Collect deduplicated real audio hits strictly inside the gap
    in_hits = []
    if hits_s:
        for h in sorted(float(x) for x in hits_s if x is not None):
            if t_a_f + 0.14 <= h <= t_b_f - 0.14:
                if not in_hits or (h - in_hits[-1]) >= 0.28:
                    in_hits.append(h)

    # Build ordered knot schedule `(tk, kind)` where kind is 'strike' or 'bounce'
    knot_sched = []
    if in_hits:
        anchors = [t_a_f] + in_hits + [t_b_f]
        for idx_a in range(len(anchors) - 1):
            ta_i = anchors[idx_a]
            tb_i = anchors[idx_a + 1]
            span = tb_i - ta_i
            if span > 1.02:
                n_sub = max(2, int(math.ceil(span / 0.85)))
                for m in range(1, n_sub):
                    knot_sched.append((ta_i + span * m / float(n_sub), 'bounce'))
            if idx_a + 1 < len(anchors) - 1:
                knot_sched.append((tb_i, 'strike'))
    else:
        n_legs = max(2, int(math.ceil(gap / 0.82)))
        for k in range(1, n_legs):
            tk = t_a_f + gap * k / float(n_legs)
            is_bnc = (n_legs >= 3 and (k % 2 == 1) and k < n_legs - 1)
            knot_sched.append((tk, 'bounce' if is_bnc else 'strike'))

    knots_t = [t_a_f] + [tk for tk, _ in knot_sched] + [t_b_f]
    knots_p = [tuple(p_a)]
    evs = []
    cur_far = (float(p_a[1]) >= NET_Y)
    for tk, kind_k in knot_sched:
        frac = (tk - t_a_f) / max(1e-4, gap)
        x_ref = (1.0 - frac) * float(p_a[0]) + frac * float(p_b[0])
        if kind_k == 'bounce':
            y_g = 15.5 if not cur_far else 4.5
            pk = _clamp_court_point((x_ref, y_g, BALL_R), z_min=BALL_R, z_max=BALL_R)
            knots_p.append(pk)
            evs.append({'t': round(tk, 4), 'kind': 'sim_floor', 'pos': [round(c, 3) for c in pk]})
        else:
            want_far = not cur_far
            pls = _players_3d_at(cam, tk, track_frames, track_t0, track_fps)
            if pls:
                opp = [pl for pl in pls if (pl[2] >= NET_Y) == want_far]
                chosen = min(opp or pls, key=lambda r: abs(r[1] - x_ref))
                pk = _clamp_court_point((chosen[1], chosen[2], 1.05), z_min=0.55, z_max=1.95)
                pid_k = chosen[0]
            else:
                pk = _clamp_court_point((x_ref, 15.0 if want_far else 5.0, 1.05), z_min=0.55, z_max=1.95)
                pid_k = None
            knots_p.append(pk)
            cur_far = (pk[1] >= NET_Y)
            evs.append({'t': round(tk, 4), 'kind': 'sim_multi_strike', 'pos': [round(c, 3) for c in pk], 'hitter': pid_k})
    knots_p.append(tuple(p_b))

    arcs = []
    for k in range(len(knots_t) - 1):
        ak = _make_sim_arc(knots_t[k], knots_t[k + 1], knots_p[k], knots_p[k + 1], 'sim_blind', drag_k=dk, sim_confident=False)
        if ak is not None:
            arcs.append(ak)
    return arcs, evs


def _bridge_gap_physics(cam, prev_arc, nxt_arc, track_frames=None, track_t0=0.0, track_fps=30.0, depth=0, hits_s=None):
    """Solve exact-seam (`0.000 m`), canopy-bounded (`max_z <= 5.8 m`) 3D physics bridge across `[prev_arc.t1 .. nxt_arc.t0]`.

    Tags deterministic short bridges (`sim_confident=True`: <=0.75s free flight, <=0.95s tight bounce/strike)
    separately from uncertain multi-shot blind blackouts (`sim_confident=False`, `source='sim_blind'`). Pure stdlib.
    """
    t_a = float(prev_arc['t1'])
    t_b = float(nxt_arc['t0'])
    gap = t_b - t_a
    if gap <= 1e-4:
        return [], []
    p_a = tuple(float(x) for x in prev_arc['p1'])
    v_a = tuple(float(x) for x in prev_arc['v1'])
    p_b = tuple(float(x) for x in nxt_arc['p0'])
    v_b = tuple(float(x) for x in nxt_arc['v0'])
    dk = float(prev_arc.get('drag_k', DRAG_K))
    z_cap = MAX_SIM_LOB_Z_M if (v_a[2] > 5.5 or v_b[2] < -5.5) else MAX_SIM_Z_M

    # Very tiny gap (<= 0.08 s): direct exact BVP seam closure, validated against monocular depth teleports
    if gap <= 0.08:
        a_dir = _make_sim_arc(t_a, t_b, p_a, p_b, 'sim_flight', drag_k=dk, sim_confident=True)
        if _sim_arc_valid(a_dir, max_sp=175.0, max_z=z_cap):
            return [a_dir], []
        # Depth mismatch on tiny seam -> still never inject fake player knots; keep smooth direct seam!
        if a_dir is not None:
            a_dir['sim_confident'] = False
            a_dir['source'] = 'sim_blind'
            return [a_dir], []
        return [], []

    # Hypothesis 1: Uninterrupted free flight (glare / net / player occlusion / lob)
    if gap <= 1.25:
        pf, vf = propagate_state(p_a, v_a, gap, drag_k=dk)
        d_dir = math.sqrt(sum((pf[k] - p_b[k]) ** 2 for k in range(3)))
        ang = _vec_angle_deg(vf, v_b)
        if d_dir <= 1.85 and ang <= 42.0:
            is_conf = (gap <= 1.00 and d_dir <= 1.25 and ang <= 38.0)
            a_dir = _make_sim_arc(t_a, t_b, p_a, p_b, 'sim_flight' if is_conf else 'sim_blind', drag_k=dk, sim_confident=is_conf)
            if _sim_arc_valid(a_dir, max_z=z_cap) and _vec_angle_deg(a_dir['v0'], v_a) <= 45.0:
                if is_conf and float(a_dir.get('speed_kmh') or 0.0) < 18.0:
                    a_dir['sim_confident'] = False
                    a_dir['source'] = 'sim_blind'
                return [a_dir], [{'t': round(0.5 * (t_a + t_b), 4), 'kind': 'sim_flight', 'miss_m': round(d_dir, 3)}]

    # Hypothesis 2 & 3: Search meeting point `t_m` for floor/glass bounce OR tracked player strike!
    if gap <= 2.35:
        n_steps = max(10, min(36, int(round(gap / 0.04))))
        best_bnc = None
        best_str = None
        for k in range(1, n_steps):
            dt1 = gap * k / float(n_steps)
            dt2 = gap - dt1
            if dt1 < 0.03 or dt2 < 0.03:
                continue
            if dt1 > MAX_SIM_LEG_S + 0.25 or dt2 > MAX_SIM_LEG_S + 0.25:
                continue
            t_m = t_a + dt1
            pf, vf, evs = propagate_with_bounces(p_a, v_a, dt1, drag_k=dk, step=0.008)
            pb, vb = propagate_state(p_b, v_b, -dt2, drag_k=dk, max_step=0.012)
            if not (_in_court_bounds(pf, margin_xy=1.2, z_hi=z_cap) and _in_court_bounds(pb, margin_xy=1.2, z_hi=z_cap)):
                continue
            d_meet = math.sqrt(sum((pf[j] - pb[j]) ** 2 for j in range(3)))
            mid = (0.5 * (pf[0] + pb[0]), 0.5 * (pf[1] + pb[1]), 0.5 * (pf[2] + pb[2]))

            if gap <= 1.9 and d_meet <= 2.6:
                kind = None
                pm = None
                if evs and evs[-1]['kind'] == 'floor':
                    kind = 'floor'
                    pm = _clamp_court_point((mid[0], mid[1], BALL_R), z_min=BALL_R, z_max=BALL_R)
                elif mid[2] <= 0.35 and vf[2] <= 1.0 and vb[2] >= -1.0:
                    kind = 'floor'
                    pm = _clamp_court_point((mid[0], mid[1], BALL_R), z_min=BALL_R, z_max=BALL_R)
                elif evs and evs[-1]['kind'].startswith('glass'):
                    kind = evs[-1]['kind']
                    ep = evs[-1]['pos']
                    pm = _clamp_court_point((ep[0], ep[1], max(BALL_R, mid[2])), z_min=BALL_R, z_max=4.0)
                elif mid[0] <= 0.45 or mid[0] >= COURT_W - 0.45 or mid[1] <= 0.45 or mid[1] >= COURT_L - 0.45:
                    gx = BALL_R if mid[0] <= 0.45 else (COURT_W - BALL_R if mid[0] >= COURT_W - 0.45 else mid[0])
                    gy = BALL_R if mid[1] <= 0.45 else (COURT_L - BALL_R if mid[1] >= COURT_L - 0.45 else mid[1])
                    kind = 'glass'
                    pm = _clamp_court_point((gx, gy, max(0.20, mid[2])), z_min=BALL_R, z_max=4.0)
                if kind is not None and pm is not None:
                    cost_b = d_meet
                    if best_bnc is None or cost_b < best_bnc[0]:
                        best_bnc = (cost_b, t_m, pm, kind)

            pls = _players_3d_at(cam, t_m, track_frames, track_t0, track_fps)
            p_hit = _clamp_court_point((mid[0], mid[1], max(0.45, min(2.35, mid[2]))), z_min=0.40, z_max=2.45)
            h_pid = None
            p_bonus = 0.0
            if pls:
                best_pl = min(pls, key=lambda r: math.hypot(r[1] - mid[0], r[2] - mid[1]))
                d_pl = math.hypot(best_pl[1] - mid[0], best_pl[2] - mid[1])
                if d_pl <= 2.8:
                    w_pl = 0.45 if d_meet > 0.6 else 0.25
                    p_hit = _clamp_court_point((
                        (1.0 - w_pl) * mid[0] + w_pl * best_pl[1],
                        (1.0 - w_pl) * mid[1] + w_pl * best_pl[2],
                        max(0.50, min(2.35, mid[2] if mid[2] > 0.35 else 1.05)),
                    ), z_min=0.45, z_max=2.45)
                    h_pid = best_pl[0]
                    p_bonus = max(0.0, 1.4 - 0.45 * d_pl)
            cost_s = d_meet - p_bonus + 0.15 * abs(dt1 - 0.5 * gap)
            bnc_ev = evs[0] if (evs and 0.03 < float(evs[0]['dt']) < dt1 - 0.03) else None
            if best_str is None or cost_s < best_str[0]:
                best_str = (cost_s, d_meet, t_m, p_hit, h_pid, bnc_ev)

        if best_bnc is not None and best_bnc[0] <= 1.75:
            cost_b, t_m, pm, kind = best_bnc
            # AH118 precision-first (proven 11/12 = 92%): tight 3D bounce closure (gap <= 0.70s, cost_b <= 0.55m) AND active speed (22..165 km/h)
            is_conf = (gap <= 0.70 and cost_b <= 0.55)
            src_b = 'sim_bounce' if is_conf else 'sim_blind'
            a1 = _make_sim_arc(t_a, t_m, p_a, pm, src_b, drag_k=dk, sim_confident=is_conf)
            a2 = _make_sim_arc(t_m, t_b, pm, p_b, src_b, drag_k=dk, sim_confident=is_conf)
            if _sim_arc_valid(a1, max_z=z_cap) and _sim_arc_valid(a2, max_z=z_cap):
                if is_conf and (
                    float(a1.get('speed_kmh') or 0.0) < 22.0
                    or float(a2.get('speed_kmh') or 0.0) < 22.0
                    or float(a1.get('speed_kmh') or 0.0) > 165.0
                    or float(a2.get('speed_kmh') or 0.0) > 165.0
                ):
                    for ax in (a1, a2):
                        ax['sim_confident'] = False
                        ax['source'] = 'sim_blind'
                return [a1, a2], [{'t': round(t_m, 4), 'kind': f'sim_{kind}', 'pos': [round(x, 3) for x in pm], 'miss_m': round(cost_b, 3)}]

        if best_str is not None:
            _cs, d_meet, t_m, p_hit, h_pid, bnc_ev = best_str
            # AH118 precision-first (proven 11/12 = 92%): player-anchored strike <= 0.85s, d_meet <= 0.75m, active speed 22..165 km/h
            is_conf = (gap <= 0.85 and d_meet <= 0.75 and (h_pid is not None or not track_frames))
            src_s = 'sim_strike' if is_conf else 'sim_blind'
            legs = []
            evs_out = []
            if bnc_ev is not None:
                t_bnc = t_a + float(bnc_ev['dt'])
                p_bnc = _clamp_court_point(bnc_ev['pos'], z_min=BALL_R, z_max=4.0)
                l1a = _make_sim_arc(t_a, t_bnc, p_a, p_bnc, 'sim_bounce' if is_conf else 'sim_blind', drag_k=dk, sim_confident=is_conf)
                l1b = _make_sim_arc(t_bnc, t_m, p_bnc, p_hit, src_s, drag_k=dk, hitter=h_pid, sim_confident=is_conf)
                if _sim_arc_valid(l1a, max_z=z_cap) and _sim_arc_valid(l1b, max_z=z_cap):
                    legs.extend([l1a, l1b])
                    evs_out.append({'t': round(t_bnc, 4), 'kind': f"sim_{bnc_ev['kind']}", 'pos': [round(x, 3) for x in p_bnc]})
            if not legs:
                l1 = _make_sim_arc(t_a, t_m, p_a, p_hit, src_s, drag_k=dk, hitter=h_pid, sim_confident=is_conf)
                if l1 is not None:
                    legs.append(l1)
            l2 = _make_sim_arc(t_m, t_b, p_hit, p_b, src_s, drag_k=dk, hitter=h_pid, sim_confident=is_conf)
            if legs and l2 is not None and all(_sim_arc_valid(lg, max_sp=168.0, max_z=z_cap) for lg in legs + [l2]):
                all_legs = legs + [l2]
                if is_conf and any(
                    float(lg.get('speed_kmh') or 0.0) < 22.0 or float(lg.get('speed_kmh') or 0.0) > 165.0
                    for lg in all_legs
                ):
                    for lg in all_legs:
                        lg['sim_confident'] = False
                        lg['source'] = 'sim_blind'
                evs_out.append({'t': round(t_m, 4), 'kind': 'sim_strike', 'pos': [round(x, 3) for x in p_hit], 'hitter': h_pid, 'miss_m': round(d_meet, 3)})
                return all_legs, evs_out

    if gap > MAX_SIM_LEG_S:
        return _bridge_multi_legs(cam, t_a, p_a, t_b, p_b, dk, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps, hits_s=hits_s)

    # Short fallback (<= MAX_SIM_LEG_S): NEVER inject fake player knots into short (<0.40s) gaps (AH111 teleport fix!)
    uv_a_fb = cam.project(p_a) if cam is not None else None
    uv_b_fb = cam.project(p_b) if cam is not None else None
    d2d_fb = math.hypot(uv_b_fb[0] - uv_a_fb[0], uv_b_fb[1] - uv_a_fb[1]) if (uv_a_fb and uv_b_fb) else 999.0
    a_fb = _make_sim_arc(t_a, t_b, p_a, p_b, 'sim_blind', drag_k=dk, sim_confident=False)
    if _sim_arc_valid(a_fb, max_sp=175.0, max_z=z_cap):
        if gap <= 0.25 and d2d_fb <= 120.0 and 18.0 <= float(a_fb.get('speed_kmh') or 0.0) <= 145.0:
            a_fb['source'] = 'sim_flight'
            a_fb['sim_confident'] = True
        return [a_fb], [{'t': round(0.5 * (t_a + t_b), 4), 'kind': 'sim_flight'}]
    if gap < 0.40 and a_fb is not None:
        a_fb['source'] = 'sim_blind'
        a_fb['sim_confident'] = False
        return [a_fb], [{'t': round(0.5 * (t_a + t_b), 4), 'kind': 'sim_flight'}]
    return _bridge_multi_legs(cam, t_a, p_a, t_b, p_b, dk, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps, hits_s=hits_s)


def _propagate_tail_arcs(last_arc, t_end, drag_k=DRAG_K):
    """Forward-propagate `last_arc` to `t_end` splitting cleanly at every floor/glass bounce. Pure."""
    t_cur = float(last_arc['t1'])
    t_end = float(t_end)
    if t_end <= t_cur + 0.02:
        return []
    p_cur = tuple(float(x) for x in last_arc['p1'])
    v_cur = tuple(float(x) for x in last_arc['v1'])
    arcs_out = []
    step = 0.006
    seg_t0, seg_p0, seg_v0 = t_cur, p_cur, v_cur
    x, y, z = p_cur
    vx, vy, vz = v_cur
    n_steps = max(1, int(math.ceil((t_end - t_cur) / step)))
    h = (t_end - t_cur) / float(n_steps)
    bounces = 0
    for s in range(n_steps):
        (nx, ny, nz), (nvx, nvy, nvz) = propagate_state((x, y, z), (vx, vy, vz), h, drag_k=drag_k, max_step=h)
        t_next = t_cur + (s + 1) * h
        hit = False
        if nz < BALL_R and nvz < 0.0:
            nz = BALL_R
            nvz = -nvz * COR_FLOOR
            nvx *= COR_FLOOR_T
            nvy *= COR_FLOOR_T
            if abs(nvz) < 0.65:
                nvz = 0.0
            hit = True
        elif nx < BALL_R and nvx < 0.0 and nz <= 3.3:
            nx = BALL_R
            nvx = -nvx * COR_GLASS
            nvy *= COR_GLASS_T
            hit = True
        elif nx > COURT_W - BALL_R and nvx > 0.0 and nz <= 3.3:
            nx = COURT_W - BALL_R
            nvx = -nvx * COR_GLASS
            nvy *= COR_GLASS_T
            hit = True
        elif ny < BALL_R and nvy < 0.0 and nz <= 4.2:
            ny = BALL_R
            nvy = -nvy * COR_GLASS
            nvx *= COR_GLASS_T
            hit = True
        elif ny > COURT_L - BALL_R and nvy > 0.0 and nz <= 4.2:
            ny = COURT_L - BALL_R
            nvy = -nvy * COR_GLASS
            nvx *= COR_GLASS_T
            hit = True
        if not _in_court_bounds((nx, ny, nz), margin_xy=0.9, z_lo=-0.1, z_hi=MAX_SIM_LOB_Z_M):
            if t_next - seg_t0 > 0.01:
                sp = math.sqrt(seg_v0[0] ** 2 + seg_v0[1] ** 2 + seg_v0[2] ** 2) * 3.6
                conf_t = (bounces == 0 and (t_next - t_cur) <= 0.45 and 22.0 <= sp <= 165.0)
                arcs_out.append({
                    't0': round(seg_t0, 4), 't1': round(t_next, 4),
                    'p0': [round(c, 4) for c in seg_p0], 'v0': [round(c, 4) for c in seg_v0],
                    'p1': [round(x, 4), round(y, 4), round(z, 4)], 'v1': [round(vx, 4), round(vy, 4), round(vz, 4)],
                    'drag_k': round(drag_k, 5), 'n_obs': 0, 'reproj_px': None,
                    'speed_kmh': round(sp, 1), 'max_z_m': round(max(seg_p0[2], z), 3),
                    'net_clear_m': None, 'init_src': 'sim_tail', 'source': 'sim_tail' if conf_t else 'sim_blind',
                    'b3d_verified': False, 'sim_confident': conf_t,
                })
            break
        if hit:
            bounces += 1
            if t_next - seg_t0 > 0.005:
                sp = math.sqrt(seg_v0[0] ** 2 + seg_v0[1] ** 2 + seg_v0[2] ** 2) * 3.6
                conf_t = (bounces == 1 and (t_next - t_cur) <= 0.45 and 22.0 <= sp <= 165.0)
                arcs_out.append({
                    't0': round(seg_t0, 4), 't1': round(t_next, 4),
                    'p0': [round(c, 4) for c in seg_p0], 'v0': [round(c, 4) for c in seg_v0],
                    'p1': [round(nx, 4), round(ny, 4), round(nz, 4)], 'v1': [round(vx, 4), round(vy, 4), round(vz, 4)],
                    'drag_k': round(drag_k, 5), 'n_obs': 0, 'reproj_px': None,
                    'speed_kmh': round(sp, 1), 'max_z_m': round(max(seg_p0[2], nz), 3),
                    'net_clear_m': None, 'init_src': 'sim_tail', 'source': 'sim_tail' if conf_t else 'sim_blind',
                    'b3d_verified': False, 'sim_confident': conf_t,
                })
            seg_t0 = t_next
            seg_p0 = (nx, ny, nz)
            seg_v0 = (nvx, nvy, nvz)
            if bounces >= 5:
                x, y, z, vx, vy, vz = nx, ny, nz, nvx, nvy, nvz
                break
        x, y, z, vx, vy, vz = nx, ny, nz, nvx, nvy, nvz
    else:
        if t_end - seg_t0 > 0.005:
            sp = math.sqrt(seg_v0[0] ** 2 + seg_v0[1] ** 2 + seg_v0[2] ** 2) * 3.6
            conf_t = (bounces == 0 and (t_end - t_cur) <= 0.45 and 22.0 <= sp <= 165.0)
            arcs_out.append({
                't0': round(seg_t0, 4), 't1': round(t_end, 4),
                'p0': [round(c, 4) for c in seg_p0], 'v0': [round(c, 4) for c in seg_v0],
                'p1': [round(x, 4), round(y, 4), round(z, 4)], 'v1': [round(vx, 4), round(vy, 4), round(vz, 4)],
                'drag_k': round(drag_k, 5), 'n_obs': 0, 'reproj_px': None,
                'speed_kmh': round(sp, 1), 'max_z_m': round(max(seg_p0[2], z), 3),
                'net_clear_m': None, 'init_src': 'sim_tail', 'source': 'sim_tail' if conf_t else 'sim_blind',
                'b3d_verified': False, 'sim_confident': conf_t,
            })
    return arcs_out


def _arc_obs_median_err_px(cam, arc):
    """Return `(median_px, max_px)` 2D reprojection error of `evaluate_arc(arc, ti)` against `arc['obs_uv']`. Pure."""
    obs_uv = arc.get('obs_uv') or []
    if cam is None or not obs_uv:
        return None, None
    errs = []
    for ti, uo, vo in obs_uv:
        ev = evaluate_arc(arc, ti)
        pr = cam.project(ev['pos'])
        if pr is None:
            return 999.0, 999.0
        errs.append(math.hypot(pr[0] - float(uo), pr[1] - float(vo)))
    if not errs:
        return None, None
    errs.sort()
    return errs[len(errs) // 2], errs[-1]


def _reanchor_arc_depth(cam, prev_arc, nxt_arc):
    """Residual-verified depth re-anchoring across a short (`<= 0.40 s`), close-2D (`<= 140 px`) seam.

    Unlike naive endpoint ray-scaling (which broke gravity curvature in the middle of 37 arcs in AH112),
    this refits `nxt_arc['obs_uv']` via full 6-DOF court-constrained LM softly anchored to `prev_arc['p1']`,
    recomputes `reproj_px`, and ONLY accepts the refit if median obs error is `<= 5.5 px`, max obs error is
    `<= 11.5 px`, and 3D gap shrinks by `>= 28%`. Otherwise returns `nxt_arc` untouched. Pure stdlib.
    """
    if cam is None:
        return nxt_arc
    obs_uv = nxt_arc.get('obs_uv') or []
    if len(obs_uv) < 3:
        return nxt_arc
    t_gap = float(nxt_arc['t0']) - float(prev_arc['t1'])
    if t_gap < -0.02 or t_gap > 0.40:
        return nxt_arc
    p_gap = math.sqrt(sum((float(nxt_arc['p0'][k]) - float(prev_arc['p1'][k])) ** 2 for k in range(3)))
    if p_gap <= 2.0:
        return nxt_arc
    uv_p1 = cam.project(prev_arc['p1'])
    uv_n0 = cam.project(nxt_arc['p0'])
    if uv_p1 is None or uv_n0 is None:
        return nxt_arc
    if math.hypot(uv_n0[0] - uv_p1[0], uv_n0[1] - uv_p1[1]) > 140.0:
        return nxt_arc
    obs_list = [(float(o[0]), float(o[1]), float(o[2])) for o in obs_uv]
    dk = float(nxt_arc.get('drag_k', DRAG_K))
    refit = fit_ballistic_arc(
        cam,
        obs_list,
        drag_k=dk,
        anchor_p0=tuple(float(c) for c in prev_arc['p1']),
        anchor_weight=1.0,
        min_pts=len(obs_list),
        max_reproj_px=6.5,
        allow_outlier_trim=False,
    )
    if refit is None:
        return nxt_arc
    new_p_gap = math.sqrt(sum((float(refit['p0'][k]) - float(prev_arc['p1'][k])) ** 2 for k in range(3)))
    if new_p_gap > 0.72 * p_gap:
        return nxt_arc
    med_err, max_err = _arc_obs_median_err_px(cam, refit)
    if med_err is None or med_err > 5.5 or max_err > 11.5:
        return nxt_arc
    refit['source'] = nxt_arc.get('source') or 'observed'
    refit['hitter'] = nxt_arc.get('hitter')
    refit['obs_uv'] = obs_uv
    return refit


def simulate_rally_3d(
    cam,
    selected_arcs,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    play_t0=None,
    play_t1=None,
    extend_tail_to=None,
    fps=60.0,
    hits_s=None,
):
    """Build a 100% continuous, canopy-bounded, exact-seam (`0.000 m`) 3D trajectory across `[rally_t0..rally_t1]`.

    Distinguishes real observations (`observed`, `guided_tracknet`), deterministic short physics bridges
    (`sim_confident=True`), and uncertain blind gaps (`sim_confident=False`, `source='sim_blind'`). Pure stdlib.
    """
    if not selected_arcs:
        return [], [], {
            'continuity_pct': 0.0, 'obs_pct': 0.0, 'guided_tracknet_pct': 0.0, 'guided_4k_pct': 0.0,
            'real_pct': 0.0, 'sim_tight_pct': 0.0, 'sim_blind_pct': 0.0, 'confident_pct': 0.0,
            'sim_pct': 0.0, 'max_sim_gap_s': 0.0, 'max_step_px': 0.0,
            'max_seam_m': 0.0, 'max_sim_z_m': 0.0, 'reproj_median_px': None, 'reproj_med': None,
            'reproj_p90_px': None, 'out_of_bounds_frames': 0,
        }

    ordered = [dict(a, source=a.get('source') or 'observed') for a in sorted(selected_arcs, key=lambda x: (float(x['t0']), float(x['t1'])))]
    cont = []
    sim_events = []

    # 1. Serve-start anchor (`play_t0 -> ordered[0].t0`)
    first = ordered[0]
    if play_t0 is not None and float(play_t0) < float(first['t0']) - 0.02:
        dt_srv = float(first['t0']) - float(play_t0)
        dk0 = float(first.get('drag_k', DRAG_K))
        if dt_srv <= 0.50:
            p_bwd, _ = propagate_state(first['p0'], first['v0'], -dt_srv, drag_k=dk0)
            if _in_court_bounds(p_bwd, margin_xy=0.5, z_lo=0.25, z_hi=4.0):
                a_srv = _make_sim_arc(float(play_t0), float(first['t0']), p_bwd, first['p0'], 'sim_serve', drag_k=dk0, sim_confident=True)
                if _sim_arc_valid(a_srv):
                    cont.append(a_srv)
        if not cont:
            pls0 = _players_3d_at(cam, float(play_t0), track_frames, track_t0, track_fps)
            if pls0:
                srv_pl = min(pls0, key=lambda r: math.hypot(r[1] - float(first['p0'][0]), r[2] - float(first['p0'][1])))
                p_srv = _clamp_court_point((srv_pl[1], srv_pl[2], 0.95), z_min=0.55, z_max=1.60)
                pid_s = srv_pl[0]
            else:
                p_srv = _clamp_court_point((float(first['p0'][0]), 1.5 if float(first['p0'][1]) < NET_Y else 18.5, 0.95), z_min=0.55, z_max=1.60)
                pid_s = None
            if dt_srv <= 0.85:
                is_c_srv = (dt_srv <= 0.50)
                a_srv = _make_sim_arc(float(play_t0), float(first['t0']), p_srv, first['p0'], 'sim_serve' if is_c_srv else 'sim_blind', drag_k=dk0, hitter=pid_s, sim_confident=is_c_srv)
                if _sim_arc_valid(a_srv):
                    cont.append(a_srv)
            if not cont:
                v_srv_g, _, _, _, _, _ = solve_bvp_ballistic(p_srv, first['p0'], min(dt_srv, 0.85), drag_k=dk0)
                fake_prev = {'t1': float(play_t0), 'p1': list(p_srv), 'v1': list(v_srv_g), 'drag_k': dk0}
                srv_arcs, srv_evs = _bridge_gap_physics(cam, fake_prev, first, track_frames, track_t0, track_fps, hits_s=hits_s)
                for sa in srv_arcs:
                    sa['source'] = 'sim_blind'
                    sa['init_src'] = 'sim_serve'
                    sa['sim_confident'] = False
                    if sa.get('hitter') is None:
                        sa['hitter'] = pid_s
                cont.extend(srv_arcs)
                sim_events.extend(srv_evs)

    # 2. Stitch every consecutive pair of selected real arcs with depth re-anchoring & exact-seam (`<= 0.005 m`) 3D physics
    cont.append(first)
    for nxt_raw in ordered[1:]:
        prev = cont[-1]
        nxt = _reanchor_arc_depth(cam, prev, dict(nxt_raw))
        t_gap = float(nxt['t0']) - float(prev['t1'])
        p_gap = math.sqrt(sum((float(nxt['p0'][k]) - float(prev['p1'][k])) ** 2 for k in range(3)))
        if t_gap > 1e-4:
            b_arcs, b_evs = _bridge_gap_physics(cam, prev, nxt, track_frames, track_t0, track_fps, hits_s=hits_s)
            cont.extend(b_arcs)
            sim_events.extend(b_evs)
        elif p_gap > 0.02:
            t_mid = 0.5 * (float(prev['t1']) + float(nxt['t0']))
            half_s = min(0.03, 0.30 * max(0.01, float(prev['t1']) - float(prev['t0'])), 0.30 * max(0.01, float(nxt['t1']) - float(nxt['t0'])))
            if half_s >= 0.006:
                t_p_new = t_mid - half_s
                t_n_new = t_mid + half_s
                p_p1, v_p1 = propagate_state(prev['p0'], prev['v0'], t_p_new - float(prev['t0']), drag_k=float(prev.get('drag_k', DRAG_K)))
                prev['t1'] = round(t_p_new, 4)
                prev['p1'] = [round(c, 4) for c in p_p1]
                prev['v1'] = [round(c, 4) for c in v_p1]
                p_n0, v_n0 = propagate_state(nxt['p0'], nxt['v0'], t_n_new - float(nxt['t0']), drag_k=float(nxt.get('drag_k', DRAG_K)))
                nxt['t0'] = round(t_n_new, 4)
                nxt['p0'] = [round(c, 4) for c in p_n0]
                nxt['v0'] = [round(c, 4) for c in v_n0]
                a_sm = _make_sim_arc(prev['t1'], nxt['t0'], prev['p1'], nxt['p0'], 'sim_flight', drag_k=float(prev.get('drag_k', DRAG_K)), sim_confident=True)
                if a_sm is not None:
                    if not _sim_arc_valid(a_sm, max_sp=MAX_SPEED_KMH, max_z=MAX_SIM_LOB_Z_M):
                        a_sm['source'] = 'sim_blind'
                        a_sm['sim_confident'] = False
                    cont.append(a_sm)
        cont.append(nxt)

    # 3. Rally-end tail (`ordered[-1].t1 -> max(play_t1, extend_tail_to)`)
    last = cont[-1]
    tail_target = play_t1
    if extend_tail_to is not None and (tail_target is None or float(extend_tail_to) > float(tail_target)):
        tail_target = float(extend_tail_to)
    if tail_target is not None and float(tail_target) > float(last['t1']) + 0.02:
        t_tail_end = float(tail_target)
        tail_arcs = _propagate_tail_arcs(last, min(t_tail_end, float(last['t1']) + 2.8), drag_k=float(last.get('drag_k', DRAG_K)))
        cont.extend(tail_arcs)
        end_cur = cont[-1]
        rem_t = t_tail_end - float(end_cur['t1'])
        if rem_t > 0.02:
            if rem_t <= 1.2:
                p_rest = _clamp_court_point((float(end_cur['p1'][0]), float(end_cur['p1'][1]), BALL_R), z_min=BALL_R, z_max=BALL_R)
                a_rest = _make_sim_arc(float(end_cur['t1']), t_tail_end, end_cur['p1'], p_rest, 'sim_blind', drag_k=DRAG_K, sim_confident=False)
                if _sim_arc_valid(a_rest, max_z=MAX_SIM_Z_M):
                    cont.append(a_rest)
                else:
                    ex_arcs, _ = _bridge_multi_legs(cam, float(end_cur['t1']), end_cur['p1'], t_tail_end, p_rest, DRAG_K, track_frames, track_t0, track_fps, hits_s=hits_s)
                    cont.extend(ex_arcs)
            else:
                pls_end = _players_3d_at(cam, t_tail_end, track_frames, track_t0, track_fps)
                if pls_end:
                    p_e = _clamp_court_point((pls_end[0][1], pls_end[0][2], BALL_R), z_min=BALL_R, z_max=1.0)
                else:
                    p_e = _clamp_court_point((float(end_cur['p1'][0]), float(end_cur['p1'][1]), BALL_R), z_min=BALL_R, z_max=BALL_R)
                ex_arcs, ex_evs = _bridge_multi_legs(cam, float(end_cur['t1']), end_cur['p1'], t_tail_end, p_e, DRAG_K, track_frames, track_t0, track_fps, hits_s=hits_s)
                cont.extend(ex_arcs)
                sim_events.extend(ex_evs)

    # Hard invariant (AH114): NO simulated arc exceeding MAX_SPEED_KMH (175 km/h) may ever be tagged sim_confident=True!
    for a_chk in cont:
        if str(a_chk.get('source') or '').startswith('sim_') and bool(a_chk.get('sim_confident')):
            if float(a_chk.get('speed_kmh') or 0.0) > MAX_SPEED_KMH:
                a_chk['sim_confident'] = False
                a_chk['source'] = 'sim_blind'

    # 4. Measure 3D continuity, real-vs-tight-vs-blind shares, seams, canopy height, max 60 fps step, and bounds strictly over [play_t0 .. play_t1]
    max_seam_m = 0.0
    for idx_s in range(len(cont) - 1):
        dm = math.sqrt(sum((float(cont[idx_s + 1]['p0'][k]) - float(cont[idx_s]['p1'][k])) ** 2 for k in range(3)))
        if dm > max_seam_m:
            max_seam_m = dm
    max_sim_z_m = max(
        (float(a.get('max_z_m') or 0.0) for a in cont if str(a.get('source') or '').startswith('sim_')),
        default=0.0,
    )

    r_t0 = float(play_t0) if play_t0 is not None else float(cont[0]['t0'])
    r_t1 = float(play_t1) if (play_t1 is not None and float(play_t1) > r_t0 + 0.2) else float(cont[-1]['t1'])
    fps_f = max(1.0, float(fps))
    n_tot = max(1, int(round((r_t1 - r_t0) * fps_f)) + 1)
    n_cov = 0
    n_obs = 0
    n_gtn = 0
    n_g4k = 0
    n_sim_tight = 0
    n_sim_blind = 0
    oob = 0
    max_step_px = 0.0
    prev_uv = None
    cur_sim_run = 0
    max_sim_run = 0
    for k in range(n_tot):
        tk = r_t0 + k / fps_f
        hit_arc = None
        for a in cont:
            if float(a['t0']) - 1e-3 <= tk <= float(a['t1']) + 1e-3:
                hit_arc = a
                break
        if hit_arc is None:
            prev_uv = None
            continue
        ev = evaluate_arc(hit_arc, tk)
        p = ev['pos']
        if not _in_court_bounds(p, margin_xy=1.0, z_lo=-0.15, z_hi=7.2):
            oob += 1
        n_cov += 1
        src = str(hit_arc.get('source') or 'observed')
        if src == 'observed':
            n_obs += 1
            cur_sim_run = 0
        elif src == 'guided_tracknet':
            n_gtn += 1
            cur_sim_run = 0
        elif src == 'guided_4k':
            n_g4k += 1
            cur_sim_run = 0
        else:
            if hit_arc.get('sim_confident', src != 'sim_blind'):
                n_sim_tight += 1
            else:
                n_sim_blind += 1
            cur_sim_run += 1
            if cur_sim_run > max_sim_run:
                max_sim_run = cur_sim_run
        pr = evaluate_arc_2d(cam, hit_arc, tk) if cam is not None else None
        if pr is not None and 0.0 <= pr[0] <= W0 and 0.0 <= pr[1] <= H0:
            if prev_uv is not None:
                st = math.hypot(pr[0] - prev_uv[0], pr[1] - prev_uv[1])
                if st > max_step_px:
                    max_step_px = st
            prev_uv = pr
        else:
            prev_uv = None

    reprojs = sorted(float(a['reproj_px']) for a in ordered if a.get('reproj_px') is not None)
    med_r = reprojs[len(reprojs) // 2] if reprojs else None
    p90_r = reprojs[min(len(reprojs) - 1, int(0.9 * (len(reprojs) - 1)))] if reprojs else None
    n_real = n_obs + n_gtn + n_g4k
    sim_metrics = {
        'continuity_pct': round(100.0 * n_cov / float(n_tot), 2),
        'obs_pct': round(100.0 * n_obs / float(n_tot), 2),
        'guided_tracknet_pct': round(100.0 * n_gtn / float(n_tot), 2),
        'guided_4k_pct': round(100.0 * n_g4k / float(n_tot), 2),
        'real_pct': round(100.0 * n_real / float(n_tot), 2),
        'sim_tight_pct': round(100.0 * n_sim_tight / float(n_tot), 2),
        'sim_blind_pct': round(100.0 * n_sim_blind / float(n_tot), 2),
        'confident_pct': round(100.0 * (n_real + n_sim_tight) / float(n_tot), 2),
        'sim_pct': round(100.0 * (n_sim_tight + n_sim_blind) / float(n_tot), 2),
        'max_sim_gap_s': round(max_sim_run / fps_f, 3),
        'max_step_px': round(max_step_px, 2),
        'max_seam_m': round(max_seam_m, 4),
        'max_sim_z_m': round(max_sim_z_m, 3),
        'reproj_median_px': round(med_r, 3) if med_r is not None else None,
        'reproj_med': round(med_r, 3) if med_r is not None else None,
        'reproj_p90_px': round(p90_r, 3) if p90_r is not None else None,
        'out_of_bounds_frames': oob,
    }
    return cont, sim_events, sim_metrics


def estimate_ball_time_offset(
    flights,
    bt0,
    bfps,
    video_path,
    video_shift=0.0,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    max_shift_frames=3,
    max_samples=22,
):
    """Calibrate per-clip constant sub-second time offset between `ball4k` timestamps and native-4K video.

    Fixes AH107 finding (iii): FFmpeg `-ss` + `framestep=2` can make `ball4k` run 1-2 source frames
    (17-33 ms) ahead of the film timeline, pushing fast-ball crosshairs 15-50 px off the real ball.
    Samples high-speed open-air detections and scores compact moving yellow/bright blobs at integer
    video-frame shifts `d in [-max_shift_frames..+max_shift_frames]`.
    Returns `(offset_s, offset_frames, n_used)`. Silently returns `(0.0, 0, 0)` if video/cv2 unavailable.
    """
    if not video_path or not os.path.isfile(video_path) or not flights:
        return 0.0, 0, 0
    try:
        import cv2
        import numpy as np
    except ImportError:
        return 0.0, 0, 0

    bfps_f = max(1.0, float(bfps))
    bt0_f = float(bt0)
    v_sh = float(video_shift)
    # Gather open-air fast mid-flight detections (highest temporal leverage!)
    cands = []
    for fl in (flights or []):
        pts = fl.get('pts') or []
        if len(pts) < 5:
            continue
        for i in range(1, len(pts) - 1):
            t_p = bt0_f + float(pts[i][0]) / bfps_f
            u_p, v_p = float(pts[i][1]), float(pts[i][2])
            if not (60.0 <= u_p <= W0 - 60.0 and 50.0 <= v_p <= H0 - 50.0):
                continue
            dt_l = (float(pts[i + 1][0]) - float(pts[i - 1][0])) / bfps_f
            if dt_l <= 1e-4:
                continue
            sp2d = math.hypot(float(pts[i + 1][1]) - float(pts[i - 1][1]), float(pts[i + 1][2]) - float(pts[i - 1][2])) / dt_l
            if sp2d < 160.0:
                continue
            if track_frames and _point_in_player_box(u_p, v_p, t_p, track_frames, track_t0, track_fps, pad_frac=0.16):
                continue
            cands.append((sp2d, t_p, u_p, v_p))

    if len(cands) < 4:
        return 0.0, 0, 0
    # Spread picks across time while preferring fast balls
    cands.sort(key=lambda r: r[1])
    if len(cands) > max_samples:
        step = (len(cands) - 1) / float(max_samples - 1)
        picks = [cands[int(round(k * step))] for k in range(max_samples)]
    else:
        picks = cands

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return 0.0, 0, 0
    v_fps = float(cap.get(cv2.CAP_PROP_FPS) or 60.0)
    vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if vw < 1280 or vh < 720 or v_fps < 15.0:
        cap.release()
        return 0.0, 0, 0

    sx, sy = vw / W0, vh / H0
    r_win = max(14, int(round(14.0 * sx)))
    m_sh = max(1, int(max_shift_frames))
    # Precompute centered Gaussian kernel for scoring exact blob alignment at (u_p, v_p)
    yy, xx = np.mgrid[-r_win:r_win + 1, -r_win:r_win + 1].astype(np.float32)
    g_w = np.exp(-(xx * xx + yy * yy) / (2.0 * (5.5 * sx) ** 2))

    votes = []
    shift_totals = {d: 0.0 for d in range(-m_sh, m_sh + 1)}
    try:
        for _sp, t_p, u_p, v_p in picks:
            f_c = int(round((t_p - v_sh) * v_fps))
            f0 = max(0, f_c - m_sh - 2)
            f1 = f_c + m_sh + 2
            cx4, cy4 = int(round(u_p * sx)), int(round(v_p * sy))
            x0, x1 = cx4 - r_win, cx4 + r_win + 1
            y0, y1 = cy4 - r_win, cy4 + r_win + 1
            if x0 < 0 or y0 < 0 or x1 > vw or y1 > vh:
                continue
            cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
            patches = {}
            for fk in range(f0, f1 + 1):
                ok, fr = cap.read()
                if not ok or fr is None:
                    break
                patches[fk] = fr[y0:y1, x0:x1]
            sc_map = {}
            for d in range(-m_sh, m_sh + 1):
                fk = f_c + d
                if (fk - 2) not in patches or fk not in patches or (fk + 2) not in patches:
                    continue
                im0, imc, im2 = patches[fk - 2], patches[fk], patches[fk + 2]
                d1 = cv2.absdiff(imc, im0).max(axis=2).astype(np.float32)
                d2 = cv2.absdiff(imc, im2).max(axis=2).astype(np.float32)
                mot = np.minimum(d1, d2)
                # Yellow/bright contrast boost
                b_c = imc[:, :, 0].astype(np.float32)
                g_c = imc[:, :, 1].astype(np.float32)
                r_c = imc[:, :, 2].astype(np.float32)
                yell = np.maximum(0.0, 0.5 * (g_c + r_c) - b_c)
                comb = np.where(mot >= 14.0, mot + 0.45 * yell, 0.0)
                sc_map[d] = float((comb * g_w).sum())
            if len(sc_map) < 2 * m_sh + 1:
                continue
            vals_sorted = sorted(sc_map.values())
            med_s = vals_sorted[len(vals_sorted) // 2]
            best_d = max(sc_map, key=lambda k: sc_map[k])
            if sc_map[best_d] >= max(80.0, 1.30 * max(1.0, med_s)):
                votes.append(best_d)
                for d, sv in sc_map.items():
                    shift_totals[d] += sv
    finally:
        cap.release()

    if len(votes) < 5:
        return 0.0, 0, len(votes)
    votes.sort()
    med_d = int(votes[len(votes) // 2])
    # Require clear consensus (>= 50% of votes within +-1 of median and beating d=0 by >= 12%)
    agree = sum(1 for v in votes if abs(v - med_d) <= 1)
    if med_d != 0 and agree >= max(4, int(math.ceil(0.50 * len(votes)))):
        if shift_totals[med_d] >= 1.12 * max(1.0, shift_totals[0]):
            return round(med_d / v_fps, 4), med_d, len(votes)
    return 0.0, 0, len(votes)


def refine_gaps_with_tracknet_raw(
    cam,
    continuous_arcs,
    raw_doc,
    time_offset_s=0.0,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    search_r_px=54.0,
    bt0=0.0,
    bfps=30.0,
):
    """Pass-2A Physics-Guided TrackNet Neural Tube Rescue (zero extra GPU time, pure stdlib).

    Scans cached `match/ball4k/<cid>_raw.json` (2-view or 4-view `v1..v4` strict + loose peaks) inside
    simulated gaps for real neural TrackNet detections within `+-search_r_px` of the bounded 3D physics
    path and outside padded player boxes (`pad_frac=0.16`). Requires `>= 2` STRICT peaks in each rescued
    chain (eliminating loose background shimmer like AH108 `c0 17.45/21.16`), `reproj_px <= 4.0`, and
    `travel_2d >= 35 px`. Returns `(new_arcs, new_flights)`. Pure stdlib.
    """
    if not isinstance(raw_doc, dict) or not continuous_arcs or cam is None:
        return [], []
    strict_lists = [
        (raw_doc.get('v1_s') or [], 18.0),
        (raw_doc.get('v2_s') or [], 22.0),
        (raw_doc.get('v3_s') or [], 26.0),
        (raw_doc.get('v4_s') or [], 26.0),
    ]
    loose_lists = [
        (raw_doc.get('v1_l') or [], 4.0),
        (raw_doc.get('v2_l') or [], 8.0),
        (raw_doc.get('v3_l') or [], 10.0),
        (raw_doc.get('v4_l') or [], 10.0),
    ]
    n_f = max((len(lst) for lst, _ in (strict_lists + loose_lists)), default=0)
    if n_f == 0:
        return [], []
    r_t0 = float(raw_doc.get('t0') or bt0) + float(time_offset_s)
    r_fps = max(1.0, float(raw_doc.get('fps') or bfps))

    sim_windows = [
        (float(a['t0']), float(a['t1']))
        for a in continuous_arcs
        if str(a.get('source') or '').startswith('sim_') and (float(a['t1']) - float(a['t0'])) >= 0.09
    ]
    if not sim_windows:
        return [], []
    sim_windows.sort(key=lambda w: w[0])
    spans = []
    for w0, w1 in sim_windows:
        if spans and w0 <= spans[-1][1] + 0.15:
            spans[-1] = (spans[-1][0], max(spans[-1][1], w1))
        else:
            spans.append((w0, w1))
    # Search inside ALL simulated gaps, but ONLY use `sim_confident` arcs + real-arc extrapolations
    # (NEVER `sim_blind`!) so long gaps rescue clean WASB/TrackNet peaks at their anchored edges.
    if not spans:
        return [], []

    real_arcs = [a for a in continuous_arcs if not str(a.get('source') or '').startswith('sim_')]
    conf_sim_arcs = [a for a in continuous_arcs if str(a.get('source') or '').startswith('sim_') and bool(a.get('sim_confident'))]

    def _pred_uvs(t_q):
        uvs = []
        for ac in conf_sim_arcs:
            if float(ac['t0']) - 1e-4 <= t_q <= float(ac['t1']) + 1e-4:
                ev = evaluate_arc(ac, t_q)
                pr = cam.project(ev['pos'])
                if pr is not None:
                    uvs.append((pr[0], pr[1], 1.0))
                break
        for a in real_arcs:
            dt_f = t_q - float(a['t1'])
            if 0.0 < dt_f <= 0.85:
                pf, _, _ = propagate_with_bounces(a['p1'], a['v1'], dt_f, drag_k=float(a.get('drag_k', DRAG_K)))
                if _in_court_bounds(pf, margin_xy=0.8, z_hi=MAX_SIM_LOB_Z_M):
                    pr = cam.project(pf)
                    if pr is not None:
                        uvs.append((pr[0], pr[1], 1.2))
            dt_b = float(a['t0']) - t_q
            if 0.0 < dt_b <= 0.75:
                pb, _ = propagate_state(a['p0'], a['v0'], -dt_b, drag_k=float(a.get('drag_k', DRAG_K)))
                if _in_court_bounds(pb, margin_xy=0.8, z_hi=MAX_SIM_LOB_Z_M):
                    pr = cam.project(pb)
                    if pr is not None:
                        uvs.append((pr[0], pr[1], 1.2))
        return uvs

    new_arcs = []
    new_flights = []
    min_pts_tn = 3 if r_fps <= 35.0 else 4
    is_wasb_ens = str(raw_doc.get('backend') or '').startswith('wasb_')
    for sp0, sp1 in spans:
        f_lo = max(0, int(math.floor((sp0 - r_t0) * r_fps)))
        f_hi = min(n_f - 1, int(math.ceil((sp1 - r_t0) * r_fps)))
        dets = []  # (t_q, u_c, v_c, tot_sc, is_strict, is_wasb_loose, is_wasb_any)
        for fi in range(f_lo, f_hi + 1):
            t_q = r_t0 + fi / r_fps
            if t_q < sp0 - 0.02 or t_q > sp1 + 0.02:
                continue
            preds = _pred_uvs(t_q)
            if not preds:
                continue
            frame_cands = []
            for s_idx, (src_list, bonus) in enumerate(strict_lists):
                if fi < len(src_list) and src_list[fi]:
                    for c in src_list[fi]:
                        if len(c) >= 3:
                            if is_wasb_ens and s_idx in (2, 3) and len(c) > 3 and float(c[3]) > (300.0 if float(c[1]) >= 575.0 else 165.0):
                                continue
                            w_any = bool(is_wasb_ens and s_idx in (0, 1))
                            frame_cands.append((float(c[0]), float(c[1]), float(c[2]) + bonus, True, False, w_any))
            for l_idx, (src_list, bonus) in enumerate(loose_lists):
                if fi < len(src_list) and src_list[fi]:
                    for c in src_list[fi]:
                        if len(c) >= 3:
                            if is_wasb_ens and l_idx in (2, 3) and len(c) > 3 and float(c[3]) > (300.0 if float(c[1]) >= 575.0 else 165.0):
                                continue
                            # In WASB ensemble raw docs, v1_l/v2_l (l_idx in 0,1) are WASB probability*100
                            w_loose_ok = bool(is_wasb_ens and l_idx in (0, 1) and float(c[2]) >= 24.0)
                            w_any = bool(is_wasb_ens and l_idx in (0, 1) and float(c[2]) >= 18.0)
                            frame_cands.append((float(c[0]), float(c[1]), float(c[2]) + bonus, False, w_loose_ok, w_any))
            if not frame_cands:
                continue
            best_c = None
            for u_c, v_c, sc_c, is_st, is_wl, is_wa in frame_cands:
                if not _point_in_court_2d(cam, u_c, v_c):
                    continue
                if track_frames and _point_in_player_box(u_c, v_c, t_q, track_frames, track_t0, track_fps, pad_frac=0.16):
                    continue
                best_d = min(math.hypot(u_c - pu, v_c - pv) for pu, pv, _ in preds)
                if best_d > float(search_r_px):
                    continue
                tot_sc = sc_c - 0.80 * best_d
                if best_c is None or tot_sc > best_c[0]:
                    best_c = (tot_sc, t_q, u_c, v_c, is_st, is_wl, is_wa)
            if best_c is not None:
                dets.append((best_c[1], best_c[2], best_c[3], best_c[0], best_c[4], best_c[5], best_c[6]))

        if len(dets) < min_pts_tn:
            continue
        runs = []
        run = [dets[0]]
        for di in dets[1:]:
            dt_d = di[0] - run[-1][0]
            dp_d = math.hypot(di[1] - run[-1][1], di[2] - run[-1][2])
            if 0.0 < dt_d <= 0.14 and dp_d <= 125.0 * max(1.0, dt_d * r_fps):
                run.append(di)
            else:
                if len(run) >= min_pts_tn:
                    runs.append(run)
                run = [di]
        if len(run) >= min_pts_tn:
            runs.append(run)

        for r_seq in runs:
            # Require >= 2 STRICT peaks OR >= 2 strong WASB loose peaks (>=0.24 prob) inside physics-anchored tube
            n_strict = sum(1 for item in r_seq if item[4])
            n_wasb_l = sum(1 for item in r_seq if item[5])
            n_wasb_any = sum(1 for item in r_seq if item[6])
            if n_strict < 2 and n_wasb_l < 2:
                continue
            # On WASB+TN ensembles, require >= 1 WASB detection in rescued gap chain (kills 0/0 TN-only AH114 c2 96.80)
            if is_wasb_ens and n_wasb_any < 1:
                continue
            obs_r = [(tr, ur, vr) for tr, ur, vr, _, _, _, _ in r_seq]
            us_r = [o[1] for o in obs_r]
            vs_r = [o[2] for o in obs_r]
            min_trv_r = 24.0 if n_wasb_l >= 2 else 35.0
            if math.hypot(max(us_r) - min(us_r), max(vs_r) - min(vs_r)) < min_trv_r:
                continue
            fitted = _fit_flight_recursive(
                cam, obs_r, min_pts=min_pts_tn,
                track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                source='guided_tracknet',
            )
            for arc in fitted:
                if float(arc['reproj_px']) > 4.0:
                    continue
                if _arc_body_overlap_frac(cam, arc, track_frames, track_t0, track_fps) > 0.25:
                    continue
                new_arcs.append(arc)
                pts_fl = [[int(round((tr - bt0) * bfps)), round(ur, 2), round(vr, 2), 6.0, 55.0] for tr, ur, vr in obs_r if float(arc['t0']) - 1e-3 <= tr <= float(arc['t1']) + 1e-3]
                if len(pts_fl) >= 3:
                    xs_f = [p[1] for p in pts_fl]
                    ys_f = [p[2] for p in pts_fl]
                    new_flights.append({
                        'pts': pts_fl,
                        'travel': round(math.hypot(max(xs_f) - min(xs_f), max(ys_f) - min(ys_f)), 1),
                        'body': 0.0,
                        'b3d_verified': bool(arc['b3d_verified']),
                        'b3d_guided_tracknet': True,
                        'reproj_px': arc['reproj_px'],
                        'speed_kmh': arc['speed_kmh'],
                    })
    return new_arcs, new_flights


def refine_gaps_with_4k_video(
    cam,
    continuous_arcs,
    video_path,
    bt0,
    bfps=60.0,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    search_r_px=42.0,
    video_shift=0.0,
):
    """Pass-2B Physics-Guided Native-4K Gap Refiner (Standing Order 12: unshrunk 4K pixels).

    Runs ONLY on short canopy-valid simulated gaps (`0.12 s <= dur <= 1.35 s`, `max_z_m <= 6.2`) so it
    never searches empty roof truss space, and enforces strict player-box exclusion (`pad_frac=0.18`,
    `body_overlap <= 0.25`, `reproj_px <= 3.5`, `travel_2d >= 35`) to eliminate arm/body false locks
    (AH107 `c5 179.92`). Requires cv2 + numpy; silently returns `([], [])` if video is missing.
    """
    if not video_path or not os.path.isfile(video_path) or not continuous_arcs or cam is None:
        return [], []
    sim_windows = [
        (float(a['t0']), float(a['t1']), a)
        for a in continuous_arcs
        if str(a.get('source') or '').startswith('sim_')
        and 0.12 <= (float(a['t1']) - float(a['t0'])) <= 1.35
        and float(a.get('max_z_m') or 0.0) <= MAX_SIM_LOB_Z_M
    ]
    if not sim_windows:
        return [], []
    try:
        import cv2
        import numpy as np
    except ImportError:
        return [], []

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return [], []
    v_fps = float(cap.get(cv2.CAP_PROP_FPS) or bfps)
    vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if vw < 1280 or vh < 720 or v_fps < 10.0:
        cap.release()
        return [], []
    sx, sy = vw / W0, vh / H0
    r4k = max(24, int(round(float(search_r_px) * sx)))

    # Merge nearby sim windows (within 0.20 s, capped to <= 1.6 s) so we seek once per tight gap span
    sim_windows.sort(key=lambda w: w[0])
    spans = []
    for w0, w1, _ in sim_windows:
        if spans and w0 <= spans[-1][1] + 0.20 and (max(spans[-1][1], w1) - spans[-1][0]) <= 1.60:
            spans[-1] = (spans[-1][0], max(spans[-1][1], w1))
        else:
            spans.append((w0, w1))

    new_arcs = []
    new_flights = []
    try:
        v_sh = float(video_shift)
        for sp0, sp1 in spans:
            pad_f = 2
            f_start = max(0, int(round((sp0 - v_sh) * v_fps)) - pad_f)
            f_end = max(f_start, int(round((sp1 - v_sh) * v_fps)) + pad_f)
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
            buf = []
            dets = []  # [(t_s, u1080, v1080, score)]
            for fi in range(f_start, f_end + 1):
                ok, fr = cap.read()
                if not ok or fr is None:
                    break
                buf.append((fi, fr))
                if len(buf) > 5:
                    buf.pop(0)
                if len(buf) < 5:
                    continue
                f_mid, im_mid = buf[2]
                t_mid = v_sh + f_mid / v_fps
                if t_mid < sp0 - 0.01 or t_mid > sp1 + 0.01:
                    continue
                ev = evaluate_3d(continuous_arcs, t_mid)
                if ev is None:
                    continue
                pr = cam.project(ev['pos'])
                if pr is None:
                    continue
                u_p, v_p = pr
                if not (40.0 <= u_p <= W0 - 40.0 and 35.0 <= v_p <= H0 - 35.0):
                    continue
                cx4, cy4 = int(round(u_p * sx)), int(round(v_p * sy))
                x0, x1 = max(0, cx4 - r4k), min(vw, cx4 + r4k)
                y0, y1 = max(0, cy4 - r4k), min(vh, cy4 + r4k)
                if x1 - x0 < 20 or y1 - y0 < 20:
                    continue
                roi_prev = buf[0][1][y0:y1, x0:x1]
                roi_cur = im_mid[y0:y1, x0:x1]
                roi_next = buf[4][1][y0:y1, x0:x1]
                d1 = cv2.absdiff(roi_cur, roi_prev).max(axis=2)
                d2 = cv2.absdiff(roi_cur, roi_next).max(axis=2)
                mot = np.minimum(d1, d2)
                mask = (mot >= 18).astype(np.uint8)
                n_lbl, _lbl, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
                best_cand = None
                for li in range(1, n_lbl):
                    area = int(stats[li, cv2.CC_STAT_AREA])
                    bw_c = int(stats[li, cv2.CC_STAT_WIDTH])
                    bh_c = int(stats[li, cv2.CC_STAT_HEIGHT])
                    if area < 6 or area > 520 or max(bw_c, bh_c) > 42:
                        continue
                    cu4 = x0 + float(cents[li, 0])
                    cv4 = y0 + float(cents[li, 1])
                    u_c, v_c = cu4 / sx, cv4 / sy
                    dist_pred = math.hypot(u_c - u_p, v_c - v_p)
                    if dist_pred > float(search_r_px):
                        continue
                    if not _point_in_court_2d(cam, u_c, v_c):
                        continue
                    if track_frames and _point_in_player_box(u_c, v_c, t_mid, track_frames, track_t0, track_fps, pad_frac=0.18):
                        continue
                    px_x, px_y = int(round(cents[li, 0])), int(round(cents[li, 1]))
                    px_x = max(0, min(roi_cur.shape[1] - 1, px_x))
                    px_y = max(0, min(roi_cur.shape[0] - 1, px_y))
                    b_v, g_v, r_v = [float(c) for c in roi_cur[px_y, px_x]]
                    yell = max(0.0, 0.5 * (g_v + r_v) - b_v)
                    peak_m = float(mot[px_y, px_x])
                    sc = peak_m + 0.70 * yell - 0.85 * dist_pred
                    if best_cand is None or sc > best_cand[0]:
                        best_cand = (sc, t_mid, u_c, v_c)
                if best_cand is not None:
                    dets.append((best_cand[1], best_cand[2], best_cand[3], best_cand[0]))

            if len(dets) >= MIN_ARC_PTS:
                run = [dets[0]]
                runs = []
                for d_i in dets[1:]:
                    dt_d = d_i[0] - run[-1][0]
                    dp_d = math.hypot(d_i[1] - run[-1][1], d_i[2] - run[-1][2])
                    if 0.0 < dt_d <= 0.085 and dp_d <= 85.0 * max(1.0, dt_d * v_fps):
                        run.append(d_i)
                    else:
                        if len(run) >= MIN_ARC_PTS:
                            runs.append(run)
                        run = [d_i]
                if len(run) >= MIN_ARC_PTS:
                    runs.append(run)
                for r_seq in runs:
                    obs_r = [(t_r, u_r, v_r) for t_r, u_r, v_r, _ in r_seq]
                    us_r = [o[1] for o in obs_r]
                    vs_r = [o[2] for o in obs_r]
                    if math.hypot(max(us_r) - min(us_r), max(vs_r) - min(vs_r)) < 35.0:
                        continue
                    for seg in _split_2d_kinks(obs_r):
                        if len(seg) < MIN_ARC_PTS:
                            continue
                        pid, anc_p = _nearest_player_anchor(cam, seg[0][0], seg[0][1], seg[0][2], track_frames, track_t0, track_fps)
                        arc = fit_ballistic_arc(cam, seg, anchor_p0=anc_p, anchor_weight=0.0 if len(seg) >= 10 else 0.8, max_reproj_px=3.5)
                        if arc is not None and float(arc['reproj_px']) <= 3.5:
                            if _arc_body_overlap_frac(cam, arc, track_frames, track_t0, track_fps) > 0.25:
                                continue
                            arc['hitter'] = pid
                            arc['source'] = 'guided_4k'
                            new_arcs.append(arc)
                            pts_fl = [[int(round((t_r - bt0) * bfps)), round(u_r, 2), round(v_r, 2), 6.0, 60.0] for t_r, u_r, v_r in seg]
                            xs_f = [p[1] for p in pts_fl]
                            ys_f = [p[2] for p in pts_fl]
                            new_flights.append({
                                'pts': pts_fl,
                                'travel': round(math.hypot(max(xs_f) - min(xs_f), max(ys_f) - min(ys_f)), 1),
                                'body': 0.0,
                                'b3d_verified': bool(arc['b3d_verified']),
                                'b3d_guided_4k': True,
                                'reproj_px': arc['reproj_px'],
                                'speed_kmh': arc['speed_kmh'],
                            })
    finally:
        cap.release()
    return new_arcs, new_flights


def _veto_static_suspect_arcs(cam, arcs, video_path, video_shift=0.0):
    """Fast single-pass native-4K 3-frame motion veto (`m = min(|I(t)-I(t-1/30)|, |I(t)-I(t+1/30)|)`) on suspect arcs.

    AH111 Diag 3 proved static no-ball locks (chairs behind far glass `c0 20.21`, net tape `c0 32.16`) have
    `m p95 = 1..2, max = 7..17`, whereas moving balls have `p95 >= 10, max >= 29`. Uses one chronological pass
    with `cap.grab()` skipping and 49x49 patch-only grayscale conversion (~50x faster than random 4K seeks).
    Returns `(kept_arcs, vetoed_spans)`. No-op without cv2/video.
    """
    if not arcs or not video_path or not os.path.isfile(str(video_path)):
        return arcs, []
    try:
        import cv2
        import numpy as np
    except Exception:
        return arcs, []

    suspect_idxs = []
    for idx, a in enumerate(arcs):
        y_avg = 0.5 * (float(a['p0'][1]) + float(a['p1'][1]))
        is_susp = (
            y_avg >= 14.0
            or abs(y_avg - NET_Y) < 2.0
            or float(a.get('reproj_px') or 0.0) > 4.5
            or int(a.get('n_obs') or 0) <= 6
            or str(a.get('init_src') or '') == 'anchored_2d'
        )
        if is_susp:
            suspect_idxs.append(idx)
    if not suspect_idxs:
        return arcs, []

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return arcs, []
    vetoed = set()
    vetoed_spans = []
    try:
        v_fps = float(cap.get(cv2.CAP_PROP_FPS) or 60.0)
        vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 3840)
        vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 2160)
        sx = float(vw) / W0
        sy = float(vh) / H0
        step_f = max(1, int(round(v_fps / 30.0)))
        patch_r = max(12, int(round(12.0 * sx)))  # +-24 px in 4K

        # Build all 3-frame patch requests up front so we decode in ONE chronological pass!
        checks = []  # (arc_idx, [gp, gc, gn])
        frame_reqs = {}  # f_idx -> list of (chk_id, slot, x0, y0, x1, y1)
        for idx in suspect_idxs:
            a = arcs[idx]
            obs_uv = a.get('obs_uv') or []
            samples = []
            if len(obs_uv) >= 3:
                pick_ids = [0, len(obs_uv) // 2, len(obs_uv) - 1]
                for pi in pick_ids:
                    samples.append((float(obs_uv[pi][0]), float(obs_uv[pi][1]), float(obs_uv[pi][2])))
            else:
                t0_a, t1_a = float(a['t0']), float(a['t1'])
                for frac in (0.25, 0.50, 0.75):
                    ts = t0_a + frac * (t1_a - t0_a)
                    uv = evaluate_arc_2d(cam, a, ts)
                    if uv is not None:
                        samples.append((ts, float(uv[0]), float(uv[1])))
            for ts, u_s, v_s in samples:
                fi = int(round((ts - float(video_shift)) * v_fps))
                if fi - step_f < 0:
                    continue
                cx = int(round(u_s * sx))
                cy = int(round(v_s * sy))
                x0 = max(0, cx - patch_r)
                x1 = min(vw, cx + patch_r + 1)
                y0 = max(0, cy - patch_r)
                y1 = min(vh, cy + patch_r + 1)
                if x1 - x0 < 8 or y1 - y0 < 8:
                    continue
                cid_chk = len(checks)
                checks.append([idx, [None, None, None]])
                for slot, fk in enumerate((fi - step_f, fi, fi + step_f)):
                    frame_reqs.setdefault(fk, []).append((cid_chk, slot, x0, y0, x1, y1))

        cur_f = -1
        for target_f in sorted(frame_reqs.keys()):
            if cur_f < 0 or target_f < cur_f or (target_f - cur_f) > 28:
                cap.set(cv2.CAP_PROP_POS_FRAMES, target_f)
                cur_f = target_f
            while cur_f < target_f:
                if not cap.grab():
                    break
                cur_f += 1
            if cur_f != target_f:
                continue
            ok, bgr = cap.read()
            cur_f += 1
            if not ok or bgr is None:
                continue
            for cid_chk, slot, x0, y0, x1, y1 in frame_reqs[target_f]:
                checks[cid_chk][1][slot] = cv2.cvtColor(bgr[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)

        arc_stats = {}  # arc_idx -> [checked, best_p95, best_max]
        for arc_idx, triplet in checks:
            gp, gc, gn = triplet
            if gp is None or gc is None or gn is None:
                continue
            if gp.shape != gc.shape or gn.shape != gc.shape:
                continue
            d1 = cv2.absdiff(gc, gp)
            d2 = cv2.absdiff(gc, gn)
            m = np.minimum(d1, d2)
            p95 = float(np.percentile(m, 95))
            mm = float(m.max())
            st = arc_stats.get(arc_idx)
            if st is None:
                arc_stats[arc_idx] = [1, p95, mm]
            else:
                st[0] += 1
                if p95 > st[1]:
                    st[1] = p95
                if mm > st[2]:
                    st[2] = mm

        for arc_idx, (checked, best_p95, best_max) in arc_stats.items():
            if checked >= 2 and best_p95 < 7.0 and best_max < 24.0:
                vetoed.add(arc_idx)
                a = arcs[arc_idx]
                vetoed_spans.append((float(a['t0']), float(a['t1'])))
    finally:
        cap.release()
    if not vetoed:
        return arcs, []
    return [a for i, a in enumerate(arcs) if i not in vetoed], vetoed_spans


def solve_clip_3d(
    cam,
    flights,
    bt0,
    bfps=60.0,
    track_frames=None,
    track_t0=0.0,
    track_fps=30.0,
    clip_len_s=None,
    play_t0=None,
    play_t1=None,
    extend_tail_to=None,
    video_path=None,
    video_shift=0.0,
    tracknet_raw=None,
    use_classical_4k_refiner=False,
    hits_s=None,
):
    """Reconstruct continuous 3D ballistic trajectories for one clip from 2D flights (`ball4k`).

    v6 pipeline (AH112 surgical fixes):
      0. Calibrate exact per-clip `ball4k` time offset (`+-3` 60fps frames) on native 4K video.
      1. Chronological flight sorting + sequential 3D depth anchoring + recursive bounce/hit splitting +
         court-constrained LM 3D fitting with `obs_uv` spin-lock preservation + body-safe `anchored_2d`
         recovery (`res_2d<=3.0`, `rms<=9.0`, `med<=6.5`) + anchored 3-frame 30fps recovery.
      2. Fast single-pass native-4K 3-frame motion veto on suspect arcs (`m p95 < 7 & max < 24`),
         preserving serve launch `flights_out`.
      3. Pass 1 Global Single-Ball 3D DP + residual-verified LM depth re-anchoring (`median <= 5.5 px`) +
         canopy-bounded exact-seam simulation (`sim_metrics` evaluated strictly on `[play_t0 .. play_t1]`).
      4. Pass 2A (up to 2 rounds): TrackNet/WASB Raw Neural Tube Rescue at anchored edges of ALL gaps
         (never querying `sim_blind`) without polluting `flights_out`.
    Pure stdlib (4K time calibration & static motion veto activate only when `video_path` exists and cv2 is installed).
    """
    bfps = float(bfps)
    bt0 = float(bt0)
    time_off_s, time_off_f, time_off_n = 0.0, 0, 0
    if video_path and flights:
        time_off_s, time_off_f, time_off_n = estimate_ball_time_offset(
            flights, bt0=bt0, bfps=bfps, video_path=video_path, video_shift=video_shift,
            track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
        )
        bt0 = bt0 + time_off_s

    min_pts = MIN_ARC_PTS_30FPS if bfps <= 35.0 else MIN_ARC_PTS
    raw_arcs = []
    flights_out = []
    obs_frames = set()
    all_frames_3d = set()
    shots = []

    ordered_flights = sorted(
        (flights or []),
        key=lambda f: float((f.get('pts') or [[1e9]])[0][0]),
    )
    prev_arc = None
    for fl in ordered_flights:
        pts = fl.get('pts') or []
        if track_frames and _flight_stuck_in_body(pts, bt0, bfps, track_frames, track_t0, track_fps):
            continue
        obs = []
        for p in pts:
            fi = float(p[0])
            t_s = bt0 + fi / bfps
            u = float(p[1])
            v = float(p[2])
            obs.append((t_s, u, v))
            obs_frames.add(int(round(fi)))
            all_frames_3d.add(int(round(fi)))
        if len(pts) < min_pts:
            # At 30 fps, allow a clean anchored 3-frame flight (`0.067s`) with >=26 px travel and <=3.0 px RMS
            if bfps <= 35.0 and len(obs) == 3 and prev_arc is not None:
                dt_s3 = float(obs[0][0]) - float(prev_arc['t1'])
                uv_p3 = cam.project(prev_arc['p1'])
                trv_3 = math.hypot(max(o[1] for o in obs) - min(o[1] for o in obs), max(o[2] for o in obs) - min(o[2] for o in obs))
                if -0.10 <= dt_s3 <= 0.45 and uv_p3 is not None and trv_3 >= 26.0 and math.hypot(obs[0][1] - uv_p3[0], obs[0][2] - uv_p3[1]) <= 220.0:
                    a3 = fit_ballistic_arc(cam, obs, anchor_p0=list(prev_arc['p1']), anchor_weight=0.8, min_pts=3, max_reproj_px=3.0, allow_outlier_trim=False)
                    if a3 is not None and (not track_frames or _arc_body_overlap_frac(cam, a3, track_frames, track_t0, track_fps) < 0.30):
                        a3['source'] = 'observed'
                        raw_arcs.append(a3)
                        prev_arc = a3
            flights_out.append(dict(fl, b3d_verified=False))
            continue

        sub_segs = _split_2d_kinks(obs, min_len=min_pts)
        fl_verified = False
        fl_rms = None
        fl_speed = None
        for seg in sub_segs:
            seq_anchor = None
            if prev_arc is not None and seg:
                dt_seq = float(seg[0][0]) - float(prev_arc['t1'])
                if -0.10 <= dt_seq <= 0.45:
                    uv_prev = cam.project(prev_arc['p1'])
                    if uv_prev is not None and math.hypot(float(seg[0][1]) - uv_prev[0], float(seg[0][2]) - uv_prev[1]) <= 240.0:
                        seq_anchor = list(prev_arc['p1'])
            fitted_arcs = _fit_flight_recursive(
                cam, seg, min_pts=min_pts,
                track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                source='observed',
                seq_anchor_p0=seq_anchor,
            )
            for arc in fitted_arcs:
                raw_arcs.append(arc)
                prev_arc = arc
                if arc['b3d_verified']:
                    fl_verified = True
                fl_rms = arc['reproj_px'] if fl_rms is None else min(fl_rms, arc['reproj_px'])
                fl_speed = arc['speed_kmh'] if fl_speed is None else max(fl_speed, arc['speed_kmh'])
                pid = arc.get('hitter')
                nc_m = arc.get('net_clear_m')
                if (
                    arc['b3d_verified']
                    and arc['reproj_px'] <= 3.0
                    and arc['n_obs'] >= 10
                    and 25.0 <= arc['speed_kmh'] <= 165.0
                    and (nc_m is None or float(nc_m) >= -0.05)
                    and isinstance(pid, int) and pid >= 0
                ):
                    shots.append({
                        't0': arc['t0'],
                        't1': arc['t1'],
                        'hitter': pid,
                        'speed_kmh': arc['speed_kmh'],
                        'max_z_m': arc['max_z_m'],
                        'net_clear_m': arc['net_clear_m'],
                        'reproj_px': arc['reproj_px'],
                        'n_obs': arc['n_obs'],
                    })

        fl_copy = dict(fl)
        fl_copy['b3d_verified'] = bool(fl_verified)
        if fl_rms is not None:
            fl_copy['reproj_px'] = fl_rms
        if fl_speed is not None:
            fl_copy['speed_kmh'] = fl_speed
        flights_out.append(fl_copy)

    # Native-4K 3-frame motion veto on static suspect arcs (chairs/lamp/net-tape false locks!)
    raw_arcs, vetoed_spans = _veto_static_suspect_arcs(cam, raw_arcs, video_path, video_shift=video_shift)
    if vetoed_spans:
        clean_fl = []
        for fl_o in flights_out:
            pts_o = fl_o.get('pts') or []
            if not pts_o:
                continue
            tf0 = bt0 + float(pts_o[0][0]) / bfps
            tf1 = bt0 + float(pts_o[-1][0]) / bfps
            # Never prune serve-window flights from `flights_out` (protects tall pan serve framing)
            near_serve = (play_t0 is not None and tf0 <= float(play_t0) + 1.5 and tf1 >= float(play_t0) - 0.5)
            is_vetoed = (not near_serve) and any(tf0 >= vs0 - 0.05 and tf1 <= vs1 + 0.05 for vs0, vs1 in vetoed_spans)
            if not is_vetoed:
                clean_fl.append(fl_o)
        flights_out = clean_fl

    # Pass 1: Global Single-Ball 3D DP + Residual-Verified Depth Re-Anchor + Canopy-Bounded Exact-Seam Simulation
    selected_arcs = select_single_ball_arcs(
        cam, raw_arcs, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
        play_t0=play_t0, play_t1=play_t1,
    )
    continuous_arcs, sim_events, sim_metrics = simulate_rally_3d(
        cam, selected_arcs, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
        play_t0=play_t0, play_t1=play_t1, extend_tail_to=extend_tail_to, fps=max(60.0, bfps),
        hits_s=hits_s,
    )

    # Pass 2A (up to 2 rounds): Physics-Guided TrackNet/WASB Raw Neural Tube Rescue (never pollutes `flights_out`!)
    guided_tn_arcs = []
    if tracknet_raw and continuous_arcs:
        for _tn_round in range(2):
            r_arcs, r_fl = refine_gaps_with_tracknet_raw(
                cam, continuous_arcs, tracknet_raw, time_offset_s=time_off_s,
                track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                bt0=bt0, bfps=bfps,
            )
            if r_arcs and video_path:
                r_arcs, _ = _veto_static_suspect_arcs(cam, r_arcs, video_path, video_shift=video_shift)
            if not r_arcs:
                break
            guided_tn_arcs.extend(r_arcs)
            raw_arcs.extend(r_arcs)
            for gf in r_fl:
                for pt_g in gf['pts']:
                    all_frames_3d.add(int(pt_g[0]))
            selected_arcs = select_single_ball_arcs(
                cam, raw_arcs, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                play_t0=play_t0, play_t1=play_t1,
            )
            continuous_arcs, sim_events, sim_metrics = simulate_rally_3d(
                cam, selected_arcs, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                play_t0=play_t0, play_t1=play_t1, extend_tail_to=extend_tail_to, fps=max(60.0, bfps),
                hits_s=hits_s,
            )

    # Pass 2B: Classical Native-4K Gap Refiner (opt-in only; disabled by default after AH108 audit)
    guided_arcs = []
    if use_classical_4k_refiner and video_path and continuous_arcs:
        guided_arcs, guided_fl = refine_gaps_with_4k_video(
            cam, continuous_arcs, video_path, bt0=bt0, bfps=bfps,
            track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
            video_shift=video_shift,
        )
        if guided_arcs:
            raw_arcs.extend(guided_arcs)
            for gf in guided_fl:
                for pt_g in gf['pts']:
                    all_frames_3d.add(int(pt_g[0]))
            selected_arcs = select_single_ball_arcs(
                cam, raw_arcs, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                play_t0=play_t0, play_t1=play_t1,
            )
            continuous_arcs, sim_events, sim_metrics = simulate_rally_3d(
                cam, selected_arcs, track_frames=track_frames, track_t0=track_t0, track_fps=track_fps,
                play_t0=play_t0, play_t1=play_t1, fps=max(60.0, bfps),
                hits_s=hits_s,
            )

    sim_metrics['time_offset_s'] = round(time_off_s, 4)
    sim_metrics['time_offset_frames'] = int(time_off_f)
    sim_metrics['time_offset_samples'] = int(time_off_n)

    stitched_arcs, bridges, events = stitch_arcs(cam, selected_arcs if selected_arcs else raw_arcs, max_gap_s=2.00, fps=bfps)
    ext_bridges = _extrapolate_arc_edges(cam, stitched_arcs, fps=bfps, fwd_max_s=0.90, bwd_max_s=0.55)
    emitted_bridges = 0
    for br in (bridges + ext_bridges):
        bpts = []
        for tk, u, v, zm in br['pts']:
            fi = int(round((tk - bt0) * bfps))
            if fi in all_frames_3d:
                continue
            if track_frames and _point_in_player_box(u, v, tk, track_frames, track_t0, track_fps):
                continue
            bpts.append([fi, u, v, 4.0, 40.0])
        if len(bpts) >= 4:
            xs_b = [p[1] for p in bpts]
            ys_b = [p[2] for p in bpts]
            trv_b = math.hypot(max(xs_b) - min(xs_b), max(ys_b) - min(ys_b))
            if trv_b >= 24.0:
                for p in bpts:
                    all_frames_3d.add(int(p[0]))
                flights_out.append({
                    'pts': bpts,
                    'travel': round(trv_b, 1),
                    'body': 0.0,
                    'b3d_verified': bool(br.get('b3d_verified', False)),
                    'b3d_bridge': True,
                    'kind': br.get('kind', 'physics_bridge'),
                })
                emitted_bridges += 1

    if play_t0 is not None and play_t1 is not None and float(play_t1) > float(play_t0) + 0.5:
        f_lo = int(round((float(play_t0) - bt0) * bfps))
        f_hi = int(round((float(play_t1) - bt0) * bfps))
        total_frames = max(1, f_hi - f_lo + 1)
        obs_cnt = sum(1 for fi in obs_frames if f_lo <= fi <= f_hi)
        all_cnt = sum(1 for fi in all_frames_3d if f_lo <= fi <= f_hi)
    else:
        total_frames = int(round(float(clip_len_s) * bfps)) if clip_len_s and clip_len_s > 0 else (
            (max(all_frames_3d) - min(all_frames_3d) + 1) if all_frames_3d else 1
        )
        total_frames = max(1, total_frames)
        obs_cnt = len(obs_frames)
        all_cnt = len(all_frames_3d)
    reprojs = [float(a['reproj_px']) for a in raw_arcs if a.get('reproj_px') is not None]
    return {
        'sim_version': SIM_VERSION,
        'bt0': round(bt0, 4),
        'bfps': round(bfps, 3),
        'arcs': stitched_arcs,
        'continuous_arcs': continuous_arcs,
        'events': events,
        'sim_events': sim_events,
        'shots': shots,
        'flights_out': flights_out,
        'sim_metrics': sim_metrics,
        'metrics': {
            'coverage_2d': round(min(1.0, obs_cnt / total_frames), 4),
            'coverage_3d': round(min(1.0, all_cnt / total_frames), 4),
            'arcs_fitted': len(raw_arcs),
            'arcs_selected': len(selected_arcs),
            'arcs_guided_tracknet': len(guided_tn_arcs),
            'arcs_guided_4k': len(guided_arcs),
            'arcs_verified': sum(1 for a in raw_arcs if a['b3d_verified']),
            'bridges': emitted_bridges,
            'events': len(events),
            'shots_verified': len(shots),
            'mean_reproj_px': round(sum(reprojs) / len(reprojs), 3) if reprojs else None,
            'reproj_med': sim_metrics.get('reproj_med'),
            'continuity_pct': sim_metrics['continuity_pct'],
            'obs_pct': sim_metrics['obs_pct'],
            'guided_tracknet_pct': sim_metrics['guided_tracknet_pct'],
            'guided_4k_pct': sim_metrics['guided_4k_pct'],
            'real_pct': sim_metrics['real_pct'],
            'sim_pct': sim_metrics['sim_pct'],
            'sim_tight_pct': sim_metrics.get('sim_tight_pct', 0.0),
            'sim_blind_pct': sim_metrics.get('sim_blind_pct', 0.0),
            'confident_pct': sim_metrics.get('confident_pct', sim_metrics['real_pct']),
            'max_sim_gap_s': sim_metrics['max_sim_gap_s'],
            'max_step_px': sim_metrics['max_step_px'],
            'max_seam_m': sim_metrics['max_seam_m'],
            'max_sim_z_m': sim_metrics['max_sim_z_m'],
            'time_offset_frames': sim_metrics['time_offset_frames'],
            'time_offset_s': sim_metrics['time_offset_s'],
        },
    }


# ---------------------------------------------------------------------------
# Replay Broadcast Comet Trail Helper (Approach B — v9 slow-mo ONLY)
# ---------------------------------------------------------------------------

def verified_replay_trail_points(flights, t_s, bt0, bfps=60.0, tail_s=0.18, max_pts=10):
    """Return trailing `[(age_frac, u1080, v1080), ...]` for 3D-verified flights at time `t_s`.

    Strictly returns `[]` unless a flight has `b3d_verified=True` and active observations within
    `[t_s - tail_s, t_s]` (zero synthetic trail on unverified or bridged guesses!). Pure stdlib.
    """
    bfps = float(bfps)
    t_lo = float(t_s) - float(tail_s)
    t_hi = float(t_s) + 0.5 / max(1.0, bfps)
    best_pts = []
    for fl in (flights or []):
        if not fl.get('b3d_verified') or fl.get('b3d_bridge'):
            continue
        pts = fl.get('pts') or []
        seg = []
        for p in pts:
            tp = float(bt0) + float(p[0]) / bfps
            if t_lo <= tp <= t_hi:
                age = max(0.0, min(1.0, (float(t_s) - tp) / max(1e-4, float(tail_s))))
                seg.append((tp, age, float(p[1]), float(p[2])))
        if len(seg) >= 2 and (t_s - seg[-1][0]) <= (2.5 / max(1.0, bfps)):
            seg.sort(key=lambda r: r[0])
            if len(seg) > max_pts:
                seg = seg[-max_pts:]
            if len(seg) > len(best_pts):
                best_pts = [(age, u, v) for _, age, u, v in seg]
    return best_pts


def draw_replay_trail(frame_bgr, trail_xy, scale=1.0):
    """Composite a subtle tapered translucent warm-lime broadcast comet trail on a BGR replay frame.

    `trail_xy`: ordered oldest -> newest `[(age_frac, x_px, y_px), ...]` in `frame_bgr` pixels.
    Only called on 3D-verified winning slow-mo replays (`REPLAY_TRAIL=1`). Requires cv2 + numpy.
    """
    if not trail_xy or len(trail_xy) < 2:
        return frame_bgr
    import cv2
    import numpy as np

    h, w = frame_bgr.shape[:2]
    overlay = frame_bgr.copy()
    # Warm broadcast lime-gold in BGR (never harsh neon, legible over dark turf and bright sky)
    core_bgr = (65, 245, 225)
    glow_bgr = (30, 195, 240)
    n = len(trail_xy)
    for i in range(n - 1):
        a0, x0, y0 = trail_xy[i]
        a1, x1, y1 = trail_xy[i + 1]
        if not (0 <= x0 < w and 0 <= y0 < h and 0 <= x1 < w and 0 <= y1 < h):
            continue
        fresh = max(0.0, 1.0 - 0.5 * (a0 + a1))
        thick = max(1, int(round((1.5 + 3.0 * fresh) * scale)))
        cv2.line(overlay, (int(round(x0)), int(round(y0))), (int(round(x1)), int(round(y1))), glow_bgr, thick + max(1, int(round(2 * scale))), cv2.LINE_AA)
        cv2.line(overlay, (int(round(x0)), int(round(y0))), (int(round(x1)), int(round(y1))), core_bgr, thick, cv2.LINE_AA)
    # Soft tip highlight right behind current ball
    _, lx, ly = trail_xy[-1]
    if 0 <= lx < w and 0 <= ly < h:
        r_tip = max(2, int(round(4.0 * scale)))
        cv2.circle(overlay, (int(round(lx)), int(round(ly))), r_tip, core_bgr, -1, cv2.LINE_AA)
    return cv2.addWeighted(overlay, 0.52, frame_bgr, 0.48, 0.0)


# ---------------------------------------------------------------------------
# Pipeline Runner (`ensure_ball3d_for_points`)
# ---------------------------------------------------------------------------

def _expand_track_frames(tr_doc):
    """Expand a `tracks/cN.json` doc (`players: {pid: {f, box, head}}`) into per-frame `{pid: box}` list.

    Matches `closeup.track_at` (interpolates across <= 30-frame gaps; tolerates <= 6-frame ends).
    Also passes through synthetic docs that already carry `frames: [...]`. Pure stdlib.
    """
    if not isinstance(tr_doc, dict):
        return []
    if isinstance(tr_doc.get('frames'), list):
        return tr_doc['frames']
    players = tr_doc.get('players') or {}
    unlabelled = tr_doc.get('unlabelled') or []
    if not players and not unlabelled:
        return []
    max_f = 0
    parsed = {}
    for k, p in (players.items() if isinstance(players, dict) else []):
        if not isinstance(p, dict):
            continue
        fs = p.get('f') or []
        boxes = p.get('box') or []
        if not fs or len(fs) != len(boxes):
            continue
        pid = int(k) if str(k).lstrip('-').isdigit() else k
        parsed[pid] = (list(map(int, fs)), boxes)
        if fs[-1] > max_f:
            max_f = int(fs[-1])
    for idx_u, p in enumerate(unlabelled if isinstance(unlabelled, list) else []):
        if not isinstance(p, dict):
            continue
        fs = p.get('f') or []
        boxes = p.get('box') or []
        if not fs or len(fs) != len(boxes):
            continue
        pid = int(p.get('id', -1 - idx_u))
        parsed[pid] = (list(map(int, fs)), boxes)
        if fs[-1] > max_f:
            max_f = int(fs[-1])
    if not parsed:
        return []
    n_frames = max_f + 1
    out = [{} for _ in range(n_frames)]
    for pid, (fs, boxes) in parsed.items():
        # Fill exact frames + <= 6-frame ends + <= 30-frame interpolated interior gaps
        f0 = max(0, fs[0] - 6)
        for q in range(f0, fs[0]):
            out[q][pid] = list(boxes[0])
        for idx in range(len(fs)):
            fi = fs[idx]
            if 0 <= fi < n_frames:
                out[fi][pid] = list(boxes[idx])
            if idx + 1 < len(fs):
                a, b = fs[idx], fs[idx + 1]
                if 1 < b - a <= 30:
                    ba, bb = boxes[idx], boxes[idx + 1]
                    for q in range(a + 1, b):
                        w = (q - a) / float(b - a)
                        out[q][pid] = [(1.0 - w) * float(ba[c]) + w * float(bb[c]) for c in range(min(len(ba), len(bb)))]
        f_end = min(n_frames - 1, fs[-1] + 6)
        for q in range(fs[-1] + 1, f_end + 1):
            out[q][pid] = list(boxes[-1])
    return out


def _write_summary(out_dir, summary):
    os.makedirs(out_dir, exist_ok=True)
    sum_path = os.path.join(out_dir, 'summary.json')
    tmp_s = sum_path + '.tmp'
    with open(tmp_s, 'w') as fh:
        json.dump(summary, fh, indent=2)
    os.replace(tmp_s, sum_path)
    return summary


def _drop_clip(out_dir, cid):
    """Remove the 3D ball of a clip that an earlier run made: it stands on a camera that is not accepted now."""
    for ext in ('.json', '.npz'):
        if os.path.isfile(os.path.join(out_dir, cid + ext)):
            os.remove(os.path.join(out_dir, cid + ext))


def ensure_ball3d_for_points(work_dir, pts_doc, force=False, need_exact=True):
    """Run 3D physics trajectory solving on every selected reel clip and write `match/ball3d/`.

    Reads `court.json`, `match/ball4k/cN.npz` (falling back to `match/ball/cN.npz`), and
    `match/tracks/cN.json`. Writes `match/ball3d/cN.json`, `match/ball3d/cN.npz`, and
    `match/ball3d/summary.json`. Returns summary dict.

    The court is read by `court_file`: a coarse court gives no 3D ball (`need_exact`; heights and speeds stand on
    the camera), and a court with a drift track gives each clip the camera of its own film time
    (`court_file.film_clock`: the points count in clip time). A clip where the court has no camera (the phone moved)
    is left out, with the reason in `no_camera`. The files of an earlier run go with it: render.py draws what it finds.
    """
    import court_file
    import numpy as np
    import tallfollow as tf

    match_dir = os.path.join(work_dir, 'match')
    court_doc = None
    for cf in (os.path.join(match_dir, 'court.json'), os.path.join(work_dir, 'court.json')):
        if os.path.isfile(cf):
            court_doc = court_file.load_court(cf)
            break
    out_dir = os.path.join(match_dir, 'ball3d')
    cam, cam_src, cam_rms = camera_from_court_json(court_doc)
    if cam is None:
        return {'ok': False, 'reason': 'no_calibrated_court', 'clips': {}}
    try:
        court_file.need(court_doc, need_exact)
    except court_file.CoarseCourt as exc:
        print(f'ball_3d: no 3D ball: {exc}', file=sys.stderr, flush=True)
        no = {'ok': False, 'reason': 'coarse_court', 'detail': str(exc), 'clips': {}}
        # what an earlier run made stands on a camera that is not accepted now: no speed and no drawn ball from it
        for name in (os.listdir(out_dir) if os.path.isdir(out_dir) else []):
            if re.fullmatch(r'c\d+\.(json|npz)', name):
                _drop_clip(out_dir, os.path.splitext(name)[0])
        return _write_summary(out_dir, no) if os.path.isfile(os.path.join(out_dir, 'summary.json')) else no
    drift, no_camera = bool(court_doc.get('drift')), {}
    film_t = court_file.film_clock(match_dir)

    os.makedirs(out_dir, exist_ok=True)
    clips_rep = {}
    all_shots = []

    # Match reel_qa / local_finish tail adjustments (AH117 c2 105.33 -> 106.07 fix) using fresh ball4k (never stale ball3d!)
    import copy
    pts_eff = copy.deepcopy(pts_doc) if isinstance(pts_doc, dict) else {}
    try:
        here_dir = os.path.dirname(os.path.abspath(__file__))
        if here_dir not in sys.path:
            sys.path.insert(0, here_dir)
        import score_bridge
        mt_p = os.path.join(match_dir, 'match-1.json')
        if not os.path.isfile(mt_p):
            mt_p = os.path.join(match_dir, 'match.json')
        mt_d = json.load(open(mt_p)) if os.path.isfile(mt_p) else {}
        team_of = {int(k): int(v) for k, v in (mt_d.get('team') or {}).items()}
        st_p = os.path.join(match_dir, 'stretches.json')
        stretches = (json.load(open(st_p)).get('stretches') or []) if os.path.isfile(st_p) else []
        score_bridge.trim_dead_tail_from_ball_and_tracks(pts_eff, match_dir, team_of=team_of, prefer_ball3d=False)
        score_bridge.extend_active_tail_from_ball(pts_eff, match_dir, stretches=stretches, prefer_ball3d=False)
    except Exception as _tail_exc:
        print(f"ball_3d tail-sync warning: {_tail_exc}", flush=True)

    for p in (pts_eff.get('points') or []):
        if not isinstance(p, dict) or 'id' not in p or p.get('serve_t') is None:
            continue
        cid = str(p['id'])
        out_json = os.path.join(out_dir, f'{cid}.json')
        out_npz = os.path.join(out_dir, f'{cid}.npz')
        if drift:   # the camera of this clip's own film time
            t_a = float(p['serve_t'])
            t_b = max(t_a, *(float(p[k]) for k in ('last_t', 'dead_t', 'end') if p.get(k) is not None))
            try:
                cam = camera_from_court_json({'camera': court_file.camera_at(court_doc, film_t(cid, t_a), film_t(cid, t_b))})[0]
            except court_file.NoCamera as exc:
                no_camera[cid] = str(exc)
                _drop_clip(out_dir, cid)
                print(f'ball_3d: {cid}: {exc}', file=sys.stderr, flush=True)
                continue
        if not force and os.path.isfile(out_json) and os.path.isfile(out_npz):
            try:
                cached = json.load(open(out_json))
                if drift and cached.get('camera') != cam.to_dict():
                    raise ValueError('solved with another camera')
                if int(cached.get('sim_version') or 0) >= SIM_VERSION and isinstance(cached.get('continuous_arcs'), list):
                    clips_rep[cid] = cached.get('metrics') or {}
                    all_shots.extend(cached.get('shots') or [])
                    continue
            except Exception:
                pass

        # Prefer 4K 60 fps ball file over 1080p
        b_path = os.path.join(match_dir, 'ball4k', f'{cid}.npz')
        if not os.path.isfile(b_path):
            b_path = os.path.join(match_dir, 'ball', f'{cid}.npz')
        fl, bt0, bfps = tf.flights_of(b_path)
        tr_path = os.path.join(match_dir, 'tracks', f'{cid}.json')
        tr_frames, tr_t0, tr_fps = None, 0.0, 30.0
        if os.path.isfile(tr_path):
            tr = json.load(open(tr_path))
            tr_frames = _expand_track_frames(tr)
            tr_t0 = float(tr.get('t0') or 0.0)
            tr_fps = float(tr.get('fps') or (30000.0 / 1001.0))
            if fl and tr_frames:
                fl = tf.filter_body_flights(fl, tr_frames, tr_t0, bt0, fps=tr_fps, bfps=bfps)

        clip_len = max(1.0, float(p.get('end') or (float(p['serve_t']) + 8.0)) - float(p.get('start_t') or float(p['serve_t'])))
        play_t0 = float(p['serve_t'])
        play_t1_raw = p.get('dead_t') if p.get('dead_t') is not None else p.get('last_t')
        play_t1 = float(play_t1_raw) if (play_t1_raw is not None and float(play_t1_raw) > play_t0 + 0.5) else None
        clip_end_t = float(p.get('end')) if p.get('end') is not None else None
        play_t1_sim = play_t1
        if play_t1 is not None:
            play_t1_sim = max(play_t1 + 3.0, clip_end_t if clip_end_t is not None else play_t1 + 3.0)
        vid_path, vid_shift = None, 0.0
        try:
            import ball_4k
            h_src = ball_4k.resolve_hires_source(work_dir, play_t0, play_t1_sim or (play_t0 + clip_len))
            if h_src and h_src.get('hires') and h_src.get('file') and os.path.isfile(h_src['file']):
                vid_path = h_src['file']
                vid_shift = float(h_src.get('shift') or 0.0)
        except Exception:
            pass
        raw_tn_doc = None
        raw_tn_path = os.path.join(match_dir, 'ball4k', f'{cid}_raw.json')
        if os.path.isfile(raw_tn_path):
            try:
                raw_tn_doc = json.load(open(raw_tn_path))
            except Exception:
                raw_tn_doc = None
        hits_clip = [float(h) for h in (p.get('hits') or []) if isinstance(h, (int, float))]
        res = solve_clip_3d(
            cam,
            fl,
            bt0=bt0,
            bfps=bfps,
            track_frames=tr_frames,
            track_t0=tr_t0,
            track_fps=tr_fps,
            clip_len_s=clip_len,
            play_t0=play_t0,
            play_t1=play_t1,
            extend_tail_to=play_t1_sim,
            video_path=vid_path,
            video_shift=vid_shift,
            tracknet_raw=raw_tn_doc,
            hits_s=hits_clip,
        )
        doc_out = {
            'sim_version': res['sim_version'],
            'clip': cid,
            'camera_source': cam_src,
            'camera_rms_px': cam_rms,
            'camera': cam.to_dict(),
            'bt0': res['bt0'],
            'bfps': res['bfps'],
            'play_t0': round(play_t0, 4),
            'play_t1': round(play_t1, 4) if play_t1 is not None else None,
            'arcs': res['arcs'],
            'continuous_arcs': res['continuous_arcs'],
            'events': res['events'],
            'sim_events': res['sim_events'],
            'shots': res['shots'],
            'sim_metrics': res['sim_metrics'],
            'metrics': res['metrics'],
        }
        tmp_j = out_json + '.tmp'
        with open(tmp_j, 'w') as fh:
            json.dump(doc_out, fh, indent=2)
        os.replace(tmp_j, out_json)

        fl_save = res['flights_out']
        if fl_save and tr_frames:
            fl_save = tf.filter_body_flights(fl_save, tr_frames, tr_t0, float(res['bt0']), fps=tr_fps, bfps=float(res['bfps']))

        max_fi = 0
        for fl_o in fl_save:
            for pt_o in (fl_o.get('pts') or []):
                if int(pt_o[0]) > max_fi:
                    max_fi = int(pt_o[0])
        path_arr = np.full((max_fi + 1, 3), np.nan, np.float32)
        for fl_o in fl_save:
            for pt_o in (fl_o.get('pts') or []):
                fk = int(pt_o[0])
                if 0 <= fk <= max_fi:
                    path_arr[fk] = [float(pt_o[1]), float(pt_o[2]), float(pt_o[3]) if len(pt_o) > 3 else 4.0]
        tmp_npz = out_npz + '.tmp.npz'
        np.savez_compressed(
            tmp_npz,
            t0=float(res['bt0']),
            fps=float(bfps),
            path=path_arr,
            flights=json.dumps(fl_save),
            source='3d',
        )
        os.replace(tmp_npz, out_npz)
        clips_rep[cid] = res['metrics']
        for sh in res['shots']:
            all_shots.append(dict(sh, clip=cid))

    summary = {
        'ok': True,
        'camera_source': cam_src,
        'camera_rms_px': cam_rms,
        'camera': camera_from_court_json(court_doc)[0].to_dict(),
        'clips': clips_rep,
        'shots': all_shots,
        'fastest_shot': max(all_shots, key=lambda s: float(s['speed_kmh'])) if all_shots else None,
    }
    if drift:
        summary['no_camera'] = no_camera
    return _write_summary(out_dir, summary)
