"""Tests of the free rehearsal (rehearse.sh, rehearse.py): what it reads from the images and from the code, and the one line at its end. Standard library only, no ffmpeg, no net.
run: python scripts/highlights/modal/test_rehearse.py"""
import contextlib, io, os, subprocess, sys, tempfile, types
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
said = subprocess.run([sys.executable, '-I', f'{HERE}/rehearse.py', 'lists'], capture_output=True, text=True, env=dict(os.environ, KICKSMASH_SCORE_PAYLOAD=HERE)); check(said.returncode == 0 and 'procps' in said.stdout and 'procps' not in apt, ('with a folder of the score module its image counts too', said))

# ---------------------------------------------------------------- the ffmpeg of the images
J = R.job(); version, command = R.setup(); check((version, command) == (J.FFMPEG_VERSION, J.FFMPEG_SETUP) and f'FFMPEG_VERSION={version}\n' in said.stdout and "FFMPEG_SETUP='set -e; " in said.stdout and {'curl', 'ca-certificates', 'xz-utils'} <= set(apt), 'the rehearsal installs it with the command of the images')
apt_, put, late = ('apt_install', ('ffmpeg',), {}), ('run_commands', (command,), {}), ('apt_install', ('ffmpeg', 'x'), {}); keep = R.job
for did, good in (([apt_, put], True), ([apt_], False), ([put, apt_], False), ([apt_, put, late], False), ([], False)):
    fake = types.SimpleNamespace(**{k: R.Image([apt_, put]) for k in ('base', 'image', 'sound_image', 'who_image', 'score_image')}, reader_image=R.Image(did), FFMPEG_VERSION=version, FFMPEG_SETUP=command); R.job = lambda: fake
    try: R.setup(); why = ''
    except SystemExit as e: why = str(e)
    check((why == '') == good and (good or why == 'FAIL reader_image does not have the pinned ffmpeg'), ('an image without it is a failure', did, why))
R.job = keep
import hashlib, shutil, tarfile
if shutil.which('sha256sum') and shutil.which('curl') and shutil.which('xz'):      # the command itself, with a made-up archive and folders of its own: no net, and nothing of this computer changes
    with tempfile.TemporaryDirectory() as d:
        top = J.FFMPEG_URL.split('/')[-1][:-len('.tar.xz')]
        def archive(v):
            os.makedirs(f'{d}/a/{top}/bin', exist_ok=True); [(open(f'{d}/a/{top}/bin/{p}', 'w').write(f'#!/bin/sh\necho "{p} version {v} Copyright"\n'), os.chmod(f'{d}/a/{top}/bin/{p}', 0o755)) for p in ('ffmpeg', 'ffprobe', 'ffplay')]
            with tarfile.open(f'{d}/f.tar.xz', 'w:xz') as t: t.add(f'{d}/a/{top}', top)
            return hashlib.sha256(open(f'{d}/f.tar.xz', 'rb').read()).hexdigest()
        def put_in(sum_):
            for x in ('local', 'bin'): shutil.rmtree(f'{d}/{x}', ignore_errors=True); os.makedirs(f'{d}/{x}')
            os.makedirs(f'{d}/t', exist_ok=True); c = command.replace(J.FFMPEG_URL, f'file://{d}/f.tar.xz').replace(J.FFMPEG_SHA256, sum_).replace('/usr/local/bin/', f'{d}/local/').replace('/usr/bin/', f'{d}/bin/'); check('/usr/' not in c, c)
            r = subprocess.run(['sh', '-c', c], capture_output=True, text=True, env=dict(os.environ, PATH=f"{d}/local:{os.environ['PATH']}", TMPDIR=f'{d}/t')); return r, sorted(os.listdir(f'{d}/local')), {x: os.path.realpath(f'{d}/bin/{x}') for x in sorted(os.listdir(f'{d}/bin'))}
        r, local, links = put_in(archive(version)); check(r.returncode == 0 and local == ['ffmpeg', 'ffprobe'] and links == {p: os.path.realpath(f'{d}/local/{p}') for p in local} and os.listdir(f'{d}/t') == [], ('the two programs, and the name in /usr/bin leads to the same one', r, local, links))
        r, local, links = put_in(J.FFMPEG_SHA256); check(r.returncode != 0 and local == [] and links == {}, ('another file than the one with the sum: nothing is installed, and the image is not made', r, local))
        r, local, links = put_in(archive('6.1.1')); check(r.returncode != 0, ('programs that say another version: the image is not made', r))

