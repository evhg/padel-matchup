"""The checks of score_door.py with a stand-in for the private module: a folder with an entry.py of a few lines (`module`), whose switches.json says how each phase behaves. No model and no film.

    python test_score_door.py [the names of some of its functions]

modal/test_fastreel.py and test_local_reel.py use `module` too."""
import contextlib, io, json, os, signal, subprocess, sys, tempfile, threading, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
import score_door as D

ENTRY = r'''
import json, os, subprocess, sys, time
a = sys.argv[1:]; what = a[0]; o = dict(zip(a[1::2], a[2::2])); work = o['--work']; here = os.path.dirname(os.path.abspath(__file__)); S = json.load(open(here + '/switches.json')); how = S.get(what, 'good')
def note(**k):
    with open(work + ('/sweeps.jsonl' if what == 'sweep' else '/calls.jsonl'), 'a') as f: f.write(json.dumps(dict(k, what=what, args=o, at=time.time(), key=any(x in os.environ for x in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'RUNNER_WALLET_KEY', 'RUNNER_WALLET_KEY_FILE')), names=sorted(x for x in os.environ if x.startswith(('ANTHROPIC', 'CLAUDE_CODE_USE', 'RUNNER_'))), module=os.environ.get('KICKSMASH_SCORE_PAYLOAD'), cores=os.environ.get('KICKSMASH_SCORE_CORES'), pid=os.getpid(), path=os.environ.get('PATH'), ff=os.environ.get('FFBIN'), assets=os.environ.get('REEL_ASSETS'))) + '\n')
note(begins=True)
if 'nap' in S and what in S['nap']: time.sleep(S['nap'][what])
def start(**k):
    child = subprocess.Popen([sys.executable, '-I', '-c', 'import signal, time; %stime.sleep(300)' % ('signal.signal(signal.SIGTERM, signal.SIG_IGN); ' if S.get('deaf') else '')], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **k); note(child=child.pid)
    with open(work + '/running.txt', 'a') as f: f.write('%d\n' % child.pid)
if what == 'sweep':
    for l in open(work + '/running.txt') if os.path.exists(work + '/running.txt') and how == 'good' else []:
        try: os.kill(int(l), 9)
        except OSError: pass
    if how == 'slow': time.sleep(300)
    print('two lines\nprogram 7 does not end' if how == 'fail' else 'all is quiet'); sys.exit(how == 'fail')
if what == 'cost':
    print('no object' if how == 'broken' else json.dumps(S.get('cost_is', {'requests': 3, 'dollars': {'list': 0.5}}))); sys.exit(how == 'fail')
json.load(open(o['--request'])); assert os.path.exists(o['--film'])
if what == 'check': print('ok   ffmpeg     it runs' if how == 'good' else 'FAIL ffmpeg     it does not run' if how == 'fail' else 'ok   ffmpeg     it runs\nwarn out folder  the lock does not hold')
if how == 'crash': raise SystemExit('a line that no reel shows')
if how == 'slow':
    if S.get('deaf'): import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)
    start(); start(start_new_session=True); note(ready=True); time.sleep(300)
if how == 'dies': start(); start(start_new_session=True); note(ready=True); os.kill(os.getpid(), 9)
if how == 'spends':      # one dollar after the other goes into the folder, as long as the limit of the request lets it, with what was spent there before
    while True:
        spent = sum(1 for _ in open(work + '/spent.txt')) if os.path.exists(work + '/spent.txt') else 0
        if spent >= json.load(open(o['--request']))['score_chain']['max_dollars']: break
        with open(work + '/spent.txt', 'a') as f: f.write('1\n')
        time.sleep(S.get('each', 0.05))
doc = {'ok': how != 'fail', 'why': 'the film is too dark' if how == 'fail' else None}
if what == 'phase1': doc['warm_up'] = S.get('warm_up')
if what == 'phase3':
    doc.update(rows=3, rows_with_score=2); json.load(open(o['--finder'])); os.makedirs(work + '/box', exist_ok=True)
    for name in S.get('box', ['score-count.json']): json.dump(S.get('count', {}), open(work + '/box/' + name, 'w'))
doc = S.get('answer', doc)
with open(f'{work}/{what}.json', 'w') as f: f.write('{"ok": tr' if how == 'broken' else '["ok"]' if how == 'list' else json.dumps(doc))
note(ends=True); sys.exit(1 if how in ('fail', 'exit') else 0)
'''
ASK = {'form': 'plain', 'transport': 'anthropic', 'max_dollars': 8}
n_ok = 0


def ok(cond, msg):
    global n_ok
    if not cond: raise AssertionError(msg)
    n_ok += 1


def module(folder, **switches):
    """The stand-in module in `folder` -> the folder."""
    os.makedirs(folder, exist_ok=True)
    with open(f'{folder}/entry.py', 'w') as f: f.write(ENTRY)
    with open(f'{folder}/switches.json', 'w') as f: json.dump(switches, f)
    return folder


def calls(work):
    """What the module was asked in this work folder, in its order."""
    f = f'{work}/calls.jsonl'; return [json.loads(l) for l in open(f)] if os.path.exists(f) else []


def sweeps(work):
    """The calls `sweep`: they stand apart, for they come after each forced end."""
    f = f'{work}/sweeps.jsonl'; return [json.loads(l) for l in open(f)] if os.path.exists(f) else []


def started(work): return [c['child'] for c in calls(work) if 'child' in c]


def till(what, seconds=20):
    """Waits until this is true -> is it?"""
    end = time.time() + seconds
    while not what() and time.time() < end: time.sleep(0.02)
    return bool(what())


def asked(work): return [c['what'] for c in calls(work) if c.get('begins')]


def alive(pid):
    try: os.kill(pid, 0)
    except OSError: return False
    return subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()[:1] not in ('', 'Z')


class Shared:
    """Stands in for modal.Dict: what all machines share. `put` with skip_if_exists looks and writes in one step, as the server does. down: it gives no answer."""
    def __init__(self): self.d, self.lock, self.down, self.asked = {}, threading.Lock(), False, []
    def one(self, what, key):
        self.asked.append((what, key))
        if self.down: raise ConnectionError('no answer')
    def get(self, key, default=None):
        with self.lock: self.one('get', key); return json.loads(json.dumps(self.d[key])) if key in self.d else default
    def pop(self, key, default=None):
        with self.lock: self.one('pop', key); return self.d.pop(key, default)
    def put(self, key, value, *, skip_if_exists=False):
        with self.lock:
            self.one('put', key)
            if skip_if_exists and key in self.d: return False
            self.d[key] = value; return True


class Times:
    """The seconds of score_door for a test. `with Times(BEAT=0.1):`"""
    def __init__(self, **k): self.k = k
    def __enter__(self): self.was = {k: getattr(D, k) for k in self.k}; [setattr(D, k, v) for k, v in self.k.items()]
    def __exit__(self, *_): [setattr(D, k, v) for k, v in self.was.items()]


