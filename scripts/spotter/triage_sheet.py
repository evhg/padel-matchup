"""Step 12: the triage sheet as code (ffmpeg and numpy only). One JPEG with N marks, for a serve / not-serve call.

    python triage_sheet.py <4K film> <out.jpg> <film name> <t1> [<t2> ...]   (N = the number of times; 4 or fewer)

The layout is the one that rounds 2-4 measured (the work/tools/r2b.py sheets, 1792 px wide). For each mark, two rows:
- row 1, the far court: a 1792x640 crop of the 4K frame (x, y from geo.py: zetn and match2 (1024, 330), match4 (960, 760)),
  shrunk 2x by block means to 896x320, at t-0.5 s (left) and t+0.3 s (right), with a red line between;
- row 2, the near half: rows 860-2156 of the frame (3840x1296), shrunk 6x by block means to 640x216, at the same two
  times, then a black box (512x216) that holds the mark number (1..N) in yellow.
One mark = 1792x536 px. The sheet: 1792 x 536*N px. Every frame gets the contrast stretch 1.25*v - 70 (the stand-in for
the HLG tone map of the newer films). JPEG by ffmpeg (mjpeg, 4:2:0, -q:v QV); QV=3 gives about the bytes of the OpenCV
quality 85 that the test measured. The frame times come from the film timestamps (ffmpeg -ss on the decoded stream).
A JSON beside the sheet gives the mark times, the real frame times and the crops."""
import json, os, re, subprocess, sys
import numpy as np
import geo

W, H = 3840, 2160
BEFORE, AFTER = -0.5, 0.3
NEAR_Y = (860, 2156)                                       # 1296 rows = 6 x 216
QV = int(os.environ.get('SHEET_QV', 3))
DIG = {'1': ' # ##  #  # ###', '2': '##   # # #  ###', '3': '##   # #   ### ', '4': '# ## ####  #  #',
       '5': '####  ##   ### ', '6': ' ###  #### ####', '7': '###  # #  #  # ', '8': '#### #### #####'}   # 3x5, row by row


def frame(path, t):
    """The frame at t s (RGB, 2160x3840) and its real time from the stream timestamps."""
    cmd = ['ffmpeg', '-v', 'info', '-nostdin', '-ss', f'{max(0.0, t):.3f}', '-i', path, '-frames:v', '1', '-map', '0:v:0',
           '-vf', 'showinfo', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    p = subprocess.run(cmd, capture_output=True); b = p.stdout
    m = re.findall(rb'pts_time:([0-9.]+)', p.stderr)
    if len(b) < W * H * 3: return np.zeros((H, W, 3), np.uint8), None
    im = np.frombuffer(b[:W * H * 3], np.uint8).reshape(H, W, 3).astype(np.float32)
    return np.clip(im * 1.25 - 70, 0, 255).astype(np.uint8), (max(0.0, t) + float(m[0])) if m else None


def shrink(a, k):
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w].reshape(h // k, k, w // k, k, 3).mean(axis=(1, 3)).round().astype(np.uint8)


def digit(box, ch, y0, x0, s=14):
    pat = DIG[ch].ljust(15)
    for i, c in enumerate(pat):
        if c == '#': r, q = divmod(i, 3); box[y0 + r * s:y0 + (r + 1) * s, x0 + q * s:x0 + (q + 1) * s] = (255, 230, 0)


def mark_rows(path, film, t, k):
    fx, fy = geo.get(film)['far_crop'][:2]
    fr = [frame(path, t + o) for o in (BEFORE, AFTER)]
    far = np.hstack([shrink(f[fy:fy + 640, fx:fx + 1792], 2) for f, _ in fr])
    far[:, 895:897] = (255, 0, 0)
    near = np.hstack([shrink(f[NEAR_Y[0]:NEAR_Y[1]], 6) for f, _ in fr])
    box = np.zeros((216, 1792 - near.shape[1], 3), np.uint8); digit(box, str(k), 70, 230)
    return np.vstack([far, np.hstack([near, box])]), [ft for _, ft in fr]


def sheet(path, film, times, out):
    rows, info = [], []
    for k, t in enumerate(times, 1):
        r, ft = mark_rows(path, film, t, k); rows.append(r)
        info.append(dict(n=k, t=t, frame_t=[round(x, 4) if x is not None else None for x in ft]))
    S = np.vstack(rows); h, w = S.shape[:2]
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-i', '-',
                    '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-q:v', str(QV), out], input=S.tobytes(), check=True)
    meta = dict(film=film, marks=info, sheet_px=[w, h], jpeg=f'ffmpeg mjpeg yuvj420p -q:v {QV}', bytes=os.path.getsize(out),
                far=dict(crop=[*geo.get(film)['far_crop'][:2], 1792, 640], shrink=2, tile=[896, 320]),
                near=dict(rows=list(NEAR_Y), shrink=6, tile=[640, 216]), times=[BEFORE, AFTER], stretch='1.25*v-70')
    json.dump(meta, open(os.path.splitext(out)[0] + '.json', 'w'), indent=1)
    return meta


if __name__ == '__main__':
    path, out, film, *ts = sys.argv[1:]
    m = sheet(path, film, [float(x) for x in ts], out)
    print('sheet', m['sheet_px'], 'bytes', m['bytes'], 'long side', max(m['sheet_px']))