# ---------------------------------------------------------------- a filter graph in a text
known = {'scale', 'crop', 'overlay', 'null', 'format', 'split', 'fade'}; f = lambda t: R.filters_in(t, known)
check(f('scale=1920:-2:flags=lanczos,crop=w=10:h=20') == {'scale': {'flags'}, 'crop': {'w', 'h'}}, f('scale=1920:-2:flags=lanczos,crop=w=10:h=20'))
check(f("[0:v]split[a][b];[a][b]overlay=x='if(gt(t,1),2,3)':y=" + R.HOLE + '[v]') == {'split': set(), 'overlay': {'x', 'y'}}, 'labels, a quoted sum, a hole')
check(f('scale=2,nosuchfilter=a=1').keys() == {'scale', 'nosuchfilter'}, 'a filter that this ffmpeg does not have is still asked for')
check(not f('the scale of the film') and not f('null') and not f('stream=width,height') and not f('a/b=c'), 'plain words are no filter graph')
files = {os.path.basename(p) for p in R.files_of_the_job()}; check({'fastreel.py', 'film_clips.py', 'reel_colour.py', 'share.py'} <= files and 'local_reel.py' not in files, sorted(files))
F, E, B, O = R.asked(known); check('libx264' in E and 'aac' in E and 'filter_complex' in O and len(F) >= 6, (sorted(E), len(O), sorted(F)))

check(all(f in O.get(o, ()) for o, f in (('x264-params', 'render.py'), ('max_error_rate', 'film_clips.py'), ('force_key_frames', 'share.py'))), ('an option with a hyphen, and a list of options with no input and no encoder', O))
check(not any('tallpan' in f for f in files) and set(R.LEFT_OUT) == {('test_tallpan.py', 'EndToEnd')}, ('the one test that stays away is of a tool that the job does not start', R.LEFT_OUT))

# ---------------------------------------------------------------- what stops a rehearsal that looks at nothing
def heard(f, *a):
    with contextlib.redirect_stdout(io.StringIO()) as o: r = f(*a)
    return r, o.getvalue()
keep = R.lines, R.asked; R.lines = lambda *a: [' .. scale V->V x', ' V..... libx264 x', '-crf x']
for found, code in ((({'scale': (set(), {'a.py'})}, {}, {}, {}), 1), (({}, {}, {}, {}), 1)):
    R.asked = lambda known: found; r = heard(R.check_ffmpeg); check(r[0] == code and 'finds too few filters and encoders and bitstream filters and options' in r[1], ('a search that finds almost nothing in the code is a failure, not a pass', r))
R.lines, R.asked = keep
keep = R.MEASURES; fine, off, torn = lambda D: ('49151', []), lambda D: ('43105', ['43105 and not 49151']), lambda D: 1 / 0      # one wrong number fails, and so does a measurement that gives no answer; the others still run
for m, code, words in (([fine], 0, 'ok 1 measurements'), ([off, fine], 1, 'FAIL this ffmpeg gives other numbers: <lambda>: 43105 and not 49151'), ([torn, fine], 1, 'ZeroDivisionError')):
    R.MEASURES = m; r = heard(R.check_numbers); check(r[0] == code and words in r[1].splitlines()[-1] and r[1].count('49151') >= 1, r)
