"""Three hard hits of the reel's own clips go before the title of the opening: each on a beat, with a white flash, a shake and the sound of the match.

    python opening_shots.py <work folder> <opening.mp4> [<opening.mp4> ...]          (the wide and the tall opening of the first match; each has its list <opening>.json)

It runs when the clips are followed (match/tracks, match/points.json): the openings are drawn before that. Only the clips of the first match count: the opening names its players. A hit counts only when three things agree, all of them of what the job has:
- the body: the wrist of a near player goes over the shoulders (an overhead), the partner's does not, and no side of the film cuts the player;
- the sound: hits.py hears a sharp sound of J_SURE dB or more in that swing, and not before the hitting hand is up: until 29 December 2026 a sound 0.10 s before the racket met the ball
  passed for the hit, and the flash came three pictures too early;
- the point: the hit is inside the point that the reel shows.
With fewer than three such hits the opening starts with its title, and the list says so ("no_shots"): no detector is loosened to find a third one.
The shots take six beats: two for each, the hit in the middle. The beats count back from the title, as all beats of an opening count back from its end (look_plan.py), so the music stays with every slam.
env: HL_HOME.
"""
import json, math, os, subprocess, sys
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import film_clips, shots as SH                                                               # noqa: E402

FPS = 30000 / 1001; SR = 48000; N, EACH = 3, 2      # three shots of two beats
OVER, OVER_MOST, MATE = 0.75, 1.7, 0.45             # the wrist over the middle of the shoulders, in lengths of the torso: an overhead; more is a wrong skeleton; the partner stays under MATE
FAST = 2.3                                          # the wrist, in heights of the player a second: a hand that is only held up is no hit (sure hits of three films: 2.4 to 6.3)
J_SURE = 6.0                                        # dB: the jump of a sound that is a hit (the rule of the hand-made reel)
EARLY, LATE = 0.22, 0.10                            # the wrist is fastest up to EARLY after the sound (it goes on through the ball) and at most LATE before it
TALL_PX = 190                                       # the least height of the player in the 1080p picture
STEP = 1 / 15                                       # s: the tracks have a player each 1/15 s, so the moment at which a hand is highest is right to this
AIR = 0.015                                         # s: the sound needs this from a player at the near end to the phone
HIGH = {False: 1.95, True: 2.4}                      # the window of a shot, in heights of the player: wide, tall
LV = {'film': -13.0, 'hit': -15.0, 'whoosh': -23.0}


# ---------------------------------------------------------------- which hits
def lift(k):
    """How far the higher wrist is over the middle of the shoulders, in lengths of the torso, or None. Pure."""
    k = np.asarray(k, np.float64)
    if min(k[5, 2], k[6, 2], k[11, 2], k[12, 2]) < 0.3: return None
    sh, hp = k[5:7, :2].mean(0), k[11:13, :2].mean(0); t = float(np.linalg.norm(sh - hp)) + 1e-6; v = [float(sh[1] - k[w, 1]) / t for w in (9, 10) if k[w, 2] >= 0.35]; return max(v) if v else None


def top_of(p, t, a, b):
    """The picture between a and b in which the hitting hand of a player is highest over the shoulders, or None. The hitting hand is the one of those that get
    over the shoulders (OVER) that is fastest at picture t: the other arm of an overhead can point at the ball, and comes down before the hit. Pure."""
    f = np.array(p['f'], float); q = np.array([np.asarray(k, np.float64)[:13] for k in p['kp']]); i = int(np.clip(np.searchsorted(f, t), 1, len(f) - 1)); sh, hp = q[:, 5:7, :2].mean(1), q[:, 11:13, :2].mean(1)
    up = [np.where((f >= a) & (f <= b) & (q[:, w, 2] > 0.3), (sh[:, 1] - q[:, w, 1]) / (np.linalg.norm(sh - hp, axis=1) + 1e-6), -np.inf) for w in (9, 10)]
    fast = [float(np.linalg.norm((q[i, w, :2] - hp[i]) - (q[i - 1, w, :2] - hp[i - 1]))) if min(q[i, w, 2], q[i - 1, w, 2]) > 0.3 and u.max() >= OVER else -1.0 for w, u in zip((9, 10), up)]
    return float(f[int(np.argmax(up[int(np.argmax(fast))]))]) if max(fast) >= 0 else None