class Place:
    """A work folder with a request and a film, and the module beside it."""
    def __init__(self, ask=ASK, module_too=True, **switches):
        self.t = tempfile.TemporaryDirectory(); d = os.path.realpath(self.t.name); self.work = f'{d}/score'; os.makedirs(self.work); self.film = f'{d}/film.mov'; open(self.film, 'w').close()
        self.finder = f'{d}/point-finder.json'; json.dump({}, open(self.finder, 'w')); json.dump({'score_chain': ask}, open(f'{self.work}/request.json', 'w')); self.env = dict(os.environ, **{D.VARIABLE: f'{d}/module', 'ANTHROPIC_API_KEY': 'no-key'})
        if module_too: module(f'{d}/module', **switches)
    def __enter__(self): self.was = dict(os.environ); os.environ.clear(); os.environ.update(self.env); return self
    def __exit__(self, *_): os.environ.clear(); os.environ.update(self.was); self.t.cleanup()
    def run(self, what, **k): return D.run(what, self.film, self.work, **dict({'finder': self.finder} if what == 'phase3' else {}, **k))


class Threaded:
    """A step of the job as the store of steps has it: `spawn` starts it, and its call has `get` and `cancel`."""
    def __init__(self, f): self.f = f
    def spawn(self, *a):
        halt, kept = threading.Event(), []; t = threading.Thread(target=lambda: kept.append(self.f(*a, halt=halt)), daemon=True); t.start()
        def get(timeout=None):
            t.join(timeout)
            if not kept: raise TimeoutError()
            return kept[0]
        return types.SimpleNamespace(get=get, cancel=halt.set)


def wait(call, seconds, name):
    """As fastreel.answer_of."""
    try: return call.get(timeout=seconds)
    except Exception: call.cancel(); raise


def shape(w):
    if not isinstance(w, list) or any(len(x) != 2 for x in w): raise ValueError('no')


def door(place, until=60, **k):
    s = {'phase1': Threaded(lambda f, w, halt: D.run('phase1', f, w, halt=halt)), 'phase2': Threaded(lambda f, w, halt: D.run('phase2', f, w, halt=halt)), 'rest': Threaded(lambda what, f, w, finder=None, halt=None: D.run(what, f, w, finder=finder, halt=halt))}
    d = D.Door(s, place.film, place.work, time.time() + until, wait, shape, **k); d.start(); return d


def test_refused():
    ok(D.refused(ASK) is None and D.refused({'form': 'session', 'transport': 'sub'}) is None and D.refused({'form': 'plain', 'transport': 'sub', 'max_dollars': 1.5}) is None, 'the ways that are allowed')
    for ask, word in ((True, 'object'), ('plain', 'object'), ([], 'object'), ({}, 'form'), ({'form': 'plain'}, 'transport'), (dict(ASK, form='other'), 'form'), (dict(ASK, form=['plain']), 'form'), (dict(ASK, transport=None), 'transport'), (dict(ASK, form='session'), 'needs the form'),
                      (dict(ASK, extra=1), 'nobody knows'), *((dict(ASK, max_dollars=x), 'max_dollars') for x in (None, 0, -1, True, '8', float('nan'), float('inf'), D.MOST + 0.01, 10 ** 400)), ({'form': 'plain', 'transport': 'anthropic'}, 'max_dollars'), ({'form': 'plain', 'transport': 'sub', 'max_dollars': 'x'}, 'max_dollars')):
        ok(word in (D.refused(ask) or ''), f'{ask} is refused for its {word}: {D.refused(ask)}')
    for by in ('anthropic', 'runner'):      # each transport that pays has the same rules, and the reason names the one that was asked
        paid = {'form': 'plain', 'transport': by}; ok([D.refused(dict(paid, max_dollars=x)) for x in (8, 0.5, D.MOST)] == [None] * 3, f'{by} with a good limit')
        for ask in (paid, *(dict(paid, max_dollars=x) for x in (None, 0, -1, True, '8', D.MOST + 0.01))): ok(D.refused(ask) == f'the transport "{by}" pays for each call, so "score_chain" needs "max_dollars", a number over 0 and at most 100', f'{ask}: nothing is paid without a limit: {D.refused(ask)}')
        ok(D.refused(dict(paid, form='session', max_dollars=8)) == f'the transport "{by}" needs the form "plain"', f'{by} with another form')


def test_calls():
    with Place(warm_up=[[0, 7]]) as p:
        ok(p.run('phase1', cores=5) == {'ok': True, 'why': None, 'warm_up': [[0, 7]]} and p.run('phase2') == {'ok': True, 'why': None} and p.run('phase3') == {'ok': True, 'why': None, 'rows': 3, 'rows_with_score': 2}, 'three good phases')
        ok(p.run('cost') == {'ok': True, 'why': None, 'cost': {'requests': 3, 'dollars': {'list': 0.5}}}, 'what the module used')
        C = {c['what']: c for c in calls(p.work)}; R = f'{p.work}/request.json'
        ok([C[k]['args'] for k in ('phase1', 'phase2', 'phase3', 'cost')] == [{'--film': p.film, '--work': p.work, '--request': R}] * 2 + [{'--film': p.film, '--work': p.work, '--request': R, '--finder': p.finder}, {'--work': p.work}], f'the arguments of each call: {C}')
        ok([C[k]['key'] for k in ('phase1', 'phase2', 'phase3', 'cost')] == [True, True, False, False] and C['phase1']['cores'] == '5', 'only the two phases with a model get the key that pays, and a phase hears its cores')
    with Place({'form': 'session', 'transport': 'sub'}) as p: p.run('phase1'); p.run('phase2'); ok([c['key'] for c in calls(p.work)] == [False] * 4, 'another transport never gets the key that pays')
    for ask in ({'form': 'plain', 'transport': 'anthropic'}, None):
        with Place(ask) as p: ok(p.run('phase1')['ok'] is False and calls(p.work) == [], f'{ask}: refused also on the machine of the phase, before the module starts')
    with Place(module_too=False) as p: ok('no score module' in p.run('phase1')['why'], 'no folder')
    with Place() as p: os.remove(f'{p.work}/request.json'); ok('cannot be read' in p.run('phase1')['why'] and calls(p.work) == [], 'no request')


