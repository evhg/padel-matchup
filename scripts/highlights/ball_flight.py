"""ball_flight.py: the ball in the air and what it touches. Geometry and chance only, no picture (numpy only).

ball_exact.py finds the places of the ball in the pictures. This file turns them into flights in the real court and tells
  Flights    where a row of places must be cut in flights (gravity in the real court, exact dynamic programme)
  Flight     one flight: place and speed at any time, each with its covariance
  contact    two flights that meet: which surface or racket, when, where, each with its chance and its error
  hidden     one flight between two contacts: the chance that NO contact hides in it (link_p)
Nothing here knows a film: a camera (ball_3d.Camera3D), a court layout (LAYOUT) and the time stamps come in.
Court axes: X 0..10 left to right, Y 0..20 (net at 10), Z up; metres and seconds. PX = picture elements of the film."""
import math
import numpy as np

BALL_D = .066       # m: a padel ball (6.35-6.77 cm by the rules)
DRAG = .0197        # 1/m: ball_3d.DRAG_K (air, the ball's size and mass)
V_MAX = 55.         # m/s (200 km/h): faster than any padel stroke
G = np.array([0, 0, -9.81])
EDGE = 1.2          # px: the soft edge makes the ball look this much too big (colour is stored at half size in 4:2:0 film)
SIZE_SD = .15       # the depth that the ball's size gives is right to this share (measured on dev)
PX0, PX1 = .68, .008        # px, and share of the ball's size: error of one measured place along u or v (dev: 0.7 to 1.0 px from 7 to 90 px balls)
TAU = .009          # s: errors of places this near in time are alike (dev: 0.1 to 0.15 from one frame to the next at 60 a second)
SLOW, SLOW_T = 1.0 / 3840, .2      # share of the picture's width, and s: what the lens model and spin leave over, slowly changing along a flight (dev: with it a clean flight is judged clean)
CAM_PX = 1 / 2600   # share of the picture's width: what the court camera itself may be off when the court file does not say it (1.5 px at 3840: a guess; the files that say it: 1 to 2)
COURT_SD = .3       # m: how far outside the walls a ball of this court may seem to be, besides the known errors (a guess that no dev flight contradicts)
A_SIG = 5.          # m/s2: in the cut, drag and spin may change the acceleration this much (drag is 8 m/s2 at 20 m/s)
SPIN = 2.           # m/s2: in the fit, where drag is known, what is left for spin
BREAK = 14.         # price of one more flight, in chi-square: 9 free numbers need this much to be real
F_MAX = 1.25        # s: the longest single flight that is tried in the cut

# The court's walls (standard court). A court file may carry its own 'layout' in this form. For each wall: (from, to, up to
# this height is glass, up to this height is mesh); from/to run along the wall in metres. What is above is open.
LAYOUT = {'near': [(0, 10, 3., 4.)], 'far': [(0, 10, 3., 4.)],
          'left': [(0, 2, 3., 4.), (2, 4, 2., 3.), (4, 16, 0., 3.), (16, 18, 2., 3.), (18, 20, 3., 4.)],
          'right': [(0, 2, 3., 4.), (2, 4, 2., 3.), (4, 16, 0., 3.), (16, 18, 2., 3.), (18, 20, 3., 4.)]}
WALLS = {'near': (1, 0.), 'far': (1, 20.), 'left': (0, 0.), 'right': (0, 10.)}
BOUNCE = {'floor': (.75, .85), 'glass': (.70, .88), 'fence': (.50, .75)}       # share of speed kept across and along (ball_3d.COR_*; the fence is a guess)
NET_Z, NET_MID, TAPE = .92, .88, .06          # m: the net's height at the posts and in the middle, and its white tape (5 to 6.3 cm by the rules)

RACKET_RATE = .8    # 1/s: racket contacts per second of play (dev: 0.7 to 0.9)
RACKET_V = np.array([8., 15., 6.])     # m/s: spread of the speed that a racket gives (X, Y, Z)
GRAZE = .03         # share of racket contacts that only graze the ball, change of speed 0.2 to 2 m/s (a guess: no film has labels for it)
REACH = 1.5         # m: from the middle of a player to the ball at a racket contact (arm and racket)
NEAR_UP = 6.        # the ball is within reach of a player about 1/6 of the time (four circles of REACH on 10 x 20 m)
REACH_SD = .35      # m: how sharp this limit is
LINK_W = (.286, 1.027, 1.087, .5)      # what hidden() finds, held against 80,000 trials with a known answer (no void ones; racket, graze, floor, glass and net; real and drawn flights): log-odds of a hidden contact = w0 + w1 * found + w2 when .1 s and more is unseen + w3 when the stretch is shorter than .25 s. GRAZE is a guess and most misses are grazes: with 1 % grazes the top is .999, with 10 % it is .993
LINK_TOP = .9974    # the best link_p there is: contacts that the trials show and hidden() never sees
LINK_OUT = .98      # no link_p above this where no trial was: under 8 places, over 2 s, more than .2 s unseen (a guess, on the safe side)


def noise(D): return PX0 + PX1 * np.asarray(D, float)


def corr(dt):
    """How many times more a slow error weighs because the errors of near frames are alike (1 = independent frames)."""
    f = math.exp(-dt / TAU); return (1 + f) / (1 - f)