def swings(tr, near):
    """The overhead swings of the near players of one clip: [{"k", "t": when the wrist is fastest, "top": when that hand is highest, "peak", "over", "box"}]. Pure."""
    out = []; L = {k: {f: lift(q) for f, q in zip(p['f'], p['kp'])} for k, p in tr['players'].items() if int(k) in near}
    for k, up in L.items():
        p = tr['players'][k]; speed = SH.wrist_speed(p); runs = []
        for f in sorted(f for f, v in up.items() if v is not None and OVER <= v):
            if runs and f - runs[-1][-1] <= 8: runs[-1].append(f)
            else: runs.append([f])
        for q in runs:
            v = [(s, f) for f, s in speed if q[0] - 6 <= f <= q[-1] + 6]
            if not v: continue
            s, f = max(v); most = max(up[g] for g in q); mate = [max((w for g, w in L[j].items() if w is not None and abs(g - f) <= 8), default=None) for j in L if j != k]
            if s < FAST or most > OVER_MOST or any(m is not None and m >= MATE for m in mate): continue
            top = top_of(p, f, q[0] - 6, q[-1] + 6)
            if top is None: continue
            i = int(np.argmin([abs(g - f) for g in p['f']])); out.append({'k': k, 't': tr['t0'] + f / SH.FPS, 'top': tr['t0'] + top / SH.FPS, 'peak': s, 'over': most, 'box': [float(b) for b in p['box'][i][:4]]})
    return out


def sure(swing, sounds, point, beat, clip, wide=1920):
    """The hit of a swing, or None: {"t": the contact, "jump", ...}. sounds: [(s, dB)]; point: of points.json; clip: (a, b), the film that is there; wide: the columns of the picture that the boxes are measured in. Pure."""
    b = swing['box']; h = b[3] - b[1]; got = [(d, t) for t, d in sounds if d >= J_SURE and -LATE <= swing['t'] - t <= EARLY and swing['top'] - t <= STEP]      # a hand that still goes up has not hit the ball
    if not got or h < TALL_PX or b[0] < 4 or b[2] > wide - 4: return None
    d, t = max(got); t -= AIR; end = point.get('dead_t') or point.get('last_t')
    if point.get('serve_t') is None or end is None or not point['serve_t'] - 0.3 <= t <= end + 0.3 or t - beat - 0.05 < clip[0] or t + beat + 0.05 > clip[1]: return None
    return {**swing, 't': t, 'jump': d, 'score': swing['over'] * min(1, swing['peak'] / 9) * min(1, h / 450) * min(1.2, d / 14)}


def choose(hits):
    """Three hits of three points, the best of each point, three different players when they are there; the best one last. [] when there are not three. Pure."""
    best = {}
    for h in hits: best[h['id']] = max(best.get(h['id'], h), h, key=lambda q: q['score'])
    left = sorted(best.values(), key=lambda q: (-q['score'], q['t'])); took = []
    while left and len(took) < N:
        q = next((q for q in left if q['who'] not in [o['who'] for o in took]), left[0]); took.append(q); left.remove(q)
    return took[1:] + took[:1] if len(took) == N else []


def sound_of(f, a=None, n=None):
    """The sound of a file, (samples, 2), 48 kHz."""
    cut = ['-ss', f'{a:.5f}'] if a is not None else []
    x = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', *cut, '-i', f, '-map', '0:a:0', '-ac', '2', '-ar', str(SR), *(['-t', f'{n / SR + 0.05:.4f}'] if n else []), '-f', 'f32le', '-'], capture_output=True).stdout, np.float32).reshape(-1, 2)
    return x if n is None else np.pad(x[:n], ((0, max(0, n - len(x))), (0, 0)))


def rate_of(f):
    """The pictures a second of a file."""
    a, b = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip().strip(',').split('/'); return float(a) / float(b)