def test_bad_answers():
    for what in ('phase1', 'phase2', 'phase3'):
        for how, word in (('fail', 'too dark'), ('crash', 'no answer'), ('broken', 'no answer'), ('list', 'no answer'), ('exit', 'exit code is 1')):
            with Place(**{what: how}) as p: r = p.run(what); cut = word == 'no answer'; ok({k: r[k] for k in r if k != 'why'} == dict({'ok': False}, **({'cut': True} if cut else {})) and word in r['why'] and 'no reel shows' not in r['why'] and len(sweeps(p.work)) == cut, f'{what} {how}: {r}')
    with Place(answer={'ok': 'yes', 'why': None}) as p: r = p.run('phase2'); ok(r['ok'] is False and 'without a reason' in r['why'], f'only true is a yes: {r}')
    for how in ('fail', 'broken'):
        with Place(cost=how) as p: ok(p.run('cost')['ok'] is False, f'cost {how}')
    with Place(phase3='crash') as p:      # what an earlier call left is no answer of this one
        json.dump({'ok': True}, open(f'{p.work}/phase3.json', 'w')); os.makedirs(f'{p.work}/box'); json.dump({}, open(f'{p.work}/box/score-count.json', 'w'))
        ok(p.run('phase3')['ok'] is False and os.listdir(f'{p.work}/box') == [], 'the answer and the score of an earlier call go away first')


def test_stopped():
    for name, k in (('no end after', {'limit': 1}), ('it was stopped', {'halt': threading.Event()})):
        with Place(phase2='slow') as p:
            if 'halt' in k: threading.Timer(1, k['halt'].set).start()
            a = time.time(); r = p.run('phase2', **k); pids = [c['pid'] for c in calls(p.work) if c.get('begins')] + started(p.work)
            ok(r['ok'] is False and r['cut'] is True and name in r['why'] and time.time() - a < 20 and len(pids) == 3 and till(lambda: not any(map(alive, pids)), 2), f'{name}: the program and what it started are gone, also what has a session of its own: {r} {pids}')
            ok(len(sweeps(p.work)) == 1 and sweeps(p.work)[0]['args'] == {'--work': p.work} and sweeps(p.work)[0]['key'] is False, f'the module is asked to sweep once, without the key: {sweeps(p.work)}')


def test_hurry():
    """The saves around the end of a call in the cloud."""
    with Times(GRACE=2), Place(phase2='slow', deaf=True) as p: r, did = cloud(p, 'phase2', limit=1.5); ok('no end after' in r['why'] and did.count('save') >= 4, f'from the begin of the end a save each second, for nobody knows how long the machine still lives: {did}')
    with Times(BEAT=0.1, LOST=0.8), Place(nap={'phase2': 2}) as p:
        did = []; r, _ = cloud(p, 'phase2', save=lambda: did.append(1)); n = len(did); time.sleep(0.4); ok(r['ok'] and n > 8 and len(did) == n, f'a call may be longer than LOST when its saves are good, and after it there are none: {r} {n} {len(did)}')
    with Times(BEAT=0.2, LOST=0.6), Place(phase2='slow') as p:
        s = Shared(); threading.Thread(target=lambda: (till(lambda: started(p.work)), setattr(s, 'down', True)), daemon=True).start(); r, _ = cloud(p, 'phase2', store=s); ok('its claim on the folder is lost' in r['why'], f'no answer about the claim for too long: {r}')
    with Place() as p:
        n = []
        def save():
            n.append(1)
            if len(n) in (2, 3): raise OSError('not now')
        r, _ = cloud(p, 'phase2', save=save); ok(r['ok'] and len(n) == 4, f'the last save is tried again: {len(n)}')


def test_what_goes_on():
    """Nothing of the module runs after the end, however that came."""
    with Place(phase1='dies') as p:      # the program is killed from outside: what it started was alone then, and paid
        r = p.run('phase1'); pids = started(p.work); ok(len(pids) == 2 and till(lambda: not any(map(alive, pids)), 2) and r['ok'] is False and r['cut'] is True and 'exit code -9' in r['why'], f'killed from outside: {r} {pids}')
    with Place(phase1='dies', sweep='fail') as p:      # `end` alone stops the group, and the reason says what is not sure
        r = p.run('phase1'); a, b = started(p.work); ok(till(lambda: not alive(a), 2) and alive(b) and 'something of it may still run: program 7 does not end' in r['why'], f'a sweep that fails is in the reason: {r}'); os.kill(b, signal.SIGKILL)
    with Times(SWEEP=0.5), Place(phase1='dies', sweep='slow') as p: a = time.time(); r = p.run('phase1'); os.kill(started(p.work)[1], signal.SIGKILL); ok('may still run: TimeoutExpired' in r['why'] and time.time() - a < 6, f'a sweep that hangs: {r}')
    with Place() as p:      # it ends by itself in the moment in which it is stopped
        n = []; r = D.run('phase2', p.film, p.work, start=lambda cmd, **k: subprocess.Popen(cmd, start_new_session=True, **k), poll=lambda q: n.append(1) or (q.wait() if len(n) > 1 else None), halt=types.SimpleNamespace(is_set=lambda: True)); ok(r == {'ok': False, 'why': 'it was stopped', 'cut': True} and len(sweeps(p.work)) == 1, f'stopped is stopped: {r}')
    with Times(GRACE=1), Place(phase1='slow', deaf=True) as p:      # who does not listen is killed
        halt = threading.Event(); threading.Thread(target=lambda: (till(lambda: any(c.get('ready') for c in calls(p.work))), halt.set()), daemon=True).start(); a = time.time(); r = p.run('phase1', halt=halt); pids = [calls(p.work)[0]['pid']] + started(p.work)
        ok(len(pids) == 3 and till(lambda: not any(map(alive, pids)), 2) and 1 < time.time() - a < 15, f'a program that does not listen is killed: {r} {pids}')
    class Stop(BaseException): pass
    def boom(p): raise Stop()
    with Place(phase1='slow') as p:      # the machine of the cloud is told to stop: an error in the middle of the call
        n = []; halt = types.SimpleNamespace(is_set=lambda: any(c.get('ready') for c in calls(p.work)) and boom(p), hurry=lambda: n.append(1))
        try: p.run('phase1', halt=halt); n.append('no error')
        except Stop: pass
        pids = started(p.work); ok(n == [1] and len(pids) == 2 and till(lambda: not any(map(alive, pids)), 2), f'and the end begins with a word to who saves: {n} {pids}')
    with Place() as p: r = p.run('phase2', halt=types.SimpleNamespace(is_set=lambda: False, hurry=lambda: 1 / 0)); ok(r == {'ok': True, 'why': None} and sweeps(p.work) == [], 'a good end needs none of it')
    with Place(phase2='slow') as p: r = p.run('phase2', halt=types.SimpleNamespace(is_set=lambda: True, why='for this reason')); ok(r['why'] == 'for this reason', f'the reason of who stops it: {r}')


