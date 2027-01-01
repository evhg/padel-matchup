"""The one door between the reel job and a private score module. The module is not in this repository; without it a reel is made as before.

The module is a folder with a program `entry.py`. The folder: the environment variable KICKSMASH_SCORE_PAYLOAD, or /root/score (its place in the image). It is called six ways:

    entry.py phase1 --film F --work D --request R                   -> D/phase1.json {"ok", "why", "warm_up": [[from, to], ...] | null}, seconds of the film
    entry.py phase2 --film F --work D --request R                   -> D/phase2.json {"ok", "why"}
    entry.py phase3 --film F --work D --request R --finder P        -> D/phase3.json {"ok", "why", "rows", "rows_with_score"} and D/box/score-count.json (honest.counted); no model
    entry.py cost --work D                                          -> one JSON object on its standard output: what the module used so far
    entry.py check --film F --work D --request R                    -> D/check.json {"ok", "why"}: does this machine have what the phases need? No model
    entry.py sweep --work D                                         -> nothing that the module started for this D runs any more, also what has a session of its own; exit code 1: something still runs

Each phase can start again and goes on where it stopped. What it spends is in D before it is spent, and "max_dollars" counts all that was spent in D before. Exit code 0 means "ok": true. R is the start request of the job (without its key for the posts), P the point-finder.json of the job.
`Door` is the side of the job: phase 1, then phase 2, beside the job's own steps; the waits; phase 3. Nothing here ever raises into the job: a phase that fails is a reason in words.
`Claim` is the right to count one film, for one job at a time, and `guarded` is a call on a machine of the cloud: it saves what is spent while it is spent.
README: "The running score from a private module". Only the standard library: it also runs under Python 3.9."""
import json, os, signal, subprocess, sys, threading, time, uuid

VARIABLE, PLACE = 'KICKSMASH_SCORE_PAYLOAD', '/root/score'
CORES = 'KICKSMASH_SCORE_CORES'      # the cores that a phase may use, for entry.py
FORMS, TRANSPORTS = ('plain', 'session'), ('anthropic', 'runner', 'sub')
MOST = 100                           # dollars: a "max_dollars" over this is taken for a typing error
KEYS = {'anthropic': ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'),      # these pay: only the check and the two phases that may ask a model get them, and only those of the transport of the request
        'runner': ('RUNNER_WALLET_KEY', 'RUNNER_WALLET_KEY_FILE', 'RUNNER_URL')}      # the last one is no key: the address that the signed questions go to