class Lens:
    """A Camera3D for whole arrays of points."""
    def __init__(self, cam):
        self.R, self.T, self.C = np.array(cam.R, float), np.array(cam.t, float), np.array(cam.C, float)
        self.f, self.k1, self.k2, self.cx, self.cy, self.size = cam.f, cam.k1, cam.k2, cam.cx, cam.cy, cam.size
        c = np.array([(x, y, z) for x in (0., 10.) for y in (0., 20.) for z in (0., 4.)]) @ self.R.T + self.T
        inside = 0 < self.C[0] < 10 and 0 < self.C[1] < 20
        self.near, self.far = (1. if inside else float(max(1., c[:, 2].min()))), float(max(6., c[:, 2].max()))      # m: depth of the court before the camera

    def xy(self, P):
        """Places (..., 3) -> u, v, depth, and the undistorted a, b. Behind the camera: depth is held at 0.15 m."""
        q = P @ self.R.T + self.T; z = np.maximum(q[..., 2], .15); a, b = q[..., 0] / z, q[..., 1] / z; r = np.minimum(a * a + b * b, 9.); e = 1 + self.k1 * r + self.k2 * r * r
        return self.f * a * e + self.cx, self.f * b * e + self.cy, z, a, b

    def grad(self, z, a, b):
        """d(u, v) / d(place): (..., 2, 3)."""
        R = self.R; r = np.minimum(a * a + b * b, 9.); e = 1 + self.k1 * r + self.k2 * r * r; g = 2 * self.k1 + 4 * self.k2 * r
        da = (R[0] - a[..., None] * R[2]) / z[..., None]; db = (R[1] - b[..., None] * R[2]) / z[..., None]; de = g[..., None] * (a[..., None] * da + b[..., None] * db)
        return self.f * np.stack([da * e[..., None] + a[..., None] * de, db * e[..., None] + b[..., None] * de], -2)

    def norm(self, uv):
        uv = np.asarray(uv, float); x = (uv - (self.cx, self.cy)) / self.f; p = x
        for _ in range(8): r = (p * p).sum(-1, keepdims=True); p = x / (1 + self.k1 * r + self.k2 * r * r)
        return p

    def ray(self, uv): d = np.concatenate([self.norm(uv), np.ones(np.shape(uv)[:-1] + (1,))], -1) @ self.R; return d / np.linalg.norm(d, axis=-1, keepdims=True)

    def size_at(self, P): return self.f * BALL_D / self.xy(np.asarray(P, float))[2] + EDGE


def lens(cam):
    if isinstance(cam, Lens): return cam
    if not hasattr(cam, '_lens'): cam._lens = Lens(cam)
    return cam._lens


# ---------------------------------------------------------------- flights
class Flights:
    """Split a run in flights. In a flight the ball obeys P(t) = P0 + V t + a t2 / 2 with a close to gravity; the camera
    turns this into linear equations, so every start and end can be tried (sums of the equations, then one solve).
    t: seconds, uv: px of the whole frame, D: the ball's size in px, dt: the usual time of one frame."""
    def __init__(self, cam, t, uv, D, dt):
        L = lens(cam); self.t = np.asarray(t, float); self.uv = np.asarray(uv, float); self.D = np.asarray(D, float); n = len(self.t); t0 = float(self.t.mean())
        sig = (.8 + .03 * self.D) * math.sqrt(corr(dt) / corr(1 / 60)); q = L.norm(self.uv); Z = L.f * BALL_D / np.maximum(2., self.D - EDGE); w = L.f / Z / sig; s = (self.t - t0)[:, None]; R, T = L.R, L.T
        A = np.zeros((n, 3, 9)); b = np.zeros((n, 3))
        for r, (row, c, ww) in enumerate(((R[0] - q[:, :1] * R[2], T[0] - q[:, 0] * T[2], w), (R[1] - q[:, 1:] * R[2], T[1] - q[:, 1] * T[2], w), (np.tile(R[2], (n, 1)), T[2] - Z, 1 / (.8 * Z)))):
            A[:, r] = ww[:, None] * np.concatenate([row, row * s, row * s * s / 2], 1); b[:, r] = -ww * c
        z = lambda a: np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(a, 0)])
        self.N = z(np.einsum('qri,qrj->qij', A, A)); self.b = z(np.einsum('qri,qr->qi', A, b)); self.c = z((b * b).sum(1))
        self.pN = np.diag([1e-6] * 6 + [1 / A_SIG ** 2] * 3); self.pb = self.pN @ np.concatenate([np.zeros(6), G]); self.pc = (G ** 2).sum() / A_SIG ** 2

    def solve(self, i, j):
        """Chi-square of the best flight through points i..j-1 (arrays)."""
        N = self.N[j] - self.N[i] + self.pN; b = self.b[j] - self.b[i] + self.pb; c = self.c[j] - self.c[i] + self.pc
        return c - (np.linalg.solve(N, b[..., None])[..., 0] * b).sum(-1)

    def split(self):
        n = len(self.t); I, J = np.meshgrid(np.arange(n), np.arange(n + 1), indexing='ij'); m = J > I; m[:, 1:] &= self.t[None, :] - self.t[:, None] <= F_MAX
        C = np.full((n, n + 1), np.inf); C[m] = self.solve(I[m], J[m]); best = np.full(n + 1, np.inf); best[0] = 0; fr = np.zeros(n + 1, int)
        for j in range(1, n + 1): v = best[:j] + C[:j, j] + BREAK; fr[j] = int(v.argmin()); best[j] = v[fr[j]]
        out = []; j = n
        while j > 0: out.append((int(fr[j]), j)); j = fr[j]
        return out[::-1]