def test_environment():
    """Who gets which keys, and that no call gets another address for them: each transport with each call."""
    own = {'anthropic': ['ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'], 'runner': ['RUNNER_URL', 'RUNNER_WALLET_KEY', 'RUNNER_WALLET_KEY_FILE'], 'sub': []}
    env = dict(A='1', ANTHROPIC_BASE_URL='x', ANTHROPIC_CUSTOM_HEADERS='x', CLAUDE_CODE_USE_BEDROCK='1', CLAUDE_CODE_USE_VERTEX='1', **{k: f'the value of {k}' for names in own.values() for k in names})
    for transport, what, keys in [(t, w, w in ('check', 'phase1', 'phase2')) for t in own for w in ('check', 'phase1', 'phase2', 'phase3', 'cost', 'sweep')]:
        got = D.child_env(env, what, '/the/module', transport, 3); ok(got == dict({'A': '1', 'PYTHONDONTWRITEBYTECODE': '1', D.VARIABLE: '/the/module', D.CORES: '3'}, **({k: env[k] for k in own[transport]} if keys else {})), f'{transport} {what}: {sorted(got)}')
    bare = {'A': '1', 'PYTHONDONTWRITEBYTECODE': '1', D.VARIABLE: '/the/module', D.CORES: '3'}
    for transport, what in [(t, w) for t in ('ANTHROPIC', 'runner ', '', None, 7) for w in ('check', 'phase1', 'phase2')] + [(t, w) for t in own for w in ('phase4', 'Phase1', '', None)]:      # a name that nobody knows gets no key
        got = D.child_env(env, what, '/the/module', transport, 3); ok(got == bare, f'a transport or a call that nobody knows, {transport!r} {what!r}: {sorted(got)}')
    machine = {x for x in os.environ if x.startswith(('ANTHROPIC', 'CLAUDE_CODE_USE', 'RUNNER_'))} - set(env)      # what the machine has by itself under such a name (a CI machine calls its own things RUNNER_...): no key of ours, and not what this test is about
    for transport in own:
        with Place(dict(ASK, transport=transport)) as p:
            os.environ.update(env); p.run('phase1'); p.run('phase3'); C = calls(p.work); ok([[n for n in c['names'] if n not in machine] for c in C if c.get('begins')] == [own[transport], []] and all(c['module'] == D.payload() for c in C), f'and so in a call with {transport}: {C}')
    was = D.PLACE
    with Place() as p:
        try: D.PLACE = os.environ.pop(D.VARIABLE); ok(D.payload() == D.PLACE and p.run('phase2')['ok'] and calls(p.work)[0]['module'] == D.PLACE, 'without the variable: the place in the image, and the module hears it')
        finally: D.PLACE = was


def test_claim():
    """One holder at a time, over all machines."""
    s = Shared(); a, b = D.Claim(s, ['film', 'folder']), D.Claim(s, ['film', 'other'])
    with Times(BEAT=0.05, LOST=0.3, STALE=0.6):
        ok(a.take() is None and a.holds() and set(s.d) == {'film', 'folder'}, 'the first one gets it'); go = threading.Event(); t = threading.Thread(target=lambda: [a.renew() for _ in iter(lambda: go.wait(0.05), True)], daemon=True); t.start()
        at = time.time(); why = b.take(); ok('another start' in (why or '') and time.time() - at < 0.4 and set(s.d) == {'film', 'folder'} and not b.holds() and a.holds(), f'the second one hears why, and nothing of the first changes: {why} {s.d}')
        c = D.Claim(s, ['folder', 'film2']); ok(c.take() and 'film2' not in s.d, 'the same folder with another film: no'); e = D.Claim(s, ['film2', 'folder']); ok(e.take() and 'film2' not in s.d, 'and the key that it had goes back')
        got = []; w = threading.Thread(target=lambda: got.append(b.take(wait=5)), daemon=True); w.start(); time.sleep(0.3); ok(got == [], 'one that may wait does so'); go.set(); t.join(); a.drop(); w.join(3); ok(got == [None] and b.holds() and set(s.d) == {'film', 'other'} and a.renew() is False, f'until the right is given back: {got} {s.d}')
        a.drop(); ok(b.holds(), 'who does not have it takes nothing away')
        # the holder dies: many wait, one gets it
        many = [D.Claim(s, ['film']) for _ in range(8)]; got = {}; alive_ = []
        def go_(c):
            got[c.me] = c.take()
            if got[c.me] is None:
                alive_.append(c)
                for _ in range(20): c.renew(); time.sleep(0.05)
        T = [threading.Thread(target=go_, args=(c,), daemon=True) for c in many]; at = time.time(); [x.start() for x in T]; ok(till(lambda: alive_, 5) and time.time() - at > 0.4, 'nobody has it before the silence was long enough'); ok(b.renew() is False and not b.holds(), 'the silent one never comes back'); [x.join(5) for x in T]
        ok(len(alive_) == 1 and sum(v is None for v in got.values()) == 1 and len(got) == 8, f'and then one only: {got}')
        time.sleep(0.7); f = D.Claim(s, ['film']); ok(f.take() is None and f.holds() and f.renew() is True and s.d['film']['job'] != f.me and len([k for k in s.d if k.startswith('film')]) == 3, f'the next one after two that died: {s.d}'); f.drop(); g = D.Claim(s, ['film']); ok(not f.holds() and g.take() is None and 'film' in s.d and g.holds(), 'given back: the row begins again')
        # the store gives no answer
        s.down = True; ok(g.renew() is None and g.holds() is None and g.taken() is None, 'no answer is not a no'); D.Claim(s, ['film'], g.me).drop(); s.down = False; ok(g.holds() and g.renew() is True, 'and it goes on'); s.down = True; time.sleep(0.35); s.down = False; ok(g.renew() is False and s.d['film']['at'] < time.time() - 0.3, 'after LOST s it never writes again')
        ok(g.taken() is False and D.Claim(s, ['film'], 'x').taken() is True, 'who stands there')
        s.d['old'] = {'job': 'x', 'at': time.time() - 0.4}; ok(D.Claim(s, ['old'], 'x').holds() is False, 'without a sign for LOST s it is no right'); s.d['old']['at'] = time.time(); ok(D.Claim(s, ['old'], 'x').holds() is True and D.Claim(s, ['old'], 'y').holds() is False, 'and it is of one')
        x = D.Claim(s, ['late']); x.take(); real = s.put; s.put = lambda *a, **k: (time.sleep(0.2), real(*a, **k))[1]; t = threading.Thread(target=x.renew, daemon=True); t.start(); time.sleep(0.05); x.drop(); s.put = real; t.join(); ok('late' not in s.d and x.renew() is False and 'late' not in s.d, f'a sign of life that was on its way does not come after the end: {s.d}')
        h = D.Claim(s, ['new']); h.take(); h.good -= 0.2; s.down = True; h.renew(); s.down = False; ok(h.good < time.time() - 0.15, 'a sign that did not come through is none')


