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
MIN_VERIFIED_PTS = 8
MIN_VERIFIED_SPAN_S = 0.14
MAX_REPROJ_PX = 4.5             # 1080p px max RMS for accepted 3D arc
MAX_VERIFIED_REPROJ_PX = 3.5    # 1080p px max RMS for v9 verified trail / stats
MIN_SPEED_KMH = 10.0
MAX_SPEED_KMH = 175.0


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

    def __init__(self, f, C, ypr_rad, k1=0.0, size=(W0, H0)):
        self.f = float(f)
        self.C = (float(C[0]), float(C[1]), float(C[2]))
        self.ypr = (float(ypr_rad[0]), float(ypr_rad[1]), float(ypr_rad[2]))
        self.k1 = float(k1)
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
        d = 1.0 + self.k1 * r2
        return (self.f * nx * d + self.cx, self.f * ny * d + self.cy)

    def undistort_norm(self, u, v):
        """1080p pixel (u, v) -> undistorted normalized camera coordinates (nx, ny)."""
        xd = (float(u) - self.cx) / self.f
        yd = (float(v) - self.cy) / self.f
        if abs(self.k1) < 1e-9:
            return (xd, yd)
        rd = math.hypot(xd, yd)
        if rd < 1e-9:
            return (0.0, 0.0)
        r = rd
        for _ in range(6):
            f_val = r * (1.0 + self.k1 * r * r) - rd
            df = 1.0 + 3.0 * self.k1 * r * r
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
        cam = Camera3D(float(cam_d['f']), cam_d['C'], ypr_rad, k1=float(cam_d.get('k1', 0.0)), size=sz)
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
    """Split a 2D flight `[(t, u, v), ...]` at sharp velocity kinks (bounces or hits). Pure."""
    n = len(obs)
    if n < 2 * min_len:
        return [obs]
    # Compute local smoothed velocities on 2-step windows so 1-frame pixel jitter doesn't cause false splits
    cuts = []
    for i in range(min_len, n - min_len + 1):
        dt1 = obs[i][0] - obs[i - 2][0]
        dt2 = obs[min(n - 1, i + 2)][0] - obs[i][0]
        if dt1 <= 1e-4 or dt2 <= 1e-4:
            continue
        vx1 = (obs[i][1] - obs[i - 2][1]) / dt1
        vy1 = (obs[i][2] - obs[i - 2][2]) / dt1
        vx2 = (obs[min(n - 1, i + 2)][1] - obs[i][1]) / dt2
        vy2 = (obs[min(n - 1, i + 2)][2] - obs[i][2]) / dt2
        s1 = math.hypot(vx1, vy1)
        s2 = math.hypot(vx2, vy2)
        if s1 < 60.0 or s2 < 60.0:
            continue
        cos_a = max(-1.0, min(1.0, (vx1 * vx2 + vy1 * vy2) / (s1 * s2)))
        ang = math.degrees(math.acos(cos_a))
        # Upward reversal in image y (vy1 > +80 downward -> vy2 < -80 upward) is a classic floor bounce!
        floor_kink = (vy1 > 80.0 and vy2 < -80.0)
        # Sideways reversal is a wall bounce or racket return!
        horiz_kink = (vx1 * vx2 < -6400.0 and ang >= 60.0)
        big_turn = (ang >= angle_deg and max(s1, s2) > 150.0) or (max(s1, s2) / max(1.0, min(s1, s2)) > speed_ratio and ang >= 25.0)
        if floor_kink or horiz_kink or big_turn:
            if not cuts or i - cuts[-1][0] >= min_len:
                cuts.append((i, ang + (100.0 if floor_kink else 0.0)))
            elif ang > cuts[-1][1]:
                cuts[-1] = (i, ang + (100.0 if floor_kink else 0.0))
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


