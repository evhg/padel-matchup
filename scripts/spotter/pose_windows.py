"""Step 7, stage 2 input: skeletons at 20 a second (one picture in three) for SPAN s around each candidate.

    python pose_windows.py <film> [thr=0.1]      (data in SPOT_WORK)

Candidates: the stage 1 marks (score thr or more) of the model trained on the OTHER films (leave-one-film-out,
stage1-<others>-to-<film>-pooled.npy; SPOT_S1 names another training set), so that the candidates of a training film
look like those of a test film; plus each labelled serve with no mark within 1 s, centred at
its contact moved by a random amount up to 0.5 s (more training serves). Out: spotter/win-<film>.npz with, for
each picture: the candidate number, the time, up to 8 boxes and skeletons (YOLOX-tiny + RTMPose-s, as pose_pass)."""
import json, os, sys, time
import numpy as np
from rtmlib import YOLOX, RTMPose
import pose_pass as PP
import stage1 as S

SPAN = 1.2


def candidates(film, thr):
    other = os.environ.get('SPOT_S1') or S.others(film)
    t, p = np.load(f'{S.WORK}/spotter/stage1-{other}-to-{film}-pooled.npy')
    C = [m for m, _ in S.marks(t, p, thr)]
    rng = np.random.default_rng(0); M = np.array(C)
    for r in S.labels(film):
        if r['verdict'] == 'serve' and r['contact_t'] and (len(M) == 0 or np.min(abs(M - r['contact_t'])) > 1.0):
            C.append(r['contact_t'] + rng.uniform(-0.5, 0.5))
    return sorted(C)


def main():
    film = sys.argv[1]; thr = float(sys.argv[2]) if len(sys.argv) > 2 else 0.1
    import geo
    g = geo.get(film); PP.FAR, PP.NEAR = g['far_crop'], g['near_crop']
    C = candidates(film, thr); out = f'{S.WORK}/spotter/win-{film}.npz'
    det = YOLOX(PP.DET, model_input_size=(416, 416), backend='onnxruntime', device='cpu')
    pose = RTMPose(PP.POSE, model_input_size=(192, 256), backend='onnxruntime', device='cpu')
    I, T, B, K = [], [], [], []; s = time.time()
    old = None
    if os.path.exists(out):                    # reuse the windows of candidates already done (within 0.05 s)
        with np.load(out) as z: old = {k: z[k] for k in z.files}
    reused = 0
    for ci, c in enumerate(C):
        if old is not None and len(old['cand']):
            j = int(np.argmin(abs(old['cand'] - c)))
            if abs(old['cand'][j] - c) < 0.05:
                k = np.flatnonzero(old['i'] == j)
                I += [ci] * len(k); T += list(old['t'][k]); B += list(old['box'][k]); K += list(old['kp'][k]); reused += 1
                continue
        for t, im in PP.frames(f'{S.WORK}/{film}/film/video.mov', c - SPAN, 2 * SPAN, 3):
            bx = PP.people(det, im)
            bb = np.zeros((PP.MAXP, 5), np.float32); kk = np.zeros((PP.MAXP, 17, 3), np.float32)
            if bx:
                kp, ks = pose(im, bboxes=[b[:4] for b in bx])
                bb[:len(bx)] = bx; kk[:len(bx), :, :2] = kp; kk[:len(bx), :, 2] = ks
            I.append(ci); T.append(t); B.append(bb); K.append(kk)
        if ci % 50 == 0 and old is None:
            print(f'{ci} of {len(C)} candidates  {time.time() - s:.0f} s', flush=True)
            np.savez_compressed(out, cand=np.array(C), i=np.array(I), t=np.array(T), box=np.array(B), kp=np.array(K))
    np.savez_compressed(out, cand=np.array(C), i=np.array(I), t=np.array(T), box=np.array(B), kp=np.array(K))
    print('done', len(C), 'candidates', reused, 'reused', len(T), 'pictures', round(time.time() - s), 's')


if __name__ == '__main__':
    main()