class Flight:
    """One flight fitted in real pixels: gravity and drag are known, a small free acceleration takes the spin.
    at(t) -> place and speed; cov_at(t) -> their 6 x 6 covariance; uv(t) -> picture."""
    def __init__(self, cam, t, uv, D, spin=SPIN, x0=None, size=SIZE_SD):
        L = self.L = lens(cam); self.t = np.asarray(t, float); self.tm = float(self.t.mean()); self.uvs = np.asarray(uv, float).reshape(-1, 2); self.D = np.asarray(D, float); n = self.n = len(self.t)
        self.sg = sg = .7 + .03 * self.D; Z = L.f * BALL_D / np.maximum(2., self.D - EDGE); w = np.ones(n); dg = 1 if n > 1 else 0
        W = (np.column_stack([L.norm(self.uvs) * Z[:, None], Z]) - L.T) @ L.R; c = np.polyfit(self.t - self.tm, W, dg) if dg else np.vstack([0 * W[0], W[0]])      # start: a straight line at the depth that the size gives
        x = np.concatenate([c[1], c[0], [0, 0, 0]]) if x0 is None else np.array(x0, float); self.prior = np.concatenate([np.full(6, 1e-3), np.full(3, 1 / spin)]); q = size * math.sqrt(n)
        for turn in range(12):
            self._keep(x); r, J = self._res(x); s = np.hypot(r[:, 0], r[:, 1]) / sg; w = 1 / np.maximum(1, s / 3) if turn > 2 else w      # Huber: one bad point does not bend the flight
            rz = (self._z / Z - 1) / q; Jz = self._Jz / Z[:, None] / q; k = np.sqrt(w) / sg
            Ji = np.concatenate([J[:, 0] * k[:, None], J[:, 1] * k[:, None]]); Jo = np.vstack([Jz, np.diag(self.prior)]); H = Ji.T @ Ji + Jo.T @ Jo
            dx = -np.linalg.solve(H + 1e-9 * np.eye(9), Ji.T @ np.concatenate([r[:, 0] * k, r[:, 1] * k]) + Jo.T @ np.concatenate([rz, x * self.prior * np.r_[np.zeros(6), np.ones(3)]]))
            x = x + dx / max(np.abs(dx[:3]).max() / 3, np.abs(dx[3:6]).max() / 15, 1)
            if np.abs(dx).max() < 1e-4: break
        self.x = x; self._keep(x); r, J = self._res(x); self.res = r; self.w = w; self.J = J; self.err = np.hypot(r[:, 0], r[:, 1]); self.rms = float(np.sqrt((self.err ** 2).mean())); self.size_ratio = float(np.median(self._z / Z))
        k = np.sqrt(w) / noise(self.D); Ji = np.concatenate([J[:, 0] * k[:, None], J[:, 1] * k[:, None]]); self.Hz = Jo.T @ Jo; oz = np.concatenate([(self._z / Z - 1) / q, x * self.prior * np.r_[np.zeros(6), np.ones(3)]]); self.gz = Jo.T @ oz; self.cz = float(oz @ oz); dt = float(np.median(np.diff(self.t))) if n > 1 else 1 / 60; self.cc = corr(dt)
        over = max(1., float((w[:, None] * (r / noise(self.D)[:, None]) ** 2).sum()) / max(3., 2 * n - 6)); self.cov = np.linalg.inv(Ji.T @ Ji / (self.cc * over) + self.Hz + 1e-9 * np.eye(9))      # near frames have like errors; and a flight that fits badly knows less

    def _keep(self, x):
        """Drag along the flight for the numbers x, as a table of what it adds to speed and place: the flight without drag
        first, then each round uses the speeds of the round before (six rounds: right to under 1 mm)."""
        h = .02; i = np.arange(-math.ceil((self.tm - self.t.min() + .6) / h), math.ceil((self.t.max() - self.tm + .6) / h) + 1); s = i * h; k = int(-i[0]); V0 = x[3:6] + (x[6:] + G) * s[:, None]; dv = 0.
        def whole(a): c = np.zeros_like(a); np.cumsum((a[1:] + a[:-1]) * (h / 2), 0, out=c[1:]); return c - c[k]
        for _ in range(6): V = V0 + dv; dv = whole(-DRAG * np.minimum(np.sqrt((V * V).sum(1, keepdims=True)), V_MAX) * V)
        self._tab = np.concatenate([s[:, None], whole(dv), dv], 1)

    def at(self, t, x=None):
        x = self.x if x is None else x; s = np.atleast_1d(np.asarray(t, float)) - self.tm; T = self._tab; g = (s - T[0, 0]) / (T[1, 0] - T[0, 0]); i = np.clip(g.astype(int), 0, len(T) - 2); g = np.clip(g - i, 0, 1)[:, None]; d = T[i, 1:] * (1 - g) + T[i + 1, 1:] * g; a = x[6:] + G
        return x[:3] + x[3:6] * s[:, None] + a * s[:, None] ** 2 / 2 + d[:, :3], x[3:6] + a * s[:, None] + d[:, 3:]

    def cov_at(self, t):
        s = np.atleast_1d(np.asarray(t, float)) - self.tm; J = np.zeros((len(s), 6, 9)); e = np.eye(3)
        J[:, :3, :3] = e; J[:, :3, 3:6] = e * s[:, None, None]; J[:, :3, 6:] = e * (s ** 2 / 2)[:, None, None]; J[:, 3:, 3:6] = e; J[:, 3:, 6:] = e * s[:, None, None]
        return J @ self.cov @ J.transpose(0, 2, 1)

    def uv(self, t): u, v, *_ = self.L.xy(self.at(t)[0]); return np.stack([u, v], 1)
    def depth(self, t): return self.L.xy(self.at(t)[0])[2]

    def _res(self, x):
        P, _ = self.at(self.t, x); u, v, z, a, b = self.L.xy(P); s = self.t - self.tm; B = np.stack([np.ones(self.n), s, s * s / 2], 1); ex = lambda d: np.concatenate([d * B[:, q:q + 1] for q in range(3)], 1); g = self.L.grad(z, a, b)
        self._z = z; self._Jz = ex(np.tile(self.L.R[2], (self.n, 1))); return np.stack([u, v], 1) - self.uvs, np.stack([ex(g[:, 0]), ex(g[:, 1])], 1)


def pull(cam, t, uv, D):
    """How hard this object falls: vertical acceleration (m/s2) at the depth that its size gives, with its error. A ball
    in the air reads about -10 (-5..-16 with drag and spin), a ball in a pocket, a shoe or a hat reads 0."""
    F = Flight(cam, t, uv, D, spin=30.); return float(F.x[8] - 9.81), float(math.sqrt(F.cov[8, 8])), F


def flight_test(cam, t, uv, D):
    """(flight, '' or why this is not a ball in the air, (fall, its error))."""
    a, sd, F = pull(cam, t, uv, D); F = Flight(cam, t, uv, D, x0=np.r_[F.x[:6], np.zeros(3)]); P, V = F.at(F.t[[0, -1]]); sp = float(np.linalg.norm(V, axis=1).max()); d = float(np.mean(D)); step = float(np.median(np.hypot(*np.diff(F.uv(F.t), axis=0).T))) if F.n > 1 else 0.          # step: px from one frame to the next, the longer the streak the less sure its middle
    why = ('not a flight' if F.rms > 2.5 + .06 * d + .05 * step else 'does not fall' if a - 2 * sd > -4 or (a + 9.81) ** 2 / (sd * sd + 4) - (a / sd) ** 2 > 4 else 'too fast' if sp > V_MAX + 10 else 'below the floor' if P[:, 2].max() < -.4 else
           'outside' if not (-4 < P[:, 0].min() and P[:, 0].max() < 14 and -6 < P[:, 1].min() and P[:, 1].max() < 26) else 'wrong size' if not .7 < F.size_ratio < 1.4 else '')
    return F, why, (a, sd)