def fit_ballistic_arc(cam, obs, drag_k=DRAG_K, anchor_p0=None, anchor_weight=0.0):
    """Fit a 3D ballistic arc `(p0, v0)` with gravity + drag to 2D observations `[(t, u, v), ...]`.

    1. Solves the exact closed-form linear gravity-locked 6x6 system (`_linear_gravity_init`).
    2. If the linear depth is out of court bounds (e.g., very short flat drive), falls back to
       either `anchor_p0` (player/bounce contact) or a ray-depth grid search along `[3..22 m]`.
    3. Refines `(p0, v0)` directly in pixel reprojection space with RK4 quadratic drag via damped
       Gauss-Newton (Levenberg-Marquardt).
    Returns a dict `{t0, t1, p0, v0, drag_k, n_obs, reproj_px, speed_kmh, max_z_m, net_clear_m,
    b3d_verified, ...}` or None if no physically valid fit exists. Pure stdlib.
    """
    if len(obs) < MIN_ARC_PTS:
        return None
    t0 = float(obs[0][0])
    t1 = float(obs[-1][0])
    span = t1 - t0
    if span < 0.06:
        return None

    # Candidate initializations: (1) closed-form gravity-locked linear solve, (2) optional anchor
    inits = []
    lin = _linear_gravity_init(cam, obs)
    if lin is not None:
        lp0, lv0 = lin
        lsp = math.sqrt(lv0[0] ** 2 + lv0[1] ** 2 + lv0[2] ** 2) * 3.6
        if _in_court_bounds(lp0, margin_xy=2.5, z_lo=-1.0, z_hi=14.0) and lsp <= 220.0:
            inits.append((lp0, lv0, 'gravity'))

    if anchor_p0 is not None:
        # Ray-initialized from anchor depth
        _, d_end = cam.ray(obs[-1][1], obs[-1][2])
        # Guess endpoint at similar depth
        C0 = cam.C
        s_anc = max(1.5, math.sqrt((anchor_p0[0] - C0[0]) ** 2 + (anchor_p0[1] - C0[1]) ** 2 + (anchor_p0[2] - C0[2]) ** 2))
        pe = (C0[0] + s_anc * d_end[0], C0[1] + s_anc * d_end[1], C0[2] + s_anc * d_end[2])
        v_guess = (
            (pe[0] - anchor_p0[0]) / span,
            (pe[1] - anchor_p0[1]) / span,
            (pe[2] - anchor_p0[2] + 0.5 * GRAVITY * span * span) / span,
        )
        inits.append((tuple(anchor_p0), v_guess, 'anchor'))

    if not inits:
        # Coarse depth sweep along first observation ray (s in 5, 10, 15, 20 m)
        C0, d0 = cam.ray(obs[0][1], obs[0][2])
        _, d1 = cam.ray(obs[-1][1], obs[-1][2])
        for s_try in (6.0, 11.0, 16.0, 20.0):
            p_try = (C0[0] + s_try * d0[0], C0[1] + s_try * d0[1], max(0.2, C0[2] + s_try * d0[2]))
            if not _in_court_bounds(p_try, margin_xy=1.5, z_lo=-0.2, z_hi=10.0):
                continue
            pe = (C0[0] + s_try * d1[0], C0[1] + s_try * d1[1], max(0.2, C0[2] + s_try * d1[2]))
            v_try = (
                (pe[0] - p_try[0]) / span,
                (pe[1] - p_try[1]) / span,
                (pe[2] - p_try[2] + 0.5 * GRAVITY * span * span) / span,
            )
            inits.append((p_try, v_try, 'grid'))

    if not inits:
        return None

    # Sample up to 24 evenly spaced observations for fast LM iterations
    if len(obs) > 24:
        step = (len(obs) - 1) / 23.0
        fit_obs = [obs[int(round(i * step))] for i in range(24)]
    else:
        fit_obs = obs

    def _res_vec(state):
        p = (state[0], state[1], state[2])
        v = (state[3], state[4], state[5])
        res = []
        for ti, u, vv in fit_obs:
            pt, _ = propagate_state(p, v, ti - t0, drag_k=drag_k, max_step=0.012)
            pr = cam.project(pt)
            if pr is None:
                return None
            res.append(pr[0] - u)
            res.append(pr[1] - vv)
        if anchor_p0 is not None and anchor_weight > 0.0:
            res.append(anchor_weight * (p[0] - anchor_p0[0]))
            res.append(anchor_weight * (p[1] - anchor_p0[1]))
            res.append(anchor_weight * 0.5 * (p[2] - anchor_p0[2]))
        return res

    best = None
    eps = [1e-3, 1e-3, 1e-3, 5e-3, 5e-3, 5e-3]
    for p_init, v_init, init_src in inits:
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
        if not (_in_court_bounds(p_fin) and _in_court_bounds(p_mid) and _in_court_bounds(p_end)):
            continue

        # Evaluate full RMS on ALL observations
        sq = 0.0
        ok_all = True
        for ti, u, vv in obs:
            pt, _ = propagate_state(p_fin, v_fin, ti - t0, drag_k=drag_k, max_step=0.01)
            pr = cam.project(pt)
            if pr is None:
                ok_all = False
                break
            sq += (pr[0] - u) ** 2 + (pr[1] - vv) ** 2
        if not ok_all:
            continue
        rms = math.sqrt(sq / len(obs))
        sp0 = math.sqrt(v_fin[0] ** 2 + v_fin[1] ** 2 + v_fin[2] ** 2) * 3.6
        if not (MIN_SPEED_KMH <= sp0 <= MAX_SPEED_KMH):
            continue
        if rms > MAX_REPROJ_PX:
            continue

        # Compute max height and net clearance (if arc crosses Y = NET_Y)
        max_z = max(p_fin[2], p_mid[2], p_end[2])
        net_clear = None
        if (p_fin[1] - NET_Y) * (p_end[1] - NET_Y) <= 0.0 and abs(p_end[1] - p_fin[1]) > 0.1:
            # Bisect exact net-crossing time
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

        verified = (
            rms <= MAX_VERIFIED_REPROJ_PX
            and len(obs) >= MIN_VERIFIED_PTS
            and span >= MIN_VERIFIED_SPAN_S
            and init_src in ('gravity', 'anchor')
            and (net_clear is None or net_clear >= -0.05)
        )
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
            'b3d_verified': bool(verified),
        }
        if best is None or cand['reproj_px'] < best['reproj_px']:
            best = cand
    return best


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
):
    """Reconstruct continuous 3D ballistic trajectories for one clip from 2D flights (`ball4k`).

    Returns a dict with:
      - `arcs`: list of fitted & bridged 3D arcs (millisecond-queryable via `evaluate_3d`)
      - `events`: bounce, strike, and occlusion-bridge events
      - `flights_out`: upgraded 2D flights list (with `b3d_verified`, `reproj_px`, `speed_kmh`, plus
        physics-bridged gap & edge-propagated flights) ready to save as `match/ball3d/cN.npz`
      - `shots`: verified 3D shots with hitting player id, `speed_kmh`, `max_z_m`, `net_clear_m`
      - `metrics`: `coverage_2d`, `coverage_3d`, `arcs_fitted`, `arcs_verified`, `bridges`, `mean_reproj_px`
    Pure stdlib.
    """
    bfps = float(bfps)
    bt0 = float(bt0)
    raw_arcs = []
    flights_out = []
    obs_frames = set()
    all_frames_3d = set()
    shots = []

    for fl in (flights or []):
        pts = fl.get('pts') or []
        if track_frames and _flight_stuck_in_body(pts, bt0, bfps, track_frames, track_t0, track_fps):
            continue
        if len(pts) < MIN_ARC_PTS:
            flights_out.append(dict(fl, b3d_verified=False))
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

        sub_segs = _split_2d_kinks(obs)
        fl_verified = False
        fl_rms = None
        fl_speed = None
        for seg in sub_segs:
            pid, anc_p = _nearest_player_anchor(cam, seg[0][0], seg[0][1], seg[0][2], track_frames, track_t0, track_fps)
            arc = fit_ballistic_arc(cam, seg, anchor_p0=anc_p, anchor_weight=0.0 if len(seg) >= 12 else 0.8)
            if arc is None and anc_p is not None:
                arc = fit_ballistic_arc(cam, seg, anchor_p0=anc_p, anchor_weight=2.0)
            if arc is not None:
                arc['hitter'] = pid
                raw_arcs.append(arc)
                if arc['b3d_verified']:
                    fl_verified = True
                fl_rms = arc['reproj_px'] if fl_rms is None else min(fl_rms, arc['reproj_px'])
                fl_speed = arc['speed_kmh'] if fl_speed is None else max(fl_speed, arc['speed_kmh'])
                # Verified 3D shot for match stats (strict <= 10% honesty gate + net clearance >= -0.05m + named player)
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

    stitched_arcs, bridges, events = stitch_arcs(cam, raw_arcs, max_gap_s=2.00, fps=bfps)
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
    reprojs = [float(a['reproj_px']) for a in raw_arcs]
    return {
        'bt0': round(bt0, 4),
        'bfps': round(bfps, 3),
        'arcs': stitched_arcs,
        'events': events,
        'shots': shots,
        'flights_out': flights_out,
        'metrics': {
            'coverage_2d': round(min(1.0, obs_cnt / total_frames), 4),
            'coverage_3d': round(min(1.0, all_cnt / total_frames), 4),
            'arcs_fitted': len(raw_arcs),
            'arcs_verified': sum(1 for a in raw_arcs if a['b3d_verified']),
            'bridges': emitted_bridges,
            'events': len(events),
            'shots_verified': len(shots),
            'mean_reproj_px': round(sum(reprojs) / len(reprojs), 3) if reprojs else None,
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


def ensure_ball3d_for_points(work_dir, pts_doc, force=False):
    """Run 3D physics trajectory solving on every selected reel clip and write `match/ball3d/`.

    Reads `court.json`, `match/ball4k/cN.npz` (falling back to `match/ball/cN.npz`), and
    `match/tracks/cN.json`. Writes `match/ball3d/cN.json`, `match/ball3d/cN.npz`, and
    `match/ball3d/summary.json`. Returns summary dict.
    """
    import numpy as np
    import tallfollow as tf

    match_dir = os.path.join(work_dir, 'match')
    court_doc = None
    for cf in (os.path.join(match_dir, 'court.json'), os.path.join(work_dir, 'court.json')):
        if os.path.isfile(cf):
            with open(cf) as fh:
                court_doc = json.load(fh)
            break
    cam, cam_src, cam_rms = camera_from_court_json(court_doc)
    if cam is None:
        return {'ok': False, 'reason': 'no_calibrated_court', 'clips': {}}

    out_dir = os.path.join(match_dir, 'ball3d')
    os.makedirs(out_dir, exist_ok=True)
    clips_rep = {}
    all_shots = []

    for p in (pts_doc.get('points') or []):
        if not isinstance(p, dict) or 'id' not in p or p.get('serve_t') is None:
            continue
        cid = str(p['id'])
        out_json = os.path.join(out_dir, f'{cid}.json')
        out_npz = os.path.join(out_dir, f'{cid}.npz')
        if not force and os.path.isfile(out_json) and os.path.isfile(out_npz):
            try:
                cached = json.load(open(out_json))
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
        )
        doc_out = {
            'clip': cid,
            'camera_source': cam_src,
            'camera_rms_px': cam_rms,
            'camera': cam.to_dict(),
            'bt0': res['bt0'],
            'bfps': res['bfps'],
            'arcs': res['arcs'],
            'events': res['events'],
            'shots': res['shots'],
            'metrics': res['metrics'],
        }
        tmp_j = out_json + '.tmp'
        with open(tmp_j, 'w') as fh:
            json.dump(doc_out, fh, indent=2)
        os.replace(tmp_j, out_json)

        max_fi = 0
        for fl_o in res['flights_out']:
            for pt_o in (fl_o.get('pts') or []):
                if int(pt_o[0]) > max_fi:
                    max_fi = int(pt_o[0])
        path_arr = np.full((max_fi + 1, 3), np.nan, np.float32)
        for fl_o in res['flights_out']:
            for pt_o in (fl_o.get('pts') or []):
                fk = int(pt_o[0])
                if 0 <= fk <= max_fi:
                    path_arr[fk] = [float(pt_o[1]), float(pt_o[2]), float(pt_o[3]) if len(pt_o) > 3 else 4.0]
        tmp_npz = out_npz + '.tmp.npz'
        np.savez_compressed(
            tmp_npz,
            t0=float(bt0),
            fps=float(bfps),
            path=path_arr,
            flights=json.dumps(res['flights_out']),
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
        'camera': cam.to_dict(),
        'clips': clips_rep,
        'shots': all_shots,
        'fastest_shot': max(all_shots, key=lambda s: float(s['speed_kmh'])) if all_shots else None,
    }
    sum_path = os.path.join(out_dir, 'summary.json')
    tmp_s = sum_path + '.tmp'
    with open(tmp_s, 'w') as fh:
        json.dump(summary, fh, indent=2)
    os.replace(tmp_s, sum_path)
    return summary