def test_race():
    """Two machines look at the same moment, and both see that the film is free: one gets it. Free from the begin, and free because the holder is silent."""
    with Times(BEAT=0.1, STALE=0.6):
        for silent in (False, True):
            s = Shared(); s.d.update({'film': {'job': 'dead', 'at': time.time() - 9}} if silent else {}); real, both, first = s.get, threading.Barrier(2), threading.local()
            def get(key, default=None):
                v = real(key, default)
                if key == ('film after dead' if silent else 'film') and not getattr(first, 'done', False): first.done = True; both.wait(5)
                return v
            s.get = get; got, C, over = {}, [D.Claim(s, ['film']) for _ in range(2)], threading.Event()
            def go(c):
                got[c.me] = c.take()
                while got[c.me] is None and not over.wait(0.05): c.renew()
            T = [threading.Thread(target=go, args=(c,), daemon=True) for c in C]; [t.start() for t in T]; ok(till(lambda: len(got) == 2, 5), f'both hear an answer: {got}'); over.set(); [t.join(5) for t in T]; s.get = real
            won = [c for c in C if got[c.me] is None]; ok(len(won) == 1 and won[0].holds() and 'another start' in next(v for v in got.values() if v), f'one gets it, silent={silent}: {got} {s.d}')


def test_drop_race():
    """A holder that went silent gives its right back at the moment in which the next one takes over: a third one must not find the film free."""
    s = Shared(); a, b, c = (D.Claim(s, ['film']) for _ in range(3)); a.take(); s.d['film']['at'] -= D.STALE + 1; a.good -= D.LOST + 1; real = s.get; took = []
    def get(key, default=None):
        v = real(key, default)
        if not took and key == f'film after {a.me}': took.append(1); took.append(b.take())      # `a` has just read that nobody stands behind it
        return v
    s.get = get; a.drop(); s.get = real; ok(took == [1, None] and ('pop', 'film') not in s.asked and b.holds(), f'who is past LOST changes nothing in the store: {s.d}')
    over = threading.Event(); t = threading.Thread(target=lambda: [b.renew() for _ in iter(lambda: over.wait(0.05), True)], daemon=True); t.start()
    with Times(BEAT=0.2): why = c.take()
    over.set(); t.join(); ok('another start' in (why or '') and b.holds() and not c.holds(), f'and the third one hears no: {why} {s.d}'); b.drop(); ok(c.take() is None and c.holds() and s.d['film']['job'] == c.me, f'after the second one the film is free, and the row begins again: {s.d}')
    c.good -= D.LOST - 5; c.drop(); ok('film' not in s.d, f'one whose last sign is younger than LOST gives it back: {s.d}')


def cloud(p, what='phase1', store=None, job=None, disk=None, **k):
    """`guarded` with a shared folder that is another one than that of the machine -> (its answer, the calls of the folder). disk: a list that gets a copy of spent.txt at each save."""
    did = []
    def save():
        did.append('save')
        if disk is not None: disk[:] = [open(f'{p.work}/spent.txt').read().count('1')] if os.path.exists(f'{p.work}/spent.txt') else [0]
    k = dict({'save': save, 'load': lambda: did.append('load')}, **k); return D.guarded(store if store is not None else Shared(), k.pop('save'), k.pop('load'), what, p.film, p.work, job, **k), did


def test_saves():
    """A save that ends in the error of files that are open is one, but nobody hides it. And the lines of the check are in the log of the machine."""
    def out(f):
        s = io.StringIO()
        with contextlib.redirect_stdout(s): got = f()
        return got, s.getvalue()
    busy = 'volume busy: phase2.log is open'
    with Times(BEAT=0.1, LOST=0.5), Place(nap={'phase2': 1}) as p:
        n = []; (r, _), said = out(lambda: cloud(p, 'phase2', save=lambda: n.append(1) or (busy if len(n) > 1 else None))); ok(r['ok'] and r['saves'] == {'clean': 1, 'open_files': len(n) - 1} and len(n) > 5, f'they count as saved, for a time longer than LOST, and are counted apart: {r} {len(n)}')
        ok(said.count(busy) == 1 and f'phase2: 1 saves went through, and {len(n) - 1} ended in the error' in said, f'one line at the first time, and the numbers at the end: {said}')
    with Place(warm_up=[[0, 7]], check='warns') as p: (r, _), said = out(lambda: cloud(p)); ok(r['ok'] and 'check: warn out folder the lock does not hold' in said and 'check: ok ffmpeg' in said, f'a warning stops nothing, and the log of the machine shows it: {r} {said}')
    with Place(check='fail') as p: (r, _), said = out(lambda: cloud(p)); ok(not r['ok'] and 'check: FAIL ffmpeg' in said and r['saves'] == {'clean': 2, 'open_files': 0}, f'and so with a check that fails: {r} {said}')
    with Place(module_too=False) as p: ok('no score module' in cloud(p)[0]['why'], 'no check, and no log of one')
    # the job adds up what its phases say
    answers = {'phase1': {'ok': True, 'why': None, 'saves': {'clean': 2, 'open_files': 5}}, 'phase2': {'ok': False, 'why': 'x', 'cut': True, 'saves': {'clean': 1, 'open_files': 7}}}; steps = {k: Threaded(lambda *a, halt, k=k: answers[k]) for k in answers}
    with Place() as p: d = D.Door({**steps, 'rest': Threaded(lambda *a, halt: {'ok': True, 'cost': {'requests': 3}, 'saves': {'clean': 9, 'open_files': 9}})}, p.film, p.work, time.time() + 9, wait, shape); d.start(); d.count(p.finder); got = d.cost(); ok(got == {'requests': 3, 'saves': {'clean': 3, 'open_files': 12}, 'cut': True}, f'both numbers of the phases, also of one that failed, and not of the question for the cost: {got}')
    with Place() as p: d = door(p); d.count(p.finder); ok('saves' not in d.cost(), 'no saves, no numbers: a Mac has none')


def test_times():
    """The seconds fit together: who held a claim is out of the folder before it is free, and who waits for a claim still has time for the call."""
    ok(D.LOST + D.BEAT + D.GRACE + D.KILL + D.SWEEP + 2 * D.CLOSE < D.STALE, 'a holder that lost its claim sees it after LOST and a beat, then come its end, the sweep, and the end of the two threads')
    ok(D.STALE + 100 < 600 and D.GRACE + D.KILL + D.SWEEP < 300, 'the wait for a stale claim is within the limit of the calls `cost` and `phase3`, and the end of a program within that of the runner on a Mac')
    ok(D.SWEEP >= 115 + 8 + 5 + 10, 'the program of the module gives its own list 115 s, and then 8 and 5 s to what is left')
    with Times(BEAT=0.02, CLOSE=0.1):
        w = D.Watch(lambda: time.sleep(1.5), types.SimpleNamespace(taken=lambda: False, renew=lambda: True)); [t.start() for t in w.T]; time.sleep(0.1); a = time.time(); w.close(); ok(time.time() - a < 1, 'a save that hangs does not hold up the end')
    was = subprocess.run; seen = []
    with Place(phase1='dies') as p:
        def run(cmd, **k): seen.append(k.get('timeout')) if 'sweep' in cmd else None; return was(cmd, **k)
        try: D.subprocess.run = run; p.run('phase1')
        finally: D.subprocess.run = was
    ok(seen == [D.SWEEP], f'the sweep gets all of its time: {seen}')


