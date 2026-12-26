"""Tests of the free rehearsal (rehearse.sh, rehearse.py): what it reads from the images and from the code, and the one line at its end. Standard library only, no ffmpeg, no net.
run: python scripts/highlights/modal/test_rehearse.py"""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
import rehearse as R

n = 0


def check(ok, what):
    global n
    if not ok: print('FAIL', what); sys.exit(1)
    n += 1


# ---------------------------------------------------------------- the lists come from fastreel.py
(system, py), apt, pip = R.layers(); src = open(f'{HERE}/fastreel.py').read()
check(system == 'ubuntu:24.04' and py == '3.12', ('the system and the Python', system, py)); check('ffmpeg' in apt and 'nodejs' in apt and len(apt) == len(set(apt)), apt)
names = [p for a, _ in pip for p in a]; check(all('==' in p and p.split('==')[0] in src and p.split('==')[1] in src for p in names), ('each package has its version, and it is in fastreel.py', names))
check([a for a, more in pip if '--force-reinstall' in more] == [['opencv-contrib-python==' + next(p for p in names if p.startswith('opencv-contrib')).split('==')[1]]], ('OpenCV with its extra modules goes on last', pip))
said = subprocess.run([sys.executable, '-I', f'{HERE}/rehearse.py', 'lists'], capture_output=True, text=True); check(said.returncode == 0 and said.stdout.endswith(f'PIPS={len(pip)}\n'), said)

# ---------------------------------------------------------------- a filter graph in a text
known = {'scale', 'crop', 'overlay', 'null', 'format', 'split', 'fade'}; f = lambda t: R.filters_in(t, known)
check(f('scale=1920:-2:flags=lanczos,crop=w=10:h=20') == {'scale': {'flags'}, 'crop': {'w', 'h'}}, f('scale=1920:-2:flags=lanczos,crop=w=10:h=20'))
check(f("[0:v]split[a][b];[a][b]overlay=x='if(gt(t,1),2,3)':y=" + R.HOLE + '[v]') == {'split': set(), 'overlay': {'x', 'y'}}, 'labels, a quoted sum, a hole')
check(f('scale=2,nosuchfilter=a=1').keys() == {'scale', 'nosuchfilter'}, 'a filter that this ffmpeg does not have is still asked for')
check(not f('the scale of the film') and not f('null') and not f('stream=width,height') and not f('a/b=c'), 'plain words are no filter graph')
files = {os.path.basename(p) for p in R.files_of_the_job()}; check({'fastreel.py', 'film_clips.py', 'reel_colour.py', 'share.py'} <= files and 'local_reel.py' not in files, sorted(files))
F, E, B, O = R.asked(known); check('libx264' in E and 'aac' in E and 'filter_complex' in O and len(F) >= 6, (sorted(E), len(O), sorted(F)))

check(not any('tallpan' in f for f in files) and set(R.LEFT_OUT) == {('test_tallpan.py', 'EndToEnd')}, ('the one test that stays away is of a tool that the job does not start', R.LEFT_OUT))

# ---------------------------------------------------------------- the one line at the end
with tempfile.TemporaryDirectory() as d:
    os.makedirs(f'{d}/w/home/fonts'); [open(f'{d}/w/home/fonts/BarlowCondensed-{w}.ttf', 'w').write('x') for w in ('Medium', 'SemiBold', 'Bold', 'ExtraBold', 'ExtraBoldItalic')]      # so that nothing is fetched
    def put(name, text): open(f'{d}/{name}', 'w').write('#!/bin/bash\n' + text); os.chmod(f'{d}/{name}', 0o755)
    put('ffmpeg', 'echo ffmpeg version 0\n'); put('python', '[ "$2" = "$BREAK" ] && { echo "$HOME/x is broken"; exit 1; }; echo fine\n')
    def go(brk): return subprocess.run(['bash', f'{HERE}/rehearse.sh', '--local'], capture_output=True, text=True, env=dict(os.environ, REHEARSE_DIR=f'{d}/w', HL_PYTHON=f'{d}/python', FFBIN=d, BREAK=brk, REHEARSE_MODEL='0', HOME='/home/some-person'))
    r = go('nothing'); check(r.returncode == 0 and r.stdout.splitlines()[-1] == 'REHEARSAL OK', r)
    r = go('film'); check(r.returncode == 1 and r.stdout.splitlines()[-1] == 'REHEARSAL FAILED: made-up film' and '-- Python tests: ok' in r.stdout, r); check('~/x is broken' in r.stdout and 'some-person' not in r.stdout, ('the home folder is not in the log', r.stdout))
print(f'ok {n} checks')