R.MEASURES = keep; check([f.__name__ for f in R.MEASURES] == ['lime', 'veil', 'turned', 'times'], 'the measurements')
was = R.job, dict(os.environ); load = lambda word: f'[ "${{HF_HUB_OFFLINE:-0}}" = {word} ] # from_pretrained'; net, env, none = ('run_commands', (load(0),), {}), ('env', ({'HF_HUB_OFFLINE': '1'},), {}), ('run_commands', (load(1),), {})
for did, preset, code, words in (([net, env, none], None, 0, 'and then without the net'), ([net, env, none], '1', 0, 'and then without the net'), ([net, net], None, 1, 'once from the net and once without'), ([net], None, 1, 'once from the net and once without'), ([env, none], None, 1, 'once from the net and once without'), ([], None, 1, 'once from the net and once without'), ([none, env, none], None, 1, 'does not load from the net')):
    os.environ.pop('HF_HUB_OFFLINE', None)
    if preset: os.environ.update(HF_HUB_OFFLINE=preset, TRANSFORMERS_OFFLINE=preset)
    R.job = lambda: types.SimpleNamespace(who_image=R.Image(did)); r = heard(R.model); check(r[0] == code and words in r[1], ('the model is loaded from the net and without it, also when this shell has HF_HUB_OFFLINE=1', did, preset, r))
R.job = was[0]; os.environ.clear(); os.environ.update(was[1])

# ---------------------------------------------------------------- one Python for each image
later = ''
if hasattr(sys, 'stdlib_module_names'):
    N = R.needs(); check(set(N) == {'image', 'who_image', 'reader_image', 'sound_image', 'score_image'} and N['score_image'] == ({'score_door'}, {}), sorted(N)); check('transformers' in N['who_image'][1] and 'anthropic' in N['reader_image'][1] and not N['sound_image'][1] and {'cv2', 'numpy', 'rembg', 'kokoro_onnx'} <= set(N['image'][1]) and 'film_clips' in N['image'][0], N)
    check({(i, f) for i, (_, p) in N.items() if i == 'image' for m, fs in p.items() if m.split('.')[0] in ('torch', 'transformers', 'anthropic') for f in fs} == set(R.NOT_THERE), 'every file that asks the image of the pictures for torch, transformers or anthropic is known, with its reason')
    bad = R.needs(src + "\n\n@app.function(image=image)\ndef new(x):\n    return helper(x)\ndef helper(x):\n    import torch.nn\n"); check('fastreel.py' in bad['image'][1]['torch.nn'] and ('image', 'fastreel.py') not in R.NOT_THERE, 'a new function that imports torch on the image that has none')
    top = R.needs(src.replace('\nimport modal, os', '\nimport numpy\ntry: import nosuch.part\nexcept ImportError: pass\nimport modal, os', 1)); check(all(top[i][1][m] >= {'fastreel.py'} for i in top for m in ('numpy', 'nosuch.part')) and not any('modal' in p for _, p in top.values()), ('what fastreel.py imports at its top every image needs, but for modal', top['sound_image']))
    cls = R.needs(src.replace('\nclass Report:\n', '\nclass Report:\n    import torch.nn\n', 1)); check('fastreel.py' in cls['image'][1]['torch.nn'] and 'fastreel.py' not in N['image'][1]['torch.nn'] and 'torch.nn' not in cls['sound_image'][1], 'a class of fastreel.py counts for the image whose function uses it, and for no other')
    check(N['image'][1].get('PIL.features') == {'script_fonts.py'}, 'from PIL import features: a module of its own')
    keep = R.HL
    with tempfile.TemporaryDirectory() as d:      # a file of local_site: what it imports counts, a program whose name it knows is not started
        os.makedirs(f'{d}/local_site'); open(f'{d}/local_site/sitecustomize.py', 'w').write("import nosuch\nx = 'other.py'\n"); open(f'{d}/other.py', 'w').write('import torch\n'); R.HL = d
        try: got = R.needs("@app.function(image=sound_image)\ndef f(): return 'local_site/sitecustomize.py'\n")
        finally: R.HL = keep
    check(got == {'sound_image': (set(), {'nosuch': {'sitecustomize.py'}})}, got)
    keep = R.needs
    with tempfile.TemporaryDirectory() as d:      # a real Python for the one image that has no package: no net
        for packs, code, words in (({'nosuchpackage': {'a.py'}}, 1, 'sound_image cannot import nosuchpackage (a.py): ModuleNotFoundError'), ({'json': {'a.py'}}, 0, 'ok each image')):
            R.needs = lambda: {'sound_image': (set(), packs)}; r = heard(R.images, d, ('sound_image',)); check(r[0] == code and words in r[1], r)
    R.needs = keep
else: later = ' (one Python for each image: not here, this Python is older than 3.10)'

