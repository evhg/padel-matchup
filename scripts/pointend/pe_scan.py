"""Small frames for orientation only (640 x 360, never for a decision): a 3-column grid at the given times.
usage: pe_scan.py <out.png> <t0> <t1> <step>"""
import sys, subprocess, numpy as np, cv2
import os
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))   # the local work folder (film, store files)
V = os.path.join(PE_HOME, 'film', 'video.mov'); out = sys.argv[1]; t0, t1, st = map(float, sys.argv[2:5])
ims = []; t = t0
while t <= t1 + 1e-6:
    p = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{t:.3f}', '-i', V, '-frames:v', '1', '-vf', 'scale=640:360',
                        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True)
    im = cv2.convertScaleAbs(np.frombuffer(p.stdout, np.uint8).reshape(360, 640, 3), alpha=1.25, beta=-70).copy()
    cv2.putText(im, f'{t:.2f}', (6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2); ims.append(im); t += st
while len(ims) % 3: ims.append(np.zeros_like(ims[0]))
cv2.imwrite(out, np.vstack([np.hstack(ims[i:i + 3]) for i in range(0, len(ims), 3)])); print(out, len(ims))
