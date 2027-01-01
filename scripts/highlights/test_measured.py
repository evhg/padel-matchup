"""Tests for measured.py: the ffmpeg calls whose pictures a program measures have 4 filter threads, whatever the cores of their step, on the runner of a Mac and on Modal; every other call is cut to
the cores as before. And the time of each such picture, from the log of an old and of a new ffmpeg. A small script stands in for ffmpeg and writes down what it was asked: no film, no model, no network.
usage: python test_measured.py      (the last line is "ok <n> checks"; the calls themselves need numpy, OpenCV and scipy: without them they are left out and the line says so)"""
import json, os, re, subprocess, sys, tempfile, threading
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ['PYTHONDONTWRITEBYTECODE'] = '1'; sys.dont_write_bytecode = True
import local_reel as L, measured
n_ok = 0
FOUR = ['-filter_threads', '4', '-filter_complex_threads', '4']
CALLS = {'court from a film': 2, 'exact court: crops': 2, 'exact court: small': 1, 'film report': 1, 'point finder': 1, 'faces: a second': 1, 'faces: again': 1}      # each measured call, and how often `calls` makes it start ffmpeg


def ok(cond, msg):
    global n_ok
    if not cond: raise AssertionError(msg)
    n_ok += 1


def calls(film, work, wrap):
    """In a process of its own: each measured call once, as the job makes it. The stand-in for ffmpeg gives no picture, and each call can live with that."""
    import court_find as cf, film_report as fr, point_finder as pf, portrait_search as ps
    def one(name, f):
        os.environ['CALL'] = name
        try: f()
        except RuntimeError as e: assert 'ffmpeg failed' in str(e), e
    os.makedirs(f'{work}/kept', exist_ok=True); open(cf.kept_frame(f'{work}/kept', 0.5), 'w').close(); w = [wrap] if wrap else []
    big = cf.Film4K(film, work, f'{work}/kept'); info = dict(w=3840, h=2160, fps=60, trc='arib-std-b67'); at = dict(k='0', t=9.0, face=[0.5, 0.4, 0.025, 0.05])
    one('court from a film', lambda: cf.video_frames(film, 2))
    one('exact court: crops', lambda: big.grab(0.5, [(0, 0, 64, 64), (64, 64, 64, 64)]))      # the frame that was kept, and then the film
    one('exact court: small', lambda: big.small(0.5))
    one('film report', lambda: fr.Film(film).frame(0.5))
    one('point finder', lambda: list(pf.pictures(film, dict(w=3840, h=2160, seconds=60.0, key_gap=1.0, hdr='arib-std-b67'), threads=1, wrap=w)))
    one('faces: a second', lambda: ps.read_second(film, info, at, 2))
    one('faces: again', lambda: ps.read_again(film, info, dict(at, at=(0, 0, 640, 640), face=[100, 100, 96, 108], nth=(8.5, 3)), {}, 2))


def threads(args, name): return [y for x, y in zip(args, args[1:]) if x == name]


def test_the_number():
    ok(measured.FILTER_THREADS == 4 and measured.ARGS == FOUR, 'the number with which the answers were checked')
    was = os.environ.pop(measured.MARK, None); e = measured.env()
    ok(e.get(measured.MARK) and {k: v for k, v in e.items() if k != measured.MARK} == dict(os.environ) and measured.MARK not in os.environ, 'the mark is in the environment of the call, and not in the one of the program')
    if was: os.environ[measured.MARK] = was