import json      # what runs in the Python of an image
def tried(d, *names): r = subprocess.run([sys.executable, '-c', R.TRY, d, json.dumps(names)], capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1')); check(r.returncode == 0, r); return json.loads(r.stdout.splitlines()[-1])
with tempfile.TemporaryDirectory() as d:
    os.makedirs(f'{d}/pack'); open(f'{d}/pack/__init__.py', 'w').write('word = 1\n'); open(f'{d}/pack/part.py', 'w').write(''); open(f'{d}/pack/torn.py', 'w').write('import nosuch\n')
    got = tried(d, 'json', 'pack.part', 'pack.word', 'pack.none', 'pack.torn', 'nosuch.part'); check(set(got) == {'pack.none', 'pack.torn', 'nosuch.part'} and "'nosuch'" in got['pack.torn'], ('a module of a package, a name in it, and neither', got))
    open(f'{d}/cv2.py', 'w').write(''); check(list(tried(d, 'json')) == ['cv2.ximgproc'], 'an image with OpenCV has its contrib modules'); open(f'{d}/cv2.py', 'w').write('ximgproc = 1\n'); check(tried(d, 'json') == {}, 'and this one has')

# ---------------------------------------------------------------- the packages that the checks run with
with tempfile.TemporaryDirectory() as d:
    for m in ('numpy', 'scipy', 'cv2', 'onnxruntime', 'PIL', 'rembg', 'rtmlib', 'kokoro_onnx', 'soundfile', 'sklearn', 'skimage', 'pymatting', 'numba', 'phonemizer', 'espeakng_loader'): open(f'{d}/{m}.py', 'w').write("__version__ = '1'\n")
    def program(p, v): open(f'{d}/{p}', 'w').write(f'#!/bin/bash\necho {p} version {v} Copyright; for i in {{1..20000}}; do echo {p} says $i; done\n'); os.chmod(f'{d}/{p}', 0o755)
    program('ffmpeg', version); program('ffprobe', version)
    def look(*how): return subprocess.run([sys.executable, '-S', f'{HERE}/rehearse.py', 'versions', *how], capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=d, PATH=d + os.pathsep + os.environ['PATH'], PYTHONDONTWRITEBYTECODE='1'))
    r = look(); check(r.returncode == 1 and 'no contrib modules' in r.stdout.splitlines()[-1], ('OpenCV without cv2.ximgproc', r)); open(f'{d}/cv2.py', 'a').write('ximgproc = 1\n')
    r = look(); check(r.returncode == 0 and f'ffmpeg version {version} Copyright\n' in r.stdout and ' says ' not in r.stdout and r.stdout.splitlines()[-1].endswith('; ffmpeg is the one of the images'), ('one line of an ffmpeg that says much', r))
    for p in ('ffmpeg', 'ffprobe'):
        program(p, '6.1.1-3ubuntu5'); r = look(); check(r.returncode == 1 and r.stdout.splitlines()[-1] == f'FAIL {p} is not the one of the images, {version}' and f'{p} version 6.1.1-3ubuntu5' in r.stdout, ('another ffmpeg than the one of the images', r)); r = look('local'); check(r.returncode == 0 and f'{p} version 6.1.1-3ubuntu5' in r.stdout, ('but on a computer with its own it is said only', r)); program(p, version)
    os.remove(f'{d}/phonemizer.py'); r = look(); check(r.returncode == 1 and 'phonemizer does not load' in r.stdout, r)

