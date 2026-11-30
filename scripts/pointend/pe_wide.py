"""Wide frames for orientation only (shrunk to 960 px wide; never for a decision): a 2 x N grid at the given times.
usage: pe_wide.py <out.png> <t> [t ...]"""
import sys, subprocess, numpy as np, cv2
import os
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))   # the local work folder (film, store files)
V = os.path.join(PE_HOME, 'film', 'video.mov'); out = sys.argv[1]; ts = [float(x) for x in sys.argv[2:]]
ims = []
for t in ts:
    p = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{t:.3f}', '-i', V, '-frames:v', '1', '-vf', 'scale=960:540',
                        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True)
    im = cv2.convertScaleAbs(np.frombuffer(p.stdout, np.uint8).reshape(540, 960, 3), alpha=1.25, beta=-70).copy()
    cv2.putText(im, f'{t:.2f}', (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2); ims.append(im)
while len(ims) % 2: ims.append(np.zeros_like(ims[0]))
cv2.imwrite(out, np.vstack([np.hstack(ims[i:i + 2]) for i in range(0, len(ims), 2)])); print(out)