def beyond(F, cam):
    """How far outside the court's walls does this flight stand, in its own errors (the median along the flight)? The error
    of the place has three parts: the flight's own, what the court file says that the camera may be off (cam.err_px), and
    COURT_SD for the court itself."""
    P = F.at(F.t)[0]; px = getattr(cam, 'err_px', CAM_PX * F.L.size[0]); s = np.sqrt(np.diagonal(F.cov_at(F.t), axis1=1, axis2=2)[:, :2] + COURT_SD ** 2 + (px * F.L.xy(P)[2] / F.L.f)[:, None] ** 2)
    return float(np.median(np.max(np.concatenate([-P[:, :2] / s, (P[:, :2] - (10., 20.)) / s], 1), 1)))


def meet(A, B, ta, tb):
    """When do two flights touch in the picture? (time, distance px) inside ta..tb."""
    s = np.linspace(ta, tb, max(2, int((tb - ta) / .0005) + 2)); d = np.hypot(*(A.uv(s) - B.uv(s)).T); k = int(d.argmin()); return float(s[k]), float(d[k])


# ---------------------------------------------------------------- what was touched
cdf = np.vectorize(lambda x: .5 * (1 + math.erf(max(-9., min(9., x)) / math.sqrt(2))), otypes=[float])


def panels(layout, wall, P, sd):
    """(chance of glass, chance of mesh) at the place P of a wall, P right to sd (3 numbers)."""
    ax = WALLS[wall][0]; q = 1 - ax; glass = mesh = 0.
    for a, b, g, m in layout[wall]:
        s = np.maximum(sd, .02); along = cdf((b - P[..., q]) / s[..., q]) - cdf((a - P[..., q]) / s[..., q]); up = lambda h: cdf((h - P[..., 2]) / s[..., 2]); glass = glass + along * up(g); mesh = mesh + along * np.maximum(up(m) - up(g), 0)
    return glass, mesh


def turns(V):
    """What each surface makes of the speeds V (n, 3): {name: (axis, place, matrix, spread of the outgoing speed)}."""
    sp = np.linalg.norm(V, axis=-1, keepdims=True); out = {}
    for kind, name, ax, at in [('floor', 'floor', 2, BALL_D / 2)] + [(k, f'{k} {w}', ax, BALL_D / 2 if at == 0 else at - BALL_D / 2) for w, (ax, at) in WALLS.items() for k in ('glass', 'fence')]:
        ac, al = BOUNCE[kind]; M = np.eye(3) * al; M[ax, ax] = -ac; out[name] = (ax, at, M, (.8 + .10 * sp) * (2 if kind == 'fence' else 1))
    return out


def gauss(e, S):
    """log density of e (..., m) under the covariance S (..., m, m)."""
    L = np.linalg.cholesky(S); y = np.linalg.solve(L, e[..., None])[..., 0]; return -.5 * (y * y).sum(-1) - np.log(np.diagonal(L, axis1=-2, axis2=-1)).sum(-1) - .5 * e.shape[-1] * math.log(2 * math.pi)


def near_player(P, sd, t, players):
    """How likely is it that somebody can touch a ball here? players: None (not known), or f(t) -> [(X, Y), ...] of the
    feet at that time. Without players: 1 everywhere under 3.2 m, so the answer is careful. With them: all racket contacts
    happen near somebody, so there the rate is NEAR_UP times higher, and elsewhere it is almost nothing."""
    low = cdf((3.2 - P[:, 2]) / np.maximum(.2, sd[:, 2]))
    low = np.maximum(low, .15)                                            # the height comes from the ball's size: never nobody at all
    if players is None: return low
    out = np.zeros(len(P))
    for q, s in enumerate(t):
        for x, y in players(float(s)): d = math.hypot(P[q, 0] - x, P[q, 1] - y); out[q] = max(out[q], float(cdf((REACH - d) / math.hypot(REACH_SD, .5 * (sd[q, 0] + sd[q, 1])))))
    return low * np.maximum(NEAR_UP * out, .06)


def in_reach(P, sd, t, players):
    """The chance (0..1) that somebody can have a racket at the place P (errors sd) at time t: low enough, and, when the
    players are known, near enough to one of them."""
    low = float(cdf((3.2 - P[2]) / max(.1, sd[2])))
    return low if players is None else low * max([float(cdf((REACH - math.hypot(P[0] - x, P[1] - y)) / math.hypot(REACH_SD, .5 * (sd[0] + sd[1])))) for x, y in players(float(t))] + [0.])