def test_there():
    """What has ended and waits only for its parent does not count as running: on Linux it is in the group until then, and `end` would wait for it in vain."""
    p = types.SimpleNamespace(pid=4000001); was = D.os.killpg, D.subprocess.run; says = []
    try:
        D.os.killpg = lambda group, sign: None; D.subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout=''.join(l + '\n' for l in says))
        for lines, so in ((['4000001 Z'], False), (['4000001 Z+', '4000002 S', '    1 Ss'], False), (['4000001 Z', '4000001 S'], True), ([' 4000001 R+'], True), ([], False)): says[:] = lines; ok(D.there(p, lambda: -9) is so, f'{lines}: does it run? {so}')
        says[:] = ['4000001 Z']; a = time.time(); D.end(p, lambda: -9); ok(time.time() - a < 1, 'and the end is at once')
    finally: D.os.killpg, D.subprocess.run = was
    q = subprocess.Popen([sys.executable, '-I', '-c', 'pass'], start_new_session=True); ok(till(lambda: not alive(q.pid)) and not D.there(q, lambda: 0), 'a real one, that nobody has asked for yet'); q.wait()


def test_guarded():
    """A call in the cloud: what it spends is saved while it is spent, and one call at a time works in a folder."""
    with Place(warm_up=[[0, 7]]) as p:
        s = Shared(); r, did = cloud(p, store=s); ok(r == {'ok': True, 'why': None, 'warm_up': [[0, 7]], 'saves': {'clean': 2, 'open_files': 0}} and did == ['load', 'save', 'save'] and asked(p.work) == ['check', 'phase1'] and s.d == {}, f'load, a first save, the check, the phase, a last save, and the claim is gone: {r} {did} {s.d}')
        r, did = cloud(p, 'phase2'); ok(r['ok'] and asked(p.work)[2:] == ['phase2'], 'the check comes before phase 1 only'); r, did = cloud(p, 'cost'); ok(r['cost']['requests'] == 3, 'the cost')
    with Place(check='fail') as p: r, did = cloud(p); ok(r['ok'] is False and r['why'] == 'this machine cannot run it: the film is too dark' and asked(p.work) == ['check'], f'a check that says no: no phase starts: {r}')
    with Times(BEAT=0.2), Place(phase2='spends', each=0.1) as p:      # the beat
        disk = []; seen = []; T = threading.Thread(target=lambda: [seen.append(disk[:]) or time.sleep(0.1) for _ in range(8)], daemon=True); T.start(); r, did = cloud(p, 'phase2', disk=disk); T.join(); ok(r['ok'] and did.count('save') >= 5 and any(x and 0 < x[0] < 8 for x in seen) and disk == [8], f'what is spent is saved while it is spent: {seen} {did}')
    class Stop(BaseException): pass
    with Times(BEAT=0.5), Place(phase2='spends', each=0.3) as p:      # stopped in the middle, as Modal does it: an error in the main thread
        s = Shared(); disk = []; real = D.Watch.is_set
        def is_set(w):
            if os.path.exists(f'{p.work}/spent.txt') and len(open(f'{p.work}/spent.txt').readlines()) >= 3: raise Stop()
            return real(w)
        try: D.Watch.is_set = is_set; cloud(p, 'phase2', store=s, disk=disk); disk = 'no error'
        except Stop: pass
        finally: D.Watch.is_set = real
        n = len(open(f'{p.work}/spent.txt').readlines()); ok(disk == [n] and 3 <= n < 8 and s.d == {}, f'the last save has all that was spent: {disk} {n}'); r, _ = cloud(p, 'phase2'); ok(r['ok'] and len(open(f'{p.work}/spent.txt').readlines()) == 8, 'and the next start has only the rest of the limit')
    def no(): raise OSError('the disk is away')
    with Times(BEAT=0.1), Place() as p: r, _ = cloud(p, save=no); ok(r['ok'] is False and 'takes no save' in r['why'] and 'saves' not in r and calls(p.work) == [], f'nothing starts when nothing can be saved: {r}')
    with Times(BEAT=0.1, LOST=0.8), Place(phase2='slow') as p:
        n = []; r, _ = cloud(p, 'phase2', save=lambda: n.append(1) if not n else no()); ok(r['cut'] is True and 'could not be saved' in r['why'] and till(lambda: not any(map(alive, started(p.work))), 2), f'saves that fail later stop it: {r}')
    with Times(BEAT=0.1, LOST=0.5), Place(phase2='slow') as p:
        n = []; r, _ = cloud(p, 'phase2', save=lambda: n.append(1) if not n else len(n) < 9 and (n.append(2), time.sleep(1)) and None); ok('could not be saved' in r['why'], f'and so does a save that hangs: {r}')
    with Times(BEAT=0.1, LOST=0.5, STALE=1), Place(phase2='slow') as p:      # the job is killed: nobody cancels the phase
        s = Shared(); job = D.Claim(s, [p.film, p.work]); job.take(); a = time.time(); r, _ = cloud(p, 'phase2', store=s, job=job.me); ok(r['cut'] is True and 'the job that asked for it is over' in r['why'] and time.time() - a < 10 and not any(map(alive, started(p.work))) and set(s.d) == {p.film, p.work}, f'a phase ends by itself when its job is gone: {r}')
        r, _ = cloud(p, 'phase2', store=s, job=job.me); ok('is over' in r['why'] and 'cut' not in r and len([c for c in calls(p.work) if c.get('begins')]) == 1, f'and it does not begin then: {r}')
    with Times(BEAT=0.1, LOST=0.5), Place(phase2='slow') as p:      # another one stands there: no save writes over what it spent
        s = Shared(); did = []; t = threading.Thread(target=lambda: (till(lambda: started(p.work)), s.d.update({f'{p.work} phase': {'job': 'other', 'at': time.time() + 9}}), did.append('taken')), daemon=True); t.start()
        r, _ = cloud(p, 'phase2', store=s, save=lambda: did.append('save')); ok('its claim on the folder is lost' in r['why'] and did[-1] == 'taken' and s.d[f'{p.work} phase']['job'] == 'other', f'the folder is of another one now: {r} {did}')
    with Times(BEAT=0.1, LOST=0.5, STALE=2), Place(phase1='spends', phase2='spends', each=0.02) as p:      # two phases of two jobs in one folder: one after the other, and together one limit
        s = Shared(); R = []; T = [threading.Thread(target=lambda w=w: R.append(cloud(p, w, store=s)[0]), daemon=True) for w in ('phase1', 'phase2')]; [t.start() for t in T]; [t.join(20) for t in T]; C = [(c['what'], 'ends' in c) for c in calls(p.work) if c['what'] != 'check']
        ok([r['ok'] for r in R] == [True, True] and [e for _, e in C] == [False, True, False, True] and len(open(f'{p.work}/spent.txt').readlines()) == 8, f'one after the other, and one limit: {C}')
    with Times(BEAT=0.1, STALE=0.5), Place() as p:
        s = Shared(); other = D.Claim(s, [f'{p.work} phase']); other.take(); go = threading.Event(); threading.Thread(target=lambda: [other.renew() for _ in iter(lambda: go.wait(0.1), True)], daemon=True).start(); was = D.Claim.take; D.Claim.take = lambda c, wait=0: was(c, 1)
        try: r, did = cloud(p, 'phase2', store=s)
        finally: D.Claim.take = was; go.set()
        ok('another start' in r['why'] and did == [] and calls(p.work) == [], f'a phase that never ends: the second one goes without a word in the folder: {r} {did}')
    with Place(phase2='slow') as p: a = time.time(); r, _ = cloud(p, 'phase2', limit=1.5); ok('no end after' in r['why'] and time.time() - a < 15, f'the limit counts from the call: {r}')


