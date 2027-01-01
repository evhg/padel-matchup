"""The helper of rehearse.sh: a rehearsal of the reel job's machines without Modal, without a model and without a secret.

  python rehearse.py lists                 what the images install, read from fastreel.py: a line of shell for each layer (standard library only)
  python rehearse.py versions [local]      the versions that the checks run with; OpenCV without its extra modules is a failure, and so is another ffmpeg than the one of the images ("local": this computer's own is meant)
  python rehearse.py images <folder>       one Python for each image, from the pip list of that image alone, and in each one the modules that the functions of this image import
  python rehearse.py ffmpeg                is everything there that the job asks of ffmpeg? The list comes from the code, not from a person (`asked`). And does it give the numbers that the job counts on (`MEASURES`)?
  python rehearse.py film                  a made-up film through the picture code of the job
  python rehearse.py tests [names]         the Python tests of this folder, REHEARSE_CORES at the same time; REHEARSE_TEST_PART=2/3 runs the second third of the runs only, for a machine with little time; names, or REHEARSE_TEST_ONLY, choose the tests (`chosen`)
  python rehearse.py model                 the man/woman model as the image loads it: from the net, then without the net
Each one ends with a line that starts with "ok" or "FAIL", and its code says the same."""
import ast, os, re, subprocess, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); HL = os.path.dirname(HERE)


# ---------------------------------------------------------------- the images of fastreel.py
class Image:
    """Stands in for modal.Image and keeps what each image is made of."""
    def __init__(self, did=()): self.did = tuple(did)
    def __getattr__(self, name):
        if name.startswith('__'): raise AttributeError(name)
        return lambda *a, **k: Image(self.did + ((name, a, k),))


def job():
    """fastreel.py as a module, with nothing of Modal behind it."""
    any_ = types.SimpleNamespace; f = lambda *a, **k: (lambda fn: fn)
    modal = types.ModuleType('modal'); modal.App = lambda *a, **k: any_(function=f, local_entrypoint=f); modal.Volume = any_(from_name=lambda *a, **k: any_(reload=lambda: None, commit=lambda: None))
    modal.Secret = any_(from_dict=lambda *a, **k: None, from_name=lambda *a, **k: None); modal.Image = Image(); sys.modules['modal'] = modal
    for p in (HL, HERE):
        if p not in sys.path: sys.path.insert(0, p)
    import fastreel; return fastreel


def pip_of(a, k):
    """One pip_install of an image -> [its packages, its options]."""
    left = set(k) - {'index_url', 'extra_options'}
    if left: raise SystemExit(f'FAIL pip_install has an option that this rehearsal does not know: {sorted(left)}')
    return [list(a), ([] if not k.get('index_url') else ['--index-url', k['index_url']]) + k.get('extra_options', '').split()]


def layers():
    """-> (the Python of the images, the apt packages of all of them, the pip layers in their order: [packages, options])."""
    m = job(); images = [m.base, m.image, m.sound_image, m.who_image, m.reader_image, m.score_image]; py, apt, pip = set(), [], []
    for im in images:
        for name, a, k in im.did:
            if name == 'from_registry': py.add((a[0], k['add_python']))
            elif name == 'apt_install': apt += [x for x in a if x not in apt]
            elif name == 'pip_install':
                if pip_of(a, k) not in pip: pip.append(pip_of(a, k))
            elif name not in ('run_commands', 'env', 'add_local_dir', 'add_local_file'): raise SystemExit(f'FAIL an image has a layer that this rehearsal does not know: {name}')
    if len(py) != 1: raise SystemExit(f'FAIL the images have more than one system or Python: {sorted(py)}')
    return py.pop(), apt, pip


def setup():
    """-> (the version, the command) of the ffmpeg that the images pin (fastreel.FFMPEG_SETUP). An image that does not run this command behind what it needs (FFMPEG_APT), or that gets the one of apt again behind it, is a failure. The images are those that a function of fastreel.py names."""
    m = job()
    for name in sorted({'base', *re.findall(r'^@app\.function\(image=(\w+)', open(f'{HERE}/fastreel.py').read(), re.M)}):
        did = getattr(m, name).did; of = lambda kind, want: [i for i, (x, a, _) in enumerate(did) if x == kind and set(want) <= set(a)]; put = of('run_commands', [m.FFMPEG_SETUP]); first = of('apt_install', m.FFMPEG_APT)
        if not put or not first or first[0] > put[0] or max(of('apt_install', ['ffmpeg'])) > max(put): raise SystemExit(f'FAIL {name} does not have the pinned ffmpeg')
    return m.FFMPEG_VERSION, m.FFMPEG_SETUP


# ---------------------------------------------------------------- one Python for each image
# (the image, a file) whose functions need a package that the image does not have: they do not run there, and why. Everything else that an image cannot import is a failure.
NOT_THERE = {('image', 'sr.py'): 'render.py imports it only when SRMIX is over 0, and the job sets SRMIX=0 wherever it draws',
             ('image', 'ball_tracknet.py'): 'only ensure_ball4k_for_points of ball_4k.py uses it, and no step of the job calls that',
             ('image', 'who.py'): 'the step "make" names its files only; who.py runs in the step "players", on who_image',
             ('image', 'serve_reader.py'): 'the step "make" uses its arithmetic only; read_clip runs in the step "read_serve", on reader_image'}


def imports_and_files(tree):
    """-> (the modules that a piece of code imports, also inside its functions, and for "from a import b" also a.b: b can be a module of its own; the files of this folder that it names, as "x.py" or ".../x.py")."""
    mods, files = set(), set()
    for x in ast.walk(tree):
        if isinstance(x, ast.Import): mods |= {a.name for a in x.names}
        elif isinstance(x, ast.ImportFrom) and x.module: mods |= {x.module, *(f'{x.module}.{a.name}' for a in x.names if a.name != '*')}
        elif isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value) < 200: files |= set(re.findall(r'(?:^|/)(\w+)\.py$', x.value))
    return mods, files


