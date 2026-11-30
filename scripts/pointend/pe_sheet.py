"""Crops of the 4K film at real pixels (never shrunk) around one place, over a time span: one sheet of numbered tiles.
usage: pe_sheet.py <t0> <t1> <cx> <cy> <out.png> [W H every]   (W x H real pixels, default 640 x 360; every n-th frame)
Local only: never commit a sheet. The film is HLG; our ffmpeg has no zscale, so a contrast stretch stands in for the
tone-map (as in step 4's shot_sheet.py)."""
import json, subprocess, sys, re
import os
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))   # the local work folder (film, store files)
import numpy as np, cv2
VIDEO = os.path.join(PE_HOME, 'film', 'video.mov')


def frames(t0, t1, x0, y0, W, H):
    cmd = ['ffmpeg', '-v', 'info', '-nostdin', '-hwaccel', 'videotoolbox', '-ss', f'{t0:.3f}', '-i', VIDEO, '-t', f'{t1 - t0:.3f}',
           '-map', '0:v:0', '-vf', f'crop={W}:{H}:{x0}:{y0},showinfo', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    p = subprocess.run(cmd, capture_output=True)
    ts = [t0 + float(m) for m in re.findall(rb'pts_time:([0-9.]+)', p.stderr)]
    n = W * H * 3
    ims = [np.frombuffer(p.stdout[k * n:(k + 1) * n], np.uint8).reshape(H, W, 3) for k in range(len(p.stdout) // n)]
    return ims, ts


def sheet(t0, t1, cx, cy, out, W=640, H=360, every=1, cols=None):
    W -= W % 4; H -= H % 4
    x0 = int(min(max(cx - W / 2, 0), 3840 - W)) // 2 * 2; y0 = int(min(max(cy - H / 2, 0), 2160 - H)) // 2 * 2
    ims, ts = frames(t0, t1, x0, y0, W, H)
    ims, ts = ims[::every], ts[::every]
    cols = cols or max(1, min(len(ims), 1536 // W)); rows = (len(ims) + cols - 1) // cols
    S = np.zeros((rows * (H + 22), cols * W, 3), np.uint8)
    for k, im in enumerate(ims):
        r, c = divmod(k, cols)
        S[r * (H + 22) + 22:(r + 1) * (H + 22), c * W:(c + 1) * W] = cv2.convertScaleAbs(im, alpha=1.25, beta=-70)
        tt = ts[k] if k < len(ts) else t0 + k * every / 59.94
        cv2.putText(S, f'{k}  {tt:.3f}', (c * W + 4, r * (H + 22) + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    cv2.imwrite(out, S)
    json.dump({'crop': [x0, y0, W, H], 'every': every, 'times': [round(t, 3) for t in ts]}, open(out[:-4] + '.json', 'w'))
    return out, len(ims), (x0, y0, W, H)


if __name__ == '__main__':
    a = sys.argv
    t0, t1, cx, cy, out = float(a[1]), float(a[2]), float(a[3]), float(a[4]), a[5]
    W, H, every = (int(a[6]), int(a[7]), int(a[8])) if len(a) > 8 else (640, 360, 1)
    print(*sheet(t0, t1, cx, cy, out, W, H, every))