def test_door():
    with Place(warm_up=[[0, 7]], nap={'phase1': 0.5, 'phase2': 0.5}) as p:
        d = door(p); req = d.warm_up({}); ok(req == {'warm_up': [[0, 7]]}, f'the warm-up of phase 1 comes into the request: {req}'); box = d.count(p.finder); C = [(c['what'], 'ends' if 'ends' in c else 'begins') for c in calls(p.work)]
        ok(box == f'{p.work}/box' and d.why is None and C == [(f'phase{n}', k) for n in (1, 2, 3) for k in ('begins', 'ends')], f'one phase after the other: {C}'); ok(d.waited['phase1'] > 0.3 and set(d.waited) == {'phase1', 'phase2'}, f'the waits are measured: {d.waited}'); ok(d.cost()['requests'] == 3, 'the cost')
    with Place(warm_up=[[0, 7]], phase1='slow') as p:
        d = door(p); a = time.time(); ok(d.warm_up({'warm_up': [[1, 2]]}) == {'warm_up': [[1, 2]]} and time.time() - a < 1, 'the warm-up of the request stays, and nobody waits'); d.give_up('x')
    for sw, word, seen in (({'phase1': 'fail'}, 'phase1: the film is too dark', ['phase1']), ({'phase2': 'fail'}, 'phase2: the film is too dark', ['phase1', 'phase2']), ({'phase3': 'fail'}, 'phase3: the film is too dark', ['phase1', 'phase2', 'phase3']),
                           ({'warm_up': 'early'}, 'phase1: its warm-up', ['phase1'])):
        with Place(**sw) as p:
            d = door(p); ok(d.warm_up({}) == {} and d.count(p.finder) is None and d.why.startswith(word) and asked(p.work) == seen, f'{sw}: no count, the reason, and no later phase: {d.why} {asked(p.work)}'); ok(d.cost()['requests'] == 3, 'the cost, also half way')
    with Place() as p: d = door(p); ok(d.count(p.finder + 'x') is None and 'left no file' in d.why and asked(p.work) == ['phase1', 'phase2'], 'no file of the point finder: phase 3 does not start')
    with Place() as p: d = door(p, why='not today'); ok(d.on is False and d.warm_up({}) == {} and d.count(p.finder) is None and d.cost() == {'why': 'not today'} and calls(p.work) == [], 'a module that is refused is never called')
    with Place(cost='broken') as p: d = door(p); d.count(p.finder); ok('cost' in d.cost()['why'], 'a cost that cannot be read')
    with Place(nap={'phase2': 0.5, 'phase3': 1.5}) as p: d = door(p, until=1.5); ok(d.count(p.finder) and d.why is None, f'phase 3 has time also when phase 2 took all of it: {d.why}')
    with Place(warm_up=[[0, 7]]) as p: d = door(p); d.count(p.finder); ok('cut' not in d.cost(), 'nothing was cut')
    with Place(phase2='dies') as p: d = door(p); ok(d.count(p.finder) is None and d.cost() == {'requests': 3, 'dollars': {'list': 0.5}, 'cut': True}, f'a phase that died: the cost says so: {d.why} {d.cost()}')
    for bad in ({'ok': True}, {'ok': True, 'cost': [1]}):
        with Place() as p: d = door(p); d.count(p.finder); d.steps['rest'] = Threaded(lambda *a, halt: bad); ok(d.cost() == {'why': 'cost: no answer'}, f'an answer without a cost: {d.cost()}')
    for bad in ({'ok': 1}, {'ok': 'yes'}, {}, [True]):
        with Place() as p: d = D.Door({k: Threaded(lambda *a, halt: bad) for k in ('phase1', 'phase2', 'rest')}, p.film, p.work, time.time() + 9, wait, shape); d.start(); ok(d.count(p.finder) is None and 'no answer' in d.why, f'{bad} is no answer: {d.why}')


def test_given_up():
    """After `give_up` nobody waits, and the request stays as it is, also when the phase cannot be stopped."""
    with Times(BEAT=0.1), Place(warm_up=[[0, 7]], nap={'phase1': 1.2, 'phase2': 1.2}) as p:
        n = []; real = Threaded(lambda f, w, halt: D.run('phase1', f, w)); stuck = types.SimpleNamespace(spawn=lambda *a: types.SimpleNamespace(get=real.spawn(*a).get, cancel=lambda: n.append(1) or 1 / 0))
        d = D.Door({'phase1': stuck, 'phase2': stuck, 'rest': stuck}, p.film, p.work, time.time() + 60, wait, shape); d.start(); till(lambda: calls(p.work)); d.give_up('other rallies'); a = time.time(); req = d.warm_up({}); box = d.count(p.finder)
        ok(req == {} and box is None and time.time() - a < 0.2 and d.why == 'other rallies' and len(n) == 3, f'nobody waits, nothing changes, and the cancel was tried again: {req} {time.time() - a:.1f} {n}'); ok(till(lambda: any(c.get('ends') for c in calls(p.work)), 5) and d.done['phase2'].wait(5) and d.warm_up({}) == {} and d.why == 'other rallies', 'also when phase 1 ends well after that')
    with Place(warm_up=[[0, 7]], nap={'phase1': 3}) as p:
        real = Threaded(lambda f, w, halt: D.run('phase1', f, w)); d = D.Door(dict.fromkeys(('phase1', 'phase2', 'rest'), types.SimpleNamespace(spawn=lambda *a: types.SimpleNamespace(get=real.spawn(*a).get, cancel=lambda: 1 / 0))), p.film, p.work, time.time() + 60, wait, shape); d.start()
        t = threading.Timer(0.5, d.give_up, ('it is late',)); t.start(); a = time.time(); ok(d.warm_up({}) == {} and time.time() - a < 2 and d.why == 'it is late', f'who waits already is let go: {time.time() - a:.1f}')
    with Place(phase1='fail') as p: d = door(p); d.count(p.finder); why = d.why; d.give_up('the job is over'); ok(d.why == why and 'too dark' in why, 'the first reason stays')
    with Place(warm_up=[[0, 7]]) as p: d = door(p); d.done['phase2'].wait(10); d.over, d.why = True, 'x'; ok(d.answer('phase1') == {'ok': False, 'why': 'x'} and d.warm_up({}) == {}, 'given up in the moment in which phase 1 ends well')