def touch(A, B, t0, t1, layout=LAYOUT, players=None):
    """The flights A and B meet between t0 and t1 (seconds): every kind of contact at every time, by its likelihood.
    For each time the two flights give place and speed with their errors; a surface asks: the same place, on the surface,
    and the speed after is what the surface makes of the speed before; a racket asks only the first and gives any speed.
    A surface that the ball crosses is hit for certain, a racket hit comes RACKET_RATE times a second.
    -> dict(kinds {name: chance}, log: how likely the meeting is, post(name) -> t, vt, P, cov, V1, V2, off: how badly the flights miss each other in sigmas)."""
    s = np.linspace(t0, t1, 161); ds = s[1] - s[0]; PA, VA = A.at(s); PB, VB = B.at(s); n = len(s); x = np.concatenate([PA, VA, PB, VB], 1); C = np.zeros((n, 12, 12)); C[:, :6, :6] = A.cov_at(s); C[:, 6:, 6:] = B.cov_at(s); C[:, range(12), range(12)] += np.tile([4e-4] * 3 + [.01] * 3, 2)
    same = np.zeros((3, 12)); same[:, :3] = np.eye(3); same[:, 6:9] = -np.eye(3); res = {}; vn = lambda ax: np.abs(VA[:, ax])
    def ask(name, rows, want, extra, rate):
        H = np.concatenate([np.tile(same, (n, 1, 1)), rows], 1); e = np.concatenate([-(PA - PB), want], 1); S = H @ C @ H.transpose(0, 2, 1); m = S.shape[1]; S[:, range(m), range(m)] += np.concatenate([np.full((n, 3), 1e-4), extra], 1)
        with np.errstate(divide='ignore'): res[name] = (gauss(e, S) + np.log(np.maximum(rate, 1e-300)), H, e, S)
    row = lambda ax, k=0: np.tile(np.eye(12)[ax + k], (n, 1, 1))
    def out(M): r = np.zeros((n, 3, 12)); r[:, :, 9:] = np.eye(3); r[:, :, 3:6] = -M; return r, -(VB - VA @ np.asarray(M).T)
    sdA = np.sqrt(np.diagonal(C, axis1=1, axis2=2)[:, :3]); T = turns(VA); at_wall = {}
    for name, (ax, at, M, sv) in T.items():
        go = VA[:, ax] < 0 if at < 5 and ax < 2 or ax == 2 else VA[:, ax] > 0
        if not go.any(): continue
        r, w = out(M); share = 1.
        if ax < 2:                                             # glass or mesh: where on the wall? the place that both flights give when it is on this wall
            if name.split()[1] not in at_wall:
                H = np.concatenate([np.tile(same, (n, 1, 1)), row(ax)], 1); S = H @ C @ H.transpose(0, 2, 1) + 1e-4 * np.eye(4); K = (C @ H.transpose(0, 2, 1) @ np.linalg.inv(S))[:, :3]; at_wall[name.split()[1]] = panels(layout, name.split()[1], PA + (K @ np.concatenate([PB - PA, (at - PA[:, ax])[:, None]], 1)[..., None])[..., 0], np.sqrt(np.maximum(np.diagonal(C[:, :3, :3] - K @ H @ C[:, :, :3], axis1=1, axis2=2), 1e-4)))
            share = at_wall[name.split()[1]][name[0] != 'g']
        ask(name, np.concatenate([row(ax), r], 1), np.concatenate([(at - PA[:, ax])[:, None], w], 1), np.concatenate([np.full((n, 1), 1e-4), np.tile(sv ** 2, (1, 3))], 1), vn(ax) * share * go)
    for wall, (ax, at) in WALLS.items():                       # the corner of floor and wall: two contacts within 0.1 s look like one
        name = f'glass {wall}'
        if name not in T: continue
        at, M, sv = T[name][1:]; go = (VA[:, 2] < 0) & (VA[:, ax] < 0 if at < 5 else VA[:, ax] > 0)
        if not go.any(): continue
        r, w = out(M @ T['floor'][2] / .95); g, f = panels(layout, wall, (PA + PB) / 2, np.minimum(sdA, 1.)); kind = 'glass' if g.mean() >= f.mean() else 'fence'
        ask(f'floor+{kind} {wall}', np.concatenate([row(2), row(ax), r], 1), np.concatenate([(BALL_D / 2 - PA[:, 2])[:, None], (at - PA[:, ax])[:, None], w], 1), np.concatenate([np.full((n, 1), 1e-4) + (vn(2)[:, None] * .03) ** 2, .05 ** 2 + (vn(ax)[:, None] * .035) ** 2, np.tile(1.5 * sv ** 2, (1, 3))], 1), vn(2) * vn(ax) * .12 * go)
    sp = np.linalg.norm(VA, axis=1, keepdims=True); zc = cdf((NET_Z - PA[:, 2]) / np.maximum(.03, np.minimum(sdA[:, 2], .5))); tape = zc * cdf((PA[:, 2] - .75) / np.maximum(.05, np.minimum(sdA[:, 2], .5)))
    for name, M, sv, sh in (('net', np.diag([.2, .1, .2]), 1. + .15 * sp, zc), ('net tape', np.eye(3) * .75, .8 + .2 * sp, tape * .3)):
        r, w = out(M); ask(name, np.concatenate([row(1), r], 1), np.concatenate([(10 - PA[:, 1])[:, None], w], 1), np.concatenate([np.full((n, 1), .05 ** 2), np.tile(sv ** 2, (1, 3))], 1), vn(1) * sh)
    r, w = out(np.zeros((3, 3))); near = near_player((PA + PB) / 2, np.minimum(sdA, 1.), s, players); ask('racket', r, w, np.tile(RACKET_V ** 2, (n, 1)), RACKET_RATE * near)
    net = lambda k: 'net' if k == 'net tape' else k; top = max(float(v[0].max()) for v in res.values()); ev = {}
    for k, v in res.items(): ev[net(k)] = ev.get(net(k), 0) + float(np.exp(v[0] - top).sum())
    tot = sum(ev.values()); kinds = {k: v / tot for k, v in ev.items()}
    def post(name):
        """Time, place and speeds of the contact when it is this kind."""
        lg, H, e, S = res[name if name != 'net' or res['net'][0].max() > res['net tape'][0].max() else 'net tape']; w = np.exp(lg - lg.max()); w /= w.sum(); K = C @ H.transpose(0, 2, 1) @ np.linalg.inv(S); y = x + (K @ e[..., None])[..., 0]; Q = C - K @ H @ C
        m = w @ y; d = y - m; Q = np.einsum('q,qij->ij', w, Q) + np.einsum('q,qi,qj->ij', w, d, d); t = float(w @ s); D = PA - PB; k = int(w.argmax())
        return dict(t=t, vt=float(w @ (s - t) ** 2), P=m[:3], cov=Q[:3, :3], V1=m[3:6], V2=m[9:12], off=float(np.sqrt(max(0, D[k] @ np.linalg.solve(C[k, :3, :3] + C[k, 6:9, 6:9] + 1e-4 * np.eye(3), D[k])))))
    return dict(kinds=kinds, log=top + math.log(tot * ds), post=post)