# ---------------------------------------------------------------- the one line at the end
src_sh = open(f'{HERE}/rehearse.sh').read(); check('sh -c "$FFMPEG_SETUP"' in src_sh and 'github.com/BtbN' not in src_sh + open(f'{HERE}/rehearse.py').read() and src_sh.index('step "pinned ffmpeg"') > src_sh.index('step "apt packages"'), 'the shell runs the command of the images, after the packages of apt, and has no copy of it')
with tempfile.TemporaryDirectory() as d:
    os.makedirs(f'{d}/w/home/fonts'); [open(f'{d}/w/home/fonts/BarlowCondensed-{w}.ttf', 'w').write('x') for w in ('Medium', 'SemiBold', 'Bold', 'ExtraBold', 'ExtraBoldItalic')]      # so that nothing is fetched
    def put(name, text): open(f'{d}/{name}', 'w').write('#!/bin/bash\n' + text); os.chmod(f'{d}/{name}', 0o755)
    put('ffmpeg', 'echo ffmpeg version 0\n'); put('python', '[ "$2" = "$BREAK" ] && { echo "$HOME/x is broken"; exit 1; }; echo fine\n')
    os.makedirs(f'{d}/w/images/image/bin'); open(f'{d}/w/images/image/bin/python', 'w').write('#!/bin/bash\necho the Python of the image: $2\n'); os.chmod(f'{d}/w/images/image/bin/python', 0o755)
    def go(brk, model='0', images='0', **half): return subprocess.run(['bash', f'{HERE}/rehearse.sh', '--local'], capture_output=True, text=True, env=dict(os.environ, REHEARSE_DIR=f'{d}/w', HL_PYTHON=f'{d}/python', FFBIN=d, BREAK=brk, REHEARSE_MODEL=model, REHEARSE_IMAGES=images, HOME='/home/some-person', **half))
    r = go('nothing'); check(r.returncode == 0 and r.stdout.splitlines()[-1] == 'REHEARSAL OK (skipped: one Python for each image; man/woman model)', r); check('-- man/woman model: skipped, REHEARSE_MODEL=1 loads it' in r.stdout and '-- one Python for each image: skipped, ' in r.stdout and 'the Python of the image' not in r.stdout, r)
    r = go('nothing', '1', '1'); check(r.returncode == 0 and r.stdout.splitlines()[-1] == 'REHEARSAL OK' and 'skipped' not in r.stdout and 'the Python of the image: film' in r.stdout, r)
    r = go('versions'); check(r.returncode == 1 and r.stdout.splitlines()[-1] == 'REHEARSAL FAILED: versions', r); r = go('images', '0', '1'); check(r.stdout.splitlines()[-1] == 'REHEARSAL FAILED: one Python for each image' and 'the Python of the image' not in r.stdout, r)
    r = go('film'); check(r.returncode == 1 and r.stdout.splitlines()[-1] == 'REHEARSAL FAILED: made-up film' and '-- Python tests: ok' in r.stdout, r);
    r = go('tests', REHEARSE_TESTS='0'); check(r.returncode == 0 and r.stdout.splitlines()[-1] == 'REHEARSAL OK (skipped: one Python for each image; man/woman model; Python tests)' and '-- made-up film: ok' in r.stdout, ('the half without the tests', r))
    r = go('film', REHEARSE_FILM='0'); check(r.returncode == 0 and r.stdout.splitlines()[-1] == 'REHEARSAL OK (skipped: one Python for each image; man/woman model; made-up film)' and '-- Python tests: ok' in r.stdout, ('the half without the film', r)); r = go('film')
    r = go('nothing', REHEARSE_FILM='0', REHEARSE_TEST_PART='2/3'); check(r.returncode == 0 and r.stdout.splitlines()[-1] == 'REHEARSAL OK (skipped: one Python for each image; man/woman model; made-up film; the Python tests outside part 2/3)', ('a part of the tests is named in the last line', r)); r = go('film')
    check('~/x is broken' in r.stdout and 'some-person' not in r.stdout, ('the home folder is not in the log', r.stdout))
jobs = [[str(i)] for i in range(10)]; parts = [R.part(jobs, f'{k}/3')[0] for k in (1, 2, 3)]
check(sorted(sum(parts, [])) == sorted(jobs) and [len(x) for x in parts] == [4, 3, 3] and parts[0][:2] == [['0'], ['3']] and R.part(jobs, '') == (jobs, '') and R.part(jobs, '2/3')[1] == ' (part 2 of 3: 3 of 10 runs)', ('the parts hold every run once, the first runs spread over them', parts))
for bad in ('0/3', '4/3', '2', 'a/b', '1/0'):
    try: R.part(jobs, bad); check(False, ('a wrong part is refused', bad))
    except SystemExit as e: check('REHEARSE_TEST_PART' in str(e), e)
print(f'ok {n} checks{later}')