def needs(src=None):
    """What the functions of each image import. -> {image: (the modules of this folder that fastreel.py itself imports there, {module of a package: the files that import it})}. A function of
    fastreel.py counts with every function and class of it that it uses on the same machine, and with every file of this folder that these import or start. What fastreel.py imports outside its
    functions and classes every image needs, but for `modal`, which Modal brings itself."""
    tree = ast.parse(src or open(f'{HERE}/fastreel.py').read()); defs = {d.name: d for d in tree.body if isinstance(d, (ast.FunctionDef, ast.ClassDef))}; top = imports_and_files(ast.Module([x for x in tree.body if x not in defs.values()], []))[0] - {'modal'}; std = sys.stdlib_module_names; read = {}
    def image_of(d): return next((k.value.id for c in d.decorator_list if isinstance(c, ast.Call) for k in c.keywords if k.arg == 'image'), None)
    def own(m): return any(os.path.exists(f'{HL}/{p}{m}.py') for p in ('', 'local_site/'))
    def file(m):
        if m not in read:
            f = next((f for f in (f'{HL}/{m}.py', f'{HL}/local_site/{m}.py') if os.path.exists(f)), None); mods, files = imports_and_files(ast.parse(open(f).read())) if f else (set(), set())
            read[m] = mods, files if f and 'local_site' not in f[len(HL):] else set()      # sitecustomize.py names a program to know it, and starts none
        return read[m]
    got = {}
    for name in [n for n, d in defs.items() if image_of(d)]:
        direct, packs = got.setdefault(image_of(defs[name]), (set(), {})); seen, todo, start = set(), [name], set()
        while todo:
            a = todo.pop()
            if a in seen: continue
            seen.add(a); mods, files = imports_and_files(defs[a]); mods |= top; start |= {m.split('.')[0] for m in mods} | files; direct |= {m for m in mods if own(m)}
            for m in mods:
                if not own(m.split('.')[0]) and m.split('.')[0] not in std: packs.setdefault(m, set()).add('fastreel.py')
            todo += [x.id for x in ast.walk(defs[a]) if isinstance(x, ast.Name) and x.id in defs and not image_of(defs[x.id])]      # one with an image of its own runs on another machine
        seen, todo = set(), list(start)
        while todo:
            f = todo.pop()
            if f in seen: continue
            seen.add(f); mods, files = file(f)
            for m in mods:
                if not own(m.split('.')[0]) and m.split('.')[0] not in std: packs.setdefault(m, set()).add(f'{f}.py')
            todo += [m.split('.')[0] for m in mods | files]
    return got


TRY = """import importlib.util, json, sys; sys.path[:0] = [sys.argv[1]]; bad = {}
def load(m):
    try: importlib.import_module(m)
    except ModuleNotFoundError as e:      # "from a import b": b is no module, so it has to be a name in a
        a, _, b = m.rpartition('.')
        if e.name != m or not a: raise
        getattr(importlib.import_module(a), b)
for m in json.loads(sys.argv[2]):
    try: load(m)
    except BaseException as e: bad[m] = f'{type(e).__name__}: {e}'[:300]
if importlib.util.find_spec('cv2') and not hasattr(importlib.import_module('cv2'), 'ximgproc'): bad['cv2.ximgproc'] = 'OpenCV has no contrib modules: the plain package lies over the other one'
print('\\n' + json.dumps(bad))"""