def contact(cam, t, uv, D, cut, dt, layout=LAYOUT, players=None, bonus=None, pad=1.5):
    """The contact between the places before number cut and those from it on, when the last places before it and the first
    after it may stand on the wrong side: every cut near the given one is tried, each with its own two flights, and all of
    them count by their likelihood (left-over errors, and how well the two flights meet on something).
    bonus: a surface that the picture already spoke for (it counts as much as the geometry).
    -> dict(kinds, name, t, err_t, P, cov, V1, V2, off, cut, A, B, pair)."""
    t, uv, D = (np.asarray(a, float) for a in (t, uv, D)); n = len(t); a, b = max(0, np.searchsorted(t, t[cut] - F_MAX)), min(n, np.searchsorted(t, t[cut - 1] + F_MAX)); S = Flights(cam, t[a:b], uv[a:b], D[a:b], dt); c = cut - a; m = b - a
    J = np.array([j for j in range(max(4, c - 10), min(m - 4, c + 10) + 1) if abs(t[a + j] - t[cut]) < .12 or j == c], int) if m >= 8 else np.array([], int)
    if c not in J: J = np.append(J, c)
    chi = S.solve(np.zeros(len(J), int), J) + S.solve(J, np.full(len(J), m)); keep = [int(j) for j in J[chi - chi.min() < 14] if min(j, m - j) >= 3]; keep = keep or [c]; rows = []
    for j in sorted(keep, key=lambda j: chi[list(J).index(j)])[:9]:
        A, B = Flight(cam, t[a:a + j], uv[a:a + j], D[a:a + j]), Flight(cam, t[a + j:b], uv[a + j:b], D[a + j:b]); lo, hi = A.t[-1] - pad * dt, B.t[0] + pad * dt; k, _ = meet(A, B, lo, hi); w = max(.06, 2 * dt); r = touch(A, B, max(lo, k - w), min(hi, k + w), layout, players)
        left = sum(float(((F.w[:, None] * (F.res / noise(F.D)[:, None]) ** 2).sum() + F.x[6:] @ F.x[6:] / SPIN ** 2) / F.cc) for F in (A, B)); rows.append((-.5 * left + .5 * sum(np.linalg.slogdet(F.cov)[1] for F in (A, B)) + r['log'], j, A, B, r))
    top = max(q[0] for q in rows); W = np.array([math.exp(max(q[0] - top, -60)) for q in rows]); W /= W.sum(); kinds = {}
    for w, q in zip(W, rows):
        for k, v in q[4]['kinds'].items(): kinds[k] = kinds.get(k, 0) + w * v
    if bonus:
        fit = {k: v for k, v in kinds.items() if bonus in k.split('+') or k.endswith('+' + bonus)} or {bonus: 1.}; s = sum(fit.values()) or 1.; kinds = {k: (kinds.get(k, 0) + fit.get(k, 0) / s) / 2 for k in {bonus, *kinds}}
    name = max(kinds, key=kinds.get); pick = name if any(name in q[4]['kinds'] for q in rows) else 'racket'; use = [(w * q[4]['kinds'][pick], q[4]['post'](pick), q) for w, q in zip(W, rows) if w * q[4]['kinds'].get(pick, 0) > 1e-4] or [(1., rows[int(W.argmax())][4]['post']('racket'), rows[int(W.argmax())])]
    w = np.array([u[0] for u in use]); w /= w.sum(); p = [u[1] for u in use]; mean = lambda k: sum(x * q[k] for x, q in zip(w, p)); T = mean('t'); P = mean('P'); best = use[int(w.argmax())]
    return dict(kinds=kinds, name=name, t=T, err_t=math.sqrt(sum(x * (q['vt'] + (q['t'] - T) ** 2) for x, q in zip(w, p))), P=P, cov=sum(x * (q['cov'] + np.outer(q['P'] - P, q['P'] - P)) for x, q in zip(w, p)), V1=mean('V1'), V2=mean('V2'), off=best[1]['off'], cut=a + best[2][1], A=best[2][2], B=best[2][3])


def on_tape(cam, uv, D):
    """Which places (uv, sizes D) stand before the white tape of the net in the picture? There the tape pulls the place of the
    ball towards it: a ball that only passes seems to bend. The tape: TAPE wide, from post to post, NET_MID in the middle."""
    x = np.linspace(0, 10, 41); top = NET_MID + (NET_Z - NET_MID) * np.abs(x - 5) / 5; u, v, z, *_ = lens(cam).xy(np.stack([x, np.full(41, 10.), top - TAPE / 2], 1)); m = z > .3; half = lens(cam).f * TAPE / 2 / z[m]
    if m.sum() < 2: return np.zeros(len(uv), bool)
    a, b = np.stack([u, v], 1)[m][:-1], np.stack([u, v], 1)[m][1:]; uv = np.asarray(uv, float)[:, None]; s = np.clip(((uv - a) * (b - a)).sum(-1) / np.maximum(((b - a) ** 2).sum(-1), 1e-9), 0, 1); d = np.hypot(*np.moveaxis(uv - a - s[..., None] * (b - a), -1, 0)); D = np.asarray(D, float)[:, None]
    return (d < D / 2 + half[1:] + 3 * noise(D)).any(1)


def camera_err(cam, P, kind_ax=None, at=None):
    """What an error of the court camera does to a place (1 sd, 3 numbers): across the ray, or along a surface."""
    L = lens(cam); px = getattr(cam, 'err_px', CAM_PX * L.size[0]); u, v, z, *_ = L.xy(np.asarray(P, float))
    if kind_ax is None: return np.full(3, px * z / L.f)
    q = on_plane(L, kind_ax, at, (u, v)); a, b = on_plane(L, kind_ax, at, (u + px, v)), on_plane(L, kind_ax, at, (u, v + px))
    return np.full(3, px * z / L.f) if q is None or a is None or b is None else np.sqrt((a - q) ** 2 + (b - q) ** 2)


def on_plane(cam, ax, at, uv):
    """The place on a floor or wall that this picture point shows, or None."""
    L = lens(cam); d = L.ray(np.asarray(uv, float)); s = (at - L.C[ax]) / d[ax] if abs(d[ax]) > 1e-6 else -1
    return None if s <= 0 else L.C + s * d