def test_the_runner():
    """tool_args: only a call with the mark and the fixed number in front keeps it."""
    rest = ['-v', 'error', '-threads', '4', '-i', 'a', '-vf', 'x', '-']; mark = {measured.MARK: '1'}
    for cores in (1, 3, 6, 12):
        env = {'REEL_READ': str(cores), 'REEL_THREADS': str(cores), 'REEL_X264': '4', 'REEL_FF': '/ff'}; t = str(min(4, cores)); c = str(cores); lead = lambda n: ['-filter_threads', n, '-filter_complex_threads', n]
        ok(L.tool_args('ffmpeg', FOUR + rest, {**env, **mark}) == ['/ff/ffmpeg', *FOUR, *rest[:3], t, *rest[4:]], f'{cores} cores: a measured call has 4, once, and its decoder no more than the cores')
        ok(L.tool_args('ffmpeg', FOUR + ['-i', 'a', '-'], {**env, **mark}) == ['/ff/ffmpeg', *FOUR, '-threads', c, '-i', 'a', '-'], f'{cores} cores: and a measured call that names no decoder threads')
        ok(L.tool_args('ffmpeg', FOUR + rest, env) == ['/ff/ffmpeg', *lead(t), *lead(t), *rest[:3], t, *rest[4:]], f'{cores} cores: the same call without the mark is cut as before')
        ok(L.tool_args('ffmpeg', rest, {**env, **mark}) == L.tool_args('ffmpeg', rest, env) == ['/ff/ffmpeg', *lead(t), *rest[:3], t, *rest[4:]], f'{cores} cores: the mark alone changes nothing')
        for other in (lead('9'), ['-v', 'error', *FOUR]): ok(L.tool_args('ffmpeg', other + ['-i', 'a', '-'], {**env, **mark}) == L.tool_args('ffmpeg', other + ['-i', 'a', '-'], env), f'{cores} cores: nor does the mark with another number, or with the number in another place: {other}')
        ok(L.tool_args('ffprobe', ['x'], {**env, **mark}) == ['/ff/ffprobe', '-threads', c, 'x'], f'{cores} cores: ffprobe has no filters')
        ok(L.tool_args('ffprobe', FOUR + ['x'], {**env, **mark}) == ['/ff/ffprobe', '-threads', c, *lead(t), 'x'], f'{cores} cores: and the mark does nothing for ffprobe: its arguments stay, cut as for each other call')


def test_the_source():
    """Each file with a tone curve is one that measures, or one of those that were looked at and left. And in the first ones no ffmpeg with a picture goes without the fixed number."""
    tone = re.compile(r"zscale=|\bhdr\.(vf|sdr|_TAIL)|\bTONE\b"); have = {f for f in os.listdir(HERE) if f.endswith('.py') and not f.startswith('test_') and tone.search(open(f'{HERE}/{f}').read())}
    changed = {'court_find.py': 4, 'film_report.py': 1, 'point_finder.py': 1, 'portrait_search.py': 2}
    marks = {'court_find.py': 3, 'film_report.py': 1, 'point_finder.py': 1, 'portrait_search.py': 1}      # the places that start the calls (one place can start several)
    reel = {'film_clips.py', 'render.py', 'reel_colour.py', 'reel_points.py', 'versus.py', 'build.py', 'review.py', 'hdr.py', 'local_reel.py'}      # the pictures of the reel itself, or none
    by_hand = {'ball_score_film.py', 'gallery.py', 'hit_frames.py', 'label_clips.py', 'player_tracks.py', 'portrait_film.py'}      # tools that no step of the job starts
    ok(have == {*changed, *reel, *by_hand}, f'a new file with a tone curve: does a program measure its pictures? Then measured.py. {sorted(have ^ {*changed, *reel, *by_hand})}')
    for f, n in changed.items():
        # a command: "ffmpeg" in a list, and its first option behind it. The question for the filters and the read of the sound give no picture
        s = open(f'{HERE}/{f}').read(); bare = [l.strip()[:90] for l in s.split('\n') if re.search(r"""(ffbin\('ffmpeg'\)|\bFFMPEG|'ffmpeg'), (?=['*])(?!\*measured\.ARGS)""", l) and "'-filters'" not in l and "'-vn'" not in l]
        ok(s.count("*measured.ARGS, '-") == n and bare == [], f'{f}: {n} measured calls, and no other one that reads pictures: {bare}')
        ok(s.count('env=measured.env()') == marks[f], f'{f}: {marks[f]} places that start such a call give it the mark (the runner on a Mac cuts the number without it)')


