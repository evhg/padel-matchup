"""Tests of join_parts.py: twelve made-up parts, each with a white picture and a tone at the same moment, joined by ffmpeg.
run: python scripts/highlights/test_join_parts.py      (ffmpeg and numpy; about 5 seconds)"""
import os, subprocess, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import join_parts

n = [0]
def check(ok, what):
    n[0] += 1
    if not ok: print('FAIL', what); sys.exit(1)

g = join_parts.sound_graph([6.5, 20.95])
check(g.count('atrim=0:') == 2 and 'atrim=0:20.950000' in g and '[1:a]' in g and '[2:a]' in g, 'each part has its own length')
check(g.endswith('[a0][a1]concat=n=2:v=0:a=1[a]'), 'the parts are joined in order')

N, AT = 12, 0.5      # the flash and the tone of each part start here, s
ff = lambda *a: subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *a], check=True)
with tempfile.TemporaryDirectory() as d:
    parts = []
    for i in range(N):      # as render.py writes a part: 30000/1001 frames a second, the sound a little longer than the picture
        p = f'{d}/{i:02d}.mp4'; parts.append(p)
        ff('-f', 'lavfi', '-t', '1.42', '-i', 'color=black:s=64x64:r=30000/1001', '-f', 'lavfi', '-t', '1.45', '-i', 'sine=f=1000:r=48000',
           '-vf', f"drawbox=c=white:t=fill:enable='between(t,{AT},{AT + .3})'", '-af', f"volume='if(between(t,{AT},{AT + .3}),1,0)':eval=frame,asetnsamples=64",
           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', p)
    open(f'{d}/list.txt', 'w').write(''.join(f"file '{p}'\n" for p in parts))
    def late(out):
        """For each part: how much later its tone starts than its white picture, s."""
        raw = lambda *a: subprocess.run(['ffmpeg', '-v', 'error', '-i', out, *a, '-'], capture_output=True, check=True).stdout
        v = np.frombuffer(raw('-vf', 'fps=200,scale=1:1,format=gray', '-f', 'rawvideo'), np.uint8) > 128
        a = np.abs(np.frombuffer(raw('-ac', '1', '-ar', '8000', '-f', 's16le'), np.int16).astype(float)); a = a[:len(a) // 40 * 40].reshape(-1, 40).max(1) > 1000
        up = lambda x: (np.flatnonzero(np.diff(x.astype(int)) == 1) + 1) / 200
        fv, fa = up(v), up(a); check(len(fv) == N and len(fa) == N, f'{N} flashes and {N} tones, not {len(fv)} and {len(fa)}'); return fa - fv
    ff('-f', 'concat', '-safe', '0', '-i', f'{d}/list.txt', '-c', 'copy', f'{d}/old.mp4'); old = late(f'{d}/old.mp4')
    check(old[-1] - old[0] > 0.15, f'the plain copy drifts, as on the real reel: {old.round(3)}')
    join_parts.join(parts, f'{d}/list.txt', f'{d}/new.mp4'); new = late(f'{d}/new.mp4')
    check(np.ptp(new) < 0.045, f'no drift from the first part to the last: {new.round(3)}')
    check(np.abs(new).max() < 0.05, f'each tone starts with its picture: {new.round(3)}')
    check(abs(join_parts.length(f'{d}/new.mp4') - sum(map(join_parts.length, parts))) < 0.06, 'the reel is as long as its parts together')
print(f'ok {n[0]} checks')