def side_of(P, sd):
    """Which team stands where this racket contact is: ('near side' | 'far side', chance). Near is Y < 10, wherever the
    camera stands: a ball played off the hitter's own back glass is still hit from the hitter's side."""
    p = float(cdf((10 - P[1]) / max(.1, sd))); return ('near side', p) if p >= .5 else ('far side', 1 - p)


# ---------------------------------------------------------------- does a contact hide in this flight?
def whiten(F):
    """The left-over errors of a flight and the matrix that makes them independent: (times, errors, their derivatives,
    matrix, picture gradient), in the order of time."""
    L = F.L; t = F.t; k = np.argsort(t); t = t[k]; r = -F.res[k]; J = F.J[k]; sg = noise(F.D[k]) / np.sqrt(np.maximum(F.w[k], .1)); P = F.at(t)[0]; g = L.grad(*L.xy(P)[2:]); n = len(t)
    if n > 4:                                                             # in front of a player or the net the places jump more: the local error, from the steps between neighbours (a hidden contact bends the row, it does not make it jump)
        e = np.concatenate([(np.diff(r, axis=0) ** 2).sum(1) / 4 / (sg[1:] ** 2 + sg[:-1] ** 2) * 2, [np.nan]]); q = np.array([np.nanmean(np.minimum(e[max(0, i - 4):i + 4], 16)) for i in range(n)]); sg = sg * np.sqrt(np.maximum(1, q))
    d = np.abs(t[:, None] - t[None]); return t, r, J, np.linalg.inv(np.linalg.cholesky(sg[:, None] * sg[None] * np.exp(-d / TAU) + (SLOW * L.size[0]) ** 2 * np.exp(-.5 * (d / SLOW_T) ** 2))), g


def misfit(F):
    """Chi-square of one flight when near frames have like errors and the lens leaves a slow error."""
    t, r, J, W, g = whiten(F); A = np.tensordot(W, J, 1).reshape(-1, 9); y = (W @ r).ravel(); b = A.T @ y - F.gz; return float(y @ y + F.cz - b @ np.linalg.solve(A.T @ A + F.Hz + 1e-9 * np.eye(9), b))


def bend(cam, A, B, t, pulled=None):
    """Did the ball change its way at time t, between the flights A and B, or is this one flight that the noise bent?
    gain: how much worse (chi-square) one single flight fits the places of both. The ball's picture size has no say in it:
    a ball that is partly hidden looks smaller and has touched nothing. dv: the change of speed that the two flights give
    (m/s), dv_err: the error (1 sd) of this change along its own direction; along the line of sight that is some m/s.
    dv_sigma: how many sd the change is from no change, with the error of each direction: a hit that sends the ball away from
    the camera and up has a large dv_err (how far away?) and is still far from no change (up).
    pulled: f(cam, places, sizes) -> the places that something in the picture may have pulled up or down, all by the same
    number of pixels, at most half the ball: then the one flight may take the pull that suits it best."""
    q = [np.concatenate([getattr(A, k), getattr(B, k)]) for k in ('t', 'uvs', 'D')]; one = []; d = (B.at(t)[1] - A.at(t)[1])[0]; S = A.cov_at(t)[0, 3:, 3:] + B.cov_at(t)[0, 3:, 3:]
    for size in (SIZE_SD, .5, 3.):                                       # without the size a fit can run away into the camera: that is no flight, then the fit with more of the size counts
        J = Flight(cam, *q, size=size)
        if size == SIZE_SD or J.depth(J.t).min() > .6: one.append((J.rms, misfit(J)))
    one = [m for rms, m in one if rms < 3 * min(one)[0] + 3]              # a fit that ran off misses the places by hundreds of px and has a small chi-square all the same (far places have next to no weight): it explains nothing
    if pulled is not None:
        m = pulled(cam, q[1], q[2])
        for by in np.linspace(-.5, .5, 11): J = Flight(cam, q[0], q[1] + (m * by * q[2])[:, None] * (0., 1.), q[2]); one.append(misfit(J))
    return dict(gain=max(0., min(one) - misfit(A) - misfit(B)), dv=float(np.linalg.norm(d)), dv_err=float(math.sqrt(d @ S @ d) / max(1e-6, np.linalg.norm(d))), dv_sigma=float(math.sqrt(d @ np.linalg.solve(S, d))))