def test_the_calls():
    """The real functions, through the runner's own ffmpeg, lock and all, and as on Modal, where ffmpeg is started as it is."""
    with tempfile.TemporaryDirectory() as d:
        d = os.path.realpath(d); os.makedirs(f'{d}/ff'); film = f'{d}/film.mov'; open(film, 'w').close(); log = f'{d}/log'
        info = {'format': {'duration': '60'}, 'streams': [{'codec_type': 'video', 'width': 3840, 'height': 2160, 'color_transfer': 'arib-std-b67', 'r_frame_rate': '60/1', 'avg_frame_rate': '60/1'}]}
        for name, text in (('ffprobe', f"echo '{json.dumps(info)}'"), ('ffmpeg', f'case "$*" in *-filters*) echo " .S. zscale V->V x";; *) echo "$CALL|$*" >> {log}; exit 1;; esac')):
            open(f'{d}/ff/{name}', 'w').write(f'#!/bin/sh\n{text}\n'); os.chmod(f'{d}/ff/{name}', 0o755)
        def asked(env, *how):
            if os.path.exists(log): os.remove(log)
            r = subprocess.run([sys.executable, os.path.abspath(__file__), '--calls', film, f'{d}/work', *how], env=env, capture_output=True, text=True); ok(r.returncode == 0, r.stderr[-1500:])
            out = {}
            for l in open(log).read().splitlines(): k, a = l.split('|', 1); out.setdefault(k, []).append(a.split())
            ok({k: len(v) for k, v in out.items()} == CALLS, f'each measured call was made: { {k: len(v) for k, v in out.items()} }'); return out
        R = L.Run(f'{d}/run', film, 12, 6.0, ff=f'{d}/ff')
        for cores in (1, 3, 6, 12):
            env = {k: v for k, v in R.step_env('court_exact', cores).items() if k != measured.MARK}
            for k, A in asked(env, 'mac', f'{R.bin}/film-lock').items():
                ok(all(a[:4] == FOUR and threads(a, '-filter_threads') == threads(a, '-filter_complex_threads') == ['4'] for a in A), f'a step of {cores} cores on a Mac: {k}: {A[0][:12]}')
                ok(all(int(x) <= cores for a in A for x in threads(a, '-threads')), f'a step of {cores} cores on a Mac: its decoder has no more than the cores: {k}: {A[0][:12]}')
        plain = subprocess.run([f'{R.bin}/film-lock', f'{R.bin}/ffmpeg', *FOUR, '-i', film, '-'], env=dict(env_of(R, 1), CALL='plain'), capture_output=True, text=True); last = open(log).read().splitlines()[-1]
        ok(plain.returncode == 1 and threads(last.split('|')[1].split(), '-filter_threads') == ['1', '1'], f'the same words without the mark, in a step of 1 core: {last}')
        bare = {k: v for k, v in os.environ.items() if not k.startswith('REEL_') and not k.endswith('_NUM_THREADS') and k not in ('PYTHONPATH', 'COURT_FF_WRAP')}
        for cores in (1, 3, 6, 12):
            for k, A in asked(dict(bare, FFBIN=f'{d}/ff', PATH=f"{d}/ff:{os.environ['PATH']}"), 'modal', str(cores)).items():
                ok(all(a[:4] == FOUR and threads(a, '-filter_threads') == threads(a, '-filter_complex_threads') == ['4'] for a in A), f'a step of {cores} cores on Modal: {k}: {A[0][:12]}')


LINE = '[Parsed_showinfo_3 @ 0x7f] '
def log61(base, pts): return [f'{LINE}config in time_base: {base[0]}/{base[1]}, frame_rate: 30000/1001\n', f'{LINE}config out time_base: 0/0, frame_rate: 0/0\n'] + [f'{LINE}n:{k:4d} pts:{p:7d} pts_time:{p * base[0] / base[1]:<7.6g} duration:   1001 duration_time:0.0333667 fmt:bgr24 cl:unspecified sar:1/1 s:64x48 i:P iskey:1 type:I \n' for k, p in enumerate(pts)]      # as ffmpeg 6.1 writes them


def test_the_clock():
    """The times of pictures: from the whole number and the time base, with the digits of ffmpeg 9, whatever text stands beside them."""
    def told(lines): c = measured.Clock(); return [t for t in (c.time(l) for l in lines) if t is not None]
    for base, pts, want in (((1, 90000), [0, 111111000, 900003003], [0.0, 1234.566667, 10000.033367]), ((1001, 60000), [1, 73999, 719281], [0.0166833, 1234.549983, 12000.004683]), ((1, 20000), [1, -1, 200001], [0.00005, -0.00005, 10.00005]), ((1, 1000000), [11, 7, 999999], [0.000011, 0.000007, 0.999999])):
        got = told(log61(base, pts)); ok(got == want, f'the time base {base}: {got}, not {want}')
    lines = log61((1, 90000), [111111000, 5]); ok('pts_time:1234.57 ' in lines[2] and '5.55556e-05' in lines[3], f'and the text beside it is the one of 6.1: {lines[2:]}')
    ok(told(lines[1:]) == [] and told([lines[0], f'{LINE}n:   3 pts:  NOPTS pts_time:NOPTS   duration: 1\n', 'frame= 3 fps=0 time=00:00:01.00\n', f'{LINE}config in time_base: 1/10, x\n', f'{LINE}n:   4 pts:     25 pts_time:2.5     duration: 1\n']) == [2.5], 'no time without a time base, none for a picture that has none, and a new time base counts from there')
    ok(told([f'{LINE}config in time_base: 0/0, frame_rate: 0/0\n', lines[1], f'{LINE}n:   0 pts:      5 pts_time:5 duration: 1\n']) == [] and told([lines[0], f'{LINE}config in time_base: 0/0, x\n', lines[2]]) == [], 'the time base 0/0 is none: no time, and no error')
    # the text that ffmpeg 9.1 wrote for these numbers (1 January 2027): the same digits
    said = {(1, 15360): {1: '0.0000651042', 7: '0.000455729', 512: '0.0333333', 15359: '0.999935', 15361: '1.000065'}, (1001, 30000): {1: '0.0333667', 3: '0.1001', 29: '0.967633', 30: '1.001', 400001: '13346.700033'}}
    ok(all(measured.as_told(p * (a / b)) == float(t) for (a, b), x in said.items() for p, t in x.items()), f'as ffmpeg 9 writes a time: { {p: measured.as_told(p * (a / b)) for (a, b), x in said.items() for p in x} }')