def size_of(f):
    """(width, height) of the pictures of a file."""
    s = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', f], capture_output=True, text=True, check=True).stdout)['streams'][0]; return s['width'], s['height']


def find(W, beat):
    """-> (the three hits, how many sure hits there are), of the clips of the first match."""
    import hits as HT
    M = f'{W}/match'; C = json.load(open(f'{M}/clips.json'))['clips']; P = {p['id']: p for p in json.load(open(f'{M}/points.json'))['points']}; x = sound_of(f'{W}/proxy.mp4'); wide = size_of(f'{W}/proxy.mp4')[0]; on = [(o[0], o[1]) for o in HT.onsets(*HT.onset_series(x))]; got = []
    for n, c in enumerate(C):
        f = f'{M}/tracks/c{n}.json'; p = P.get(f'c{n}')
        if p is None or not os.path.exists(f) or not c.get('near') or c.get('match', 1) != 1: continue
        tr = json.load(open(f))
        for s in swings(tr, {int(v) for v in c['near']}):
            h = sure(s, on, p, beat, (c['a'], c['b']), wide)
            if h: got.append({**h, 'id': f'c{n}', 'who': (c.get('match'), h['k'])})
    return choose(got), len(got)


# ---------------------------------------------------------------- the pictures
def frames_at(beat):
    """[(the first picture, the picture of the contact, the picture after the last)] of each shot, and how many there are: the beats count back from the end of the shots. Pure."""
    n = round(N * EACH * beat * FPS); at = lambda k: n - round((N * EACH - k) * beat * FPS); return [(at(EACH * i), at(EACH * i + 1), at(EACH * (i + 1))) for i in range(N)], n


def view(box, W, H, tall):
    """The window of the film on a hitter: HIGH body heights high, more over the head than under the feet, inside the film. box in film pixels. -> (x, y, w, h). Pure."""
    a = 9 / 16 if tall else 16 / 9; bh = box[3] - box[1]; h = min(H, HIGH[tall] * bh, W / a); w = h * a; x = (box[0] + box[2]) / 2 - w / 2; y = box[1] - (h - bh) * 0.6; return float(np.clip(x, 0, W - w)), float(np.clip(y, 0, H - h)), w, h


def path_of(tr, k, t0, n, scale):
    """The box of player k in each of n pictures from t0, in film pixels, smooth: the camera of the shot follows it. Pure."""
    p = tr['players'][k]; f = np.array(p['f'], float) / SH.FPS + tr['t0']; B = np.array([b[:4] for b in p['box']], float); t = t0 + np.arange(n) / FPS; q = np.stack([np.interp(t, f, B[:, i]) for i in range(4)], 1); w = np.hanning(17); w /= w.sum()
    return np.stack([np.convolve(np.pad(q[:, i], 8, 'edge'), w, 'valid') for i in range(4)], 1) * scale