def test_one_job():
    """Two jobs for one film: the claim goes with the door."""
    with Times(BEAT=0.1, LOST=0.6, STALE=1.2), Place(phase1='spends', phase2='spends', each=0.1) as p:
        s = Shared(); first, second = D.Claim(s, [p.film, p.work]), D.Claim(s, [p.film, p.work + '2']); ok(first.take() is None, 'the first job'); step = lambda what: Threaded(lambda f, w, job, halt: D.guarded(s, lambda: None, lambda: None, what, f, w, job)); rest = Threaded(lambda what, f, w, finder=None, halt=None: D.guarded(s, lambda: None, lambda: None, what, f, w, finder=finder))
        steps = {'phase1': step('phase1'), 'phase2': step('phase2'), 'rest': rest}; d = D.Door(steps, p.film, p.work, time.time() + 60, wait, shape, claim=first); d.start(); time.sleep(0.8); ok(second.take() and first.holds(), 'the door gives the signs of life, so the second job hears no'); ok(d.count(p.finder) and first.holds(), f'the first one has its count: {d.why}'); d.give_up('the job is over'); ok(s.d == {} and second.take() is None, f'then the film is free: {s.d}')
    with Times(BEAT=0.1, LOST=0.6, STALE=1.2), Place(phase1='slow') as p:      # the cancel fails, and still nothing goes on
        s = Shared(); c = D.Claim(s, [p.film, p.work]); c.take(); bad = types.SimpleNamespace(spawn=lambda *a: types.SimpleNamespace(get=Threaded(lambda f, w, job, halt: D.guarded(s, lambda: None, lambda: None, 'phase1', f, w, job)).spawn(*a).get, cancel=lambda: 1 / 0))
        d = D.Door({'phase1': bad, 'phase2': bad, 'rest': Threaded(lambda what, f, w, finder=None, halt=None: D.guarded(s, lambda: None, lambda: None, what, f, w))}, p.film, p.work, time.time() + 60, wait, shape, claim=c); d.start(); ok(till(lambda: len(started(p.work)) == 2), 'it works'); d.give_up('other rallies'); ok(till(lambda: not any(map(alive, started(p.work))), 10), 'the phase sees that the claim is gone'); got = d.cost(); ok(got['cut'] is True and got['requests'] == 3 and s.d == {}, f'and the cost is read after its last save: {got} {s.d}')
    with Times(BEAT=0.1), Place(phase1='slow') as p:
        s = Shared(); c = D.Claim(s, [p.film]); c.take(); d = door(p); d.claim = c; threading.Thread(target=d.hold, daemon=True).start(); till(lambda: started(p.work)); s.d[p.film] = {'job': 'other', 'at': time.time() + 9}; ok(till(lambda: d.over, 5) and 'lost its claim' in d.why and s.d[p.film]['job'] == 'other', f'a job that lost its claim gives up: {d.why}'); d.cost()


def test_one_wait():
    """The cost waits one time for the end of a phase that was given up, not once for each phase."""
    with Times(GRACE=0.5, SWEEP=0.5), Place() as p:
        stuck = types.SimpleNamespace(spawn=lambda *a: types.SimpleNamespace(get=lambda timeout: time.sleep(5), cancel=lambda: None)); d = D.Door({'phase1': stuck, 'phase2': stuck, 'rest': Threaded(lambda *a, halt: {'ok': True, 'cost': {'requests': 3}})}, p.film, p.work, time.time() + 60, wait, shape); d.start()
        till(lambda: d.asked); d.give_up('x'); a = time.time(); got = d.cost(); ok(got['requests'] == 3 and 0.9 < time.time() - a < 1.8, f'{time.time() - a:.1f} s {got}')


def test_door_ends():
    with Place(phase1='slow') as p: d = door(p, until=1.5); a = time.time(); ok(d.warm_up({}) == {} and time.time() - a < 20 and 'TimeoutError' in d.why and d.count(p.finder) is None and asked(p.work) == ['phase1'], f'no answer in time: the job goes on, and phase 2 does not start: {d.why}'); ok(d.cost()['cut'] is True, 'and the cost says that it was cut'); ok(len(started(p.work)) == 2 and till(lambda: not any(map(alive, started(p.work)))), 'and what it started ends too')
    for sw, seen in (({'phase1': 'slow'}, ['phase1']), ({'phase2': 'slow'}, ['phase1', 'phase2'])):
        with Place(**sw) as p:
            d = door(p); ok(till(lambda: len(started(p.work)) == 2), f'{sw}: it works')
            d.give_up('the job has other rallies'); ok(d.count(p.finder) is None and d.why == 'the job has other rallies' and asked(p.work) == seen, f'{sw}: given up: {d.why} {asked(p.work)}')
            pids = [c.get('child', c['pid']) for c in calls(p.work) if c['what'] == seen[-1]]; got = d.cost(); ok(len(pids) >= 3 and not any(map(alive, pids)), 'nothing of it goes on, so it costs nothing more'); ok(got == {'requests': 3, 'dollars': {'list': 0.5}, 'cut': True}, f'what it used is still told, and that it was cut: {got}')
    with Place() as p:
        d = D.Door({k: Threaded(lambda *a, halt, k=k: D.run(k, *a[:2])) for k in ('phase1', 'phase2', 'rest')}, p.film, p.work, time.time() + 9, wait, shape); d.give_up('too late'); d.start(); ok(d.count(p.finder) is None and d.why == 'too late' and calls(p.work) == [], 'given up before a phase starts: it does not start')
    with Place() as p:
        d = door(p); d.answer('phase2'); d.give_up('the job is over'); ok(d.count(p.finder + '.none') is None and d.why == 'the job is over' and asked(p.work) == ['phase1', 'phase2'], f'given up after two good phases: no phase 3, and the reason stays: {d.why}')
    def boom(*a): raise SystemExit('the store is away')
    with Place() as p:
        d = D.Door({k: types.SimpleNamespace(spawn=boom) for k in ('phase1', 'phase2', 'rest')}, p.film, p.work, time.time() + 9, wait, shape); d.start(); ok(d.count(p.finder) is None and 'the store is away' in d.why and set(d.cost()) == {'why'}, 'a call that cannot start is a reason, and no error in the job')
        d = D.Door({k: types.SimpleNamespace(spawn=lambda *a: types.SimpleNamespace(get=lambda timeout: None, cancel=lambda: None)) for k in ('phase1', 'phase2', 'rest')}, p.film, p.work, time.time() + 9, wait, shape); d.start(); ok(d.count(p.finder) is None and 'no answer' in d.why, 'an answer that is none')


if __name__ == '__main__':
    for k in sys.argv[1:] or [k for k in list(globals()) if k.startswith('test_')]: globals()[k]()
    print(f'ok {n_ok} checks of the door to the score module')