def test_the_readers():
    """The point finder and the ball finder take their times from that clock: an ffmpeg that writes as 6.1 does gives them the whole number, and one that says no time is an error, not a guess."""
    import ball_exact, point_finder as pf
    with tempfile.TemporaryDirectory() as d:
        want = [1234.566667, 1234.600033, 1234.6334]; lines = log61((1, 90000), [111111000, 111114003, 111117006])
        def stand_in(lines, size): open(f'{d}/log', 'w').writelines(lines); open(f'{d}/ffmpeg', 'w').write(f'#!/bin/sh\ncat {d}/log >&2\nhead -c {3 * size} /dev/zero\n'); os.chmod(f'{d}/ffmpeg', 0o755)
        was = pf.ffbin; pf.ffbin = lambda name: f'{d}/{name}'; info = dict(w=64, h=48, seconds=2000.0, key_gap=1.0, hdr=None)
        try:
            stand_in(lines, 64 * 48 * 3); got = [t for t, _ in pf.pictures('film', info)]; ok(got == want, f'the point finder: {got}'); got = [t for t, _ in pf.pictures('film', info, a=10.0)]; ok(got == [t + 10.0 for t in want], f'and from a place in the film: {got}')
            stand_in(lines[1:], 64 * 48 * 3)
            try: list(pf.pictures('film', info)); said = ''
            except RuntimeError as e: said = str(e)
            ok('a picture without a time' in said, said)
            # a line that breaks the thread which hears ffmpeg: the reader says so at once, and does not wait for the next time for ever
            def torn(self, line): raise ValueError('a line that nobody can read')
            stand_in(lines, 64 * 48 * 3); end = []; told, measured.Clock.time = measured.Clock.time, torn; hook, threading.excepthook = threading.excepthook, lambda a: None
            def ask():
                try: list(pf.pictures('film', info)); end.append('pictures')
                except RuntimeError as e: end.append(str(e))
            try: t = threading.Thread(target=ask, daemon=True); t.start(); t.join(20)
            finally: measured.Clock.time = told; threading.excepthook = hook
            ok(len(end) == 1 and 'a picture without a time' in end[0], f'a thread that broke: {end or "the reader waits for ever"}')
        finally: pf.ffbin = was
        film = ball_exact.Film.__new__(ball_exact.Film); film.__dict__.update(path='film', ff=[f'{d}/ffmpeg'], seek=False, start=0.0, end=0.0, fps=30.0); clip = ball_exact.Clip(size=(48, 64), room=40)
        stand_in(lines, 64 * 48 * 3 // 2); film.read(clip, 1234.56, 1234.64, (0, 0, 64, 48)); ok(list(clip.close().pts) == want, f'the ball finder: {clip.pts}')


def env_of(R, cores): return {k: v for k, v in R.step_env('court_exact', cores).items() if k != measured.MARK}


def main(argv):
    if argv[:1] == ['--calls']:
        film, work, where, x = argv[1:]
        if where == 'modal':      # the first line of a step of the job, and ffmpeg from the PATH: this computer can have one in a folder that point_finder.py looks in first
            L.job_module(f'{work}/job', 'x', lambda f: f).few_threads(int(x), HERE); assert os.environ['REEL_THREADS'] == x
            import point_finder; point_finder.ffbin = lambda name: name
        calls(film, work, x if where == 'mac' else ''); return
    try: import numpy, scipy, cv2      # noqa: F401
    except ImportError: whole = False
    else: whole = True
    test_the_number(); test_the_runner(); test_the_source(); test_the_clock()
    if whole: test_the_calls(); test_the_readers()
    print(f'ok {n_ok} checks' + ('' if whole else ', WITHOUT numpy'))


if __name__ == '__main__': main(sys.argv[1:])