def images(folder, only=()):
    """Builds one Python for each image that a function runs on, from the pip layers of this image alone, and imports there what the functions of the image import: a module that only
    another image has is found here and not on Modal. -> the exit code"""
    import json, time
    m = job(); bad, used = [], set(); base = os.environ.get('REHEARSE_PYTHON') or sys.executable; env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    for im, (own, packs) in sorted(needs().items()):
        if only and im not in only: continue
        t0 = time.time(); py = f'{folder}/{im}/bin/python'; pips = [pip_of(a, k) for name, a, k in getattr(m, im).did if name == 'pip_install']
        subprocess.run([base, '-m', 'venv', '--clear', *([] if pips else ['--without-pip']), f'{folder}/{im}'], check=True)
        for names, more in pips:
            r = subprocess.run([py, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--only-binary', ':all:', *more, *names], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
            if r.returncode: print(r.stdout[-1500:]); bad.append(f'{im}: pip install {" ".join(names)[:200]}'); break
        else:
            t1 = time.time(); r = subprocess.run([py, '-c', TRY, HL, json.dumps(sorted(packs) + sorted(own))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
            if r.returncode: print(r.stdout[-1500:]); bad.append(f'{im}: the imports ended with code {r.returncode}'); continue
            no = json.loads(r.stdout.splitlines()[-1])
            for x, why in no.items():
                files = packs.get(x, set()) or {'fastreel.py'}; here = {f for f in files if (im, f) in NOT_THERE}; used |= {(im, f) for f in here}
                if files - here: bad.append(f'{im} cannot import {x} ({", ".join(sorted(files - here))}): {why}')
            print(f'{im}: {len(pips)} pip layers in {t1 - t0:.0f} s; {len(packs) + len(own) - len(no)} modules imported in {time.time() - t1:.0f} s: {" ".join(x for x in sorted(packs) + sorted(own) if x not in no) or "none"}', flush=True)
            for i, f in sorted(used):
                if i == im: print(f'  not there, and not needed: {" ".join(sorted(x for x in no if f in packs.get(x, ())))} of {f}: {NOT_THERE[i, f]}')
    old = [k for k in NOT_THERE if k not in used and (not only or k[0] in only)]
    if old: bad.append(f'NOT_THERE names what is not missing any more: {old}')
    if bad: print('FAIL ' + '; '.join(bad)); return 1
    print('ok each image can import what its functions import'); return 0


def versions(local=False):
    """What the checks run with. The ffmpeg has to be the one of the images, but for local. The packages of the images that nothing else here would miss are imported too. -> the exit code"""
    import importlib, platform; print('Python', sys.version.split()[0], platform.system(), platform.machine()); said, bad = [], []; want = setup()[0]
    if os.path.exists('/proc/cpuinfo'): cpu = open('/proc/cpuinfo').read(); print('processor:', ', '.join(dict.fromkeys(re.findall(r'^model name\s*: *(.*)', cpu, re.M))), [x for x in ('avx2', 'avx512f', 'avx512bw') if re.search(rf'\b{x}\b', cpu)])      # the machines of one cloud differ, and ffmpeg, numpy and OpenCV choose their code by it: a last digit can differ
    for p in ('ffmpeg', 'ffprobe'):
        got = lines(p, '-hide_banner', '-version')[0]; print(got)
        if not local and got.split()[:3] != [p, 'version', want]: bad.append(f'{p} is not the one of the images, {want}')
    for m in ('numpy', 'scipy', 'cv2', 'onnxruntime', 'PIL', 'rembg', 'rtmlib', 'kokoro_onnx', 'soundfile', 'sklearn', 'skimage', 'pymatting', 'numba', 'phonemizer', 'espeakng_loader'):
        try: said.append(f"{m} {getattr(importlib.import_module(m), '__version__', '')}".strip())
        except Exception as e: bad.append(f'{m} does not load ({type(e).__name__}: {e})'[:300])
    print(', '.join(said))
    if 'cv2' in sys.modules and not hasattr(sys.modules['cv2'], 'ximgproc'): bad.append('OpenCV has no contrib modules (cv2.ximgproc): the plain package lies over the other one')
    if bad: print('FAIL ' + '; '.join(bad)); return 1
    print('ok all packages load, and OpenCV has its contrib modules' + ('' if local else '; ffmpeg is the one of the images')); return 0


# ---------------------------------------------------------------- what the code asks of ffmpeg
def files_of_the_job():
    """fastreel.py, and every file of this folder that it names or imports, and what those name or import."""
    got, todo = {}, [f'{HERE}/fastreel.py']
    while todo:
        f = todo.pop(); src = got[f] = open(f).read(); tree = ast.parse(src); names = set()
        for x in ast.walk(tree):
            if isinstance(x, ast.Import): names |= {a.name for a in x.names}
            elif isinstance(x, ast.ImportFrom) and x.module: names.add(x.module)
            elif isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value) < 200: names |= set(re.findall(r'(?:^|/)(\w+)\.py$', x.value))
        todo += [p for p in (f'{HL}/{n}.py' for n in names) if os.path.exists(p) and p not in got and p not in todo]
    return got


HOLE = '\0'      # the part of a text that is known only in a run


def text_of(x, names={}):
    """The text of an expression, with HOLE for what is not in the source; None when it is no text. names: the texts that the file gives a name."""
    if isinstance(x, ast.Name) and x.id in names: return names[x.id]
    if isinstance(x, ast.Constant): return x.value if isinstance(x.value, str) else None
    if isinstance(x, ast.JoinedStr): return ''.join(v.value if isinstance(v, ast.Constant) else HOLE for v in x.values)
    if isinstance(x, ast.BinOp) and isinstance(x.op, (ast.Add, ast.Mod)):
        a, b = text_of(x.left), text_of(x.right)
        return None if a is None and b is None else (a or HOLE) + (b or HOLE) if isinstance(x.op, ast.Add) else a
    return None


def texts(tree):
    """Every text of a file once, the whole of a joined one, but no text that explains (a docstring)."""
    out, skip = [], set()
    for x in ast.walk(tree):
        if isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant): skip.add(id(x.value))
    def go(x):
        t = None if id(x) in skip else text_of(x)
        if t is not None: out.append(t)
        for c in ast.iter_child_nodes(x):
            if t is None or not isinstance(c, (ast.Constant, ast.JoinedStr, ast.BinOp)): go(c)
            elif not isinstance(c, ast.Constant): [go(d) for d in ast.iter_child_nodes(c) if isinstance(d, ast.FormattedValue)]
    go(tree); return out


def filters_in(t, known):
    """{filter: its options by name} of a text, when it is a filter graph: no space outside the quotes, and one filter that this ffmpeg knows."""
    s = re.sub(r"'[^']*'", HOLE, t.replace("\\'", '')); s = re.sub(r"'.*$", HOLE, s); s = re.sub(r'\\.', HOLE, s)
    if re.search(r'(^|:)stream=|^format=(duration|size|format_name)', s): return {}      # what ffprobe shall say
    if ' ' in s.strip() or '\n' in s or '/' in s.split('=')[0]: return {}
    got = {}
    for piece in re.split(r'[;,]', re.sub(r'\[[^\]]*\]', ',', s)):
        m = re.fullmatch(r'([a-z][a-z0-9_]*)(?:@\w+)?(?:=(.*))?', piece)
        if not m: continue
        got.setdefault(m[1], set()); parts = (m[2] or '').split(':'); got[m[1]] |= {o[1] for o in (re.match(r'([A-Za-z_]\w*)=', p) for p in parts) if o}
    sure = [n for n in got if n in known]; return got if sure and ('=' in s or '[' in s) else {}


def asked(known):
    """-> ({filter: (options, files)}, {encoder: files}, {bitstream filter: files}, {option of ffmpeg: files})."""
    F, E, B, O = {}, {}, {}, {}
    for f, src in files_of_the_job().items():
        name = os.path.basename(f); tree = ast.parse(src); own = {d.targets[0].id: text_of(d.value) for d in tree.body if isinstance(d, ast.Assign) and isinstance(d.targets[0], ast.Name) and text_of(d.value)}
        for t in texts(tree):
            for k, opts in filters_in(t, known).items(): x = F.setdefault(k, (set(), set())); x[0].update(opts); x[1].add(name)
        for x in ast.walk(tree):
            if not isinstance(x, (ast.List, ast.Tuple, ast.Call)): continue
            row = [text_of(v.value if isinstance(v, ast.Starred) else v, own) for v in (x.args if isinstance(x, ast.Call) else x.elts)]
            if not row or (row[0] or '') in ('python', 'node', 'cp', 'ffprobe', 'fc-list', 'ps') or not any(r and re.fullmatch(r'-(i|c:[av]|c|f|vf|af|map|ss|t|filter_complex|bsf:v|pix_fmt|frames:v|colorspace|x264-params|max_error_rate|force_key_frames)', r) for r in row): continue
            for a, b in zip(row, row[1:] + [None]):
                if a and re.fullmatch(r'-[a-z][\w-]*(:[\w:]+)?', a): O.setdefault(a[1:].split(':')[0], set()).add(name)
                if a in ('-c:v', '-c:a', '-c', '-codec:a', '-codec:v', '-vcodec', '-acodec') and b and HOLE not in b and b != 'copy': E.setdefault(b, set()).add(name)
                if a and a.startswith('-bsf') and b: [B.setdefault(p.split('=')[0], set()).add(name) for p in re.sub(r'\([^()]*\)', '', b.split('=')[0]).split(',')]
    return F, E, B, O


def lines(*cmd): return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.splitlines()


MAC_ONLY = {'h264_videotoolbox'}      # film_clips.has_chip asks ffmpeg for the video chip before it uses it


def check_ffmpeg():
    """What `asked` finds in the code against what this ffmpeg has. -> the exit code"""
    ff = lambda *a: lines('ffmpeg', '-hide_banner', *a); print(ff('-version')[0])
    known = {l.split()[1] for l in ff('-filters') if '->' in l and len(l.split()) > 2}; encoders = {l.split()[1] for l in ff('-encoders') if re.match(r' [VAS][.\w]{5} \w', l)}; bsfs = set(ff('-bsfs')[1:])
    F, E, B, O = asked(known); full = '\n'.join(ff('-h', 'full')); bad = []
    for k, (opts, where) in sorted(F.items()):
        if k not in known: bad.append(f'the filter {k} ({", ".join(sorted(where))})'); continue
        said = '\n'.join(ff('-h', f'filter={k}')); has = set(re.findall(r'^\s+-?(\w+)\s+\[?<', said, re.M)) | ({'enable'} if "'enable' option" in said else set()) | ({'eof_action', 'shortest', 'repeatlast'} if 'framesync AVOptions' in said else set())
        bad += [f'the option {o} of the filter {k} ({", ".join(sorted(where))})' for o in sorted(opts - has)]
    bad += [f'the encoder {k} ({", ".join(sorted(w))})' for k, w in sorted(E.items()) if k not in encoders and k not in MAC_ONLY]
    bad += [f'the bitstream filter {k} ({", ".join(sorted(w))})' for k, w in sorted(B.items()) if k not in bsfs]
    def option(k):      # in the help, also as -stdin for -nostdin; the few that the help leaves out are asked with a word that means nothing
        if re.search(rf'^\s*-({re.escape(k)}|{re.escape(re.sub("^no", "", k))})\b', full, re.M): return True
        return 'nrecognized option' not in subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-f', 'lavfi', '-i', 'color=s=16x16:d=0.1', f'-{k}', '16x16', '-f', 'null', '-'], capture_output=True, text=True).stderr
    bad += [f'the option -{k} ({", ".join(sorted(w))})' for k, w in sorted(O.items()) if not option(k)]
    print('filters:', ' '.join(sorted(F))); print('encoders:', ' '.join(sorted(E)), '| of the copy:', ' '.join(sorted(B))); print('options:', ' '.join(sorted(O)))
    low = [n for n, k in (('filters', F), ('encoders', E), ('bitstream filters', B), ('options', O)) if len(k) < {'filters': 40, 'encoders': 3, 'bitstream filters': 1, 'options': 30}[n]]
    if low: bad.append(f'(the search in the code finds too few {" and ".join(low)}: it does not read the code any more)')
    if bad: print('FAIL this ffmpeg does not have: ' + '; '.join(bad)); return 1
    print(f'ok {len(F)} filters with {sum(len(v[0]) for v in F.values())} options, {len(E)} encoders, {len(B)} bitstream filters and {len(O)} options of ffmpeg are there'); return 0


# ---------------------------------------------------------------- does ffmpeg give the numbers that the job counts on? An option can be there and do something else
LIME = (200, 241, 53)      # the lime of the house. With pixels of bt601 under the name of bt709 it is about (198, 226, 46)


def made(*args):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *args], capture_output=True)
    if r.returncode: raise RuntimeError(f"ffmpeg cannot make {os.path.basename(args[-1])}: {r.stderr.decode(errors='replace')[-400:]}")
    return r.stdout