PAID = tuple(KEYS)                   # the transports that pay by the call: each needs a limit in dollars
ELSEWHERE = ('ANTHROPIC_BASE_URL', 'ANTHROPIC_CUSTOM_HEADERS', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX')      # these send a key or a question to another address: no call gets them
GRACE = 60                           # s between "stop" and "kill". The module needs up to 50 s to end what it started
KILL = 10                            # s after "kill"
SWEEP = 140                          # s for the call `sweep`
CLOSE = 30                           # s for each of the two threads of a `Watch` to end
BEAT = 15                            # s between two saves of the folder in the cloud, and between two signs of life of a claim
LOST = 120                           # s without a good save, or without a sign of life of the job: then a phase stops by itself
STALE = 420                          # s without a sign of life: then the claim is free. Who held it is out of the folder by then: LOST 120 + BEAT 15 + GRACE 60 + KILL 10 + SWEEP 140 + 2 x CLOSE 30 = 405


def words(why, most=300): return ' '.join(str(why).split())[:most]


def refused(ask):
    """Why the job does not call the module with this "score_chain" of the request, or None. Before any call: nothing is paid without a limit. Pure."""
    if not isinstance(ask, dict): return '"score_chain" in the request must be an object'
    more = sorted(set(map(str, ask)) - {'max_dollars', 'form', 'transport'})
    if more: return f'"score_chain" has a key that nobody knows: {words(", ".join(more), 80)}'
    for k, good in (('form', FORMS), ('transport', TRANSPORTS)):
        if ask.get(k) not in good: return f'"{k}" in "score_chain" must be one of {", ".join(good)}'
    by = ask['transport']; pays = by in PAID
    if pays and ask['form'] != 'plain': return f'the transport "{by}" needs the form "plain"'
    d = ask.get('max_dollars'); limit = isinstance(d, (int, float)) and not isinstance(d, bool) and 0 < d <= MOST      # no math.isfinite: it raises for a whole number of 400 digits
    if pays and not limit: return f'the transport "{by}" pays for each call, so "score_chain" needs "max_dollars", a number over 0 and at most {MOST}'
    return f'"max_dollars" in "score_chain" must be a number over 0 and at most {MOST}' if d is not None and not limit else None


def payload():
    """The folder of the module on this machine, or None."""
    d = os.environ.get(VARIABLE) or PLACE
    return os.path.abspath(d) if os.path.isfile(os.path.join(d, 'entry.py')) else None


def child_env(env, what, folder, transport, cores):
    """The environment of a call. Pure."""
    mine = KEYS.get(transport, ()) if what in ('check', 'phase1', 'phase2') else ()
    no = set(ELSEWHERE + sum(KEYS.values(), ())) - set(mine)
    return dict({k: v for k, v in env.items() if k not in no}, PYTHONDONTWRITEBYTECODE='1', **{VARIABLE: folder, CORES: str(cores)})


def there(p, poll):
    """Does the program run, or anything in its group? The program itself can be dead while what it started goes on, and pays."""
    if poll() is None: return True
    try: os.killpg(p.pid, 0)
    except (ProcessLookupError, PermissionError): return False
    try: said = subprocess.run(['ps', '-Ao', 'pgid=,stat='], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True).stdout      # on Linux one that ended counts until its parent asks for it
    except OSError: return True
    return any(l.split()[0] == str(p.pid) and l.split()[1][0] != 'Z' for l in said.splitlines())


def end(p, poll):
    """The program and all of its group stop: first asked, then killed."""
    for sign, wait in ((signal.SIGTERM, GRACE), (signal.SIGKILL, KILL)):
        if not there(p, poll): return
        try: os.killpg(p.pid, sign)
        except (ProcessLookupError, PermissionError): pass
        till = time.monotonic() + wait
        while there(p, poll) and time.monotonic() < till: time.sleep(0.05)


def sweep(work, folder, env):
    """After a forced end: what the module started in a session of its own is in no group that `end` reaches, so the module finds and stops it -> '', or the words for the reason when that is not sure."""
    try:
        r = subprocess.run([sys.executable, os.path.join(folder, 'entry.py'), 'sweep', '--work', work], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, env=env, timeout=SWEEP, start_new_session=True)
        said = '' if r.returncode == 0 else words((r.stdout.strip().splitlines() or [f'exit code {r.returncode}'])[-1], 120)
    except (OSError, subprocess.TimeoutExpired) as e: said = type(e).__name__
    return said and f'; something of it may still run: {said}'


def run(what, film, work, finder=None, cores=2, limit=7200, env=None, start=None, poll=None, halt=None):
    """One call of the module -> {"ok", "why"}, for phase1 also "warm_up"; for "cost" {"ok", "why", "cost": what it printed}. "cut": true when it did not end by itself with an answer. `work`/request.json is there already.
    What the module says goes to `work`/<what>.log. start, poll: how the runner on a Mac starts a program and asks if it ended (the program then ends with the run). halt: an event that stops it; its `why`, if it has one, is the
    reason, and its `hurry` is told that the end begins."""
    no = lambda why: {'ok': False, 'why': words(why)}
    folder = payload(); request = os.path.join(work, 'request.json')
    if not folder: return no(f'there is no score module on this machine ({VARIABLE})')
    try: ask = (json.load(open(request)) or {}).get('score_chain')
    except (OSError, ValueError, AttributeError) as e: return no(f'the request of the module cannot be read ({type(e).__name__})')
    bad = refused(ask)
    if bad: return no(bad)      # once more on the machine that pays
    out, log = os.path.join(work, 'cost.out' if what == 'cost' else f'{what}.json'), os.path.join(work, f'{what}.log')
    for f in [out] + ([os.path.join(work, 'box', 'score-count.json')] if what == 'phase3' else []):      # an answer of an earlier call is none
        if os.path.exists(f): os.remove(f)
    cmd = [sys.executable, '-u', os.path.join(folder, 'entry.py'), what] + ([] if what == 'cost' else ['--film', film]) + ['--work', work] + ([] if what == 'cost' else ['--request', request]) + (['--finder', finder] if what == 'phase3' else [])
    ran = subprocess.Popen if start is None else start; why = left = ''; env = os.environ if env is None else env; stopped = lambda: halt is not None and halt.is_set(); cut = True
    def answer():
        """What it answered, or None."""
        try:
            with open(out) as h: got = json.load(h)
        except (OSError, ValueError, RecursionError): return None
        return got if isinstance(got, dict) else None
    with open(log, 'w') as say, open(out if what == 'cost' else os.devnull, 'w') as told:
        p = ran(cmd, stdin=subprocess.DEVNULL, stdout=told if what == 'cost' else say, stderr=say, env=child_env(env, what, folder, ask['transport'], cores), **({'start_new_session': True} if start is None else {}))
        ask_it = p.poll if poll is None else (lambda: poll(p)); till = time.monotonic() + limit
        try:
            while ask_it() is None and not why:
                why = (getattr(halt, 'why', None) or 'it was stopped') if stopped() else f'no end after {limit:.0f} s' if time.monotonic() > till else ''
                time.sleep(0.05)
            cut = bool(why) or p.returncode not in (0, 1) or answer() is None
        finally:      # also when the machine of the cloud is told to stop: that comes as an error in the lines above
            if cut and hasattr(halt, 'hurry'): halt.hurry()
            end(p, ask_it)
            if cut and what != 'cost': left = sweep(work, folder, child_env(env, 'sweep', folder, ask['transport'], cores))
    cutted = {'cut': True} if cut and what != 'cost' else {}; got = answer()
    if why: return dict(no(why + left), **cutted)
    if got is None: return dict(no(f'{what} gave no answer that can be read (exit code {p.returncode}){left}'), **cutted)
    if what == 'cost': return {'ok': True, 'why': None, 'cost': got} if p.returncode == 0 else no(f'cost ended with exit code {p.returncode}')
    if got.get('ok') is not True: return dict(no(words(got.get('why') or f'{what} says no, without a reason') + left), **cutted)
    if p.returncode != 0: return dict(no(f'{what} says yes, but its exit code is {p.returncode}{left}'), **cutted)
    return {'ok': True, 'why': None, **{k: got[k] for k in ('warm_up', 'rows', 'rows_with_score') if k in got}}


class Claim:
    """A right that one holder has at a time, over all machines: to count the score of one film (a job), or to work in one folder (a phase). store: what the machines share, with `get`, `pop` and `put(key, value, skip_if_exists)`:
    a modal.Dict. Its `put` with skip_if_exists is one request, and the server itself looks and writes: of two machines that ask at the same time, one hears True. Nothing else here has to be atomic.
    Under each key stands the holder {"job", "at"}; "at" is its last sign of life. After a holder that went silent (STALE) the next one does not write over it, for two could do that: it puts itself under
    "<key> after <the silent holder>", again with skip_if_exists. So the holder is the last one of that row (`last`). Who gives the right back takes the key away, and the row begins again."""
    def __init__(self, store, keys, me=None): self.store, self.keys, self.me, self.good, self.lock = store, list(keys), me or uuid.uuid4().hex, time.time(), threading.Lock()

    def last(self, key):
        """-> (the key where the holder stands, the holder), or (key, None)."""
        at, who = key, self.store.get(key)
        while who:
            name = f"{key} after {who['job']}"; new = self.store.get(name)
            if not new: break
            at, who = name, new
        return at, who

    def take(self, wait=0):
        """None: the right is ours. Else why not. A holder that gives signs of life is waited for only `wait` s; one that gives none is waited for until it is STALE."""
        till = time.time() + wait; told = False
        for key in self.keys:
            seen = None
            while True:
                at, who = self.last(key)
                if who is None and self.store.put(key, self.sign(), skip_if_exists=True): break
                if who and time.time() - who['at'] > STALE and self.store.put(f"{key} after {who['job']}", self.sign(), skip_if_exists=True): break
                if who and seen not in (None, (who['job'], who['at'])) and time.time() >= till: self.drop(); return 'another start of the score module works on this film now'
                seen = seen or who and (who['job'], who['at'])
                if not told: print('the score module: another start has this film. Does it still live?', flush=True); told = True
                time.sleep(min(1, BEAT / 4))
        return None

    def sign(self): self.good = time.time(); return {'job': self.me, 'at': self.good}

    def taken(self):
        """Does another holder stand there now? None: the store gives no answer."""
        try: return any(who and who['job'] != self.me for _, who in map(self.last, self.keys))
        except Exception: return None

    def holds(self):
        """Is it still the right of `me`, with a sign of life? None: the store gives no answer."""
        try: return all(who and who['job'] == self.me and time.time() - who['at'] < LOST for _, who in map(self.last, self.keys))
        except Exception: return None

    def renew(self):
        """A sign of life -> True. False: the right is lost, for another has it or no sign came through for LOST s. None: this one did not come through."""
        with self.lock:      # not in the middle of `drop`: the right could be of another one then
            if time.time() - self.good > LOST: return False      # and it never writes again: another may have taken it
            try:
                R = [self.last(k) for k in self.keys]; now = time.time()
                if not all(who and who['job'] == self.me for _, who in R): return False
                for at, _ in R: self.store.put(at, {'job': self.me, 'at': now})
                self.good = now; return True
            except Exception as e: print('the score module: no sign of life:', type(e).__name__, flush=True); return None

    def drop(self):
        """The right is free again. What is not ours stays. After LOST s without a sign nothing in the store changes, as in `renew`: another one can stand behind us by then, and without our key its row is no row any more,
        so a third one would find the film free. The claim is stale soon, and the next one takes it by that way."""
        mine = self.lock.acquire(timeout=30)      # a sign of life that is on its way comes first; one that hangs is not waited for
        for k in self.keys:
            try:
                if (self.last(k)[1] or {}).get('job') == self.me and time.time() - self.good <= LOST: self.store.pop(k, None)
            except Exception as e: print('the score module: the claim stays until it is stale:', type(e).__name__, flush=True)
        if mine: self.lock.release()


class Watch:
    """Beside a call on a machine of the cloud: saves its folder every BEAT s and gives the signs of life of its claim. As `halt` of `run` it says when the call must stop, and `why`: what it spends cannot be saved, its
    claim on the folder is lost, or the job that asked for it is over (a job that is killed cannot cancel it). owner: the claim of that job, or None.
    save: None when all is well, or the words of an error that came after the save was done (fastreel.score_save). Both count as saved, and `clean` and `late` count them apart."""
    def __init__(self, save, mine, owner=None):
        self.save, self.mine, self.owner, self.why, self.saved = save, mine, owner, None, time.time(); self.clean = self.late = 0; self.quick, self.over = threading.Event(), threading.Event(); self.T = [threading.Thread(target=f, daemon=True) for f in (self.saves, self.signs)]

    def is_set(self):
        if not self.why and time.time() - self.saved > LOST: self.why = f'what it spends could not be saved for {LOST} s, so it was stopped'
        return self.why is not None

    def hurry(self): self.quick.set()      # the end begins, and nobody knows how long this machine still lives: from here a save each second

    def saves(self):
        while not self.over.is_set():
            self.over.wait(1) if self.quick.is_set() else self.quick.wait(BEAT)
            if not self.over.is_set(): self.save_now()

    def save_now(self):
        a = time.time()
        if self.mine.taken(): return None      # a save would write over what the other one spent
        try: said = self.save()
        except Exception as e: print('the score module: a save failed:', type(e).__name__, words(e, 120), flush=True); return False
        if said and not self.late: print('the score module: a save ended in an error that comes after the save itself, so it counts as saved. From here on such saves are only counted:', words(said, 200), flush=True)
        self.saved = a; self.clean, self.late = self.clean + (not said), self.late + bool(said); return True

    def tally(self): return {'saves': {'clean': self.clean, 'open_files': self.late}} if self.clean or self.late else {}

    def signs(self):
        while not self.over.wait(BEAT):
            if self.mine.renew() is False: self.why = self.why or 'its claim on the folder is lost, so it was stopped'
            if self.owner and self.owner.holds() is False: self.why = self.why or 'the job that asked for it is over'

    def close(self):
        self.over.set(); self.quick.set()
        for t in self.T:
            if t.is_alive(): t.join(CLOSE)


def lines_of(log):
    """The lines of a log of the module, also in the log of this machine: a warning of the check is seen there without the folder."""
    try:
        with open(log, errors='replace') as f: [print('the score module: check:', words(l), flush=True) for l in f if l.strip()]
    except OSError: pass


def guarded(store, save, load, what, film, work, job=None, limit=7200, **k):
    """`run` on a machine of the cloud. store: of the claims. save, load: this machine's view of the shared folder goes out, and comes in. job: `me` of the claim of the job that asks; without it nobody has to be alive.
    One call at a time works in `work`. It starts from what the last one saved, so the limit in dollars counts that; and it saves while it works and at its end, however it ends. Before phase 1 the machine is checked,
    and the lines of that check go into the log of this machine. The answer also has "saves": {"clean", "open_files"}, how many saves went through and how many ended in the error of files that are open."""
    a = time.time(); mine = Claim(store, [f'{work} phase']); owner = Claim(store, [work], job) if job else None; w = Watch(save, mine, owner); no = lambda why: {'ok': False, 'why': words(why)}; r = {}
    def answer(got): r.update(got); return r      # `finally` adds the numbers of the saves to it
    try:
        late = mine.take(STALE + 100)
        if late: return answer(no(late))
        load()      # after the claim: from here nobody else writes there
        if owner and not owner.holds(): return answer(no('the job that asked for it is over'))
        if not w.save_now(): return answer(no('the shared folder takes no save, so nothing is started'))
        [t.start() for t in w.T]; left = lambda: max(1, limit - (time.time() - a))
        if what == 'phase1':
            c = run('check', film, work, limit=min(900, left()), halt=w, **k); lines_of(os.path.join(work, 'check.log'))
            if not c['ok']: return answer(dict(c, why=words(f"this machine cannot run it: {c['why']}")))
        return answer(run(what, film, work, limit=left(), halt=w, **k))
    finally:
        w.close()
        for n in range(3):
            if w.save_now() is not False: break
            time.sleep(min(1, BEAT))
        r.update(w.tally()); print(f'the score module: {what}: {w.clean} saves went through, and {w.late} ended in the error of files that are open', flush=True)
        mine.drop()


class Door:
    """The module as the job sees it. steps: {"phase1", "phase2", "rest"}: things with `spawn(*args)`, whose answer is that of `run`. wait(call, seconds, name): the answer of such a call, or an error (fastreel.answer_of).
    until: when the job stops to wait (time.time()). check(warm_up): raises ValueError when the parts are not of the right shape. why: the reason when the module is not called at all.
    claim: the right of this job to count this film, taken already. The door gives its signs of life, tells it to the phases, and gives it back when it gives the module up. cut: a phase was stopped before its end."""
    def __init__(self, steps, film, work, until, wait, check, why=None, own=False, claim=None):
        self.steps, self.film, self.work, self.until, self.wait, self.check = steps, film, work, until, wait, check
        self.why, self.own = why, own; self.on = why is None; self.lock = threading.Lock(); self.call = None; self.over = False; self.asked = False
        self.claim, self.cut = claim, False; self.saves = {}; self.got = {}; self.done = {'phase1': threading.Event(), 'phase2': threading.Event()}; self.waited = {}

    def start(self):
        """Phase 1, and phase 2 when phase 1 is good: it needs what phase 1 made. They run beside the job."""
        if self.on: [threading.Thread(target=f, daemon=True).start() for f in [self.both] + [self.hold] * bool(self.claim)]

    def hold(self):
        """The signs of life of the claim, until the module is given up."""
        while self.claim.renew() is not False: time.sleep(BEAT)      # also after the claim was given back
        self.give_up('the job lost its claim on this film')

    def both(self):
        try:
            for name in self.done:
                if name == 'phase2' and not self.got['phase1']['ok']: self.got[name] = self.got['phase1']; break
                r = self.ask(name, self.steps[name], self.film, self.work, *([self.claim.me] if self.claim else []))
                if name == 'phase1' and r['ok'] and r.get('warm_up') is not None:
                    try: self.check(r['warm_up'])
                    except ValueError: r = {'ok': False, 'why': 'phase1: its warm-up is not a list of [from, to]'}
                self.got[name] = r; self.done[name].set()
        finally: [e.set() for e in self.done.values()]

    def ask(self, name, step, *a, until=None, late=False):
        """The answer of one call. Never an error. until: another end of the wait than that of the door. late: a call that may start also after the job gave the module up (the cost)."""
        call = None
        try:
            with self.lock:
                if self.over and not late: return {'ok': False, 'why': self.why}
                self.asked = True; call = self.call = step.spawn(*a)
            r = self.wait(call, max(1, (until or self.until) - time.time()), name)
            if not isinstance(r, dict) or type(r.get('ok')) is not bool: raise ValueError('no answer')
            self.cut = self.cut or r.get('cut') is True
            if name != 'cost': self.saves.update({k: self.saves.get(k, 0) + n for k, n in (r.get('saves') or {}).items()})
            return r if r['ok'] else {'ok': False, 'why': words(f"{name}: {r.get('why')}")}
        except BaseException as e: self.cut = self.cut or call is not None and name != 'cost'; return {'ok': False, 'why': words(f'{name}: {type(e).__name__}: {e}')}
        finally: self.call = None

    def answer(self, name):
        """The answer of phase 1 or 2, when it is there; none when the module is given up, and then nobody waits. The seconds of the wait are kept in `waited`."""
        a = time.time()
        if not self.over and not self.done[name].is_set(): print(f'the job waits for the score module: {name}', flush=True)
        while not self.over and not self.done[name].wait(0.1): pass
        self.waited[name] = round(self.waited.get(name, 0) + time.time() - a, 1)
        if self.over: return {'ok': False, 'why': self.why}
        r = self.got.get(name) or {'ok': False, 'why': f'{name}: it ended without an answer'}
        if not r['ok']: self.why = self.why or r['why']
        return r

    def warm_up(self, req):
        """The request, with the warm-up that phase 1 found. A warm-up that the request has itself stays, and then nobody waits here."""
        if self.on and 'warm_up' not in req:
            r = self.answer('phase1')
            if r['ok'] and r.get('warm_up') is not None: req['warm_up'] = r['warm_up']
        return req

    def give_up(self, why):
        """The job has no use for the module any more: what runs of it stops, and nothing of it starts. A phase whose cancel fails sees that the claim is gone, and stops by itself."""
        with self.lock:
            if self.over or not self.on: return
            self.over = True; self.why = self.why or words(why); call = self.call
        for n in range(3 if call is not None else 0):
            try: call.cancel(); break
            except Exception as e: print('the score module: cancel failed:', type(e).__name__, flush=True); time.sleep(min(1, BEAT))
        if self.claim: self.claim.drop()

    def count(self, finder):
        """The folder with score-count.json, or None: then `why` says why. Only after all three phases are good."""
        if not self.on: return None
        if self.answer('phase2')['ok']:
            if not os.path.isfile(finder): self.why = 'phase3: the point finder of the job left no file'
            else:
                r = self.ask('phase3', self.steps['rest'], 'phase3', self.film, self.work, finder, until=max(self.until, time.time() + 600))      # it takes seconds, also when phase 2 took all the time
                if r['ok']: self.why = None; return os.path.join(self.work, 'box')
                self.why = r['why']
        return None

    def cost(self):
        """What the module says it used, also when it failed half way; {"why"} when it was not called or cannot say it. "cut": true when a phase was stopped: then it is what was known at that moment.
        "saves": of the phases that gave an answer in the cloud (`guarded`), all together."""
        if not self.asked: return {'why': self.why}
        self.done['phase2'].wait(GRACE + SWEEP)      # a phase that was given up writes its last lines first. One wait: `both` sets this one last, whichever phase was the last
        r = self.ask('cost', self.steps['rest'], 'cost', self.film, self.work, until=time.time() + 600, late=True)
        return dict(r['cost'] if r['ok'] and isinstance(r.get('cost'), dict) else {'why': r.get('why') or 'cost: no answer'}, **({'saves': self.saves} if self.saves else {}), **({'cut': True} if self.cut else {}))