def hidden(F, ta, tc, before=None, after=None, kinds=(None, None), layout=LAYOUT, players=None, sure=(1., 1.)):
    """The chance that no contact hides between the contacts at ta and tc, from the one flight F that explains the places
    between them. A contact changes the speed at once. For every moment and every kind of contact: how likely are the
    left-over errors of the fit WITH such a change against WITHOUT it (errors of near frames are alike: they are made
    independent first), times how often such a contact happens there. Where the ball was not seen, or a change is too
    small to show, the two are equally likely and the chance of the contact counts in full.
    before, after: the flights that lead to ta and from tc (they pin the ends); kinds: what was touched at ta and tc
    ('floor+glass far': both at once), sure: the chance that these two contacts are real.
    -> dict(link_p, dv_min: the smallest change of speed (m/s) that would show at the worst moment of the middle 80 %
    of the stretch, unseen_s: the longest time without a place, by: what is the most likely hidden contact)."""
    L = F.L; t, r, J, W, g = whiten(F); n = len(t)
    white = lambda a: np.tensordot(W, a, 1)
    rows, rw, Hs = [white(J).reshape(2 * n, 9)], [white(r).ravel()], []
    m = int(np.clip((tc - ta) / .006, 8, 160)); tau = ta + (np.arange(m) + .5) * (tc - ta) / m; dtau = (tc - ta) / m; H = np.maximum(t[None] - tau[:, None], 0)[:, :, None, None] * g[None]
    H = np.stack([white(h) for h in H]).reshape(m, 2 * n, 3)
    for Q, te, late in ((before, ta, False), (after, tc, True)):          # the ends: this flight starts and stops where its neighbours are at the contact
        if Q is None: continue
        s = te - F.tm; q, V = F.at(te); q2, V2 = Q.at(te); gg = L.grad(*L.xy(q)[2:])[0]; j = gg @ np.concatenate([np.eye(3), np.eye(3) * s, np.eye(3) * s * s / 2], 1); dv = gg @ (V2 - V)[0]; S = gg @ Q.cov_at(te)[0, :3, :3] @ gg.T + np.eye(2) * .25 + np.outer(dv, dv) * .004 ** 2; W = np.linalg.inv(np.linalg.cholesky(S))
        rows.append(W @ j); rw.append(W @ (np.stack(L.xy(q2)[:2], 1) - np.stack(L.xy(q)[:2], 1))[0]); h = np.zeros((m, 2, 3)); 
        if late: h = (te - tau)[:, None, None] * (W @ gg)[None]
        H = np.concatenate([H, h], 1)
    A = np.concatenate(rows); rr = np.concatenate(rw); N = np.linalg.inv(A.T @ A + F.Hz + 1e-9 * np.eye(9)); AH = A.T @ H; M = H.transpose(0, 2, 1) @ H - AH.transpose(0, 2, 1) @ N @ AH; gr = (H.transpose(0, 2, 1) @ rr) - AH.transpose(0, 2, 1) @ (N @ (A.T @ rr - F.gz)); M = (M + M.transpose(0, 2, 1)) / 2
    over = max(1., float(rr @ rr - (A.T @ rr) @ N @ (A.T @ rr)) / len(rr)); M /= min(over, 2.); gr /= min(over, 2.)
    P, V = F.at(tau); Cv = F.cov_at(tau); sd = np.sqrt(np.maximum(np.diagonal(Cv, axis1=1, axis2=2), 1e-6)); odds = {}; I = np.eye(3)
    def lr(mu, S):
        Si = np.linalg.inv(S); A_ = M + Si; b = gr + (Si @ mu[..., None])[..., 0]; x = np.linalg.solve(A_, b[..., None])[..., 0]; return np.exp(np.minimum(.5 * (b * x).sum(-1) - .5 * (mu * (Si @ mu[..., None])[..., 0]).sum(-1) - .5 * np.linalg.slogdet(S)[1] - .5 * np.linalg.slogdet(A_)[1], 60))
    rate = RACKET_RATE * near_player(P, np.minimum(sd[:, :3], 4.), tau, players) * np.clip((np.minimum(tau - ta, tc - tau) - .02) / .03, 0, 1)          # a racket does not touch the ball within .02 s of another contact
    for kd, te, p in zip(kinds, (ta, tc), sure):                          # two rackets cannot follow each other at once: the ball must fly to the next player (when the first one is real)
        if kd == 'racket': rate = rate * (1 - p * (1 - np.clip(np.abs(tau - te) / .15 - .3, 0, 1)))
    full = lr(-V, np.tile(np.diag(RACKET_V ** 2), (m, 1, 1))); small = sum(lr(0 * V, np.tile(I * q * q, (m, 1, 1))) for q in (.12, .25, .5, 1.)) / 4
    odds['racket'] = float((rate * ((1 - GRAZE) * full + GRAZE * small)).sum() * dtau); odds['graze'] = float((rate * GRAZE * small).sum() * dtau)
    for name, (ax, at, Mx, sv) in turns(V).items():
        go = (V[:, ax] < 0) if (at < 5 and ax < 2 or ax == 2) else V[:, ax] > 0; s = np.maximum(sd[:, ax], .04); flux = np.exp(-.5 * ((P[:, ax] - at) / s) ** 2) / s / 2.507 * np.abs(V[:, ax]) * go
        if ax < 2: g_, f_ = panels(layout, name.split()[1], P, np.minimum(sd[:, :3], 1.)); flux = flux * (g_ if name[0] == 'g' else f_)
        for kd, te in zip(kinds, (ta, tc)):                               # the contact at the end IS this surface: it is not hit twice at once
            if kd and any(k == name or k.split()[-1] == name.split()[-1] for k in kd.split('+')): flux = flux * (np.abs(tau - te) > 3 * s / np.maximum(np.abs(V[:, ax]), .3) + .03)
        if flux.max() < 1e-9: continue
        odds[name] = float((flux * lr(V @ Mx.T - V, (sv ** 2)[..., None] * I)).sum() * dtau)
    s = np.maximum(sd[:, 1], .05); flux = np.exp(-.5 * ((P[:, 1] - 10) / s) ** 2) / s / 2.507 * np.abs(V[:, 1]); low = cdf((NET_Z + .035 - P[:, 2]) / np.maximum(.03, sd[:, 2]))
    if flux.max() * low.max() > 1e-9:
        sp = np.linalg.norm(V, axis=1)[:, None, None]; over_ = cdf((P[:, 2] - .8) / np.maximum(.03, sd[:, 2])); odds['net'] = float((flux * low * ((1 - .5 * over_) * lr(-.85 * V, (1. + .15 * sp) ** 2 * I) + .5 * over_ * (lr(-.2 * V, (.4 + .1 * sp) ** 2 * I) + small) / 2)).sum() * dtau)
    tot = max(1e-9, float(sum(v for k_, v in odds.items() if k_ != 'graze'))); mid = (tau > ta + .1 * (tc - ta)) & (tau < tc - .1 * (tc - ta)); weak = np.linalg.eigvalsh(M)[:, 0]; dv = 3.3 / np.sqrt(np.maximum(weak[mid].min() if mid.any() else 0, 1e-6)); e = np.concatenate([[ta], t[(t > ta) & (t < tc)], [tc]])
    gap = float(np.diff(e).max()); w = LINK_W; h = math.exp(w[0] + w[1] * math.log(tot) + w[2] * (gap > .1) + w[3] * (tc - ta < .25)); p = float(1 / (h + 1 / LINK_TOP))
    return dict(link_p=p if F.n >= 8 and tc - ta < 2 and gap < .2 else min(p, LINK_OUT), dv_min=float(min(dv, 99.)), unseen_s=gap, by=max((k_ for k_ in odds if k_ != 'graze'), key=odds.get), odds=odds)