def older(D):
    """For the tests of these checks: a folder with an ffmpeg that does not hear the names of the colours in its arguments, as 6.1 did not when it chose its filters. The real one does the rest. It goes first in the PATH."""
    import shutil
    with open(f'{D}/ffmpeg', 'w') as fh: fh.write(f'#!/bin/bash\na=(); while [ $# -gt 0 ]; do case "$1" in -colorspace|-color_primaries|-color_trc|-color_range) shift 2;; *) a+=("$1"); shift;; esac; done\nexec "{shutil.which("ffmpeg")}" "${{a[@]}}"\n')
    os.chmod(f'{D}/ffmpeg', 0o755); return D


def plain_ffmpeg(D):
    """For the tests: a folder with an ffmpeg that works without its code for the processor, where $NO_CHIP is set. The pictures of a part are encoded without loss, so what differs comes from the filters. It goes first in the PATH."""
    import shutil
    with open(f'{D}/ffmpeg', 'w') as fh: fh.write(f'#!/bin/bash\na=(); while [ $# -gt 0 ]; do case "$1" in -crf) a+=(-qp 0); shift 2;; *) a+=("$1"); shift;; esac; done\nexec "{shutil.which("ffmpeg")}" ${{NO_CHIP:+-cpuflags 0}} "${{a[@]}}"\n')
    os.chmod(f'{D}/ffmpeg', 0o755); return D


