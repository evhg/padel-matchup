"""Step 7, stage 1 input: the people and their RTMPose skeletons in a whole 4K film, 10 pictures a second.

    python pose_pass.py <film.mov> <out.npz> [start s] [seconds] [every]

The film is decoded at full 4K (3840x2160, 59.94 fps); every `every`-th picture (default 6: 9.99 a second) is used.
People: YOLOX-tiny (Apache-2.0, through rtmlib) on two crops: the far half at real pixels (FAR) and the near half
(NEAR, which the detector shrinks; a near player stays far larger than a far one). Skeletons: RTMPose-s body7
(Apache-2.0) on each box, cut from the full 4K picture. No YOLO from Ultralytics, nothing under GPL or AGPL.
Out: t (n, the pictures' own time stamps), and for each picture up to MAXP people: box (x0 y0 x1 y1 score) and kp (17 x [x, y, score]), 4K pixels.
Local only: the film and the out file never go to the repository."""
import subprocess, sys, time
import numpy as np
from rtmlib import YOLOX, RTMPose

FPS = 60000 / 1001
FAR = (1024, 330, 1792, 640)      # x, y, w, h: the far half of the court at real pixels (set per film: geo.py)
NEAR = (0, 760, 3840, 1400)       # the near half
MAXP = 8
DET = 'https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/yolox_tiny_8xb8-300e_humanart-6f3252f9.zip'
POSE = 'https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/rtmpose-s_simcc-body7_pt-body7_420e-256x192-acd4a1ef_20230504.zip'


def frames(film, t0, dur, every):
    """(t, picture) for every `every`-th decoded picture. t is the picture's own time stamp (showinfo), never a
    count: the films have a variable frame rate (zetn 59.913 a second on average) and the decoder drops damaged
    pictures, so a count drifts by seconds over a film."""
    import re, threading
    cmd = ['ffmpeg', '-v', 'info', '-nostdin', '-hwaccel', 'videotoolbox', '-ss', f'{t0:.3f}', '-i', film]
    if dur: cmd += ['-t', f'{dur:.3f}']
    cmd += ['-map', '0:v:0', '-vf', f"select='not(mod(n\\,{every}))',showinfo", '-fps_mode', 'passthrough',
            '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=10 ** 8)
    ts, cv = [], threading.Condition()

    def err():
        for line in p.stderr:
            m = re.search(rb'pts_time:\s*([0-9.]+)', line)
            if m:
                with cv: ts.append(t0 + float(m.group(1))); cv.notify_all()
        with cv: ts.append(None); cv.notify_all()
    threading.Thread(target=err, daemon=True).start()
    k = 3840 * 2160 * 3; i = 0
    while True:
        b = p.stdout.read(k)
        if len(b) < k: break
        with cv:
            cv.wait_for(lambda: len(ts) > i)
            t = ts[i]
        if t is None: break
        yield t, np.frombuffer(b, np.uint8).reshape(2160, 3840, 3); i += 1


def people(det, im):
    out = []
    for x, y, w, h in (FAR, NEAR):
        r = det(im[y:y + h, x:x + w])
        bx = r[0] if isinstance(r, tuple) else r
        sc = r[1] if isinstance(r, tuple) and len(r) > 1 else np.ones(len(bx))
        for b, s in zip(bx, sc): out.append([b[0] + x, b[1] + y, b[2] + x, b[3] + y, float(s)])
    out = sorted(out, key=lambda b: -b[4])
    keep = []
    for b in out:   # the two crops overlap: drop a box that mostly covers a kept one
        if all(iou(b, k) < 0.5 for k in keep): keep.append(b)
    return keep[:MAXP]


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix * iy
    return ix * iy / max(u, 1)


def main():
    global FAR, NEAR
    film, out = sys.argv[1], sys.argv[2]
    import geo
    g = geo.get(geo.film_name(film)); FAR, NEAR = g['far_crop'], g['near_crop']
    print('film', geo.film_name(film), 'FAR', FAR, 'NEAR', NEAR, flush=True)
    t0 = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    dur = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
    every = int(sys.argv[5]) if len(sys.argv) > 5 else 6
    det = YOLOX(DET, model_input_size=(416, 416), backend='onnxruntime', device='cpu')
    pose = RTMPose(POSE, model_input_size=(192, 256), backend='onnxruntime', device='cpu')
    T, B, K = [], [], []; s = time.time()
    for n, (t, im) in enumerate(frames(film, t0, dur, every)):
        bx = people(det, im)
        bb = np.zeros((MAXP, 5), np.float32); kk = np.zeros((MAXP, 17, 3), np.float32)
        if bx:
            kp, ks = pose(im, bboxes=[b[:4] for b in bx])
            bb[:len(bx)] = bx; kk[:len(bx), :, :2] = kp; kk[:len(bx), :, 2] = ks
        T.append(t); B.append(bb); K.append(kk)
        if n % 600 == 0:
            print(f'{t:.1f} s  {n} pictures  {time.time() - s:.0f} s', flush=True)
            np.savez_compressed(out, t=np.array(T), box=np.array(B), kp=np.array(K))
    np.savez_compressed(out, t=np.array(T), box=np.array(B), kp=np.array(K))
    print('done', len(T), 'pictures', round(time.time() - s), 's')


if __name__ == '__main__':
    main()
