"""Tests of join_parts.py: made-up parts, each with a white picture and a tone at the same moment, joined by ffmpeg.
run: python scripts/highlights/test_join_parts.py      (ffmpeg and numpy; about 10 seconds)"""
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
g = join_parts.sound_graph([6.5, 2.0], [1])
check('[1:a]' in g and '[2:a]' not in g and 'anullsrc=r=48000:cl=stereo,atrim=0:2.000000' in g, 'a part with no sound: silence as long as the part')
try: join_parts.join([], 'none.txt', 'none.mp4'); check(False, 'no part must be an error')
except ValueError as e: check('no part' in str(e), e)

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
    def starts(out):
        """When each white picture and each tone of a file starts, s."""
        raw = lambda *a: subprocess.run(['ffmpeg', '-v', 'error', '-i', out, *a, '-'], capture_output=True, check=True).stdout
        v = np.frombuffer(raw('-vf', 'fps=200,scale=1:1,format=gray', '-f', 'rawvideo'), np.uint8) > 128
        a = np.abs(np.frombuffer(raw('-ac', '1', '-ar', '8000', '-f', 's16le'), np.int16).astype(float)); a = a[:len(a) // 40 * 40].reshape(-1, 40).max(1) > 1000
        up = lambda x: (np.flatnonzero(np.diff(x.astype(int)) == 1) + 1) / 200
        return up(v), up(a)
    def late(out):
        """For each part: how much later its tone starts than its white picture, s."""
        fv, fa = starts(out); check(len(fv) == N and len(fa) == N, f'{N} flashes and {N} tones, not {len(fv)} and {len(fa)}'); return fa - fv
    ff('-f', 'concat', '-safe', '0', '-i', f'{d}/list.txt', '-c', 'copy', f'{d}/old.mp4'); old = late(f'{d}/old.mp4')
    check(old[-1] - old[0] > 0.15, f'the plain copy drifts, as on the real reel: {old.round(3)}')
    join_parts.join(parts, f'{d}/list.txt', f'{d}/new.mp4'); new = late(f'{d}/new.mp4')
    check(np.ptp(new) < 0.045, f'no drift from the first part to the last: {new.round(3)}')
    check(np.abs(new).max() < 0.05, f'each tone starts with its picture: {new.round(3)}')
    check(abs(join_parts.length(f'{d}/new.mp4') - sum(map(join_parts.length, parts))) < 0.06, 'the reel is as long as its parts together')

    # other parts: no sound at all, a sound that starts 0.4 s late, a sound that ends 0.6 s before the picture. Each is once the first, a middle and the last part.
    pic = ('-f', 'lavfi', '-t', '1.42', '-i', 'color=black:s=64x64:r=30000/1001'); white = ('-vf', f"drawbox=c=white:t=fill:enable='between(t,{AT},{AT + .3})'", '-c:v', 'libx264', '-pix_fmt', 'yuv420p')
    ff(*pic, *white, f'{d}/mute.mp4')
    ff(*pic, '-itsoffset', '0.4', '-f', 'lavfi', '-t', '1.0', '-i', 'sine=f=1000:r=48000', *white, '-af', f"volume='if(between(t,{AT},{AT + .3}),1,0)':eval=frame,asetnsamples=64", '-c:a', 'aac', '-ac', '2', f'{d}/late.mp4')
    ff(*pic, '-f', 'lavfi', '-t', '0.82', '-i', 'sine=f=1000:r=48000', *white, '-af', f"volume='if(between(t,{AT},{AT + .3}),1,0)':eval=frame,asetnsamples=64", '-c:a', 'aac', '-ac', '2', f'{d}/short.mp4')
    check(join_parts.has_sound(parts[0]) and not join_parts.has_sound(f'{d}/mute.mp4'), 'which part has a sound')
    for odd in ('mute', 'late', 'short'):
        for at in (0, 2, 3):
            P = parts[:3]; P.insert(at, f'{d}/{odd}.mp4'); open(f'{d}/odd.txt', 'w').write(''.join(f"file '{p}'\n" for p in P)); join_parts.join(P, f'{d}/odd.txt', f'{d}/odd.mp4')
            fv, fa = starts(f'{d}/odd.mp4'); want = np.delete(fv, at) if odd == 'mute' else fv
            check(len(fv) == 4 and len(fa) == len(want) and np.abs(fa - want).max() < 0.05, f'{odd} as part {at}: each tone starts with its own picture: {fv.round(3)} {fa.round(3)}')
            check(abs(join_parts.length(f'{d}/odd.mp4') - sum(map(join_parts.length, P))) < 0.06, f'{odd} as part {at}: the length')
print(f'ok {n[0]} checks')