def shot(W, hit, span, tall):
    """The pictures of one shot as they stand in the opening (RGB), at the real speed of the film."""
    a, c, e = span; n = e - a; t0 = hit['t'] - (c - a) / FPS; clean = f'{W}/clean4k.mp4'
    FW, FH = size_of(clean); wide = size_of(f'{W}/proxy.mp4')[0]          # the tracks are measured in the small film
    OW, OH = (1080, 1920) if tall else (1920, 1080); tr = json.load(open(f"{W}/match/tracks/{hit['id']}.json")); box = path_of(tr, hit['k'], t0, n, FW / wide); at = np.array(hit['box']) * FW / wide; size = view(at, FW, FH, tall)[3]; V = []
    for i in range(n):          # the size of the window is the one of the contact, so the picture does not breathe; it closes in from 1.22 times as wide until the hit
        z = 1 + 0.22 * (1 - min(1, i / max(1, c - a))) ** 2; b = box[i]; w = view((b[0], b[3] - size / HIGH[tall], b[2], b[3]), FW, FH, tall); z = min(z, FW / w[2], FH / w[3]); w2, h2 = w[2] * z, w[3] * z; V.append((float(np.clip(w[0] - (w2 - w[2]) / 2, 0, FW - w2)), float(np.clip(w[1] - (h2 - w[3]) / 2, 0, FH - h2)), w2, h2))
    V = np.array(V); X0, Y0 = int(V[:, 0].min()) // 2 * 2, int(V[:, 1].min()) // 2 * 2; X1, Y1 = min(FW, int(np.ceil((V[:, 0] + V[:, 2]).max() / 2)) * 2), min(FH, int(np.ceil((V[:, 1] + V[:, 3]).max() / 2)) * 2); k = min(1.0, OW / V[:, 2].min()); w, h = int((X1 - X0) * k) // 2 * 2, int((Y1 - Y0) * k) // 2 * 2
    # the first picture is the one nearest to t0 (of two in a film of 60 a second the later one: a sound is heard a little early), and the clock starts at it: with the clock at the place of the seek the shot began with two pictures that were the same
    r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{max(0, t0 - max(0.002, 1 / rate_of(clean) - 0.5 / FPS)):.5f}', '-i', clean, '-t', f'{n / FPS + 0.3:.3f}', '-an', '-vf', f'setpts=PTS-STARTPTS,fps=30000/1001:start_time=0,crop={X1 - X0}:{Y1 - Y0}:{X0}:{Y0},scale={w}:{h}:flags=lanczos{film_clips.EXACT}:in_color_matrix=bt709:in_range=tv,format=rgb24', '-frames:v', str(n), '-f', 'rawvideo', '-'], capture_output=True)
    F = np.frombuffer(r.stdout, np.uint8); m = len(F) // (w * h * 3)
    if m < n: raise RuntimeError(f'the film gave {m} of {n} pictures for a shot: {r.stderr[-300:]}')
    F = F[:n * w * h * 3].reshape(n, h, w, 3); kx, ky = w / (X1 - X0), h / (Y1 - Y0)

    def draw(i):
        x, y, vw, vh = V[i]; j = i - (c - a)
        if j > 0: q = math.exp(-j / 7) * vw * 0.012; x += q * math.sin(j * 1.7); y += 0.6 * q * math.cos(j * 2.1)
        s = vw * kx / OW; im = F[i]
        A = np.float32([[s, 0, (x - X0) * kx + s / 2 - 0.5], [0, vh * ky / OH, (y - Y0) * ky + s / 2 - 0.5]]); im = cv2.warpAffine(im, A, (OW, OH), flags=(cv2.INTER_AREA if s > 1.6 else cv2.INTER_CUBIC) | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        f = {0: 0.65, 1: 0.28}.get(j, 0.0)          # the flash: on the contact, and a little on the next picture
        return im if not f else np.clip(im.astype(np.float32) * (1 - f) + 255 * f, 0, 255).astype(np.uint8)
    return draw


def sound(W, shots_, spans, n):
    """The sound of the shots: the match at its own speed under each picture, an impact on each contact, air before it."""
    import fightnight as FN, round_sound as RS
    rng = np.random.default_rng(7); x = np.zeros((int(round(n / FPS * SR)), 2)); hit, air = FN.impact(rng, 1.2, 1.0, 0.0, 0.7), FN.whoosh(rng, 0.45)

    def put(s, i, lv): s = np.asarray(s); s = s[max(0, -i):]; i = max(0, i); e = min(len(x), i + len(s)); x[i:e] += (s[:e - i] * RS.gain_to(np.asarray(s)[:int(0.5 * SR)], lv))[:, None]
    for h, (a, c, e) in zip(shots_, spans):
        i, j = int(round(a / FPS * SR)), int(round(e / FPS * SR)); f = sound_of(f'{W}/proxy.mp4', max(0, h['t'] - (c - a) / FPS), j - i).astype(np.float64); f *= RS.gain_to(f.mean(1), LV['film']); q = int(0.006 * SR); w = np.ones(j - i); w[:q] = np.linspace(0, 1, q); w[-q:] = np.linspace(1, 0, q)
        x[i:j] += f[:len(x[i:j])] * w[:len(x[i:j]), None]; put(hit, int((c / FPS - 0.005) * SR), LV['hit']); put(air, int((c / FPS - 0.45) * SR), LV['whoosh'])
    p = float(np.abs(x).max()); return (x * min(1.0, 0.89 / max(p, 1e-9))).astype(np.float32)


# ---------------------------------------------------------------- before the opening
def add(W, opening, shots_, total):
    """The shots before one opening, in its file and its list."""
    side = os.path.splitext(opening)[0] + '.json'; D = json.load(open(side)); beat = D['beat']
    if D.get('shots'): return 'the shots are in it'
    if not shots_: D.update(shots=[], card_at=0.0, no_shots=f'{total} sure hits of 3: the opening starts with its title'); _write(D, side); return D['no_shots']
    base = os.path.splitext(opening)[0] + '-shots'
    try: return _join(W, opening, side, D, shots_, beat, base)
    finally:          # also when a step fails: the opening is whole then, and nothing of the join is left beside it
        for e in ('.mp4', '.wav', '.txt', '-0.mp4', '-1.mp4', '-all.mp4'):
            if os.path.exists(base + e): os.remove(base + e)


def _join(W, opening, side, D, shots_, beat, base):
    import fight_open as FO
    spans, n = frames_at(beat); W2, H2 = size_of(opening); tall = H2 > W2

    def frame(t):
        i = int(round(t * FPS)); j = next(j for j, s in enumerate(spans) if i < s[2])
        return now[j](i - spans[j][0])
    now = [shot(W, h, s, tall) for h, s in zip(shots_, spans)]; x = sound(W, shots_, spans, n); card = sound_of(opening); FO.write_video(frame, n, W2, H2, x, base + '.mp4')
    y = np.concatenate([x[:int(round(n / FPS * SR))], card]); m = int(round((n + D['n']) / FPS * SR - 0.03 * SR)); y = np.pad(y[:m], ((0, max(0, m - len(y))), (0, 0)))
    import soundfile as sf
    sf.write(base + '.wav', y, SR, subtype='FLOAT'); two = []
    for i, f in enumerate((base + '.mp4', opening)):          # the pictures alone: the few silent samples before an AAC sound move the pictures of a joined file 21 ms
        two.append(f'{base}-{i}.mp4'); subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', f, '-map', '0:v', '-c', 'copy', two[-1]], check=True)
    open(base + '.txt', 'w').write(''.join(f"file '{os.path.abspath(f)}'\n" for f in two))
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', base + '.txt', '-i', base + '.wav', '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-ar', str(SR), '-movflags', '+faststart', base + '-all.mp4'], check=True)
    import share
    got = share.frames(base + '-all.mp4')
    if got != n + D['n']: raise RuntimeError(f'the opening with its shots has {got} pictures, not {n + D["n"]}')
    at = n / FPS; D.update(n=n + D['n'], card_at=round(at, 4), poster=round(D['poster'] + at, 3), shots=[{'clip': h['id'], 'player': h['k'], 'film_s': round(h['t'], 3), 'at': round(s[1] / FPS, 4), 'jump_db': round(h['jump'], 1), 'over': round(h['over'], 2), 'score': round(h['score'], 3)} for h, s in zip(shots_, spans)])
    D.pop('no_shots', None)
    for q in D['lines']: q['from'], q['to'] = round(q['from'] + at, 3), round(q['to'] + at, 3)
    os.replace(base + '-all.mp4', opening); _write(D, side)
    return f"three shots: {', '.join(h['id'] for h in shots_)}"


def _write(D, f):
    with open(f + '.tmp', 'w') as fh: json.dump(D, fh, indent=1, ensure_ascii=False)
    os.replace(f + '.tmp', f)


def main():
    W, files = sys.argv[1], sys.argv[2:]; beats = {json.load(open(os.path.splitext(f)[0] + '.json'))['beat'] for f in files}
    if len(beats) != 1: sys.exit(f'opening_shots.py: the openings are not on one beat: {beats}')
    S, total = find(W, beats.pop()); print('SHOTS', json.dumps({'sure': total, 'used': [{'clip': h['id'], 't': round(h['t'], 3), 'score': round(h['score'], 3)} for h in S]}))
    for f in files: print('SHOTS', os.path.basename(f), add(W, f, S, total), flush=True)


if __name__ == '__main__': main()
