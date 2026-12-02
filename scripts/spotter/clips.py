"""Step 7, frame model input: for each stage 2 candidate (win-<film>.npz), every film picture (60 a second) from
c - HALF to c + HALF as two 256 x 256 crops side by side:
- left: the deepest FAR player, real 4K pixels (not shrunk);
- right: the deepest NEAR player, a 1024 x 1024 crop shrunk 4x (the near player stays larger than a far one).
The crop places come from the skeletons at the window's middle picture and stay fixed over the clip.

    python clips.py <film>          -> spotter/clips-<film>/<n>.npy (pictures x 256 x 512 x 3, uint8) + index.json
Local only: never commit a clip (faces). HLG: the contrast stretch of step 6 stands in for the tone-map."""
import json, os, re, subprocess, sys
import numpy as np, cv2
import features as F
import stage1 as S

HALF = 0.6
FARW, NEARW, OUT = 256, 1024, 256


def place(box, kp):
    pl = F.players(box, kp); out = {}
    far = min(pl['far'], key=lambda q: q[1]) if pl['far'] else None
    near = max(pl['near'], key=lambda q: q[1]) if pl['near'] else None
    out['far'] = ((far[4][0] + far[4][2]) / 2, (far[4][1] + far[4][3]) / 2) if far else (1920, (F.FAR_Y[0] + F.FAR_Y[1]) / 2 - 100)
    out['near'] = ((near[4][0] + near[4][2]) / 2, (near[4][1] + near[4][3]) / 2) if near else (1920, 1700)
    return out


def corner(cx, cy, w):
    return int(min(max(cx - w / 2, 0), 3840 - w)) // 2 * 2, int(min(max(cy - w / 2, 0), 2160 - w)) // 2 * 2


def clip(film, c, pf, pn):
    fx, fy = corner(*pf, FARW); nx, ny = corner(*pn, NEARW)
    fc = (f'[0:v]split=2[a][b];[a]crop={FARW}:{FARW}:{fx}:{fy}[f];'
          f'[b]crop={NEARW}:{NEARW}:{nx}:{ny},scale={OUT}:{OUT}:flags=area[n];[f][n]hstack,showinfo[o]')
    cmd = ['ffmpeg', '-v', 'info', '-nostdin', '-hwaccel', 'videotoolbox', '-ss', f'{c - HALF:.4f}', '-i',
           f'{S.WORK}/{film}/film/video.mov', '-t', f'{2 * HALF:.4f}', '-filter_complex', fc, '-map', '[o]',
           '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    p = subprocess.run(cmd, capture_output=True); k = OUT * 2 * OUT * 3
    ts = [c - HALF + float(m) for m in re.findall(rb'pts_time:([0-9.]+)', p.stderr)]
    n = min(len(p.stdout) // k, len(ts))
    ims = np.frombuffer(p.stdout[:n * k], np.uint8).reshape(n, OUT, 2 * OUT, 3)
    return cv2.convertScaleAbs(ims.reshape(-1, 2 * OUT, 3), alpha=1.25, beta=-70).reshape(n, OUT, 2 * OUT, 3), ts[:n], (fx, fy, nx, ny)


def main():
    film = sys.argv[1]; d = np.load(f'{S.WORK}/spotter/win-{film}.npz'); F.use(film)
    C, I, T, B, K = d['cand'], d['i'], d['t'], d['box'], d['kp']
    out = f'{S.WORK}/spotter/clips-{film}'; os.makedirs(out, exist_ok=True); idx = []
    for ci, c in enumerate(C):
        k = np.flatnonzero(I == ci)
        j = k[np.argmin(abs(T[k] - c))] if len(k) else None
        pl = place(B[j], K[j]) if j is not None else {'far': (1920, (F.FAR_Y[0] + F.FAR_Y[1]) / 2 - 100), 'near': (1920, 1700)}
        ims, ts, cr = clip(film, float(c), pl['far'], pl['near'])
        np.save(f'{out}/{ci}.npy', ims); idx.append(dict(n=ci, cand=float(c), times=[round(v, 4) for v in ts], crops=cr))
        if ci % 100 == 0: print(ci, 'of', len(C), flush=True); json.dump(idx, open(f'{out}/index.json', 'w'))
    json.dump(idx, open(f'{out}/index.json', 'w')); print('done', len(idx))


if __name__ == '__main__':
    main()
