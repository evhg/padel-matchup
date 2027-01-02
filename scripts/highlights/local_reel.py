"""A reel on this computer, from the film alone, with the steps of the reel job.

    python local_reel.py <film> --out <folder> --assets <folder> [--plan points] [--cores N] [--memory GB] [--wrap "<lock command>"] [--fast] [--width 2880]

It runs `run_make` of modal/fastreel.py, the same code as on Modal. Only what Modal gives is made here: the store is a folder in --out, and each step
runs in a process of its own with its own /tmp. The reel comes in <folder>/reel/. README: "The reel on this computer".

Without the options below the reel has everything that the job makes: names where they are sure, faces, titles, and the parts drawn from a clean file of 3840.
What runs beside what never changes the reel. Two options give up something for time, and both are off:
--fast     "reel": "fast": no names, no faces, no score box.
--width    2880: a smaller clean file. A little less sharp; about half the disk and the memory of a drawing.

--plan     points: the point finder chooses the rallies, not the sound.
--cores    the cores that all steps together may use. --memory: the same for memory, in GB. A step starts only when both are free (`cost`). Not given: three quarters of
           the cores of this computer and half of its memory.
--wrap     a command put before each read of the film, for example a lock that other jobs use too. One read of the film at a time, always.
           With it, a drawing from a clean file wider than 2880 counts as such a read.
--assets   models/, fonts/, endcard/feedback.png, kicksmash-music-<name>.mp3, cheers/, gallery/faces.json, clip-vit-base-patch32/. Or the environment variable REEL_ASSETS.
--request  a JSON file with the start request of the job (the matches and their players). Without it: one match, Team A against Team B.
           With "score_chain" in it, and the folder of the private score module in KICKSMASH_SCORE_PAYLOAD, the reel gets the running score of that module (`Beside`; README,
           "The running score from a private module"). The module works beside the steps and has half of --cores and --memory for that time.

A step that fails stops the run, with the name of the step and its log. The same command again goes on where the run stopped.

The overlap (`Ahead`): the clock of the clips is known before they are cut (film_clips.even_frames). So each clip gets its ball, its tracks and its
drawing as soon as it is cut, in a work folder of its own that ends with that clip, while the next one is cut. `run_make` then finds them done. A part drawn
ahead is taken only when its plan is the same as in the job's own plan; else it is drawn again.

times.jsonl: one line for each step ("step", "clip", "start", "end", "seconds", "lock_wait_s", "core_wait_s", "cores", "cores_used", "gb", "reads"), and one
for each command inside a step ("part", "of"). For the court also what its own Python did ("part": "python")."""
import json, os, sys, time
import measured

HERE = os.path.dirname(os.path.abspath(__file__))
LAST = 0.1      # a part of a command or of the Python work shorter than this gets no line