def middle(f, size, at=0.0):
    """R, G, B of the middle of a picture of a file, as its name (bt709) says: counted here from the stored numbers, because ffmpeg's own quick way to rgb is some levels off, and not the same in each build."""
    said = lines('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_space', '-of', 'csv=p=0', f); name = ''.join(said).strip().strip(',')
    if name != 'bt709': raise RuntimeError(f'{os.path.basename(f)} does not say that its colours are bt709, but "{name}"')
    w, h = size; raw = made('-ss', str(at), '-i', f, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-')
    if len(raw) != w * h * 3 // 2: raise RuntimeError(f'{os.path.basename(f)} is not {w}x{h}')
    half = h // 4 * (w // 2) + w // 4; y, u, v = (raw[h // 2 * w + w // 2] - 16) / 219, (raw[w * h + half] - 128) / 224, (raw[w * h * 5 // 4 + half] - 128) / 224
    return tuple(round(255 * x) for x in (y + 1.5748 * v, y - 0.18732 * u - 0.46812 * v, y + 1.8556 * u))


def drawn(w, seg, k):
    """One part that goes out (FINAL), drawn wide by render.py in the folder w at the scale k. -> R, G, B of its middle"""
    import json; json.dump({'points': [{'id': 'c0', 'serve_t': 0.5, 't0': 0.3, 't1': 1.2, 'end_t': 0.8}]}, open(f'{w}/points.json', 'w')); json.dump(seg, open(f'{w}/00-part.json', 'w'))
    env = dict(os.environ, SCALE=str(k), SRMIX='0', COUNTER='0', MISSING='skip', MARK='1', CLOCK_START='', FINAL=f'{w}/points.json', FINAL_SCORE='-'); env.pop('TALL', None)
    r = subprocess.run([sys.executable, f'{HL}/render.py', f'{w}/no-film.mp4', f'{w}/00-part.json', f'{w}/00-part.mp4'], capture_output=True, text=True, env=env)
    if r.returncode: raise RuntimeError(f'render.py does not draw a part ({os.path.basename(w)}): {(r.stderr or r.stdout)[-400:]}')
    return middle(f'{w}/00-part.mp4', (1920, 1080), 0.3)


def lime_of_a_part(D):
    """A card of the house's lime as a part: drawn larger and made small again, and with the look of the automatic reel drawn at the size that it has. -> {name: R, G, B}"""
    got = {}
    for name, k, look in (('drawn larger', 1.5, None), ('drawn at its size', 1, {'n': 35, 'wipe_in': 'round', 'wipe_out': 'round'})):
        w = f'{D}/part-{k}'; os.makedirs(w); made('-f', 'lavfi', '-i', f'color=0x{bytes(LIME).hex()}:s={int(1920 * k)}x{int(1080 * k)}:d=0.1,format=rgb24', '-frames:v', '1', f'{w}/card.png')
        got[f'a part {name}'] = drawn(w, {'kind': 'card', 'dur': 1.2, 'image': f'{w}/card.png', **({'look': look} if look else {})}, k)
    return got


def lime_of_an_opening(D):
    """A film of the lime whose file says bt709, as fight_open.py makes the opening, as a part: in a reel with the look, and in one that got no look after all (nobody could read the beat of its track). -> {name: R, G, B}"""
    got = {}; f = f'{D}/opening.mp4'
    made('-f', 'lavfi', '-i', f'color=0x{bytes(LIME).hex()}:s=1920x1080:r=30000/1001:d=0.7,format=rgb24', '-f', 'lavfi', '-i', 'sine=r=48000:d=0.7', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:range=tv', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-colorspace', 'bt709', '-color_range', 'tv', '-c:a', 'aac', f)
    for name, look in (('with the look', {'n': 20, 'wipe_in': 'round', 'wipe_out': 'round'}), ('without a look', None)):
        w = f'{D}/opening {name}'; os.makedirs(w); got[f'an opening {name}'] = drawn(w, {'kind': 'file', 'path': f, **({'look': look} if look else {})}, 1.5)
    return got


def lime_of_a_film(D):
    """A film of the house's lime whose file does not say its colours (a player and ffmpeg then take bt601), cut by the command of film_clips.py: 8 bits, 10 bits, and wider than the clean file. -> {name: R, G, B}"""
    import film_clips as fc; got = {}; was = fc.CLEAN_W
    for name, pix, width in (('8 bits', 'yuv420p', 640), ('10 bits', 'yuv420p10le', 640), ('made smaller', 'yuv420p', 320)):
        f = f'{D}/film-{pix}-{width}.mkv'; made('-f', 'lavfi', '-i', f'color=0x{bytes(LIME).hex()}:s=640x360:r=30:d=0.5,format=rgb24,scale=out_color_matrix=bt601:out_range=tv,format={pix}', '-c:v', 'ffv1', f); fc.CLEAN_W = width
        try: info = fc.probe(f); cmd = fc.cut_command(f, 0.0, 0.3, 9, info, f'{D}/big.mp4', f'{D}/small.mp4', f'{D}/seen.txt')
        finally: fc.CLEAN_W = was
        made(*cmd[cmd.index('-y') + 1:]); got[f'a cut film ({name})'] = middle(f'{D}/big.mp4', (width, width * 9 // 16)); got[f'its working copy ({name})'] = middle(f'{D}/small.mp4', (1920, 1080))
    return got


def lime(D):
    """The colours of the files that the job writes are those that their names say (film_clips.TO709), and each of these files says the name bt709 itself (`middle`). Each step that turns colours rounds exactly (film_clips.EXACT), so a file is 1 level
    off at the most, whatever the processor; 2 is the limit. Without the exact rounding it was up to 5, another number on each machine, and the fault of an older ffmpeg is 15."""
    said, bad = [], []
    for got, most in ((lime_of_a_part(D), 2), (lime_of_an_opening(D), 2), (lime_of_a_film(D), 2)):
        said += [f'{k} {v}' for k, v in got.items()]; bad += [f'the lime of {k} is {v} and not {LIME}' for k, v in got.items() if max(abs(a - b) for a, b in zip(v, LIME)) > most]
    return f'the lime is {LIME}: ' + ', '.join(said), bad


def veil(D):
    """The division with which reel_colour.filters takes a veil away, on 16 bits, cut out of the filters of a clip that has one, in each of the three colours. The numbers are so large that whole numbers of 32 bits do not hold them."""
    import reel_colour as rc; png = f'{D}/veil.png'; made('-f', 'lavfi', '-i', 'color=white:s=16x16:d=0.1,format=rgb48be', '-frames:v', '1', png)
    graph = rc.filters({'trc': 'arib-std-b67', 'used': [0.06, 0.48, 0.925], 'png': png}, (16, 16)); step = re.match(r"(?:'[^']*'|[^',;\[])+", graph.split('[lk0][lk1]')[1])[0]
    said, bad = [], []; plain = lambda n: f'color=black:s=16x16:d=0.1,format=gbrp16le,lutrgb=r={n}:g={n}:b={n}'; whole = lambda raw: [int.from_bytes(raw[i * 512:i * 512 + 2], 'little') for i in range(3)]      # 16 x 16 numbers of 2 bytes for each colour
    for a, b, want in ((45000, 60000, 49151), (20000, 60000, 21845), (60000, 45000, 65535), (0, 0, 65535)):
        got = whole(made('-f', 'lavfi', '-i', plain(a), '-f', 'lavfi', '-i', plain(b), '-filter_complex', step, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'gbrp16le', '-'))
        said.append(f'{a} / {b} = {got[0] if len(set(got)) == 1 else got}'); bad += [f'{a} / {b} is {got} (green, blue, red) and not {want}'] if got != [want] * 3 else []
    return f'{step}: ' + ', '.join(said), bad


def turned(D):
    """An HDR film of a phone that was held upright: its picture is turned by a note beside it. hdr.kind has to see the curve, or the reel is grey, and film_clips.probe the turn."""
    import film_clips as fc, hdr; f, t = f'{D}/flat.mp4', f'{D}/turned.mp4'; names = 'colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:range=limited'
    made('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=0.5,format=yuv420p10le,setparams=range=tv:color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc', '-c:v', 'libx265', '-preset', 'ultrafast', '-x265-params', f'log-level=error:pools=2:{names}', '-tag:v', 'hvc1', f)
    made('-display_rotation', '90', '-i', f, '-c', 'copy', t); said, bad = [], []
    for name, film, want in (('as it is', f, (320, 180, False)), ('turned', t, (180, 320, True))):
        i = fc.probe(film); got = (hdr.kind(film), i['trc'], (i['w'], i['h'], i['turned'])); said.append(f'{name} {got}'); bad += [f'an HLG film, {name}, is read as {got}'] if got != ('arib-std-b67', 'arib-std-b67', want) else []
    return ', '.join(said), bad


def times(D):
    """The times of the pictures of a film that is longer than 1000 s, as the point finder and the ball finder read them: each one against pictures * seconds of a picture."""
    import ball_exact, point_finder as pf; f = f'{D}/long.mp4'; n, d = 30000, 10010; total = 4200      # 2.997 pictures a second: no time is a round number, and the last one is at 1401 s
    made('-f', 'lavfi', '-i', f'color=gray:s=64x48:r={n}/{d}:d={total * d / n:.3f}', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '3', '-pix_fmt', 'yuv420p', f); bad = []
    i = pf.probe(f); key = [t for t, _ in pf.pictures(f, i)]; every = [t for t, _ in pf.pictures(f, i, fps=n / d, a=1200.0, b=1204.0)]
    film = ball_exact.Film(f, ['ffmpeg']); clip = ball_exact.Clip(x0=0, y0=0, size=(48, 64), room=40); film.read(clip, 1300.0, 1304.0, (0, 0, 64, 48)); clip.close(); ball = [float(t) for t in clip.pts]
    want = [k * d / n for k in range(0, total, 3)]; off = max((abs(a - b) for a, b in zip(key, want)), default=9); grid = lambda T: max((abs(t - round(t * n / d) * d / n) for t in T), default=9)
    if len(key) != len(want) or off > 2e-6: bad.append(f'the key pictures of the point finder: {len(key)} of {len(want)}, up to {off * 1000:.3f} ms off')
    thin = [1200.0 + k * d / n for k in range(1, 13)]; far = max((abs(x - y) for x, y in zip(every, thin)), default=9)      # a read from a place in the film, all pictures at a number a second: the filter fps puts them on its own grid, which starts at that place
    if len(every) != 12 or far > 2e-6: bad.append(f'all pictures of a few seconds, from the point finder: {len(every)} of 12, up to {far * 1000:.3f} ms off')
    if len(ball) != 12 or grid(ball) > 2e-6: bad.append(f'the pictures of the ball finder: {len(ball)} of 12, up to {grid(ball) * 1000:.3f} ms off')
    return f'{len(key)} key pictures up to {key[-1] if key else 0} s, at the most {off * 1e6:.2f} millionths of a second off; {len(every)} from a place in the film, {far * 1e6:.2f} off; the ball finder {len(ball)} pictures from {ball[0] if ball else 0} s, {grid(ball) * 1e6:.2f} off', bad


MEASURES = [lime, veil, turned, times]      # each one takes an empty folder -> (what it measured, what is wrong)


def check_numbers():
    """What MEASURES finds with this ffmpeg. The graphs and the options come from the code of the job. -> the exit code"""
    import tempfile; bad = []; HL in sys.path or sys.path.insert(0, HL)
    for f in MEASURES:
        with tempfile.TemporaryDirectory(prefix='rehearsal-') as D:
            try: said, wrong = f(D)
            except Exception as e: said, wrong = 'no answer', [f'{type(e).__name__}: {e}'[:600]]
        print(f'{f.__name__}: {said}', flush=True); bad += [f'{f.__name__}: {x}' for x in wrong]
    if bad: print('FAIL this ffmpeg gives other numbers: ' + '; '.join(bad)); return 1
    print(f'ok {len(MEASURES)} measurements of what ffmpeg does with the calls of the job'); return 0


# ---------------------------------------------------------------- a made-up film through the job's own functions
def tools(name):
    """A test file of this folder for its tools only: what stands before its tests. It prints nothing."""
    import contextlib, io; src = open(f'{HL}/{name}.py').read(); m = types.ModuleType(name + '_tools'); m.__file__ = f'{HL}/{name}.py'; at = src.find('\nwith tempfile.')
    with contextlib.redirect_stdout(io.StringIO()): exec(compile(src[:at] if at > 0 else src, m.__file__, 'exec'), m.__dict__)
    return m


def film():
    """A 4K HLG film of a made-up court and a tone, made here: cut in software, joined, its colours measured (each clip gets its own grade: reel_colour.filters), then the look of the
    automatic reel: the beat of a track, the opening without faces, the parts of the tall reel, and the finish that a player's reel goes through (look_mix.py, look_checks.py), each by
    the function of fastreel.py that Modal calls. The rallies, the track and the voice (a hum) are those of test_look_reel.py. -> the exit code"""
    import json, shutil, tempfile, time
    os.environ['CLEAN_CHIP'] = '0'; sys.path[:0] = [HL]; sys.argv = [sys.argv[0], 'tools']; import film_clips as FC, numpy as np; L_ = tools('test_look_reel'); F = L_.F; C_ = tools('test_reel_colour')      # their tools only
    check, told, count = F.check, F.told, F.count; F.SCALE = 2; F.n[0] = 0; t0 = time.time(); say = lambda *a: print(f'{time.time() - t0:5.0f} s ', *a, flush=True)
    with tempfile.TemporaryDirectory(prefix='rehearsal-') as R:
        L_.LONG = 1.0; W, M = L_.world(R); os.environ['PATH'] = f'{R}/bin' + os.pathsep + os.environ['PATH']; os.environ.setdefault('OPEN_JOBS', '2'); m = F.job(R, 'a'); v = f'{R}/film.mov'; W5 = [[1.0, 7.0], [8.0, 14.0], [15.0, 22.0]]; say('the store is made')      # its clips of 1 s go away below: this film takes their place
        # 2 s of the court of test_reel_colour.py: the camera turns, the people stand somewhere else after each third of a second
        with open(f'{R}/two.rgb', 'wb') as fh: [fh.write((C_.scene(i // 20, 80 * i // 120) * 65535).astype(np.uint16).tobytes()) for i in range(120)]
        F.ff('-f', 'rawvideo', '-pix_fmt', 'rgb48le', '-s', f'{C_.W}x{C_.H}', '-r', '60000/1001', '-i', f'{R}/two.rgb', '-vf', 'format=gbrp16le,setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr:range=pc,zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt2020:t=arib-std-b67:m=bt2020nc:r=tv:npl=203,format=yuv420p10le,scale=3840:2160:flags=neighbor',
             '-c:v', 'libx265', '-preset', 'ultrafast', '-x265-params', 'log-level=error:pools=2:keyint=30:bframes=0:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:range=limited', '-color_primaries', 'bt2020', '-color_trc', 'arib-std-b67', '-colorspace', 'bt2020nc', '-tag:v', 'hvc1', f'{R}/two.mov')
        F.ff('-stream_loop', '11', '-i', f'{R}/two.mov', '-f', 'lavfi', '-i', 'sine=f=440:r=48000:d=24', '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-tag:v', 'hvc1', '-c:a', 'aac', '-shortest', v); os.remove(f'{R}/two.rgb')
        info = dict(m.probe(v), half=False); check((info['w'], info['h'], info['trc']) == (3840, 2160, 'arib-std-b67') and FC.probe(v)['trc'] == info['trc'], ('the made-up film', info)); say('the film is made')
        for x in ('proxy.mp4', 'clean4k.mp4', 'index.json', 'film.json', 'match/stretches.json'): os.remove(f'{W}/{x}')
        shutil.rmtree(f'{M}/kf'); os.remove(f'{M}/kf_times.txt'); parts = [m.film_stretch((v, i, a, b, info, W)) for i, (a, b) in enumerate(W5)]; say('cut:', parts)
        check([p['by'] for p in parts] == ['software'] * 3 and not any(p.get('holes') or p.get('silence') for p in parts), ('the clips are cut in software, whole', parts))
        m.film_join(W, W5, info, parts); S = json.load(open(f'{M}/stretches.json')); L = json.load(open(f'{W}/look.json')) if os.path.exists(f'{W}/look.json') else {}; say('joined')
        check(told(f'{W}/clean4k.mp4', 'stream=width,height,color_transfer', 'v:0') == '3840,2160,bt709' and told(f'{W}/proxy.mp4', 'stream=width,height', 'v:0') == '1920,1080', ('the clean file and the working copy', told(f'{W}/clean4k.mp4', 'stream=width,height,color_transfer', 'v:0')))
        check(count(f'{W}/clean4k.mp4') == sum(p['frames'] for p in parts) == 2 * count(f'{W}/proxy.mp4') and len(os.listdir(f'{M}/kf')) == round(count(f'{W}/proxy.mp4') / 10), ('the pictures', count(f'{W}/clean4k.mp4'), count(f'{W}/proxy.mp4'), parts))
        check(L.get('trc') == 'arib-std-b67' and [c['clip'] for c in L['clips']] == S['stretches'], ('the colours of the clips are measured', L)); check(S.get('scale') == 2, ('the scale of a 4K film', S)); say('colours:', [(c['grade'], c.get('why')) for c in L['clips']])
        check([c['grade'] for c in L['clips']] == ['own'] * 3, ('each clip gets its own grade, so the parts go through reel_colour.filters', L['clips']))
        m.look_track(M, 'bounce'); G = json.load(open(f'{M}/look-music.json')); check(abs(G['bpm'] - L_.BPM) < 0.02, ('the beat of the track', G)); r = m.look_of(W); check(len(r['rounds']) == 3, ('three rounds', r))
        r = [m.opening((W, 1, tall, 2, 'glass'))[-1] for tall in (False, True)]; check(r == ['card', 'card'], ('the opening without faces, wide and tall: the plan wants both', r)); say('the openings')
        work, segs = F.plan(m, W, True); check(os.path.exists(f'{work}/look.json'), 'the plan has the look of the automatic reel'); drawn = [m.render_part((W, s, True, 2)) for s in segs]; say('parts:', drawn)
        check(len(drawn) == 5 and {x['step'] for d in drawn for x in d[2:]} <= {'ball'}, ('the parts of the tall reel; the only way out is the ball, because nobody plays in this film', drawn)); check(m.parts_final(work), 'each part has its corner and its size, so the finish copies the pictures (GRID)')
        k, times, secs = m.finish_layout((W, True, 'bounce', False, 2)); out = f'{W}/tall.mp4'; say('finish:', times); lens = sum(count(f'{s[:-5]}.mp4') for s in segs)
        check('mix' in times and 'level' not in times and 'music' not in times, ('the sound comes from look_mix.py, not from the plain finish', times)); C = times['checks']['checks']; own = {q: w for q, w in C.items() if not q.startswith('qa_')}
        check(len(own) > 18 and not times['checks']['broken'] and set(own.values()) == {'pass'}, ('look_checks.py has looked at the reel, and each of its own checks passes', C)); say('its checks:', {q: w for q, w in C.items() if w != 'pass'} or 'all pass')
        check(told(out, 'stream=width,height,codec_name', 'v:0') == 'h264,1080,1920' and count(out) == lens and abs(secs - lens * 1001 / 30000) < 0.25, ('the tall reel', told(out, 'stream=width,height,codec_name', 'v:0'), count(out), lens, secs))
        at = [round(float(x.strip(',')) * 30000 / 1001, 2) for x in lines('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', out) if x.strip(',')]
        at = sorted(at); gaps = [round(b - a) for a, b in zip(at, at[1:])]; say('the copy: last picture at', at[-1], 'of', lens, 'gaps of more than one:', [(i, g) for i, g in enumerate(gaps) if g != 1])
        check(at[0] == 0 and max(abs(a - round(a)) for a in at) < 0.02 and min(gaps) == 1 and max(gaps) <= 2, ('the copy has its pictures on whole places, the first at 0, none twice', at[:3], [(i, g) for i, g in enumerate(gaps) if g != 1], [a for a in at if abs(a - round(a)) >= 0.02][:5]))
        check(os.path.exists(f'{W}/share.mp4') and not str(times['share']).startswith('failed') and told(f'{W}/share.mp4', 'stream=codec_type', 'a:0') == 'audio', ('the public version', times['share']))
        os.remove(f'{M}/versus-m1-wide.mp4'); os.link(out, f'{W}/wide.mp4')      # the tall poster comes from the opening, at the moment that it names; the wide one from the reel, as when there is no opening
        for k, how, size in (('tall', 'scale=720:-2:flags=lanczos', '720,1280'), ('wide', 'scale=1200:-2:flags=lanczos,crop=1200:630', '1200,630')):
            m.poster(M, W, k, how, f'{R}/{k}.jpg'); check(told(f'{R}/{k}.jpg', 'stream=width,height', 'v:0') == size, ('the poster', k, told(f'{R}/{k}.jpg', 'stream=width,height', 'v:0')))
    print(f'ok {F.n[0]} checks of the made-up film in {time.time() - t0:.0f} s'); return 0


# ---------------------------------------------------------------- the tests, and the open model
LONG = {'test_court_find.py': 0, 'test_local_reel.py': 1, 'test_look_reel.py': 2, 'test_film_clips.py': 3, 'test_ball_exact.py': 4}      # these start first
LEFT_OUT = {('test_tallpan.py', 'EndToEnd'): 'it writes its clip with the video chip of a Mac, and waits until no other ffmpeg runs; tallpan_render.py is a tool, the job does not start it'}


def part(jobs, word):
    """The runs of one part: 'k/n' is part k of n, every n-th run from the k-th on, so that the long ones at the front are spread. '' is all of them. -> (the runs, a word for the log)"""
    if not word: return jobs, ''
    m = re.fullmatch(r'([1-9][0-9]?)/([1-9][0-9]?)', word)
    if not m or int(m[1]) > int(m[2]): raise SystemExit(f'FAIL REHEARSE_TEST_PART is k/n with k from 1 to n, not {word!r}')
    k, n = int(m[1]), int(m[2]); return jobs[k - 1::n], f' (part {k} of {n}: {len(jobs[k - 1::n])} of {len(jobs)} runs)'


def chosen(words, names):
    """The tests that were asked for by name: "test_gfx.py", "modal/test_serve.py", and for the long test of the court also one of its classes, or one test of a class: "test_court_find.py:Films", "test_court_find.py:Films.test_dark". A name that is no test is a failure, not a run of less. -> {file: its classes, or none of them for the whole file}"""
    want = {}
    for w in words:
        f, _, c = w.partition(':')
        if f not in names or c and f != 'test_court_find.py': raise SystemExit(f'FAIL no test has the name {w!r}')
        want.setdefault(f, []).append(c)
    return {f: [] if '' in c else c for f, c in want.items()}


def tests(only=()):
    """Every test file of this folder, each in its own process with one thread; the long test of the court in one process for each of its classes. Only LEFT_OUT stays away, and the log says so. only, or REHEARSE_TEST_ONLY: see `chosen`. -> the exit code"""
    import glob, time; from concurrent.futures import ThreadPoolExecutor, as_completed
    cores = int(os.environ.get('REHEARSE_CORES') or os.cpu_count() or 2); env = dict(os.environ, TEST_THREADS='1', TEST_CORES='2', OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
    names = sorted((os.path.relpath(f, HL) for f in glob.glob(f'{HL}/test_*.py') + glob.glob(f'{HERE}/test_*.py')), key=lambda n: (LONG.get(n, 9), n)); names = [n for n in names if n != 'test_budget.py']; jobs = []      # test_budget.py is no test: the others import it
    want = chosen(only or re.split(r'[,\s]+', os.environ.get('REHEARSE_TEST_ONLY', '').strip(' ,')), names) if only or os.environ.get('REHEARSE_TEST_ONLY', '').strip(' ,') else {}; names = [n for n in names if not want or n in want]
    for n in names:
        away = {c: why for (f, c), why in LEFT_OUT.items() if f == n}
        if n != 'test_court_find.py' and not away: jobs.append([n]); continue
        own = {c.name: [f'{c.name}.{f.name}' for f in c.body if isinstance(f, ast.FunctionDef) and f.name.startswith('test')] for c in ast.parse(open(f'{HL}/{n}').read()).body if isinstance(c, ast.ClassDef) and any(isinstance(b, ast.Attribute) and b.attr == 'TestCase' for b in c.bases)}; cases = list(own)
        if set(away) - set(cases): print(f'FAIL {n} has no test {sorted(set(away) - set(cases))} any more: change LEFT_OUT'); return 1
        asked = want.get(n); wrong = set(asked or ()) - {*cases, *sum(own.values(), [])}
        if wrong: print(f'FAIL {n} has no test {sorted(wrong)}'); return 1
        for c, why in away.items(): print(f'left out: {n} {c}: {why}')
        jobs += [[n, *(c for c in cases if c not in away)]] if away else [[n, c] for c in cases if not asked or c in asked] + [[n, t] for c in cases if asked and c not in asked for t in own[c] if t in asked]
    jobs, which = part(jobs, os.environ.get('REHEARSE_TEST_PART', '')); which += ' (the other tests did not run)' if want else ''
    if not jobs: print('FAIL this part has no run' + which); return 1
    def run(j):
        t = time.time()
        try: r = subprocess.run([sys.executable, *j], cwd=HL, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=3600); return j, r.returncode, r.stdout, time.time() - t
        except subprocess.TimeoutExpired as e: return j, 'more than an hour', (e.stdout or b'').decode(errors='replace') if isinstance(e.stdout, bytes) else e.stdout or '', time.time() - t
    bad = []
    with ThreadPoolExecutor(cores) as P:
        for f in as_completed([P.submit(run, j) for j in jobs]):
            j, code, said, s = f.result(); rows = said.strip().splitlines(); print(f'{"ok  " if code == 0 else "FAIL"} {s:5.0f} s  {" ".join(j)}' + ('' if code == 0 else f'  (exit {code})'), flush=True)
            if code != 0: bad.append(' '.join(j)); print('\n'.join('       | ' + r[:300] for r in rows[-25:]), flush=True)
    print(f'FAIL {len(bad)} of {len(jobs)}: {", ".join(sorted(bad))}' if bad else f'ok {len(jobs)} runs of {len(names)} test files{which}'); return 1 if bad else 0


def model():
    """The commands of the image that load the open model, with what the image sets before each: the last one has no net. -> the exit code"""
    env, done = {k: v for k, v in os.environ.items() if k not in ('HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE')}, []      # a build starts without them, whatever this shell has
    env['PATH'] = os.path.dirname(sys.executable) + os.pathsep + env.get('PATH', '')      # "python" is this one
    for name, a, k in job().who_image.did:
        if name == 'env': env.update(a[0])
        for c in a if name == 'run_commands' else ():
            if 'from_pretrained' not in c: continue
            r = subprocess.run(['bash', '-c', c], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); done.append(env.get('HF_HUB_OFFLINE') == '1')
            if r.returncode: print(r.stdout[-1500:]); print('FAIL the model does not load ' + ('without' if done[-1] else 'from') + ' the net'); return 1
    if done != [False, True]: print('FAIL the image does not load the model once from the net and once without it'); return 1
    print('ok the model loads from the net, and then without the net'); return 0


if __name__ == '__main__':
    what = sys.argv[1:] or ['']
    if what[0] == 'lists':
        import shlex; (system, py), apt, pip = layers(); print(f'SYSTEM={shlex.quote(system)}\nPYTHON={shlex.quote(py)}\nAPT={shlex.quote(" ".join(apt))}'); [print(f'PIP{i}={shlex.quote(" ".join(more + names))}') for i, (names, more) in enumerate(pip)]; v, command = setup(); print(f'FFMPEG_VERSION={shlex.quote(v)}\nFFMPEG_SETUP={shlex.quote(command)}\nPIPS={len(pip)}'); sys.exit(0)
    if what[0] == 'versions': sys.exit(versions(what[1:] == ['local']))
    if what[0] == 'images' and len(what) > 1: sys.exit(images(what[1], what[2:]))
    if what[0] == 'ffmpeg': a = check_ffmpeg(); sys.exit(check_numbers() or a)
    if what[0] == 'film': sys.exit(film())
    if what[0] == 'tests': sys.exit(tests(what[1:]))
    if what[0] == 'model': sys.exit(model())
    sys.exit(__doc__)