def now(t): ms = int(t * 1000); return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(ms // 1000)) + f'.{ms % 1000:03d}'


def note(path, line):
    """One line in times.jsonl. One write: lines of two processes never mix."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try: os.write(fd, (json.dumps(line) + '\n').encode())
    finally: os.close(fd)


def span(a, b, ru=None):
    """What a line says of a piece of work from a to b; ru: the resources of its process and the ones it waited for."""
    s = b - a; cpu = ru and ru.ru_utime + ru.ru_stime
    return {'start': now(a), 'end': now(b), 'seconds': round(s, 1), **({'cores_used': round(cpu / max(s, 0.01), 1), 'gb': round(ru.ru_maxrss / (2 ** 30 if sys.platform == 'darwin' else 2 ** 20), 2)} if ru else {})}


def short(cmd):
    """A command in a few words: the program, the script, and for ffmpeg where it reads and what it writes. Pure."""
    c = [str(x) for x in cmd]; name = os.path.basename(c[0])
    if name.startswith('ff'):
        at = [f'{k} {c[i + 1]}' for k in ('-ss', '-t') for i in [c.index(k) if k in c else -1] if 0 <= i < len(c) - 1]
        return ' '.join([name, *at, '->', os.path.basename(c[-1])])
    return ' '.join([name, *[os.path.basename(x) for x in c[1:4] if not x.startswith('-')]])


# ---------------------------------------------------------------- the tools: ffmpeg and ffprobe of every step (python local_reel.py --tool <name> ...)

def tool_args(name, args, env):
    """The real command of a call: few threads for the filters, the reader and each x264. "-threads 0" is every core on Modal. A call that names its own number of
    threads keeps it, its filters have no more than that, and no number is above what the step has.
    A cut by the video chip has all threads of its step: there is no x264 to share with, and the colour table is its slow part.
    A call whose pictures are measured (measured.py: it has the mark in `env`) keeps its fixed number of filter threads, also above the cores of the step. Pure."""
    most = env.get('REEL_THREADS' if 'h264_videotoolbox' in args else 'REEL_READ', '2'); few = lambda x, top: str(min(int(x) or int(top), int(top)))
    fixed = measured.fixed(args, env) if name == 'ffmpeg' else []; args = args[len(fixed):]
    first = args[:args.index('-i') if '-i' in args else 0]; own = [y for x, y in zip(first, first[1:]) if x == '-threads' and y.isdigit()]
    each = few(own[-1], most) if own else most
    out, last = [], None
    for x in args:
        if last in ('-threads', '-filter_threads', '-filter_complex_threads') and x.isdigit(): x = few(x, most)
        out.append(x); last = x
        if x == 'libx264': out += ['-threads', env.get('REEL_X264', '2')]
    lead = (fixed or ['-filter_threads', each, '-filter_complex_threads', each] if name == 'ffmpeg' else []) + ([] if own else ['-threads', each])      # ffprobe opens a decoder too, with every core
    return [os.path.join(env['REEL_FF'], name), *lead, *out]


def reads_film(args, film): return any(x.startswith('/') and os.path.realpath(x) == film for x in args)


def reads_clean(name, args):
    """Whether a call reads the pictures of the clean file or of a piece of it: they are 4K too when the run is wider than WIDE. Or of an opening in 4K, for the
    poster: versus.py draws in 4K, and the card of the look in 1080p, which waits for no lock."""
    ins = [y for x, y in zip(args, args[1:]) if x == '-i'] if name == 'ffmpeg' else args; base = os.path.basename
    return any(base(x) in ('clean4k.mp4', 'piece.mp4') or base(x).startswith('v4k-') for x in ins) or name == 'ffmpeg' and any(base(x).startswith('versus-m') and x.endswith('.mp4') and is_wide(x) for x in ins)


def is_wide(f):
    """Whether the long side of a video is more than WIDE; yes when it does not say."""
    import subprocess
    try: return max(int(x) for x in subprocess.run([os.path.join(os.environ.get('REEL_FF', ''), 'ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip().split(',')[:2]) > WIDE
    except (OSError, ValueError): return True


def works_in_4k(name, args):
    """Whether a step works on 4K pictures from its start to its end: a drawing, and a finish that keeps the 4K master ("master4k" in the request: scorebox.py, the
    1080p file and share.py then decode the whole reel in 4K, from files that have the same names as those of 1080p)."""
    if name != 'finish_layout': return name == 'render_part'
    W, scale = args[0][0], args[0][4]
    try: return scale >= 2 and bool(json.load(open(f'{W}/match/request.json')).get('master4k'))
    except (OSError, ValueError): return False


WIDE = 2880      # a clean file wider than this is a 4K read for the lock command (--wrap), as the film is
SLOW = 4.0       # after a signal: the seconds that a lock command has to start what it holds the lock for. It may have the lock already, and a killed one never gives it back


def tool(name, args):
    """ffmpeg and ffprobe run as they are, but a read of the film waits for the lock, and with REEL_CLEAN a read of the clean file too. name "lock" and "clean": the
    command after it runs under the lock (COURT_FF_WRAP; a drawing from a wide clean file). A signal ends the command first, and never the lock command
    before it has given its lock back."""
    env = os.environ; clean_ = name == 'clean' or bool(env.get('REEL_CLEAN')) and reads_clean(name, args)
    cmd = args if name in ('lock', 'clean') else tool_args(name, args, env)
    if env.get('REEL_HELD') or (name not in ('lock', 'clean') and not clean_ and not reads_film(args, env.get('REEL_FILM'))): (os.execvp if name in ('lock', 'clean') else os.execv)(cmd[0], cmd)      # a command after a lock can be a name alone; this run's own ffmpeg never is: with no REEL_FF it would find its own script again, for ever
    import fcntl, shlex, signal, subprocess
    asked = time.time(); over = []; got = f"{env['REEL_LOCK']}.{os.getpid()}"; both = (signal.SIGTERM, signal.SIGINT)
    with open(got + '.asked', 'w') as f: f.write(env.get('REEL_STEP') or '')      # Run.waits: this time is no work
    lock = open(env['REEL_LOCK'], 'w'); fcntl.flock(lock, fcntl.LOCK_EX)
    def child(): [signal.signal(x, signal.SIG_IGN) for x in both]; signal.pthread_sigmask(signal.SIG_UNBLOCK, both)      # a shell that a signal ends does not run its own "give the lock back"; `held` takes signals again
    def command():
        try: return int(open(got).read().split()[1])
        except (OSError, ValueError, IndexError): return None
    def stop(*_):
        if over: return
        end = time.time() + SLOW
        while not command() and time.time() < end: time.sleep(0.02)
        if not command(): p.kill(); time.sleep(0.05)      # it waits for its lock still
        try: command() and os.kill(command(), signal.SIGTERM)
        except ProcessLookupError: pass
    signal.pthread_sigmask(signal.SIG_BLOCK, both)
    p = subprocess.Popen([*shlex.split(env.get('REEL_WRAP', '')), sys.executable, '-ES', os.path.abspath(__file__), '--held', got, *cmd], env=dict(env, REEL_HELD='1'), preexec_fn=child)
    for x in both: signal.signal(x, stop)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, both)
    _, status, ru = os.wait4(p.pid, 0); over.append(1); end = time.time(); code = os.waitstatus_to_exitcode(status)
    try: start = float(open(got).read().split()[0]); os.remove(got)
    except (OSError, ValueError, IndexError): start = end      # the lock command failed: the read never began
    if os.path.exists(got + '.asked'): os.remove(got + '.asked')
    note(env['REEL_TIMES'], {'part': short(cmd), 'of': env.get('REEL_STEP'), 'reads': 'the clean file' if clean_ else 'the film', 'lock_wait_s': round(start - asked, 2), **span(start, end, ru)})
    return code if code >= 0 else 128 - code


def held(path, cmd):
    """Under the lock now: say when and who, then the command. A command given by its name alone ("ffmpeg") is searched on the PATH, as on the job machine:
    there it is this run's own ffmpeg, with the threads of its step."""
    import signal
    for x in (signal.SIGTERM, signal.SIGINT): signal.signal(x, signal.SIG_DFL)
    with open(path, 'w') as f: f.write(f"{time.time()!r} {os.getpid()} {os.environ.get('REEL_STEP') or ''}")      # Run.waits: this step has the lock
    if os.path.exists(path + '.asked'): os.remove(path + '.asked')
    os.execvp(cmd[0], cmd)


# ---------------------------------------------------------------- the job's module, with the folders of this run

def here(src, vol, home, tmp):
    """The source of a module of the job with its fixed folders in this run. In one pass: a folder of this run can have "/tmp/" in its own name. Pure."""
    import re
    to = {"'/work'": repr(home), "f'/work/": f"f'{home}/", '/root/hl/rf-core.js': os.path.join(os.path.dirname(os.path.dirname(HERE)), 'public/lab/rf-core.js'), '/root/hl': HERE, '/tmp/': tmp + '/', '/vol': vol}
    return re.sub('|'.join(map(re.escape, to)), lambda m: to[m[0]], src)


class Alone(dict):
    """The claims of the score module (modal.Dict in the cloud) for a run on this computer: `run.lock` has made sure already that nobody else works in this folder."""
    def put(self, key, value, *, skip_if_exists=False): new = not (skip_if_exists and key in self); self.update({key: value} if new else {}); return new


def job_module(root, name, stand_in):
    """modal/fastreel.py with the store, /work and /tmp of this run. stand_in(function): what `@app.function` gives back."""
    import types
    vol, box = f'{root}/vol', f'{root}/box/{name}'; os.makedirs(f'{box}/tmp', exist_ok=True)
    any_ = type('Any', (), {'__getattr__': lambda s, n: lambda *a, **k: s})()
    quiet = types.SimpleNamespace(reload=lambda: None, commit=lambda: None)
    sys.modules['modal'] = types.SimpleNamespace(App=lambda *a, **k: types.SimpleNamespace(function=lambda *a, **k: stand_in, local_entrypoint=lambda *a, **k: (lambda f: f)),
        Volume=types.SimpleNamespace(from_name=lambda *a, **k: quiet), Secret=types.SimpleNamespace(from_dict=lambda *a, **k: 0, from_name=lambda *a, **k: 0), Image=any_, Dict=types.SimpleNamespace(from_name=lambda *a, **k: Alone()))
    sys.modules['modal'].Image = types.SimpleNamespace(from_registry=lambda *a, **k: any_, debian_slim=lambda *a, **k: any_)
    if HERE not in sys.path: sys.path.insert(0, HERE)
    got = []
    for mod, path in (('film_clips', f'{HERE}/film_clips.py'), ('fastreel', f'{HERE}/modal/fastreel.py')):
        m = types.ModuleType(mod); m.__file__ = path; exec(compile(here(open(path).read(), vol, f'{box}/home', f'{box}/tmp'), path, 'exec'), m.__dict__); got.append(m)
        if mod == 'film_clips': sys.modules[mod] = m
    if 'REEL_BEGAN' in os.environ: got[1].film_start = lambda M: os.environ['REEL_BEGAN']      # main has asked already: each drawing would wait for the film to read it again
    return got[1]


# ---------------------------------------------------------------- one step, in a process of its own (python local_reel.py --step <spec.json>)

class Direct:
    """A function of the job inside a step's own process: called here, one after the other."""
    def __init__(self, f): self.f = f; self.remote = f
    def __call__(self, *a): return self.f(*a)
    def map(self, jobs): return [self.f(j) for j in jobs]


def trace_commands(times, step):
    """Each command that this process runs gets a line. A read of the film has one already (`tool`)."""
    import subprocess
    P = subprocess.Popen; first = P.__init__; film = os.environ.get('REEL_FILM')
    def start(self, args, *a, **k): self.began = time.time(); first(self, args, *a, **k)
    def wait(self, flags):
        try: pid, status, ru = os.wait4(self.pid, flags)
        except ChildProcessError: return self.pid, 0
        end = time.time(); c = self.args if isinstance(self.args, (list, tuple)) else [str(self.args)]; c = [str(x) for x in c]
        if pid == self.pid and end - self.began >= LAST and not (reads_film(c[1:], film) and (os.path.basename(c[0]) in ('ffmpeg', 'ffprobe', 'film-lock'))):
            note(times, {'part': short(c), 'of': step, **span(self.began, end, ru)})
        return pid, status
    P.__init__, P._try_wait = start, wait


def trace_python(times, step, every=1.0):
    """What the step's own Python does, looked at once a second: the two outermost functions of the engine's files. A line for each stay in one place."""
    import threading
    me = threading.main_thread().ident; stop = threading.Event(); at = [None, time.time(), time.process_time()]
    def place():
        f = sys._current_frames().get(me); names = []
        while f:
            c = f.f_code
            if c.co_filename.startswith(HERE) and os.path.basename(c.co_filename) not in ('local_reel.py', 'fastreel.py'): names.append(f"{os.path.basename(c.co_filename)[:-3]}.{c.co_name}")
            f = f.f_back
        return ' > '.join(names[::-1][:3]) or None
    def turn(p):
        t, cpu = time.time(), time.process_time()
        if at[0] and t - at[1] >= LAST: note(times, {'part': 'python', 'does': at[0], 'of': step, **span(at[1], t), 'cores_used': round((cpu - at[2]) / max(t - at[1], 0.01), 1)})
        at[:] = [p, t, cpu]
    def run():
        while not stop.wait(every):
            p = place()
            if p != at[0]: turn(p)
    th = threading.Thread(target=run, daemon=True); th.start()
    def end(): stop.set(); th.join(); turn(None)
    return end


def draws_ahead(m, req, report, plan, info):
    """Whether the parts of a clip can be drawn as soon as it is cut: a court that needs no other clip, and the plan of the point finder (one from the sound looks at
    all clips together). With the look, what a clip shows depends on the clips before it (the beat) and on which rally goes last (look_plan.py). The colours of a clip of an HDR film are measured on all clips together (reel_colour.py)."""
    import film_clips
    court = req.get('court') or report and report.get('status') == 'ok' and report['court'].get('accuracy') == 'exact'
    return bool(court) and req.get('plan') == 'points' == plan.get('plan') and not m.look_on(req) and info.get('trc') not in film_clips.TONE


def clip_ready(m, n, jobs, parts, report, req, plan, V):
    """A work folder that ends with clip n, made with the job's own functions: the working copy and the sound of the clips so far, on the clock that the whole reel
    will have; the court, the clips and the plan of the finder. For a drawing also the stills and the 4K piece of clip n, which render.py finds in index.json: nothing
    else reads them. Answers whether the tracks and the drawing can start: the tracks need the court of this film and a file for each person; the drawing: draws_ahead."""
    import film_clips; info, W = jobs[0][4], jobs[0][5]; M = f'{V}/match'; S = [[j[2], j[3]] for j in jobs]
    os.makedirs(f'{V}/parts', exist_ok=True); os.makedirs(M, exist_ok=True)
    for i in range(n + 1):
        for name, src in ((f'v4k-{i:02d}.mp4', f'vp-{i:02d}.mp4'), (f'vp-{i:02d}.mp4',) * 2, (f'a-{i:02d}.wav',) * 2):      # the 4K pieces are not joined here: the working copy stands in
            d = f'{V}/parts/{name}'
            if not os.path.lexists(d): os.symlink(f'{W}/parts/{src}', d)
    draw = draws_ahead(m, req, report, plan, info); film = film_clips.join(V, S[:n + 1], info, parts[:n + 1], stills=draw, look=False)['film']
    if draw: clip_piece(m, n, W, V)
    m.write_json(plan, f'{M}/film-plan.json')
    if not req.get('court') and not (report and report.get('status') == 'ok' and report['court'].get('accuracy') == 'exact'): return {'tracks': False, 'draw': False}
    m.court_of(req, M, lambda: report); m.points_file(req, V, M, film)
    m.nobody_known(req, M); m.nobody_in_clips(req, M)
    return {'tracks': True, 'draw': draw}


def clip_piece(m, n, W, V):
    """The 4K piece of clip n, and its first second once more: a part can end with the last picture of its clip, and render.py asks that the pictures of the file go on to there."""
    start = json.load(open(f'{V}/match/stretches.json'))['stretches'][n][0]; piece = f'{W}/parts/v4k-{n:02d}.mp4'
    with open(f'{V}/piece.txt', 'w') as f: f.write(f"file '{piece}'\nfile '{piece}'\noutpoint 1.0\n")
    m.sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', f'{V}/piece.txt', '-map', '0:v', '-c', 'copy', f'{V}/piece.mp4'])
    m.write_json({'piece.mp4': {'start': start}}, f'{V}/index.json')


def clip_plan(m, n, last, scale, V):
    """The two parts of clip n, planned with the job's own functions. The end of the reel goes with its last clip only (the sound fades there)."""
    M = f'{V}/match'; env = m.plan_env(V); m.points_of(V, env); P = json.load(open(f'{M}/points.json')); m.refined(P, V, M, json.load(open(f'{M}/request.json')))
    P['points'] = [p for p in P['points'] if p.get('id') == f'c{n}']
    longest = max(b - a for a, b in json.load(open(f'{M}/film-plan.json'))['serves'])
    for p in P['points']:      # one marathon in a reel, the longest rally: a longer one can still come
        if p.get('title') == 'Marathon rally' and p['dead_t'] - p['serve_t'] < longest - 0.1: p['title'] = 'Long rally'
    if not last: P.pop('outro', None)
    m.write_json(P, f'{M}/points.json'); m.no_slow_parts(M)
    return [list(x) for x in m.parts_of(V, scale, env) if '-point' in os.path.basename(x[1])]


OWN = {'clip_ready': clip_ready, 'clip_plan': clip_plan}


def step(spec):
    """One step in this process. Its answer goes to spec["answer"]."""
    s = json.load(open(spec)); trace_commands(os.environ['REEL_TIMES'], s['id'])
    m = job_module(s['root'], s['id'], Direct)
    end = trace_python(os.environ['REEL_TIMES'], s['id']) if s['name'] == 'court_exact' else None
    r = OWN[s['name']](m, *s['args']) if s['name'] in OWN else getattr(m, s['name']).f(*s['args'])
    if end: end()
    with open(s['answer'] + '.tmp', 'w') as f: json.dump(r, f)
    os.replace(s['answer'] + '.tmp', s['answer'])


# ---------------------------------------------------------------- the runner

class StepFailed(BaseException):
    """A step failed, so the run stops. Not an Exception: the job answers some errors with a second way (the sound plan, the coarse court), and here a step that
    broke is told, not gone round."""


def finder_env(cores):
    """The point finder in several processes (its answer is the same): 2 threads for each, the rest for the read of the film. With few cores one process, and a third of the cores for the read. Pure."""
    procs = max(1, min(3, (cores - 2) // 2)); read = cores - 2 * procs if procs > 1 else max(1, cores // 3)
    return {'POINT_PROCS': str(procs), 'POINT_THREADS': '2' if procs > 1 else str(max(1, cores - read)), 'POINT_READ_THREADS': str(read), 'POINT_TIMES_PROCS': str(min(4, cores))}      # 4: as on Modal; `cost` has the GB for them


def cost(name, cores, width=2880):
    """(cores, GB, its place in the queue, what it reads) of a step when the run has `cores`. The GB are measured on a 4K film of 116 minutes at the clean
    width of 2880, one step alone, and rounded up. A wider clean file counts for more, by its number of pixels: a drawing from one of 3840 takes 2.0 GB wide and
    2.7 GB tall, all its processes together (25 December 2026). A cut by the video chip needs 5.6 seconds
    of one core for a second of play (5.5 s with 1 thread, 3.3 s with 2, 2.3 s with 3), so it gets every core up to 4.
    The finder: up to 4.2 GB for the pauses, which it may keep, an ffmpeg of up to 0.8, and 1 for each rally that is read at once (30 December 2026). Pure."""
    half = max(1, cores // 2)
    T = {'court_exact': (4, 2.0, 0, 'the film: single pictures'), 'film_points': (cores, 5.0 + int(finder_env(cores)['POINT_TIMES_PROCS']), 0, 'the film: key pictures and sound, and all pictures of a few pauses and rallies'), 'film_sound': (2, 1.0, 0, 'the film: sound'),
         'film_stretch': (4, 2.5, 0, 'the film: one clip'), 'film_join': (2, 0.5, 1, 'the clips'), 'clip_ready': (2, 0.5, 2, 'the clips so far'),
         'job': (2, 1.0, 0, 'files of the work folder'), 'clip_plan': (1, 0.7, 2, 'the plan and the sound of the clips'), 'players': (cores, 4.0, 1, 'stills of the working copy'), 'openings': (2, 8.0, 1, 'the film: its key pictures, and a second around the best faces'),
         'opening_hits': (2, 2.6, 1, 'the clean file, tracks and sound'),
         'opening': (2, 1.5, 5, 'the match file, a still'), 'render_part': (2, 1.6, 3, 'the clean file, tracks and ball'), 'ball': (1, 0.4, 4, 'the working copy'), 'follow': (2, 0.7, 5, 'the working copy, the court'),
         'finish_layout': (half, 2.3, 1, 'the parts')}
    c, gb, turn, reads = T.get(name, (1, 1.0, 1, 'files of the work folder'))
    if name in ('film_stretch', 'render_part', 'finish_layout') and width > 2880: gb = round(gb * (width / 2880) ** 2, 1)
    return min(c, cores), gb, turn, reads


class Budget:
    """The cores and the memory of the run. `take` waits until both are free. The steps that wait go in the order of their place in the queue; a small one may
    go before a big one that does not fit yet, but not for ever: after PATIENCE seconds the step that waits longest is the next one, and nothing starts before it."""
    PATIENCE = 120
    def __init__(self, cores, gb):
        import threading
        self.cores, self.gb, self.used, self.used_gb, self.most, self.most_gb = cores, gb, 0, 0.0, 0, 0.0; self.all = cores, gb; self.free = threading.Condition(); self.queue = []; self.stop = None; self.asked = {}

    def fits(self, c, gb): return self.used == 0 or self.used + c <= self.cores and self.used_gb + gb <= self.gb + 1e-9      # a step alone always goes: also one that asked for its cores before `lend`

    def lend(self, share):
        """This part of the cores and of the memory goes to something beside the steps, for as long as it works; 0: the steps have all again. At least one core stays for the steps."""
        with self.free: self.cores, self.gb = max(1, self.all[0] - int(self.all[0] * share)), self.all[1] * (1 - share); self.free.notify_all()

    def first(self):
        """The step that may start now, or None."""
        long = [q for q in self.queue if time.monotonic() - self.asked[q[1]] >= self.PATIENCE]
        if long: q = min(long, key=lambda q: self.asked[q[1]]); return q if self.fits(q[2], q[3]) else None
        return next((q for q in self.queue if self.fits(q[2], q[3])), None)

    def take(self, c, gb, turn=5):
        import itertools
        self.count = getattr(self, 'count', None) or itertools.count(); a = time.time()
        with self.free:
            me = (turn, next(self.count), c, gb); self.queue.append(me); self.queue.sort(); self.asked[me[1]] = time.monotonic()
            try:
                while True:
                    if self.stop: raise self.stop
                    if self.first() == me: break
                    self.free.wait(min(5, self.PATIENCE / 2 + 0.01))
            finally: self.queue.remove(me); del self.asked[me[1]]; self.free.notify_all()
            self.used += c; self.used_gb += gb; self.most = max(self.most, self.used); self.most_gb = max(self.most_gb, self.used_gb)
        return time.time() - a

    def give(self, c, gb):
        with self.free: self.used -= c; self.used_gb -= gb; self.free.notify_all()

    def end(self, why):
        with self.free: self.stop = self.stop or why; self.free.notify_all()


class Later:
    """An answer that comes from a thread. `get` takes no notice of the limit that the job gives it: here a step can wait an hour for the lock of the film, and that is
    no fault. The limit of a step is on its work (Run.wait, LONGEST)."""
    def __init__(self, f, *a):
        import threading
        self.out = None; self.t = threading.Thread(target=self.run, args=(f, a), daemon=True); self.t.start()
    def run(self, f, a):
        try: self.out = (f(*a), None)
        except BaseException as e: self.out = (None, e)
    def get(self, timeout=None):
        self.t.join()
        if self.out[1]: raise self.out[1]
        return self.out[0]
    def cancel(self): pass


class Beside(Later):
    """One call of the private score module (score_door.run) in a process beside the steps. Its failure is an answer, and it never stops the run; the end of the run stops it (`Run.fail`), and so does `cancel`.
    It gets the environment that this program was started with, and in it REEL_ASSETS, the folder of --assets. The environment of the steps has another ffmpeg first in its PATH, which is this program itself."""
    LIMIT = 6 * 3600      # s for a phase. The module reads the film too, and waits for the same lock as the steps
    def __init__(self, run, env, what, video, D, finder=None):
        import threading
        if what in ('phase1', 'phase2'): run.budget.lend(0.5)      # here, and not in the thread: the step that the job starts next would else ask for all cores before the thread has lent them
        self.halt = threading.Event(); super().__init__(self.work, run, env, what, video, D, finder)

    def work(self, run, env, what, video, D, finder):
        big = what in ('phase1', 'phase2'); cores = max(1, int(run.budget.all[0] * 0.5)) if big else 1; a = time.time(); name = f'score_{what}'
        def ended(p):
            with run.guard:      # as in `Run.wait`: its number is of nobody else until it leaves `live`
                code = p.poll()
                if code is not None: run.live.discard(p)
                return code
        try: import score_door; r = score_door.run(what, os.path.realpath(video), D, finder=finder, cores=cores, limit=self.LIMIT if big else 1800, env=env, start=lambda cmd, **k: run.start(name, cmd, **k), poll=ended, halt=self.halt)
        finally:
            run.busy.discard(name)
            if big: run.budget.lend(0)
        note(run.times, {'step': name, 'clip': None, 'id': name, 'run': run.id, **span(a, time.time()), 'lock_wait_s': 0, 'core_wait_s': 0, 'cores': cores, 'reads': 'beside the steps: the score module', 'ok': r['ok'], **({} if r['ok'] else {'why': r['why']})})
        return r

    def cancel(self): self.halt.set()


NEVER = 'this computer never pays, so it asks no score module with the transport "anthropic" or "runner"'


def pays(req):
    """Does this request ask for a transport of the score module that pays?"""
    import score_door; ask = req.get('score_chain'); return isinstance(ask, dict) and ask.get('transport') in score_door.PAID


def hook_score(run, m, env, paid=False):
    """The three functions of the score module, as programs of this computer -> the calls, as they start. paid: no phase starts, for the answer is NEVER."""
    import types; calls = []; no = types.SimpleNamespace(get=lambda timeout=None: {'ok': False, 'why': NEVER}, cancel=lambda: None)
    def spawn(*a): calls.append(Beside(run, env, *a)); return calls[-1]
    m.score_phase1, m.score_phase2 = (types.SimpleNamespace(spawn=lambda video, D, job=None, what=what: no if paid else spawn(what, video, D)) for what in ('phase1', 'phase2')); m.score_rest = types.SimpleNamespace(spawn=spawn); return calls


def key_of(args, files=(), more=None):
    """What an answer that is kept belongs to: the arguments, the content of the files that the step reads, and `more`."""
    import hashlib; h = hashlib.sha1(json.dumps([args, more] if more else args, sort_keys=True, default=str).encode())
    for f in files: h.update(open(f, 'rb').read() if os.path.exists(f) else b'none')
    return h.hexdigest()


def clone(a, b):
    """A copy with a new time, whole or not there; no disk where the file system can."""
    import shutil, subprocess
    os.makedirs(os.path.dirname(b), exist_ok=True)
    if sys.platform != 'darwin' or subprocess.run(['/bin/cp', '-c', a, b + '.tmp'], capture_output=True).returncode: shutil.copyfile(a, b + '.tmp')
    os.utime(b + '.tmp'); os.replace(b + '.tmp', b)


# The most seconds of work for a step, without its waits for a lock: about 20 times what it took on a film of 116 minutes with 3 cores (court 347, finder 516 without the ball, a cut 75,
# people 440, tracks of a clip 330, a drawing 45, a finish 59), so a slow computer and a long film have room. A step that works longer than this hangs.
# The finder: 10 times its 516 s, and the two and a half hours of POINT_BALL_LIMIT for the ball (the pauses and the times of the rallies).
HOUR = 3600
LONGEST = {'court_exact': 2 * HOUR, 'film_points': 4 * HOUR, 'players': 3 * HOUR, 'follow': 2 * HOUR, 'finish_layout': 2 * HOUR, 'openings': 3 * HOUR}      # each other step: an hour


class Run:
    """The steps of one run: each in its own process, inside the budget, with a line in times.jsonl."""
    def __init__(self, root, film, cores, gb, wrap='', ff='', run_id=None, width=2880):
        import threading
        self.width = width; self.root, self.film, self.budget, self.failed, self.live = root, os.path.realpath(film), Budget(cores, gb), None, set(); self.id = run_id or now(time.time())
        self.guard = threading.RLock(); self.halt = threading.Event(); self.groups, self.busy = set(), set(); self.wide = bool(wrap) and width > WIDE      # guard: a step starts, or the run has failed, never both
        self.times, self.bin = f'{root}/times.jsonl', f'{root}/bin'
        for d in ('bin', 'answers', 'logs', 'box', 'vol'): os.makedirs(f'{root}/{d}', exist_ok=True)
        for name in ('ffmpeg', 'ffprobe', 'film-lock'): self.script(name, f'exec {sys.executable} -ES {os.path.abspath(__file__)} --tool {"lock" if name == "film-lock" else name} "$@"')
        self.script('python', f'exec {sys.executable} "$@"'); self.script('cp', '/bin/cp -c "$@" 2>/dev/null || exec /bin/cp "$@"')      # a copy that takes no disk, where there is one
        self.env = dict(os.environ, PATH=f'{self.bin}:{os.environ["PATH"]}', PYTHONPATH=f'{HERE}/local_site', PYTHONDONTWRITEBYTECODE='1', REEL_BIN=self.bin, REEL_FF=ff, FFBIN=self.bin,
                        REEL_FILM=self.film, REEL_LOCK=f'{root}/film.lock', REEL_WRAP=wrap, REEL_TIMES=self.times, REEL_CLEAN='1' if self.wide else '', COURT_FF_WRAP=f'{self.bin}/film-lock', REELS_HOST='https://reels.invalid', KICKSMASH_URL='https://kicksmash.invalid')

    def script(self, name, line):
        with open(f'{self.bin}/{name}.tmp', 'w') as f: f.write(f'#!/bin/sh\n{line}\n')
        os.chmod(f'{self.bin}/{name}.tmp', 0o755); os.replace(f'{self.bin}/{name}.tmp', f'{self.bin}/{name}')

    def step_env(self, ident, cores, writes=1):
        """The threads of a step. writes: how many files one ffmpeg of it encodes at once; they share the cores."""
        n = str(cores); each = str(max(1, cores // writes)); F = finder_env(cores)
        if ident == 'film_points': n, each = F['POINT_THREADS'], F['POINT_READ_THREADS']      # its processes share the cores: each has its part, and the read has the rest
        F['REEL_SEARCH_LIMIT'] = '7200'      # the time for the portraits, with the waits for the lock of the film
        F['POINT_BALL_LIMIT'] = os.environ.get('POINT_BALL_LIMIT') or '9000'       # the time for the ball in the pauses and for the times of the rallies (BALL_WAIT and TIMES_WAIT of the job), with the waits for the lock: then the points as they are by then (fastreel.film_points)
        cache = {'MallocLargeCache': '0'} if ident.startswith('opening') else {}      # macOS keeps big blocks that a program gave back: 14.7 GB for the cut of a portrait that needs 6
        return dict(self.env, REEL_STEP=ident, REEL_THREADS=n, REEL_READ=each, REEL_X264=each, PEOPLE_PROCS=str(min(4, cores)), **F, **cache, **{k: n for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'MKL_NUM_THREADS')})

    def start(self, ident, cmd, **k):
        """A process of this run, in a group of its own. None starts after the run has failed, and none starts unseen by `fail`."""
        import subprocess
        with self.guard:
            if self.failed: raise self.failed
            p = subprocess.Popen(cmd, start_new_session=True, **k); self.live.add(p); self.busy.add(ident); return p

    def waits(self, ident):
        """Whether this step waits for the lock of the film now: a read of it asks for the lock, and no other read of it has the lock. A step can read with more than one
        thread (portrait.py): while one of its reads has the lock, that is work, whoever else waits."""
        import glob; asks = has = False
        for f in glob.glob(glob.escape(self.env['REEL_LOCK']) + '.*'):
            asked = f.endswith('.asked')
            try:
                os.kill(int(f.split('.')[-2 if asked else -1]), 0); said = open(f).read(); mine = (said if asked else said.split(' ', 2)[2]) == ident
            except (OSError, ValueError, IndexError): continue
            asks |= mine and asked; has |= mine and not asked
        return asks and not has

    def wait(self, p, name, ident, log=None, told=None):
        """Until the process ends -> (its exit code, what it used). One that works longer than LONGEST is told (as `told`) and stopped."""
        worked, last, pause, most = 0.0, time.monotonic(), 0.01, LONGEST.get(name, HOUR)
        while True:
            with self.guard:      # its number is of nobody else until it leaves `live`
                pid, status, ru = os.wait4(p.pid, os.WNOHANG)
                if pid: self.live.discard(p); p.returncode = os.waitstatus_to_exitcode(status); return p.returncode, ru
            time.sleep(pause); pause = min(pause * 1.5, 0.1); t = time.monotonic()
            if t - last < min(1.0, most): continue
            if name == 'openings' and worked > HOUR and not os.path.exists(f'{self.root}/vol/job/work/match/portraits-sure.json'): most = min(most, HOUR)      # portrait.py writes that file for an opening without names: one with them has its hour, as before
            worked += 0.0 if self.waits(ident) else t - last; last = t
            if worked > most and not self.failed: self.fail(told or ident, f'it worked for {worked:.0f} s and did not end: this step never needs more than {most:.0f} s, so it hangs. It is stopped', log)

    def fail(self, ident, why, log=None):
        """The first step that fails names the error. The others stop, also one that started a moment ago."""
        import signal
        with self.guard:
            if not self.failed:
                self.failed = StepFailed(f'step {ident} failed: {why}' + (f'\nits log: {log}' if log else '') + '\nThe same command goes on from here.'); self.halt.set(); self.budget.end(self.failed)
            for p in list(self.live):
                self.groups.add(p.pid)
                try: os.killpg(p.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError): pass
        return self.failed

    def settle(self, seconds=15):
        """After a failure or a signal: no process of the run stays, and each step that was stopped has written its line. What does not end in `seconds` after SIGTERM is
        killed, the innermost command first, one layer after the other, so that a lock command around it can still give its lock back."""
        import signal, subprocess
        def there():
            out = set()
            for g in self.groups:
                try: os.killpg(g, 0); out.add(g)
                except (ProcessLookupError, PermissionError): pass      # nobody, or only what has ended
            self.groups = out; return out
        def until(s, what):
            end = time.time() + s
            while what() and time.time() < end: time.sleep(0.05)
            return what()
        until(seconds, there)
        for last in [False] * 8 + [True]:      # a drawing under the lock command is six processes deep
            if not there(): break
            P = [l.split() for l in subprocess.run(['ps', '-Ao', 'pid=,ppid=,pgid=,stat='], capture_output=True, text=True).stdout.splitlines()]
            mine = [(int(pid), int(up)) for pid, up, g, stat in P if int(g) in self.groups and stat[0] != 'Z']; ups = {up for _, up in mine}      # Z: it has ended, and only its parent does not know it
            for pid in [pid for pid, _ in mine if last or pid not in ups]:
                try: os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError): pass
            until(1, there)
        until(5, lambda: self.busy)

    def end(self):
        """The reel is there: a part drawn ahead that nobody needs does not go on."""
        with self.guard: self.failed = self.failed or StepFailed('the run is over'); self.fail('run', 'over'); self.halt.set(); self.budget.end(self.failed)
        self.settle()

    def command(self, cmd, env=None, check=True):
        """A command that the job runs itself, between two steps: inside the budget and with a line, as a step. A copy (cp) needs no place."""
        import threading
        if threading.current_thread() is threading.main_thread(): return Later(self.command, cmd, env, check).get()      # as `step`
        name = short(cmd); c, gb, turn, reads = cost('job', self.budget.cores); free = os.path.basename(str(cmd[0])) == 'cp'; waited = 0.0 if free else self.budget.take(c, gb, turn)
        try:
            import tempfile
            with tempfile.TemporaryFile('w+') as out, tempfile.TemporaryFile('w+') as err:
                a = time.time(); key = ('command', name, a); p = self.start(key, cmd, env=env, stdout=out, stderr=err)
                try:
                    code, ru = self.wait(p, 'job', 'job', told=name); b = time.time(); out.seek(0); err.seek(0); said = out.read(); more = err.read(); said += ('\n' if said and more and not said.endswith('\n') else '') + more      # as `both` of the job
                    if b - a >= LAST or code: note(self.times, {'step': 'job', 'clip': None, 'id': name, 'run': self.id, **span(a, b, ru), 'lock_wait_s': 0, 'core_wait_s': round(waited, 1), 'cores': 0 if free else c, 'reads': reads, 'ok': code == 0})
                finally: self.busy.discard(key)
            if self.failed: raise self.failed
            if check and code: raise self.fail(name, f'{" ".join(os.path.basename(str(x)) for x in cmd[:2])} failed: {said[-600:]}')
            return round(b - a, 1), said
        finally:
            if not free: self.budget.give(c, gb)

    def step(self, name, args, clip=None, ident=None, keep=None, taken=None):
        """The answer of a step of the job. ident: its name in the log. keep: (files it reads, files it makes, what else it depends on): the answer of an earlier start is good when it was for the same
        arguments and the same files, and what it made is there. taken: the cores that the caller holds for it already."""
        import threading
        if threading.current_thread() is not threading.main_thread(): return self.do(name, args, clip, ident, keep, taken)
        return Later(self.do, name, args, clip, ident, keep, taken).get()      # a signal comes in the main thread: it must not cut off the end of a step, where its line is written

    def do(self, name, args, clip, ident, keep, taken):
        import subprocess
        ident = ident or name + (f'-{clip}' if clip is not None else ''); ans = f'{self.root}/answers/{ident}.json'; key = keep is not None and key_of([name, args], *keep[0:1], *keep[2:])
        if keep is not None and os.path.exists(ans) and os.path.exists(ans + '.key') and open(ans + '.key').read() == key and all(os.path.exists(f) for f in keep[1]):
            note(self.times, {'step': name, 'clip': clip, 'id': ident, 'run': self.id, 'kept': True, **span(time.time(), time.time())}); return json.load(open(ans))
        if self.failed: raise self.failed
        c, gb, turn, reads = cost(name, self.budget.cores, self.width); waited = 0.0
        if taken is None: waited = self.budget.take(c, gb, turn)
        try:
            ready_to_start(halt=self.halt); log = f'{self.root}/logs/{ident}.log'; spec = f'{self.root}/answers/{ident}.spec.json'
            for f in (ans, ans + '.key'):
                if os.path.exists(f): os.remove(f)
            with open(spec, 'w') as f: json.dump({'id': ident, 'name': name, 'args': args, 'root': self.root, 'answer': ans}, f)
            tmp = f'{self.root}/box/{ident}/tmp'; clean(tmp); os.makedirs(tmp)      # what a stopped start left there is not for this one
            a = time.time(); cmd = [sys.executable, '-u', os.path.abspath(__file__), '--step', spec]
            if self.wide and works_in_4k(name, args): cmd = [sys.executable, '-ES', os.path.abspath(__file__), '--tool', 'clean', *cmd]
            with open(log, 'w') as out: p = self.start(ident, cmd, env=dict(self.step_env(ident, taken or c, 2 if name in ('film_stretch', 'render_part') else 1), TMPDIR=tmp), stdout=out, stderr=subprocess.STDOUT)
            try:
                _, ru = self.wait(p, name, ident, log); b = time.time()
                wait_s = round(sum(x.get('lock_wait_s', 0) for x in lines_of(self.times) if x.get('of') == ident and x['start'] >= now(a - 1)), 1)
                note(self.times, {'step': name, 'clip': clip, 'id': ident, 'run': self.id, **span(a, b, ru), 'lock_wait_s': wait_s, 'core_wait_s': round(waited, 1), 'cores': taken or c, 'reads': reads, 'ok': p.returncode == 0})
            finally: self.busy.discard(ident)
            if self.failed: raise self.failed
            if p.returncode or not os.path.exists(ans): raise self.fail(ident, tail(log) or f'exit {p.returncode}', log)
            clean(tmp)
            if keep is not None:
                with open(ans + '.key', 'w') as f: f.write(key)
            return json.load(open(ans))
        finally:
            if taken is None: self.budget.give(c, gb)

    def remember(self, name, args, clip, files, answer, more=None):
        """The answer of a step that was made in another way: the next start finds it as if the step had run."""
        ans = f'{self.root}/answers/{name}-{clip}.json'
        for f, t in ((ans, json.dumps(answer)), (ans + '.key', key_of([name, args], files, more))):
            with open(f, 'w') as h: h.write(t)


def tail(path, n=600):
    t = open(path, errors='replace').read().strip(); return t[-n:]


def clean(folder):
    """The /tmp of a step that is done. It is of this run only."""
    import shutil; shutil.rmtree(folder, ignore_errors=True)


def lines_of(path):
    out = []
    for l in open(path) if os.path.exists(path) else []:
        try: out.append(json.loads(l))
        except ValueError: pass
    return out


def ready_to_start(least=40, tries=120, halt=None):
    """On a Mac: no step starts while less than 40% of the memory is free. After 30 minutes it goes on: the other jobs may never give it back. halt: an Event that ends
    the wait at once, when the run has failed."""
    import shutil, subprocess
    if not shutil.which('memory_pressure'): return
    for _ in range(tries):
        got = subprocess.run(['memory_pressure'], capture_output=True, text=True).stdout.strip().split()
        if not got or not got[-1].rstrip('%').isdigit() or int(got[-1].rstrip('%')) >= least: return
        if halt is None: time.sleep(15)
        elif halt.wait(15): return


def clip_of(name, job):
    """The clip and the layout of a job, for the log. Pure."""
    if name in ('follow', 'ball', 'film_stretch'): return job[1]
    if name == 'opening': return f"{job[1]}-{'tall' if job[2] else 'wide'}"
    if name == 'finish_layout': return 'tall' if job[1] else 'wide'
    if name == 'render_part': return f"{'tall' if job[2] else 'wide'}-{os.path.basename(job[1])[:-5]}"
    return None


class Stand:
    """What stands in for a Modal function: `remote`, `spawn` and `map` call `one` with the same arguments; without it, the function runs as a step of this run."""
    def __init__(self, run, f, one=None, all_=None):
        self.f, self.name = f, getattr(f, '__name__', None); self.remote = one or (lambda *a: run.step(self.name, list(a), clip_of(self.name, a[0]) if a else None)); self.all = all_
    def __call__(self, *a): return self.f(*a)
    def spawn(self, *a): return Later(self.remote, *a)
    def map(self, jobs): return self.all(jobs) if self.all else [x.get() for x in [Later(self.remote, j) for j in jobs]]


class Ahead:
    """The work on each clip of a fast reel as soon as it is cut. With names the tracks and the drawing wait for the step "players", which reads all clips together, so the
    job's own steps do all of it. What it makes goes to the job's own folder; the job then finds it, or waits for it here."""
    def __init__(self, run, m, req): self.run, self.m, self.req = run, m, req; self.ball, self.follow, self.draw, self.drawn = {}, {}, {}, {}; self.court = lambda: None

    def folder(self, n): return f'{self.run.root}/clips/{n:02d}'

    def begin(self, n, jobs, parts):
        """Clip n is cut (parts: the answers of the clips so far)."""
        W = jobs[0][5]; M = f'{W}/match'; V = self.folder(n); plan = json.load(open(f'{M}/film-plan.json')); R = self.run
        def get_ready():
            court = self.court(); return R.step('clip_ready', [n, jobs, parts, court, self.req, plan, V], n, keep=([], [f'{V}/proxy.mp4'] + [f'{V}/piece.mp4'] * draws_ahead(self.m, self.req, court, plan, jobs[0][4])))
        ready = Later(get_ready)
        edge = lambda: json.load(open(f'{V}/match/stretches.json'))['stretches'][n]
        def one(name, out, job):
            r = R.step(name, [job], n, keep=([f'{V}/match/court.json'] if name == 'follow' else [], [f'{V}/match/{out}'])); clone(f'{V}/match/{out}', f'{M}/{out}'); return r
        def ball(): ready.get(); return one('ball', f'ball/c{n}.npz', [V, n, *edge()])
        def follow(): return one('follow', f'tracks/c{n}.json', [V, n, *edge(), 1]) if ready.get()['tracks'] else None
        self.ball[n], self.follow[n] = Later(ball), Later(follow)
        def draw(tall):
            if not ready.get()['draw']: return None
            seg = next((x for x in planned.get() if x[2] == tall), None)
            return seg and (seg, R.step('render_part', [seg], f"{'tall' if tall else 'wide'}-c{n}", ident=f"draw-{n}-{'tall' if tall else 'wide'}", keep=(seen(seg[1]), [seg[1][:-5] + '.mp4'], corner_of(self.m, seg[1]))))
        def plan_it():
            if not ready.get()['draw']: return []
            self.ball[n].get(); self.follow[n].get(); return R.step('clip_plan', [n, n == len(jobs) - 1, json.load(open(f'{V}/match/stretches.json'))['scale'], V], n)
        planned = Later(plan_it)
        for tall in (False, True): self.draw[n, tall] = Later(draw, tall)

    def part(self, job):
        """(the file of this part drawn ahead, the answer of its step), or None: there is none, or its plan is not the plan of the job."""
        W, seg, tall, _ = job; name = os.path.basename(seg)[:-5].split('-', 1)[-1]
        if not name.startswith('point'): return None
        point = json.load(open(f'{W}/match/points.json'))['points'][int(name[5:])]; n = int(str(point.get('id', 'c-1'))[1:]); got = self.draw.get((n, tall)) and self.draw[n, tall].get()
        return (got[0][1][:-5] + '.mp4', got[1]) if got and same_plan(open(seg).read(), open(got[0][1]).read()) and corner_of(self.m, seg) == corner_of(self.m, got[0][1]) and seen(seg)[1:] and [open(x, 'rb').read() for x in seen(seg)[1:]] == [open(x, 'rb').read() for x in seen(got[0][1])[1:]] else None


def same_plan(a, b):
    """Whether two part files draw the same: the only difference is the folder in front of the track. Pure."""
    a, b = json.loads(a), json.loads(b)
    for x in (a, b):
        if x.get('track'): x['track'] = 'match/' + x['track'].split('/match/')[-1]
    return a == b


def seen(seg):
    """The files that a part is drawn from: its plan, the tracks and the ball, and every other file that it names (the opening, the end card)."""
    P = json.load(open(seg)); t = P.get('track'); more = []
    def walk(x):
        if isinstance(x, (dict, list)): [walk(y) for y in (x.values() if isinstance(x, dict) else x)]
        elif isinstance(x, str) and x.startswith('/') and x != t and os.path.isfile(x): more.append(x)
    walk(P); return [seg] + ([t, t.replace('/tracks/', '/ball/')[:-5] + '.npz'] if t else []) + more


def corner_of(m, seg):
    """What stands in the corner of a part (scorebox.part_corner): the moment of the day that its clip shows, and the score (with where the rallies were found first: honest.count_row; a replay shows the score of its point, so each part has them all). The drawing puts it into the part. And the colours
    of its clip (reel_colour.py), which the drawing reads too."""
    import honest
    W = seg.split('/match/')[0]; M = f'{W}/match'; name = os.path.basename(seg)[:-5].split('-', 1)[-1]; load = lambda f: json.load(open(f)) if os.path.exists(f) else {}
    P = load(f'{M}/points.json').get('points') or []; p = P[int(name[5:])] if name.startswith('point') and name[5:].isdigit() and int(name[5:]) < len(P) else {}
    n = int(str(p.get('id', 'c-1'))[1:]) if str(p.get('id', ''))[1:].isdigit() else -1; at = lambda L: L[n] if 0 <= n < len(L) else None; sets = m.score_sets(W)
    return [m.film_start(M), n, at(load(f'{M}/stretches.json').get('stretches') or []), at(load(f'{W}/film.json').get('clips') or []), None if sets == '-' else [load(sets), P, *filter(None, [honest.first_found(M, say=lambda *_: None)])], at(load(f'{W}/look.json').get('clips') or [])]


def follow_of(part):
    """Where render.py writes what the window of a tall part does. Pure."""
    return f"{os.path.dirname(part)}/follow/{os.path.basename(part)[:-4]}.follow.json"


def hook(run, m, ahead):
    """The stand-ins that do more than run the step: the clips go on alone, an answer of an earlier start is kept, and nobody is paid."""
    R = run; own = lambda name, one, all_=None: setattr(m, name, Stand(R, getattr(m, name), one, all_))
    own('court_exact', lambda v: R.step('court_exact', [v], keep=([], []))); start = m.court_exact.spawn
    def court(v): ahead.court = (x := start(v)).get; return x
    m.court_exact.spawn = court
    own('film_points', lambda *a: R.step('film_points', list(a[:3]), keep=([], [f'{a[2]}/point-finder.json'])))      # not until when the job waits: here it waits to the end (POINT_BALL_LIMIT), and a kept answer is found by what the step is given
    def cut(jobs):
        c, gb, turn, _ = cost('film_stretch', R.budget.cores, R.width); W = jobs[0][5]; parts = []; jobs = [list(j) for j in jobs]
        R.budget.take(c, gb, turn)      # held for all clips: the reading of the film is the long way, and no other step may push in between two clips
        try:
            for i, j in enumerate(jobs):
                parts.append(R.step('film_stretch', [j], i, keep=([], [f'{W}/parts/{k}' for k in (f'v4k-{i:02d}.mp4', f'vp-{i:02d}.mp4', f'a-{i:02d}.wav')]), taken=c)); m.is_fast(ahead.req) and ahead.begin(i, jobs, list(parts))
        finally: R.budget.give(c, gb)
        return parts
    own('film_stretch', None, cut)
    def first(kind, name): return lambda job: (kind.get(job[1]) and kind[job[1]].get()) or R.step(name, [list(job)], job[1])      # done ahead, or on its way; else the step
    own('follow', first(ahead.follow, 'follow')); own('ball', first(ahead.ball, 'ball'))
    def part(job):
        W, seg, tall, _ = job; out = seg[:-5] + '.mp4'; clip = clip_of('render_part', job); got = ahead.part(job); ahead.drawn[clip] = bool(got)
        if got and os.path.exists(follow_of(got[0])): clone(follow_of(got[0]), follow_of(out))
        if got: clone(got[0], out); r = [os.path.basename(out), *got[1][1:]]; R.remember('render_part', [list(job)], clip, seen(seg), r, corner_of(m, seg)); return r
        return R.step('render_part', [list(job)], clip, keep=(seen(seg), [out], corner_of(m, seg)))
    own('render_part', part)
    def hits(W):      # kept while the rallies and the tracks are the same; an opening with the players that is new has no "shots" in its list yet
        import glob; M = f'{W}/match'; made = sorted(glob.glob(glob.escape(M) + '/versus-m*.json')); ans = f'{R.root}/answers/opening_hits.json'
        if os.path.exists(ans) and any(d.get('kind') == 'players' and 'shots' not in d for d in (json.load(open(x)) for x in made)): os.remove(ans)
        return R.step('opening_hits', [W], keep=([f'{M}/clips.json', f'{M}/points.json', *sorted(glob.glob(glob.escape(M) + '/tracks/*.json'))], made))
    own('opening_hits', hits)
    # The paid reader of the serve is asked only when the request says "read_serves" (fastreel.reads_serves), and this computer never pays, also not then.
    own('read_serve', lambda job: (job[0], {'result': None, 'sheets': 0, 'usage': None, 'cost': 0.0, 'provider': None, 'failures': []}))
    m.sh = R.command


def table(lines):
    """The steps of a run as text, in the order of their start, and the sums. Pure."""
    S = sorted((x for x in lines if 'step' in x), key=lambda x: x['start']); head = f"{'step':<34}{'start':>9}{'end':>9}{'seconds':>9}{'lock':>7}{'work':>7}{'cores':>7}{'used':>6}{'GB':>6}  reads"
    row = lambda x: (f"{x['id'][:33]:<34}{x['start'][11:19]:>9}{x['end'][11:19]:>9}{x['seconds']:>9.0f}{x.get('lock_wait_s') or 0:>7.0f}{x['seconds'] - (x.get('lock_wait_s') or 0):>7.0f}"
                     f"{x.get('cores', ''):>7}{x.get('cores_used', ''):>6}{x.get('gb', ''):>6}  {'kept from an earlier start' if x.get('kept') else x.get('reads', '')}")
    return '\n'.join([head, *map(row, S)])


def watch(run, every=10):
    """load.jsonl: the load of the computer, and the cores and the memory of this run, every 10 s."""
    import shutil, subprocess, threading
    path = f'{run.root}/load.jsonl'
    def look():
        got = subprocess.run(['ps', '-Ao', 'pid=,ppid=,rss=,%cpu='], capture_output=True, text=True).stdout.split('\n'); P = [l.split() for l in got if len(l.split()) == 4]
        mine = {str(os.getpid())}
        for _ in range(12): mine |= {p[0] for p in P if p[1] in mine}
        me = [p for p in P if p[0] in mine]
        note(path, {'at': now(time.time()), 'run': run.id, 'load': round(os.getloadavg()[0], 1), 'cores': round(sum(float(p[3]) for p in me) / 100, 1), 'gb': round(sum(int(p[2]) for p in me) / 2 ** 20, 2),
                    'budget': run.budget.used, 'disk_free_gb': round(shutil.disk_usage(run.root).free / 2 ** 30, 1)})
    def go():
        while True:
            free = shutil.disk_usage(run.root).free / 2 ** 30
            if free < run.disk: run.fail('disk', f'{free:.1f} GB free, and the run keeps {run.disk} GB free'); return
            try: look()
            except (OSError, ValueError): pass
            if run.over.wait(every): return
    run.over = threading.Event(); threading.Thread(target=go, daemon=True).start()


def find_ffmpeg():
    """The folder of an ffmpeg that has zscale: an HDR film needs it."""
    import shutil, subprocess
    for d in (os.environ.get('FFBIN'), os.path.dirname(shutil.which('ffmpeg') or ''), '/opt/homebrew/opt/ffmpeg-full/bin', '/usr/local/opt/ffmpeg-full/bin'):
        if d and os.path.exists(f'{d}/ffmpeg') and ' zscale ' in subprocess.run([f'{d}/ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout: return d
    raise SystemExit('no ffmpeg with zscale: set FFBIN to its folder (macOS: brew install ffmpeg-full)')


def request_of(z, root, cheers=False):
    """The start request of the job for this film. cheers: CHEERS_TIMING_PROVEN of the job. While it is False the job itself leaves the cheers out and says so, here as on Modal: the wish goes on as it is."""
    req = json.load(open(z.request)) if z.request else {'matches': [{'code': 'LOCAL', 'score': '', 'title_a': 'Team A', 'title_b': 'Team B',
        'players': [{'id': f'p{k}', 'name': f'Player {k + 1}', 'team': k // 2} for k in range(4)]}]}
    music = any(f.startswith('kicksmash-music-') for f in os.listdir(z.assets)); crowd = os.path.isdir(f'{z.assets}/cheers') and any(f.endswith('.mp3') for f in os.listdir(f'{z.assets}/cheers'))
    req.update(out='job', video='film' + os.path.splitext(z.film)[1], whole=True, dry=True, crowd=bool(req.get('crowd', cheers) and (crowd or not cheers)))
    if not music: req['music'] = 'none'
    req.pop('ask_names', None)      # nobody can answer here: a name that is not sure stays out, and `not_here` says it
    for k, v in (('plan', z.plan), ('reel', 'fast' if z.fast else None)):
        if v: req[k] = v
        else: req.pop(k, None)
    return req


def store(z, root):
    """The store of the job, as links to the film and to what --assets has now: nothing of an earlier --assets stays."""
    os.makedirs(f'{root}/vol/assets', exist_ok=True)
    for x in os.listdir(f'{root}/vol/assets'):      # another --assets than last time: nothing of the old one stays
        if os.path.islink(f'{root}/vol/assets/{x}'): os.remove(f'{root}/vol/assets/{x}')
    for a, b in [(z.film, f'{root}/vol/film{os.path.splitext(z.film)[1]}')] + [(f'{z.assets}/{x}', f'{root}/vol/assets/{x}') for x in os.listdir(z.assets)]:
        if os.path.islink(b): os.remove(b)
        os.path.lexists(b) or os.symlink(a, b)
    if os.path.islink(f'{root}/vol/gallery'): os.remove(f'{root}/vol/gallery')
    if os.path.isdir(f'{z.assets}/gallery') and not os.path.lexists(f'{root}/vol/gallery'): os.symlink(f'{z.assets}/gallery', f'{root}/vol/gallery')      # the store has it beside assets/
    os.makedirs(f'{root}/vol/assets/cheers', exist_ok=True)      # no crowd sounds is fine, but the plan lists the folder


def film_began(m, req, root):
    """When the film began ('' when nobody knows), as the job finds it, asked once in a run."""
    d = f'{root}/box/job/began'; os.makedirs(d, exist_ok=True); m.write_json(req, f'{d}/request.json'); return m.film_start(d)


CLIP = 'clip-vit-base-patch32'      # the folder of assets with the weights of the man/woman model (openai/clip-vit-base-patch32, MIT licence)


def model_env(z):
    """who.py's man/woman model: the weights on this computer, never a download in a run."""
    return dict(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', **({'CLIP': f'{z.assets}/{CLIP}'} if os.path.isdir(f'{z.assets}/{CLIP}') else {}))


def not_here(z, req, models=None, cheers=False):
    """What the job on Modal has and this computer has not, for this reel: a line for each. The run says it, so that a poorer reel is never a surprise. models: is this module installed? cheers: as in `request_of`"""
    import importlib.util, score_door
    has = models or (lambda name: importlib.util.find_spec(name) is not None); asked = json.load(open(z.request)) if z.request else {}
    return [why for no, why in ((not req['crowd'] and asked.get('crowd', cheers), f'the sounds of a crowd ({z.assets}/cheers/*.mp3)'), (req.get('music') == 'none' and asked.get('music') != 'none', f'the music ({z.assets}/kicksmash-music-<name>.mp3)'),
                                (not z.fast and not (has('transformers') and os.path.isdir(f'{z.assets}/{CLIP}')), f'the man/woman model of who.py (the Python package transformers and the weights in {z.assets}/{CLIP}): fewer players at the far end have a name'),
                                (not z.fast and not os.path.exists(f'{z.assets}/gallery/faces.json'), f'the known faces of players ({z.assets}/gallery/faces.json): fewer names are sure'),
                                (bool(asked.get('ask_names')) and not z.fast, 'the question to the players who is who (ask_names): a name that is not sure stays out'),
                                (asked.get('score_chain') is not None and not score_door.payload(), f'the private score module (its folder in {score_door.VARIABLE}): no running score'),
                                (pays(asked), f'the running score: {NEVER}'),
                                (asked.get('read_serves') is True, 'the paid reader of the serve (read_serves): this computer never pays, so a clip opens where the plan says')) if no]


def of_this_computer():
    """(cores, GB) that a run may use when nobody says it: three quarters of the cores and half of the memory. The rest is for who works at this computer."""
    n = os.cpu_count() or 2; gb = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30
    return max(1, n * 3 // 4), max(2.0, round(gb / 2, 1))


def options(argv):
    import argparse; cores, gb = of_this_computer()
    p = argparse.ArgumentParser(prog='local_reel.py', description='A reel on this computer, from the film alone, with the steps of the reel job.')
    p.add_argument('film'); p.add_argument('--out', required=True, help='the work folder; the reel comes in <out>/reel'); p.add_argument('--assets', default=os.environ.get('REEL_ASSETS'))
    p.add_argument('--plan', choices=['points']); p.add_argument('--fast', action='store_true', help='no names, no faces, no score box'); p.add_argument('--cores', type=int, default=cores, help=f'for all steps together (here {cores}: three quarters)'); p.add_argument('--memory', type=float, default=gb, help=f'GB for all steps together (here {gb}: half)')
    p.add_argument('--wrap', default='', help='a command before each read of the film (a lock)'); p.add_argument('--request'); p.add_argument('--width', type=int, default=3840, help='the width of the clean file: 3840 as in the job; 2880 is quicker and a little less sharp')
    p.add_argument('--disk', type=float, default=10.0, help='the GB of disk that stay free')
    z = p.parse_args(argv); z.film, z.out = os.path.abspath(z.film), os.path.abspath(z.out)
    if not os.path.isfile(z.film): p.error(f'no film: {z.film}')
    if not z.assets or not all(os.path.isdir(f'{z.assets}/{x}') for x in ('models', 'fonts')): p.error('--assets: a folder with models/ and fonts/ is needed')
    if z.cores < 1 or z.memory <= 0: p.error('--cores and --memory must be more than 0')
    if any(c in z.out for c in ' \'"\\{}$`'): p.error('--out: a path without spaces, quotes and {}$')      # it goes into the job's source and into shell lines
    z.assets = os.path.abspath(z.assets); return z


def main(argv):
    import fcntl, signal
    z = options(argv); clean_env = dict(os.environ, REEL_ASSETS=z.assets); root = z.out; os.makedirs(f'{root}/vol', exist_ok=True)
    lock = open(f'{root}/run.lock', 'w')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: raise SystemExit(f'a run works in {root} now')
    st = os.stat(z.film); film = {'film': os.path.realpath(z.film), 'bytes': st.st_size, 'changed': int(st.st_mtime), 'width': z.width}; f = f'{root}/film.json'
    if os.path.exists(f) and json.load(open(f)) != film: raise SystemExit(f'{root} is the work folder of another film or width: {open(f).read()}')
    with open(f, 'w') as h: json.dump(film, h)
    os.environ.update(model_env(z))
    os.environ['CLEAN_WIDTH'] = str(z.width); run = Run(root, z.film, z.cores, z.memory, z.wrap, find_ffmpeg(), width=z.width); run.disk = z.disk
    store(z, root)
    tmp = f'{root}/box/job/tmp'; os.makedirs(tmp, exist_ok=True); os.environ.update(run.step_env('job', min(2, z.cores)), TMPDIR=tmp); a = time.time(); ahead = None; beside = []; watch(run)
    def stop(*_): raise run.fail('run', 'stopped by a signal')
    signal.signal(signal.SIGTERM, stop); signal.signal(signal.SIGINT, stop)
    try:
        m = job_module(root, 'job', lambda f: Stand(run, f)); req = request_of(z, root, m.CHEERS_TIMING_PROVEN); ahead = Ahead(run, m, req); hook(run, m, ahead); beside = hook_score(run, m, clean_env, pays(req))
        run.env['REEL_BEGAN'] = began = film_began(m, req, root); m.film_start = lambda M: began
        gone = not_here(z, req, cheers=m.CHEERS_TIMING_PROVEN); print('Not on this computer, so not in this reel:\n' + '\n'.join('- ' + x for x in gone) if gone else 'This computer has everything that the job on Modal has for this reel.', flush=True)
        note(run.times, {'run': run.id, 'started': now(a), 'film': os.path.basename(z.film), 'cores': z.cores, 'memory_gb': z.memory, 'fast': z.fast, 'width': z.width, 'plan': z.plan, 'not_here': gone})
        res = m.run_make(req)
        for x in os.listdir(res['reel']): clone(f"{res['reel']}/{x}", f'{root}/reel/{x}')
        m.write_json(res, f'{root}/result.json'); code = 0
    except BaseException as e:
        for x in (signal.SIGTERM, signal.SIGINT): signal.signal(x, signal.SIG_IGN)      # it stops already, and it ends what it started first
        if not isinstance(e, StepFailed):
            import traceback; traceback.print_exc(); e = run.fail('run', f'{type(e).__name__}: {e}')
        print(f'\n{e}', file=sys.stderr, flush=True); code = 1; run.settle()
    finally: run.over.set()
    drawn = ahead.drawn if ahead else {}
    if not code: run.end()
    for b in beside: b.t.join(300)      # a phase of the score module that was stopped: its end, and the sweep after it
    mine = [x for x in lines_of(run.times) if x.get('run') == run.id and 'step' in x]; total = time.time() - a
    wait_s = sum(x.get('lock_wait_s') or 0 for x in mine)
    fell = [] if code else res.get('fallbacks') or []
    note(run.times, {'run': run.id, 'ended': now(time.time()), 'seconds': round(total, 1), 'lock_wait_s': round(wait_s, 1), 'most_cores': run.budget.most, 'most_gb': round(run.budget.most_gb, 1), 'ok': code == 0, 'drawn_ahead': drawn, 'fallbacks': fell})
    print('\n' + table(mine)); print(f'\n{"the reel: " + root + "/reel" if not code else "no reel"}. {total / 60:.1f} minutes, {wait_s / 60:.1f} of them a step waited for the lock of the film. '
          f'{sum(drawn.values())} parts drawn ahead, {sum(not v for v in drawn.values())} after the plan.', flush=True)
    if not code: print(m.ways_out_text(fell), flush=True)      # the last lines, as in the log of the job
    return code


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['--tool']: sys.exit(tool(a[1], a[2:]))
    if a[:1] == ['--held']: held(a[1], a[2:])
    if a[:1] == ['--step']: sys.exit(step(a[1]))
    sys.exit(main(a))
