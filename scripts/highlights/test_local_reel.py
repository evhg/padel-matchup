"""Tests for local_reel.py and for the fast mode of modal/fastreel.py. No 4K, no model, no film of a person: a small made-up film goes through the
job's own `run_make`, and small scripts stand in for the steps that need a model (they check that what they read is there).
Run: python test_local_reel.py      python test_local_reel.py <name of a test> ... for some of them
TEST_CORES: the cores that the runs may use together (2). With 6 or more the whole run also shows that the clips go on beside the cut.
--together: groups of tests beside each other, as many as there are cores for, and the cores shared between them: for the gate."""
import contextlib, io, json, os, types, shutil, signal, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ['PYTHONDONTWRITEBYTECODE'] = '1'; sys.dont_write_bytecode = True
import local_reel as L
n_ok = 0; CORES = int(os.environ.get('TEST_CORES') or 2); HALF = max(1, CORES // 2)      # HALF: for two runs beside each other


def ok(cond, msg):
    global n_ok
    if not cond: raise AssertionError(msg)
    n_ok += 1


# ---------------------------------------------------------------- a copy of the engine with small stand-ins for what needs a model

HEAD = 'import json, os, sys, time, subprocess\nHL = os.environ.get("HL_HOME", ""); A = sys.argv[1:]\nif os.environ.get("BREAK") == os.path.basename(__file__): sys.exit("broken on purpose")\n'
FF = 'def video(out, s, size="192x108", tag=""): subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={s}", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={s}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-metadata", "comment=" + tag, out], check=True)\n'
STUBS = {
    'film_report.py': 'import subprocess, os, shlex\ndef exact_frames(path, d, keep=None):\n    if os.environ.get("BREAK") == "court": raise RuntimeError("broken on purpose")\n'
                      '    subprocess.run([*shlex.split(os.environ["COURT_FF_WRAP"]), os.environ["FFBIN"] + "/ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", path, "-frames:v", "1", d + "/a.png"], check=True); return [d + "/a.png"], None\n',
    'court_find.py': 'import time\ndef slow_part():\n    t = time.time()\n    while time.time() - t < 2.6: pass\ndef find_court_exact(path, frames, work=None, log=None, kept=None):\n    log("one"); slow_part()\n    return {"status": "ok", "court": {"accuracy": "exact", "FAR_TOP_Y": 300, "H": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "NET_FOOT_Y": 570}}\n',
    'point_finder.py': HEAD + 'assert json.load(open(A[1]))["accuracy"] == "exact"\nassert "--wrap" in A and os.path.exists(A[A.index("--wrap") + 1])\nassert "--ball" in A and int(A[A.index("--ball-limit") + 1]) >= 1\nassert "--times" in A and int(A[A.index("--times-procs") + 1]) >= 1\n'
                       'R = [{"serve_t": s, "end_t": s + 2.5, "clip": [s - 1, s + 3.5], "confidence": 0.9, "score": 2.0 + s / 100} for s in (3, 9, 15)]\n'
                       'def write(**ball): json.dump({"points": R, "reel": R, "ball": dict(ball, limit=4)}, open(A[2] + ".new", "w")); os.replace(A[2] + ".new", A[2])\n'
                       'write(done=False, asked=[], over_limit=[])\nif os.environ.get("BREAK") == "ball": time.sleep(600)\n'
                       'write(done=True, asked=[{"from_s": k, "to_s": k + 4, "joined": k == 5, "why": ""} for k in (5, 11)], over_limit=[{"from_s": 17, "to_s": 21, "why": "not asked: over the limit"}])\n',
    'track.py': HEAD + 'v, pre, a, b, out = A\nassert json.load(open(HL + "/match/court.json"))["accuracy"] == "exact" and os.path.exists(pre + "-model.pkl")\nT = json.load(open(HL + "/match/stretches.json"))["stretches"]\n'
                'd = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v], capture_output=True, text=True).stdout); assert d >= float(b) - 0.1, (d, b)\n'
                'time.sleep(0.3); json.dump({"fps": 30, "t0": float(a), "frames": 5, "players": {}, "unlabelled": [], "far": []}, open(out, "w")); print("done")\n',
    'ball.py': HEAD + 'assert os.path.exists(A[0]); json.dump([float(A[1])], open(A[3], "w"))\n', 'balllink.py': HEAD + 'import numpy as np\nnp.savez(A[1], cand=np.zeros(1), t0=json.load(open(A[0]))[0], fps=30.0, path=np.zeros(1), flights="[]")\n',
    'versus.py': HEAD + FF + 'm = json.load(open(A[0])); assert m["names"] == {k: "" for k in m["names"]} and json.load(open(A[1])) == {}\nvideo(A[3], 6.5)\n',
    'reel_points.py': HEAD + FF + 'v, pf, mf, work, out = A[:5]; P = json.load(open(pf)); os.makedirs(work, exist_ok=True); segs = []\n'
                      'if os.environ["REEL_STEP"] == "job": open(os.environ["LOG"] + ".env", "a").write(json.dumps([os.environ.get(k) for k in ("REEL_THREADS", "OMP_NUM_THREADS", "TMPDIR")]) + "\\n")\ndef add(d, name):\n    f = f"{work}/{len(segs):02d}-{name}.json"; t = json.dumps(d); segs.append(f)\n    if not os.path.exists(f) or open(f).read() != t: open(f, "w").write(t)\n'
                      'if os.path.exists(os.environ["VERSUS"] + "-wide.mp4"): add({"kind": "file", "path": os.environ["VERSUS"] + "-wide.mp4", "path_tall": os.environ["VERSUS"] + "-tall.mp4"}, "versus")\n'
                      'for i, c in enumerate(P["points"]): add({"kind": "clip", "t0": c["start_t"], "t1": c["end"], "track": c["track"], "serve": c["serve_t"], **({"fade": 1} if i == len(P["points"]) - 1 and P.get("outro") else {})}, f"point{i}")\n'
                      'if P.get("outro"): add({"kind": "card"}, "outro")\nL = os.path.dirname(pf) + "/look.json"\nif os.path.exists(L): json.dump(json.load(open(L)), open(work + "/look.json", "w"))\nprint("segments", len(segs)); [print(" ", os.path.basename(s)) for s in segs]\nopen(work + "/list.txt", "w").writelines("file \'" + s[:-5] + ".mp4\'\\n" for s in segs)\n'
                      'if A[5:] == ["plan"]: sys.exit(0)\nassert all(os.path.exists(s[:-5] + ".mp4") for s in segs)\nvideo(out, 3)\n',
    'render.py': HEAD + FF + 'v, seg, out = A; s = json.load(open(seg)); time.sleep(0.2)\n'
                 'if s["kind"] == "clip":\n    t = json.load(open(s["track"])); assert abs(t["t0"] - s["t0"]) < 0.2, (t["t0"], s["t0"]); assert os.path.exists(s["track"].replace("/tracks/", "/ball/")[:-5] + ".npz")\n'
                 '    I = json.load(open(os.environ["HIRES"] + "/index.json")); (name, e), = I.items(); f = os.environ["HIRES"] + "/" + name\n'
                 '    d = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "csv=p=0", f], capture_output=True, text=True).stdout.strip().strip(",")); assert name != "piece.mp4" or e["start"] <= s["t0"] and s["t1"] <= e["start"] + d - 0.1, (e, s, d)\n'
                 '    if os.environ.get("TALL"): os.makedirs(os.path.dirname(seg) + "/follow", exist_ok=True); json.dump({"t0": s["t0"]}, open(os.path.dirname(seg) + "/follow/" + os.path.basename(seg)[:-5] + ".follow.json", "w"))\n'
                 'assert os.path.exists(os.environ["FINAL"]) and os.path.exists(os.environ["STRETCHES"]) and os.path.exists(os.environ["FILM"])\n'
                 'video(out, 0.2, tag="corner drawn"); open(os.environ["LOG"], "a").write(json.dumps({"began": os.environ["CLOCK_START"], "drew": os.path.basename(seg), "with": os.environ["HIRES"].split("/")[-1], "tall": os.environ.get("TALL")}) + "\\n")\n',
    'scorebox.py': HEAD + 'import shutil; assert A[3] == "-" or json.load(open(A[3]))["verdict"] == "counted from the film"; print("BOX", A[3]); shutil.copy(A[0], A[4])\n', 'music.py': HEAD + 'import shutil; shutil.copy(A[0], A[4])\n',
    'run_det.py': HEAD + 'open(A[1], "w").write("".join(json.dumps({"f": f, "d": []}) + "\\n" for f in sorted(os.listdir(A[0]))))\n', 'cands.py': HEAD + 'open(A[1], "w").write("{}")\n', 'feat2.py': HEAD + 'open(A[2], "w").close()\n', 'feat.py': HEAD + 'open(A[2], "w").close()\n',
    'who.py': 'from who_real import match_file\n' + HEAD + 'if __name__ == "__main__":\n    assert os.environ["HF_HUB_OFFLINE"] == os.environ["TRANSFORMERS_OFFLINE"] == "1"; M = HL + "/match"; w = lambda d, n: json.dump(d, open(f"{M}/{n}", "w")); T = json.load(open(M + "/stretches.json"))["stretches"]; assert os.path.exists(M + "/feat-dino.npz")\n'
              '    w({"state": "sure", "ask": [], "tracks": [{"track": k, "player": str(p.get("id") or p["name"])} for k, p in enumerate(json.load(open(A[0]))["matches"][0]["players"])], "near_pairs": [[0, 1] for _ in T]}, "who.json"); w({"clips": [{"a": a, "b": b, "match": 1, "near": [0, 1], "far_named": True, "names_sure": True} for a, b in T]}, "clips.json"); open(M + "/ident-m1-model.pkl", "w").close(); w({}, "ident-m1.json")\n'
              '    w({"names": {"0": "", "1": "", "2": "", "3": ""}, "team": {"0": 0, "1": 0, "2": 1, "3": 1}}, "match-1.json")\n',
    'portrait.py': HEAD + 'assert os.path.exists(A[0] + "/ident-m1.json") and os.path.getsize(A[1]) > 0; open(A[2], "w").write("{}")\n',
    'opening_shots.py': HEAD + 'assert os.path.exists(A[0] + "/match/tracks/c0.json") and os.path.exists(A[0] + "/match/points.json") and len(A) == 3\nfor f in A[1:]:\n    j = f[:-4] + ".json"; D = json.load(open(j)); D["shots"] = []; json.dump(D, open(j, "w")); print("SHOTS", os.path.basename(f), "none")\n',
    'fight_open.py': HEAD + FF + 'pairs_of = lambda m: None\nstand_in = lambda s: False\nif __name__ == "__main__":\n    if os.environ.get("BREAK") == "draw": sys.exit("broken on purpose")\n    m = json.load(open(A[0])); assert float(os.environ["BEAT"]) > 0 and os.path.getsize(os.environ["PICTURE"]) > 0\n'
                     '    video(A[1], 6.5); json.dump({"track_beat": float(os.environ["BEAT"]), "poster": 1.0, "kind": "card" if os.environ.get("BREAK") == "card" else "players"}, open(A[1][:-4] + ".json", "w"))\n',
    'look_mix.py': HEAD + 'import shutil; assert os.path.exists(A[2]) and float(os.environ["BPM"]) > 0; shutil.copy(A[0], A[3])\n',
    'look_checks.py': 'check = lambda out, work, mix, match: {"checks": {"broken": "pass"}, "failed": [], "broken": False}\nhouse = lambda W, k, more=None: {}\nfailed = not_judged = lambda c: []\n',
    'share.py': 'def body(work): return [0.0]\ndef key_args(x): return []\ndef cut(work, join, f, out, enc):\n    import shutil; shutil.copy(f, out); return "copied", 1\n',
}
_made = {}
LIMIT = 240      # seconds: a runner that waits for ever is a fault, not a slow computer


def engine():
    """The engine's files with the stand-ins, and a film of 20 s with sound. Made once."""
    if not _made:
        d = os.path.realpath(tempfile.mkdtemp(prefix='local-reel-')); e = f'{d}/scripts/highlights'; os.makedirs(e + '/modal')
        for f in os.listdir(HERE):
            if f.endswith('.py') and not f.startswith('test_') or f == 'film_plan.js': shutil.copy(f'{HERE}/{f}', e)
        shutil.copy(f'{HERE}/modal/fastreel.py', e + '/modal'); shutil.copytree(f'{HERE}/local_site', e + '/local_site')
        shutil.copy(f'{HERE}/who.py', f'{e}/who_real.py')
        for f, t in STUBS.items(): open(f'{e}/{f}', 'w').write(t)
        t = open(f'{e}/local_reel.py').read(); assert t.count('\nWIDE = 2880') == 1; open(f'{e}/local_wide.py', 'w').write(t.replace('\nWIDE = 2880', '\nWIDE = 1000'))      # the runner for a clean file that counts as 4K, with the small film
        a = f'{d}/assets'; os.makedirs(a + '/models'); os.makedirs(a + '/fonts'); ff = f'{L.find_ffmpeg()}/ffmpeg'
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'aevalsrc=sin(2*PI*200*t)*lt(mod(t\\,0.6)\\,0.1):d=24', a + '/kicksmash-music-bounce.mp3'], check=True)
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=60:d=20', '-f', 'lavfi', '-i', 'sine=f=440:r=48000:d=20', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-movflags', 'use_metadata_tags', '-metadata', 'com.apple.quicktime.creationdate=2026-12-25T17:00:00+0700', f'{d}/film.mov'], check=True)
        # a lock command as other jobs have it: it says when it holds the film, and it holds nothing twice
        open(f'{d}/lock.sh', 'w').write('#!/bin/sh\nmkdir "$LOCKDIR" || { echo two reads at once >> "$LOG.twice"; }\nsleep 0.05\n"$@"\nr=$?\nrmdir "$LOCKDIR"\nexit $r\n'); os.chmod(f'{d}/lock.sh', 0o755)
        _made.update(d=d, e=e, film=f'{d}/film.mov', assets=a)
    return _made


def go(out, *more, brk='', cores=CORES, fast=True, plan=True, wrap=True, prog='local_reel.py', look=False):
    """One run of the runner -> (exit code, what it said, its lines, its folder). look: a reel with the look; without it the parts of a fast reel are drawn ahead."""
    E = engine(); root = f"{E['d']}/{out}"; os.makedirs(root, exist_ok=True)
    if not look and '--request' not in more: json.dump({'look': False, 'matches': [{'code': 'LOCAL', 'score': '', 'title_a': 'Team A', 'title_b': 'Team B', 'players': [{'id': f'p{k}', 'name': f'Player {k + 1}', 'team': k // 2} for k in range(4)]}]}, open(f'{root}/plain.json', 'w')); more += ('--request', f'{root}/plain.json')
    env = dict(os.environ, LOG=f'{root}/drew.jsonl', LOCKDIR=f'{root}/held', BREAK=brk, PATH=f"{L.find_ffmpeg()}:{os.environ['PATH']}")
    r = subprocess.Popen([sys.executable, f"{E['e']}/{prog}", E['film'], '--out', root, '--assets', E['assets'], '--cores', str(cores), '--memory', '6', '--width', '1280', '--disk', '1', *(['--plan', 'points'] if plan else []), *(['--fast'] if fast else []),
                        *(['--wrap', f"{E['d']}/lock.sh"] if wrap else []), *more], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try: said = r.communicate(timeout=LIMIT)[0]
    except subprocess.TimeoutExpired:      # SIGTERM: the runner stops its steps
        r.terminate(); said = r.communicate(timeout=30)[0]; raise AssertionError(f'a run of a made-up film of 20 s hangs, after {LIMIT} s: {said[-900:]}')
    except BaseException: r.terminate(); r.communicate(timeout=30); raise
    return r.returncode, said, L.lines_of(f'{root}/times.jsonl'), root


def steps(lines, name=None): return [x for x in lines if 'step' in x and not x.get('kept') and (name is None or x['step'] == name)]
def one(lines, ident): return next(x for x in steps(lines) if x['id'] == ident)


def test_whole_run():
    """The whole way of a fast reel: the files, the truth in reel.json, the order of the steps, the lock, the budget and the time log."""
    code, said, T, root = go('whole')
    ok(code == 0, f'a run: {said[-3000:]}')
    ok({'wide.mp4', 'tall.mp4', 'share.mp4', 'reel.json', 'versus.jpg', 'poster.jpg'} <= set(os.listdir(root + '/reel')), f'the reel: {os.listdir(root + "/reel")}')
    J = json.load(open(root + '/reel/reel.json')); M = f'{root}/vol/job/work/match'
    ok(J['names'] == {'shown': False, 'why': 'fast_reel'} and J['plan'] == {'asked': 'points', 'used': 'points', 'ball': {'limit': 4, 'asked': 2, 'joined': 1, 'over_limit': 1}} and J['score']['shown'] is False, f'reel.json says what is not in the reel: {J}')
    ok(json.load(open(root + '/result.json'))['names'] == J['names'] and json.load(open(root + '/result.json'))['clock']['names_left_out'] == 'fast_reel', 'the answer of the job says it too')
    ok(J['fallbacks'] == json.load(open(root + '/result.json'))['fallbacks'] == [] and said.rstrip().splitlines()[-1].startswith('ways out: none'), f"every step did its own work, and the last line says it: {J['fallbacks']} {said[-300:]}")
    ok(steps(T, 'players') == [] and not os.path.exists(M + '/dets.jsonl'), 'the step "people and names" does not run')
    P = json.load(open(M + '/points.json'))['points']; ok([p['serve_t'] for p in P] == [1.0, 5.5, 10.0], f'the three rallies: {P}')
    long = lambda f: float(subprocess.run([f'{L.find_ffmpeg()}/ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip().strip(','))      # an older ffprobe writes a comma behind it when the stream has side data
    for n in range(3): ok(long(f'{root}/clips/{n:02d}/piece.mp4') > long(f'{root}/vol/job/work/parts/v4k-{n:02d}.mp4') + 0.9, 'the piece of a clip is a second longer than the clip: render.py leaves a file that ends with the part')
    # the order: no step starts before what it reads is there
    pairs = [('court_exact', 'film_points'), ('film_points', 'film_stretch-0'), ('film_stretch-0', 'film_stretch-1'), ('film_stretch-1', 'film_stretch-2'), ('film_stretch-2', 'film_join')]
    for n in range(3): pairs += [(f'film_stretch-{n}', f'clip_ready-{n}'), (f'clip_ready-{n}', f'ball-{n}'), (f'clip_ready-{n}', f'follow-{n}'), (f'ball-{n}', f'clip_plan-{n}'), (f'follow-{n}', f'clip_plan-{n}'), (f'clip_plan-{n}', f'draw-{n}-wide'),
                                 (f'clip_plan-{n}', f'draw-{n}-tall'), (f'draw-{n}-tall', 'finish_layout-tall'), (f'draw-{n}-wide', 'finish_layout-wide')]
    for a, b in pairs: ok(one(T, a)['end'] <= one(T, b)['start'], f'{b} starts after {a}: {one(T, a)} {one(T, b)}')
    if CORES >= 6:
        ok(one(T, 'opening-1-wide')['start'] < one(T, 'court_exact')['end'], 'the openings are made beside the court')
        ok(one(T, 'clip_ready-0')['start'] < one(T, 'film_stretch-2')['end'] and one(T, 'follow-0')['start'] < one(T, 'film_join')['end'], 'the first clip goes on while the others are cut')
    # each step once, and each part drawn once
    ids = [x['id'] for x in steps(T) if x['step'] != 'job']; ok(len(ids) == len(set(ids)) == 32, f'each step runs once: {sorted(ids)}')
    drew = [json.loads(l) for l in open(root + '/drew.jsonl')]; ok(len(drew) == 10 and sum(d['with'] != 'work' for d in drew) == 6, f'six parts of clips drawn ahead, and the opening and the end card after the plan: {drew}')
    end = [x for x in T if 'ended' in x][0]; ok(end['drawn_ahead'] == {f'{k}-{n:02d}-{p}': p.startswith('point') for k in ('wide', 'tall') for n, p in enumerate(['versus', 'point0', 'point1', 'point2', 'outro'])}, f'the log says which: {end}')
    ok([json.load(open(f'{M}/reel-tall/follow/{n + 1:02d}-point{n}.follow.json'))['t0'] for n in range(3)] == [json.load(open(f'{M}/reel-tall/{n + 1:02d}-point{n}.json'))['t0'] for n in range(3)], 'the follow file of a tall part comes with it')
    ok({d['began'] for d in drew} == {'2026-12-25T17:00:00+0700'} and len([x for x in T if x.get('part', '').startswith('ffprobe') and x.get('of') == 'job']) == 3, f'the moment when the film began is asked once, by the run (and the kind and the length of the film), and each drawing knows it: {[x for x in T if x.get("of") == "job" and "part" in x]}')
    ok([x for x in T if x.get('of') == 'finish_layout-wide' and x.get('part', '').startswith('ffmpeg')] != [] and all(x.get('reads') != 'the film' for x in T if x.get('of', '').startswith(('draw-', 'render_part', 'finish'))), 'no drawing and no finish reads the film')
    # one read of the film at a time, under the lock command
    R = sorted((x for x in T if x.get('reads') == 'the film' and 'part' in x), key=lambda x: x['start'])
    ok(len(R) >= 6 and all(a['end'] <= b['start'] for a, b in zip(R, R[1:])) and not os.path.exists(root + '/drew.jsonl.twice'), f'one read at a time: {R}')
    ok(all(x['lock_wait_s'] >= 0.04 for x in R) and one(T, 'film_stretch-0')['lock_wait_s'] >= 0.08, f'the wait for the lock is in the log, for the read and for its step: {R}')
    ok(not os.path.exists(root + '/held') and [f for f in os.listdir(root) if f.startswith('film.lock.')] == [], 'the lock is given back')
    # the budget
    at = [sum(y['cores'] for y in steps(T) if y['step'] not in ('job', 'film_stretch') and y['start'] <= x['start'] < y['end']) + (min(4, CORES) if one(T, 'film_stretch-0')['start'] <= x['start'] < one(T, 'film_stretch-2')['end'] else 0) for x in steps(T)]
    ok(max(at) <= CORES and end['most_cores'] == CORES and end['most_gb'] <= max(6, L.cost('film_points', CORES)[1]), f'never more than {CORES} cores, and no more memory than was given, but for a step that needs more and runs alone: {at} {end} ' + str([(x['id'], x['cores'], x['start'][14:], x['end'][14:], x['seconds']) for x in steps(T)]))
    # the time log
    for x in steps(T): ok({'id', 'clip', 'start', 'end', 'seconds', 'lock_wait_s', 'core_wait_s', 'cores', 'reads', 'ok'} <= set(x), f'a line of a step says all: {x}')
    ok(all(x['cores_used'] >= 0 and x['gb'] > 0 for x in steps(T) if x['step'] != 'job'), 'the cores that a step used and its memory are measured')
    C = [x for x in T if x.get('of') == 'court_exact']; ok(any(x.get('does', '').endswith('court_find.slow_part') and x['seconds'] >= 1 and x['cores_used'] > 0 for x in C), f'the log says what the Python of the court step does: {C}')
    ok(any(x['part'].startswith('ffmpeg -ss') for x in T if x.get('of') == 'film_stretch-1'), 'the commands inside a step are in the log')
    ok('court_exact' in said and 'draw-2-tall' in said and 'parts drawn ahead' in said and '6 parts drawn ahead, 4 after' in said, f'the table at the end: {said[-2500:]}')
    ok([json.loads(l) for l in open(root + '/drew.jsonl.env')] == [[str(min(2, CORES))] * 2 + [f'{root}/box/job/tmp']] * 2, 'a command of the job itself has the threads that it booked, and the /tmp of the run')
    ok(all(x['cores'] == (0 if x['id'].startswith('cp') else min(2, CORES)) and x['gb'] > 0 for x in steps(T, 'job')) and 'python fast_points.py proxy.mp4 request.json' in {x['id'] for x in steps(T, 'job')}, f"and it is in the budget and in the log: {[(x['id'], x['cores']) for x in steps(T, 'job')]}")
    ok(sum(os.path.isdir(f'{root}/box/{b}/tmp') and os.listdir(f'{root}/box/{b}/tmp') != [] for b in os.listdir(root + '/box') if b != 'job') == 0, 'the /tmp of each step is empty after it')
    # a second start: nothing is made again but the end
    v = f'{M}/versus-m1-wide.mp4'; open(v, 'ab').write(b'another opening')
    code, said, T2, _ = go('whole'); new = [x['id'] for x in steps(T2[len(T):]) if x['step'] != 'job']; T = T2
    ok(code == 0 and sorted(new) == ['finish_layout-tall', 'finish_layout-wide', 'render_part-tall-00-versus', 'render_part-wide-00-versus'], f'another opening: its parts are drawn again, and no other: {new} {said[-800:]}')
    code, said, T2, _ = go('whole'); new = [x['id'] for x in steps(T2[len(T):]) if x['step'] != 'job']
    ok(code == 0 and sorted(new) == ['finish_layout-tall', 'finish_layout-wide'], f'a second start makes only the last step again: {new} {said[-800:]}')
    # a count of the games ("score_count") on a fast reel: nobody knows which team a row is, so there is no box, and reel.json says why
    counted(root); code, said, T2, _ = go('whole', '--request', f'{root}/counted.json'); J = json.load(open(root + '/reel/reel.json'))
    ok(code == 0 and J['score']['shown'] is False and J['score']['no_box'].startswith('no clip says which team') and not os.path.exists(f'{M}/score-sets.json') and f"no score box: {J['score']['no_box']}" in said, f"no box, and why: {J['score']} {said[-800:]}")
    engine(); other = f"{_made['d']}/other.mov"; shutil.copy(_made['film'], other); os.utime(other, (1, 1)); r = subprocess.run([sys.executable, f"{_made['e']}/local_reel.py", other, '--out', root, '--assets', _made['assets']], capture_output=True, text=True)
    ok(r.returncode != 0 and 'another film' in r.stderr, f'the folder of another film is refused: {r.stderr[-300:]}')


def counted(root):
    """A count of the games in a folder of its own ("score_dir"), and the request that asks for it: counted.json, beside plain.json."""
    state = {'sets': [0, 0], 'games': [2, 1], 'names': ['Far', 'Near']}; count = {'verdict': 'counted from the film', 'pairs': ['', ''], 'points': [{'serve_t': t, 'sure': True, 'p': 0.999, 'won': None, 'before': state, 'after': state} for t in (3.0, 9.0)] + [{'serve_t': 15.0, 'sure': False}]}
    os.makedirs(f'{root}/count', exist_ok=True); json.dump(count, open(f'{root}/count/score-count.json', 'w')); ask = json.load(open(f'{root}/plain.json')); json.dump(dict(ask, score_count=True, score_dir=f'{root}/count'), open(f'{root}/counted.json', 'w'))
    return count


def test_a_counted_score():
    """The box of a count: the parts of the rallies are drawn again with it, under the names of the teams. The next run without the switch draws them once more
    without it: neither the score file nor a part of the run before stays."""
    code, said, T, root = go('counted', fast=False); ok(code == 0, f'a run: {said[-3000:]}'); M = f'{root}/vol/job/work/match'; count = counted(root)
    rallies = sorted(f'render_part-{k}-{n + 1:02d}-point{n}' for k in ('tall', 'wide') for n in range(3))
    code, said, T2, _ = go('counted', '--request', f'{root}/counted.json', fast=False); new = [x['id'] for x in steps(T2[len(T):], 'render_part')]; T = T2; J = json.load(open(root + '/reel/reel.json'))
    ok(code == 0 and set(rallies) <= set(new) and (lambda S: S['pairs'] == ['Team B', 'Team A'] and [r['serve_t'] for r in S['points']] == [r['serve_t'] for r in count['points']] and 'Near' not in json.dumps(S))(json.load(open(f'{M}/score-sets.json'))), f'the count is the score file, with the names of the teams, and the parts of the rallies are drawn again: {new} {said[-800:]}')
    ok(J['score']['shown'] is True and J['score']['tier'] == 'count' and J['score']['points_shown'] == 2 and 'no box on the rally c2, served at 15.0 s' in said, f"reel.json and the run say which rallies have it: {J['score']} {said[-800:]}")
    code, said, T2, _ = go('counted', fast=False); new = [x['id'] for x in steps(T2[len(T):], 'render_part')]; J = json.load(open(root + '/reel/reel.json'))
    ok(code == 0 and set(rallies) <= set(new) and not os.path.exists(f'{M}/score-sets.json') and J['score']['shown'] is False, f'without the switch the box is gone, from the folder and from the parts: {new} {said[-800:]}')


def chained(root, **switches):
    """A stand-in for the private score module beside the run (test_score_door.module), and the request that asks for it: chain.json. -> what `go` needs"""
    import test_score_door as TD
    os.makedirs(root, exist_ok=True); json.dump({'look': False, 'score_chain': {'form': 'session', 'transport': 'sub'}, 'matches': [{'code': 'LOCAL', 'score': '', 'title_a': 'Team A', 'title_b': 'Team B', 'players': [{'id': f'p{k}', 'name': f'Player {k + 1}', 'team': k // 2} for k in range(4)]}]}, open(f'{root}/plain.json', 'w'))
    TD.module(f'{root}/module', count=counted(root), **switches); shutil.copy(f'{root}/plain.json', f'{root}/chain.json'); os.environ[TD.D.VARIABLE] = f'{root}/module'; return TD


def test_a_running_score():
    """"score_chain" in the request: the module works beside the steps, with half of the cores and without the ffmpeg of this program; its warm-up is in the plan, and its count in the box."""
    root = f"{engine()['d']}/chained"
    try:
        TD = chained(root, warm_up=[[0, 4]], nap={'phase1': 1, 'phase2': 2}); code, said, T, root = go('chained', '--request', f'{root}/chain.json', fast=False); M = f'{root}/vol/job/work/match'; W = f'{root}/vol/job/work/score'
    finally: os.environ.pop('KICKSMASH_SCORE_PAYLOAD', None)
    ok(code == 0, f'a run: {said[-3000:]}'); J = json.load(open(root + '/reel/reel.json')); C = TD.calls(W); K = {x['id']: x for x in T if x.get('step', '').startswith('score_')}
    ok(J['score']['tier'] == 'count' and J['score']['chain'] == {'requests': 3, 'dollars': {'list': 0.5}} and not [r for r in J['fallbacks'] if r['step'] == 'running score'] and json.load(open(f'{M}/score-sets.json'))['pairs'] == ['Team B', 'Team A'], f"the count of the module is in the box: {J['score']} {J['fallbacks']}")
    ok([p['serve_t'] for p in json.load(open(f'{M}/plan-points.json')).values()] != [] and json.load(open(f'{M}/film-plan.json'))['serves'] == [[9, 11.5], [15, 17.5]] and J['plan']['used'] == 'points', f"the rally in the warm-up of the module is not in the reel: {json.load(open(f'{M}/film-plan.json'))}")
    ok(list(K) == ['score_phase1', 'score_phase2', 'score_phase3', 'score_cost'] and all(x['ok'] for x in K.values()) and K['score_phase1']['start'] < one(T, 'court_exact')['end'] and K['score_phase1']['cores'] == max(1, CORES // 2), f'its phases are in the log, and they work beside the steps: {K}')
    ok({c['args'].get('--finder') for c in C} == {None, f'{M}/point-finder.json'} and {c['args'].get('--film') for c in C} == {None, os.path.realpath(engine()['film'])}, f"the file of this job's finder, and the film itself: {C}")
    ok(all(f'{root}/bin' not in c['path'] and c['ff'] is None for c in C), f'the module has the programs of who started the run, not those of its steps: {C}')
    ok({c['assets'] for c in C} == {engine()['assets']}, f'and the folder of --assets: {C}')
    ok(not [x for x in T if x.get('step') == 'court_exact' and x['cores'] > max(1, CORES - CORES // 2)], 'the steps leave the module its cores')


def test_a_running_score_that_stops():
    """A step that fails stops the module too; and a computer without the module says so before the run."""
    root = f"{engine()['d']}/unchained"
    try: TD = chained(root, phase1='slow'); code, said, T, root = go('unchained', '--request', f'{root}/chain.json', fast=False, brk='court')
    finally: os.environ.pop('KICKSMASH_SCORE_PAYLOAD', None)
    P = [c.get('child', c['pid']) for c in TD.calls(f'{root}/vol/job/work/score')]; ok(code == 1 and 'step court_exact failed' in said and P and not any(map(TD.alive, P)), f'nothing of the module goes on after the run: {P} {said[-600:]}')
    for by in ('anthropic', 'runner'):
        no = f"{engine()['d']}/unpaid-{by}"
        try: TD = chained(no); json.dump(dict(json.load(open(f'{root}/chain.json')), score_chain=dict(TD.ASK, transport=by)), open(f'{no}/chain.json', 'w')); code, said, T, paid = go(f'unpaid-{by}', '--request', f'{no}/chain.json', fast=False, brk='court')
        finally: os.environ.pop('KICKSMASH_SCORE_PAYLOAD', None)
        ok(code == 1 and '- the running score: ' + L.NEVER in said and f'"{by}"' in L.NEVER and TD.calls(f'{paid}/vol/job/work/score') == [], f'{by}, a transport that pays: this computer says that it does not, and asks nothing: {said[-900:]}')
    z = types.SimpleNamespace(request=f'{root}/chain.json', assets='/none', fast=True); req = {'crowd': True}; has = lambda: [x for x in L.not_here(z, req) if 'score module' in x]
    ok(len(has()) == 1, 'the list of what is not here names it'); os.environ['KICKSMASH_SCORE_PAYLOAD'] = f'{root}/module'
    try: ok(has() == [], 'and with its folder it does not')
    finally: del os.environ['KICKSMASH_SCORE_PAYLOAD']
    z.request = f'{root}/plain.json'; json.dump({'matches': []}, open(z.request, 'w')); ok(has() == [], 'nor when nobody asks for it')
    B = L.Budget(8, 12.0); B.lend(0.5); ok((B.cores, B.gb) == (4, 6.0), 'half goes to the module'); B.take(4, 1.0); w = L.Later(B.take, 1, 1.0); time.sleep(0.1); ok(w.out is None, 'and the steps wait for the rest')
    B.lend(0); w.t.join(3); ok(w.out and w.out[1] is None and B.used == 5, f'until it comes back: {w.out} {B.used}'); B = L.Budget(8, 9); B.take(1, 1); w = L.Later(B.take, 8, 1); time.sleep(0.05); B.lend(0.5); B.give(1, 1); w.t.join(5); ok(w.out and w.out[1] is None, 'a step that asked for all cores before goes alone, and does not wait for ever')
    B = L.Budget(1, 9); B.lend(1); ok(B.cores == 1, 'one core always stays')
    import score_door; B = L.Budget(8, 12.0); seen = []; real = score_door.run; run = types.SimpleNamespace(budget=B, guard=threading.Lock(), live=set(), busy=set(), times=f'{root}/lent.jsonl', id='t', start=None)
    limits = []; lent = []; lend = B.lend; B.lend = lambda share: lent.append((share, threading.current_thread() is threading.main_thread())) or lend(share)
    def answer(what, *a, cores, limit, **k): limits.append(limit); seen.append((what, cores, B.cores, B.gb)); return {'ok': what != 'phase2', 'why': 'x'}
    try: score_door.run = answer; [L.Beside(run, {}, w, '/v', '/d').get() for w in ('phase1', 'phase2', 'phase3')]
    finally: score_door.run = real
    ok(seen == [('phase1', 4, 4, 6.0), ('phase2', 4, 4, 6.0), ('phase3', 1, 8, 12.0)] and (B.cores, B.gb) == (8, 12.0), f'a phase that reads the film has half, and gives it back also when it fails: {seen} {B.cores}'); ok(limits == [6 * 3600, 6 * 3600, 1800], f'what needs no model has half an hour: {limits}')
    ok(lent == [(0.5, True), (0, False)] * 2, f'the cores are lent before the call comes back to the job, whose next step asks for its own at once: {lent}')
    # one call of it, with a run around it: a cancel, a program that dies, and the end of the run stop all that it started, also what has a session of its own
    r2 = f"{engine()['d']}/calls"; W = f'{r2}/work'; os.makedirs(W); shutil.copy(f'{root}/chain.json', f'{W}/request.json'); run = L.Run(r2, engine()['film'], 2, 4.0); env = dict(os.environ, KICKSMASH_SCORE_PAYLOAD=TD.module(f'{r2}/module', phase1='slow', phase2='dies')); os.environ['KICKSMASH_SCORE_PAYLOAD'] = f'{r2}/module'
    try:
        m = types.SimpleNamespace(); C = L.hook_score(run, m, env); b = m.score_phase1.spawn(engine()['film'], W, 'the claim of the job'); ok(TD.till(lambda: len(TD.started(W)) == 2), 'it works'); b.cancel(); r = b.get(); P = TD.started(W); ok(r['why'] == 'it was stopped' and r['cut'] and len(P) == 2 and TD.till(lambda: not any(map(TD.alive, P)), 3), f'a cancel stops it: {r} {P}'); ok(run.live == set() and run.busy == set() and C == [b], f'and the run knows that it is gone: {run.live} {run.busy}')
        r = m.score_phase2.spawn(engine()['film'], W, None).get(); P = TD.started(W)[2:]; ok(r['cut'] and 'exit code -9' in r['why'] and len(P) == 2 and TD.till(lambda: not any(map(TD.alive, P)), 3), f'a program that is killed from outside: {r} {P}')
        b = m.score_phase1.spawn(engine()['film'], W); ok(TD.till(lambda: len(TD.started(W)) == 6), 'it works'); run.fail('x', 'y'); r = b.get(); P = TD.started(W)[4:]; ok(r['ok'] is False and TD.till(lambda: not any(map(TD.alive, P)), 3), f'the end of the run: {r} {P}')
        n = len(TD.calls(W)); C = L.hook_score(run, m, env, True); ok([getattr(m, f'score_phase{k}').spawn('f', W, 'j').get(timeout=1) for k in (1, 2)] == [{'ok': False, 'why': L.NEVER}] * 2 and C == [] and len(TD.calls(W)) == n, 'this computer never pays')
    finally: del os.environ['KICKSMASH_SCORE_PAYLOAD']
    ok([L.pays({'score_chain': x}) for x in (TD.ASK, dict(TD.ASK, transport='runner'), {'form': 'plain', 'transport': 'sub'}, dict(TD.ASK, transport=['runner']), 'plain', None)] == [True, True, False, False, False, False], 'which request pays'); A = L.Alone(); ok(A.put('k', 1, skip_if_exists=True) and not A.put('k', 2, skip_if_exists=True) and A['k'] == 1 and A.put('k', 3) and A['k'] == 3, 'the claims of a run that is alone')


def test_a_running_score_that_is_deaf():
    """A module that does not listen to the signal: the run kills it, and what it started in a session of its own is found and stopped before the run ends."""
    root = f"{engine()['d']}/deaf"
    try: TD = chained(root, phase1='slow', deaf=True, nap={'sweep': 7}); code, said, T, root = go('deaf', '--request', f'{root}/chain.json', fast=False, brk='court')
    finally: os.environ.pop('KICKSMASH_SCORE_PAYLOAD', None)
    W = f'{root}/vol/job/work/score'; P = [c['pid'] for c in TD.calls(W) if c.get('begins')] + TD.started(W); ok(code == 1 and len(P) == 3 and not any(map(TD.alive, P)) and len(TD.sweeps(W)) == 1, f'nothing goes on: {P} {TD.sweeps(W)} {said[-600:]}')


def test_with_the_look():
    """A fast reel with the look: the openings wait for the track and a still, the ball and the tracks go ahead, and no part is drawn before the order of the rallies is known."""
    code, said, T, root = go('look', look=True); ok(code == 0, f'a run: {said[-3000:]}'); M = f'{root}/vol/job/work/match'; J = json.load(open(root + '/result.json'))['clock']
    P = json.load(open(M + '/points.json'))['points']; ok(J['look'] and sorted(p['round']['n'] for p in P) == [1, 2, 3] and P[-1]['round']['final'] and J['look']['track'] == 'kicksmash-music-bounce.mp3', f"the rounds and the track: {J['look']} {P}")
    ok(J['openings'] == {'1': {'wide': 'card', 'tall': 'card'}} and J['checks'] == {k: {'broken': 'pass'} for k in ('wide', 'tall')}, f"the card for a reel without faces, and the check of the end: {J['openings']} {J['checks']}")
    ok(all(one(T, f'opening-1-{k}')['start'] >= one(T, 'film_join')['end'] for k in ('wide', 'tall')) and all('mix' in t and 'music' not in t for _, t, _ in J['finish_parts']), 'the openings come after the clips, and the sound is the one of the look')
    end = [x for x in T if 'ended' in x][0]; ok(not any(end['drawn_ahead'].values()) and not any(x['id'].startswith('draw-') or x['step'] == 'clip_plan' for x in steps(T)) and len(steps(T, 'render_part')) == 10, f'each part is drawn once: {end}')
    ok(len(steps(T, 'ball')) == len(steps(T, 'follow')) == 3 and os.path.isdir(f'{root}/clips/02'), 'the ball and the tracks of each clip went ahead'); C = [f'{root}/clips/{n:02d}' for n in range(3)]
    ok(not any(os.path.exists(f'{c}/{x}') for c in C for x in ('piece.mp4', 'piece.txt')) and not any(os.listdir(f'{c}/match/kf') for c in C if os.path.isdir(f'{c}/match/kf')) and os.listdir(f'{M}/kf'), 'no 4K piece and no stills of a clip, which only a drawing ahead reads; the job has its stills')
    code, said, T2, _ = go('look', look=True); new = [x['id'] for x in steps(T2[len(T):]) if x['step'] != 'job']; ok(code == 0 and sorted(new) == ['finish_layout-tall', 'finish_layout-wide'], f'a second start makes only the last step again: {new} {said[-800:]}')
    ok(len(steps(T, 'opening_hits')) == 1 and one(T, 'opening_hits')['start'] >= max(x['end'] for x in steps(T, 'follow')) and J['opening_hits'] == ['versus-m1-wide.mp4 none', 'versus-m1-tall.mp4 none'], f"the shots of the opening come after the tracks: {J['opening_hits']}")
    f = f'{M}/versus-m1-tall.json'; D = json.load(open(f)); D.pop('shots'); json.dump(D, open(f, 'w')); code, said, T3, _ = go('look', look=True); new = [x['id'] for x in steps(T3[len(T2):]) if x['step'] != 'job']; ok(code == 0 and 'opening_hits' in new and 'shots' in json.load(open(f)), f'an opening that is new gets its shots: {new}')
    D = json.load(open(f)); D.pop('shots'); D['kind'] = 'card'; json.dump(D, open(f, 'w')); code, said, T4, _ = go('look', look=True); new = [x['id'] for x in steps(T4[len(T3):]) if x['step'] != 'job']; ok(code == 0 and 'opening_hits' not in new and 'shots' not in json.load(open(f)), f'the card with the names has no shots, and does not ask for them again: {new}')


def test_ways_out():
    """The program that draws the opening is broken. It runs in a process of its own, so here too the job goes on without an opening: the list and the last lines say it, and "strict" stops the run."""
    code, said, T, root = go('ways', brk='draw', look=True); ok(code == 0, f'a run: {said[-3000:]}'); J = json.load(open(root + '/reel/reel.json'))['fallbacks']
    ok({x['step'] for x in J} == {'opening'} and [x['used'] for x in J] == ['card without names', 'no opening, in both layouts'] * 2 and 'broken on purpose' in J[0]['why'], f'the list: {J}')
    end = said.rstrip().splitlines()[-1 - len(J):]; ok(end[0] == f'ways out: {len(J)}' and all(l.startswith('- opening: ') for l in end[1:]), f'the last lines of the run: {end}')
    json.dump({'strict': True, 'matches': [{'code': 'LOCAL', 'score': '', 'title_a': 'Team A', 'title_b': 'Team B', 'players': [{'id': f'p{k}', 'name': f'Player {k + 1}', 'team': k // 2} for k in range(4)]}]}, open(f'{root}/strict.json', 'w'))
    code, said, _, _ = go('ways', '--request', f'{root}/strict.json', brk='draw', look=True); ok(code != 0 and 'strict: the step "opening" failed: match 1' in said and 'no reel' in said, f'strict: {said[-1500:]}')
    code, said, _, _ = go('ways', '--request', f'{root}/strict.json', look=True); ok(code == 0 and json.load(open(root + '/result.json'))['fallbacks'] == [], f'the program works again: the opening is drawn, and nothing stops: {said[-1500:]}')



def test_stopped_at_the_ball():
    """The finder has written its points and hangs at the ball: it is stopped after POINT_BALL_LIMIT, the reel is made of the points without joins, and reel.json and the last lines say it."""
    was = os.environ.get('POINT_BALL_LIMIT'); os.environ['POINT_BALL_LIMIT'] = '2'
    try: code, said, T, root = go('at-the-ball', brk='ball')
    finally: os.environ.pop('POINT_BALL_LIMIT') if was is None else os.environ.update(POINT_BALL_LIMIT=was)
    ok(code == 0, f'a run: {said[-3000:]}'); J = json.load(open(root + '/reel/reel.json')); ok(J['plan'] == {'asked': 'points', 'used': 'points', 'ball': {'limit': 4, 'joined': 0, 'stopped': 'no end after 2 s'}}, f"the points are used: {J['plan']}")
    ok([w['step'] for w in J['fallbacks']] == ['ball in the pauses'] and 'ways out: 1' in said and steps(T, 'film_sound') == [] and len(steps(T, 'film_stretch')) == 3, f"three clips of the finder, and the way out is in the list: {J['fallbacks']}")


def test_normal_mode():
    """Without --fast the names step runs, and each clip is worked on by the job's own steps: nothing is made twice. The clips come from a request file, which also asks who is who.
    One core, and a clean file that counts as 4K (WIDE): each drawing is under the lock command."""
    d = engine()['d']; json.dump({'matches': [{'code': 'X', 'score': '6-4', 'players': [{'id': k, 'name': k, 'team': t} for k, t in zip('abcd', (1, 1, 2, 2))]}], 'stretches': [[2, 7], [8, 12.5]], 'ask_names': True}, open(f'{d}/request.json', 'w'))
    code, said, T, root = go('normal', '--request', f'{d}/request.json', fast=False, plan=False, cores=1, prog='local_wide.py', brk='card'); ok(code == 0, f'a normal run: {said[-3000:]}')
    ok('Not on this computer' in said and [x for x in T if 'started' in x][0]['not_here'], 'the run says what this computer has not'); J = json.load(open(root + '/reel/reel.json')); ok('plan' not in J and J['matches'][0]['code'] == 'X', f'{J}')
    ok(J['names']['shown'] is False and J['names']['why'].startswith('match 1: 0 of 4 names are sure') and J['portraits'] == {'shown': False, 'why': 'nobody proved the portraits in the clips: FileNotFoundError'} and [x['used'] for x in J['fallbacks']] == ['the plain card, without the players'], f'no name is sure and nobody proved a portrait: the list says both, and the way out says the same: {J}')
    R = json.load(open(root + '/result.json')); ok({k: R[k] for k in ('names', 'portraits', 'fallbacks')} == {k: J[k] for k in ('names', 'portraits', 'fallbacks')}, f'the answer of the job says the same: {R}')
    ok(len(steps(T, 'players')) == 1 and steps(T, 'film_points') == [] and one(T, 'openings')['start'] >= one(T, 'players')['end'], 'the people and the openings, as in the job')
    ok(steps(T, 'clip_ready') == [] and not os.path.exists(f'{root}/clips') and 'who is who' in said, f'no picture and no file of a clip is made a second time: {[x["id"] for x in steps(T)]}')
    ok(all(one(T, f'{k}-{n}')['start'] >= one(T, 'players')['end'] for n in range(2) for k in ('ball', 'follow')), 'the ball and the tracks are the steps of the job')
    D = sorted((x for x in T if x.get('reads') in ('the film', 'the clean file') and 'part' in x), key=lambda x: x['start']); R = [x for x in D if x.get('of', '').startswith('render_part')]
    ok(len(R) == 4 and all(x['reads'] == 'the clean file' and x['lock_wait_s'] >= 0.04 for x in R) and all(a['end'] <= b['start'] for a, b in zip(D, D[1:])) and not os.path.exists(root + '/drew.jsonl.twice') and not os.path.exists(root + '/held'), f'one 4K read at a time, the drawings too: {D}')
    ok([json.loads(l)[:2] for l in open(root + '/drew.jsonl.env')] == [['1', '1']] * 2 and [x for x in T if 'ended' in x][0]['most_cores'] == 1, 'one core is one thread, also for the commands between the steps')
    F = [json.loads(l)['f'] for l in open(root + '/vol/job/work/match/dets.jsonl')]; ok(len(F) > 10 and F == sorted(set(F)), f'the detectors beside each other: each picture once, in order: {len(F)}')
    ok(steps(T, 'clip_plan') == [] and len(steps(T, 'ball')) == len(steps(T, 'follow')) == 2 and len(steps(T, 'render_part')) == 4 and all(not v for v in [x for x in T if 'ended' in x][0]['drawn_ahead'].values()), f"each once, and no part ahead (the made-up ball holds no rally, so there are only the opening and the end card, wide and tall): {[(x['step'], x['clip']) for x in steps(T)]} {T[-1]}")
    code, said, T2, _ = go('normal', '--request', f'{d}/request.json', fast=False, plan=False, cores=1, prog='local_wide.py', brk='card'); J2 = json.load(open(root + '/reel/reel.json')); new = [x['id'] for x in steps(T2[len(T):]) if x['step'] != 'job']
    ok(code == 0 and 'openings' not in new and not any('earlier_run' in J[k] for k in ('names', 'portraits')) and [(J2[k]['shown'], J2[k].get('earlier_run')) for k in ('names', 'portraits')] == [(False, True)] * 2, f'planted: a second start has the opening of the first one in its reel: reel.json says that it is of an earlier run: {new} {J2} {said[-600:]}')


def test_failures():
    """A step that fails stops the run, with its name; the next start goes on from there."""
    for k in [f'draw-{n}-{x}' for n in range(3) for x in ('wide', 'tall')]: os.makedirs(f"{engine()['d']}/broken/box/{k}/tmp"); open(f"{engine()['d']}/broken/box/{k}/tmp/left", 'w').close()      # as a stopped start leaves it; which drawing comes first is not promised
    code, said, T, root = go('broken', brk='render.py')
    ok(code == 1 and 'failed: render.py failed' not in said and 'step draw-' in said and 'broken on purpose' in said and f'{root}/logs/draw-' in said and 'goes on from here' in said, f'the error names the step, the reason and the log: {said[-1500:]}')
    ok(steps(T, 'finish_layout') == [] and not os.path.exists(root + '/reel') and not os.path.exists(root + '/result.json'), 'nothing after it, and no reel')
    bad = next(x for x in steps(T) if not x['ok']); ok(all(x['start'] <= bad['end'] for x in steps(T)), f'no step starts after the failure: {bad}')
    ok(bad['id'].startswith('draw-') and os.path.isdir(f"{root}/box/{bad['id']}/tmp") and not os.path.exists(f"{root}/box/{bad['id']}/tmp/left"), f'a step begins with an empty /tmp: {bad}')
    ok('no reel' in said and [x for x in T if 'ended' in x][0]['ok'] is False, 'the log says that the run failed')
    done = {x['id'] for x in steps(T) if x['ok'] and x['step'] != 'job'}; ok('film_stretch-1' in done, f'the clips were cut: {done}'); os.remove(f'{root}/vol/job/work/parts/a-01.wav')      # a file that a step made is gone: that step runs again
    if os.path.exists(f'{root}/vol/job/work/clean4k.mp4'): os.remove(f'{root}/vol/job/work/clean4k.mp4')      # as if it stopped before the join: a fast cut is joined before the failure comes
    code, said, T2, _ = go('broken', wrap=False); again = {x['id'] for x in steps(T2[len(T):]) if x['step'] != 'job'}
    ok(not issubclass(L.StepFailed, Exception), 'no "except Exception" of the job answers a broken step with its second way')
    ok(code == 0 and 'film_stretch-1' in again and 'film_stretch-2' not in again - ({'film_stretch-2'} - done) and os.path.exists(root + '/reel/tall.mp4') and {'court_exact', 'film_points', 'film_stretch-0'} <= done and not (done & again & {'court_exact', 'film_points', 'film_stretch-0', 'follow-0', 'ball-0'}), f'the second start goes on: {again & done} {said[-800:]}')
    ok([x for x in T2[len(T):] if x.get('reads') == 'the film' and 'part' in x] and not any(x.get('reads') == 'the clean file' for x in T2), 'without a lock command the film still has the lock of the run, and a drawing has none')


def test_full_disk():
    """Less free disk than --disk: the run stops, with the reason."""
    code, said, T, root = go('disk', '--disk', '1000000'); ok(code == 1 and 'step disk failed' in said and 'GB free' in said and not os.path.exists(root + '/reel') and steps(T, 'film_points') == [], said[-900:])


def test_threads_of_a_step():
    """local_site/sitecustomize.py: every Python of a step has few threads, and an ffmpeg with its whole path is the runner's."""
    d = tempfile.mkdtemp(); os.makedirs(f'{d}/bin'); open(f'{d}/bin/ffmpeg', 'w').write('#!/bin/sh\necho ours\n'); os.chmod(f'{d}/bin/ffmpeg', 0o755)
    open(f'{d}/onnxruntime.py', 'w').write('class SessionOptions: intra_op_num_threads = 0; inter_op_num_threads = 0\nclass InferenceSession:\n    def __init__(self, path_or_bytes, sess_options=None, providers=None, provider_options=None, **k):\n'
        '        if provider_options is not None and len(provider_options) != len(providers): raise ValueError("options")\n        self.o, self.p, self.po, self.k = sess_options, providers, provider_options, k\nreal = InferenceSession\n')
    open(f'{d}/torch.py', 'w').write('n = [16, 16]\ndef get_num_threads(): return n[0]\ndef set_num_threads(x): n[0] = x\ndef set_num_interop_threads(x): n[1] = x\n')
    code = ('import cv2, json, subprocess, onnxruntime as o, torch, concurrent.futures as cf\nbig = o.SessionOptions(); big.intra_op_num_threads = 16; two = ["CoreMLExecutionProvider", "CPUExecutionProvider"]\n'
            'S = [o.InferenceSession("m"), o.InferenceSession("m", big), o.InferenceSession(path_or_bytes="m", sess_options=big, providers=["X"]), o.InferenceSession("m", None, two), o.InferenceSession("m", providers=two, provider_options=[{"a": 1}, {"b": 2}], disabled_optimizers=["z"]), o.InferenceSession("m", None, ["X", ("CPUExecutionProvider", {"c": 3})])]\n'
            'assert o.InferenceSession is o.real and all(isinstance(s, o.InferenceSession) for s in S) and isinstance(cf.ThreadPoolExecutor(), cf.thread.ThreadPoolExecutor) and [s.po for s in S] == [None, None, None, None, [{"b": 2}], [{"c": 3}]] and S[4].k == {"disabled_optimizers": ["z"]}, [s.po for s in S]\n'
            'print(json.dumps([cv2.getNumThreads(), cf.ThreadPoolExecutor(64)._max_workers, cf.ThreadPoolExecutor()._max_workers, [s.o.intra_op_num_threads for s in S], [s.o.inter_op_num_threads for s in S], sum((s.p for s in S), []), torch.n, subprocess.run(["/x/ffmpeg", "-version"], capture_output=True, text=True).stdout.strip()]))')
    run = lambda code=code, **e: subprocess.run([sys.executable, '-c', code], env=dict(os.environ, PYTHONPATH=f'{HERE}/local_site:{d}', **e), capture_output=True, text=True)
    r = run(REEL_THREADS='3', REEL_BIN=f'{d}/bin'); ok(r.returncode == 0 and json.loads(r.stdout) == [1, 3, 3, [3] * 6, [1] * 6, ['CPUExecutionProvider'] * 6, [3, 1], 'ours'], r.stdout + r.stderr[-900:])
    open(f'{d}/run_det.py', 'w').write('import onnxruntime as o; print(o.InferenceSession("m").o.intra_op_num_threads)'); det = lambda **e: subprocess.run([sys.executable, f'{d}/run_det.py'], env=dict(os.environ, PYTHONPATH=f'{HERE}/local_site:{d}', REEL_BIN=f'{d}/bin', **e), capture_output=True, text=True).stdout.strip()
    ok([det(REEL_THREADS='8', PEOPLE_PROCS='4'), det(REEL_THREADS='3', PEOPLE_PROCS='3'), det(REEL_THREADS='10')] == ['2', '1', '2'], 'the detectors beside each other share the threads of the step')
    r = run('import cv2, concurrent.futures as cf; print(cv2.getNumThreads() == 1 != __import__("os").cpu_count(), cf.ThreadPoolExecutor(64)._max_workers)'); ok(r.stdout.split() == ['False', '64'], f'without the runner nothing changes: {r.stdout}{r.stderr[-300:]}'); shutil.rmtree(d)


def test_people_in_the_budget():
    """The step "people and names" starts several detectors beside each other: four on Modal, as many as there are cores here, and together they have the threads of the step."""
    import types
    d = tempfile.mkdtemp(); mods = dict(sys.modules); keep = os.environ.pop('PEOPLE_PROCS', None); rows = {}
    try:
        for how in (None, '4', '3', '1', '0'):
            if how: os.environ['PEOPLE_PROCS'] = how
            m = L.job_module(f'{d}/{how}', 'players', L.Direct); W = f'{d}/{how}/w'; M = W + '/match'; os.makedirs(M + '/kf'); cut = []
            for i in range(10): open(f'{M}/kf/{i:06d}.jpg', 'w').close()
            def det(cmd, **k): cut.append(sorted(os.listdir(cmd[3]))); open(cmd[4], 'w').write(''.join(json.dumps({'f': f, 'd': []}) + '\n' for f in cut[-1])); return types.SimpleNamespace(wait=lambda: 0)
            m.subprocess = types.SimpleNamespace(Popen=det, DEVNULL=None); m.sh = lambda cmd, env=None, check=True: (1.0, ''); m.home = lambda W: {}; json.dump({}, open(f'{M}/who.json', 'w'))
            m.players.f(W, {}, ''); rows[how] = open(f'{M}/dets.jsonl').read(); ok(len(cut) == max(1, int(how or 4)) and max(map(len, cut)) - min(map(len, cut)) <= 1, f'{how}: the pictures are shared out: {cut}')
    finally:
        os.environ.pop('PEOPLE_PROCS', None); keep and os.environ.update(PEOPLE_PROCS=keep); shutil.rmtree(d)
        for k in ('modal', 'film_clips'): sys.modules.pop(k, None); k in mods and sys.modules.__setitem__(k, mods[k])
    ok(len(set(rows.values())) == 1 and [json.loads(l)['f'] for l in rows[None].splitlines()] == [f'{i:06d}.jpg' for i in range(10)], f'the same list whatever the number: {rows}')
    R = L.Run(tempfile.mkdtemp(), __file__, 8, 6.0); T = [(int(R.step_env('players', n)['PEOPLE_PROCS']), int(R.step_env('players', n)['REEL_THREADS'])) for n in range(1, 17)]
    ok(all(1 <= p <= 4 and p * max(1, t // p) <= n for n, (p, t) in enumerate(T, 1)) and T[7] == (4, 8), f'never more than the cores: {T}'); shutil.rmtree(R.root)


def test_one_read_at_a_time():
    """Three reads that ask for the film together, with no lock command: the runner's own lock lets one through at a time."""
    d = tempfile.mkdtemp(); read = f'mkdir {d}/reads || echo two > {d}/twice; sleep 0.4; rmdir {d}/reads'
    env = {**{k: v for k, v in os.environ.items() if not k.startswith('REEL_')}, 'REEL_LOCK': f'{d}/film.lock', 'REEL_TIMES': f'{d}/times.jsonl', 'REEL_STEP': 'x'}
    P = [subprocess.Popen([sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', '/bin/sh', '-c', read], env=env) for _ in range(3)]; codes = [p.wait() for p in P]
    T = sorted(L.lines_of(f'{d}/times.jsonl'), key=lambda x: x['start']); ok(codes == [0, 0, 0] and not os.path.exists(f'{d}/twice') and len(T) == 3 and all(a['end'] <= b['start'] for a, b in zip(T, T[1:])), f'one read at a time: {codes} {T}')
    bare = subprocess.run([sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', 'sh', '-c', f'echo bare > {d}/bare'], env=env, capture_output=True, text=True)      # portrait_search.py asks for "ffmpeg" so: on the job machine a name alone is enough
    ok(bare.returncode == 0 and os.path.exists(f'{d}/bare') and len(L.lines_of(f'{d}/times.jsonl')) == 4, f'a command given by its name alone runs under the lock: {bare.returncode} {bare.stderr[-300:]}')
    # the whole way of a read of portrait_search.py: the lock, then "ffmpeg" by its name, which is the run's own script, which gives the real ffmpeg the threads of the step
    os.makedirs(f'{d}/bin'); os.makedirs(f'{d}/ff'); tool = f'exec {sys.executable} -ES {HERE}/local_reel.py --tool'
    for f, text in ((f'{d}/bin/ffmpeg', f'{tool} ffmpeg "$@"'), (f'{d}/bin/film-lock', f'{tool} lock "$@"'), (f'{d}/ff/ffmpeg', f'echo "$@" > {d}/asked')): open(f, 'w').write(f'#!/bin/sh\n{text}\n'); os.chmod(f, 0o755)
    env2 = dict(env, PATH=f"{d}/bin:{os.environ['PATH']}", REEL_FF=f'{d}/ff', REEL_READ='2'); two = subprocess.run([f'{d}/bin/film-lock', 'ffmpeg', '-v', 'error', '-threads', '8', '-i', 'film', '-'], env=env2, capture_output=True, text=True)
    asked = open(f'{d}/asked').read().split() if os.path.exists(f'{d}/asked') else None; ok(two.returncode == 0 and asked == ['-filter_threads', '2', '-filter_complex_threads', '2', '-v', 'error', '-threads', '2', '-i', 'film', '-'], f'behind the lock, "ffmpeg" by its name is the real one with the threads of the step: {two.returncode} {asked} {two.stderr[-300:]}')
    again = subprocess.run([f'{d}/bin/film-lock', 'sh', '-c', f'echo in > {d}/in'], env=dict(env2, REEL_HELD='1'), capture_output=True, text=True); ok(again.returncode == 0 and os.path.exists(f'{d}/in'), f'a lock asked under the lock runs the name alone too: {again.returncode} {again.stderr[-300:]}')
    none = subprocess.run([f'{d}/bin/film-lock', 'ffmpeg', '-v', 'error'], env=dict(env2, REEL_FF=''), capture_output=True, text=True); ok(none.returncode != 0 and 'FileNotFoundError' in none.stderr and none.stderr.count('Traceback') == 1, f'planted: no folder of the real ffmpeg: one error, the script does not find itself again: {none.returncode} {none.stderr[-300:]}'); shutil.rmtree(d)


def test_one_run_in_a_folder():
    """Two runs never share a work folder, and a folder belongs to one film."""
    import fcntl
    root = f"{engine()['d']}/one"; os.makedirs(root); held = open(f'{root}/run.lock', 'w'); fcntl.flock(held, fcntl.LOCK_EX)
    code, said, T, _ = go('one'); ok(code == 1 and f'a run works in {root} now' in said and T == [], said[-600:]); held.close()
    json.dump({'film': '/another.mov', 'bytes': 1, 'changed': 1, 'width': 1280}, open(f'{root}/film.json', 'w'))
    code, said, T, _ = go('one'); ok(code == 1 and 'is the work folder of another film or width' in said and T == [], said[-600:])


def test_stopped():
    """A run that is stopped by a signal: the step that ran has its line too, with what it waited for the film, and none of its processes stays.
    The court runs in a thread, the finder and the cut in the main thread of the runner, where the signal comes."""
    E = engine(); open(f"{E['d']}/slow.sh", 'w').write('#!/bin/sh\nsleep 1\nexec "$@"\n'); os.chmod(f"{E['d']}/slow.sh", 0o755)
    def stop(name):
        root = f"{E['d']}/stopped-{name}"; os.makedirs(root)
        p = subprocess.Popen([sys.executable, f"{E['e']}/local_reel.py", E['film'], '--out', root, '--assets', E['assets'], '--cores', str(HALF), '--width', '1280', '--disk', '1', '--plan', 'points', '--fast', '--wrap', f"{E['d']}/slow.sh"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        a = time.time()
        while not any(x.get('of') == name and x.get('reads') for x in L.lines_of(f'{root}/times.jsonl')) and time.time() - a < 120: time.sleep(0.02)
        a = time.time(); p.terminate(); said = p.communicate(timeout=60)[0]; took[name] = time.time() - a, p.returncode, said, L.lines_of(f'{root}/times.jsonl'), root
    took = {}; names = ('court_exact', 'film_stretch-0'); th = [threading.Thread(target=stop, args=(n,)) for n in names]; [t.start() for t in th]; [t.join() for t in th]
    for n in names:
        s, code, said, T, root = took[n]; c = [x for x in steps(T) if x['id'] == n]; end = [x for x in T if 'ended' in x][0]
        ok(len(c) == 1 and c[0]['ok'] is False and c[0]['lock_wait_s'] >= 0.9 and end['lock_wait_s'] >= 0.9, f'the stopped step is in the log: {c} {end} {said[-500:]}')
        ok(code == 1 and 'stopped by a signal' in said and end['ok'] is False and s < 12, f'the run ends soon: {s:.1f} s {said[-500:]}')
        ok(subprocess.run(['pgrep', '-f', f'{root}/answers'], capture_output=True).stdout == b'', 'no step stays')


def test_failures_with_a_second_way():
    """The job has a second way for a court or a finder that breaks. Here a step that breaks stops the run."""
    got = {}
    def run(b): got[b] = go('broken-' + b.split('.')[0], brk=b, cores=HALF)
    th = [threading.Thread(target=run, args=(b,)) for b in ('court', 'point_finder.py')]; [t.start() for t in th]; [t.join() for t in th]
    for b, name in (('court', 'court_exact'), ('point_finder.py', 'film_points')):
        code, said, T, root = got[b]; ok(code == 1 and f'step {name} failed' in said and 'broken on purpose' in said and steps(T, 'film_stretch') == [] and steps(T, 'film_sound') == [], f'{name}: {said[-900:]}')


LOCK = '#!/bin/bash\nL=%s\nwhile ! mkdir "$L" 2>/dev/null; do sleep 0.1; done\ntrap \'rm -rf "$L"\' EXIT\n"$@"\n'      # a lock command that gives its lock back at its own end, and not when a signal ends it


def test_nothing_stays():
    """After a failure or a signal no process of the run lives: one that starts at that moment, one that takes no signal, one that waits for a lock. The lock is free."""
    d = os.path.realpath(tempfile.mkdtemp()); alive = lambda p: p.poll() is None; slow = [sys.executable, '-c', 'import time; time.sleep(60)']
    R = L.Run(f'{d}/a', __file__, 2, 4); R.fail('a', 'first'); late = subprocess.Popen(slow, start_new_session=True); R.live.add(late); R.fail('late', 'second'); late.wait(5)
    ok(late.returncode is not None and 'step a failed: first' in str(R.failed), 'a process that joined after the failure is stopped too, and the first error stays')
    try: R.start('b', ['/usr/bin/touch', f'{d}/began']); ok(False, 'it started')
    except L.StepFailed: ok(not os.path.exists(f'{d}/began'), 'nothing starts after the failure')
    # what a step started itself is stopped with it at once, not only when `settle` kills
    R = L.Run(f'{d}/e', __file__, 2, 4); p = R.start('s', ['/bin/sh', '-c', f'sleep 60 & echo up > "{d}/child"; wait'])
    while not os.path.exists(f'{d}/child'): time.sleep(0.02)
    group = lambda: subprocess.run(['pgrep', '-g', str(p.pid)], capture_output=True, text=True).stdout.split(); ok(len(group()) == 2, f'the step and its command: {group()}'); R.fail('x', 'y'); p.wait(5); end = time.time() + 3
    while group() and time.time() < end: time.sleep(0.05)
    ok(group() == [], f'the command of a step stops with it: {group()}')
    # many starts, and the failure among them
    R = L.Run(f'{d}/b', __file__, 2, 4); P = []; go_ = threading.Barrier(9)
    def starts():
        go_.wait()
        try:
            for _ in range(20): P.append(R.start('s', ['/bin/sleep', '60']))
        except L.StepFailed: pass
    th = [threading.Thread(target=starts) for _ in range(8)]; [t.start() for t in th]; go_.wait(); time.sleep(0.05); R.busy.clear(); R.fail('x', 'y'); [t.join() for t in th]; R.busy.clear(); [p.wait(5) for p in P]; ok(P and not any(map(alive, P)), f'{len(P)} started, none stays')
    # one that takes no signal, inside a lock command
    open(f'{d}/lock.sh', 'w').write(LOCK % f'{d}/held'); os.chmod(f'{d}/lock.sh', 0o755); deaf = [sys.executable, '-c', f'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); open("{d}/up", "w").close(); time.sleep(60)']
    R = L.Run(f'{d}/c', __file__, 2, 4, wrap=f'{d}/lock.sh'); p = R.start('deaf', [sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', *deaf], env=dict(R.env, REEL_STEP='deaf')); th = L.Later(R.wait, p, 'job', 'deaf')
    while not os.path.exists(f'{d}/up'): time.sleep(0.02)
    ok(os.path.exists(f'{d}/held'), 'it has the lock'); a = time.time(); R.fail('x', 'y'); R.busy.clear(); R.settle(0.5); th.t.join(5); left = subprocess.run(['pgrep', '-g', str(p.pid)], capture_output=True, text=True).stdout
    ok(left == '' and not os.path.exists(f'{d}/held') and time.time() - a < 8, f'killed after the wait, and the lock is free: {left} {time.time() - a:.1f} s'); T = L.lines_of(R.times); ok(len(T) == 1 and T[0]['of'] == 'deaf', f'its line is whole: {T}')
    # the same with a command below it: when that is killed first, the deaf one has not asked for its end, so `ps` shows it still
    deaf2 = [sys.executable, '-c', f'import signal, subprocess, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); subprocess.Popen([{sys.executable!r}, "-c", "import signal, subprocess, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); subprocess.Popen([\\"/bin/sleep\\", \\"60\\"]); open(\\"{d}/up2\\", \\"w\\").close(); time.sleep(60)"]); time.sleep(60)']
    R = L.Run(f'{d}/f', __file__, 2, 4, wrap=f'{d}/lock.sh'); p = R.start('deaf', [sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', *deaf2], env=dict(R.env, REEL_STEP='deaf')); th = L.Later(R.wait, p, 'job', 'deaf')
    while not os.path.exists(f'{d}/up2'): time.sleep(0.02)
    R.fail('x', 'y'); R.busy.clear(); R.settle(0.5); th.t.join(5); left = subprocess.run(['pgrep', '-g', str(p.pid)], capture_output=True, text=True).stdout; free = not os.path.exists(f'{d}/held'); shutil.rmtree(f'{d}/held', ignore_errors=True); ok(left == '' and free, f'three layers, killed from the inside, and the lock is free: {left} {free}')
    # a lock command that has the lock and is slow to start what it holds it for
    open(f'{d}/slow.sh', 'w').write((LOCK % f'{d}/held').replace('"$@"', 'sleep 1\n"$@"')); os.chmod(f'{d}/slow.sh', 0o755); R = L.Run(f'{d}/g', __file__, 2, 4, wrap=f'{d}/slow.sh'); p = R.start('slow', [sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', *slow], env=dict(R.env, REEL_STEP='slow'))
    while not os.path.exists(f'{d}/held'): time.sleep(0.01)
    os.killpg(p.pid, signal.SIGTERM); p.wait(9); free = not os.path.exists(f'{d}/held'); shutil.rmtree(f'{d}/held', ignore_errors=True); ok(free, 'it gives its lock back: it is not killed between the two')
    # a signal to the one with the lock, and to the one that waits for it
    env = {**R.env, 'REEL_STEP': 'x', 'REEL_WRAP': f'{d}/lock.sh'}; tool = lambda lock: subprocess.Popen([sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', *slow], env=dict(env, REEL_LOCK=lock), start_new_session=True)
    one_ = tool(f'{d}/1.lock')
    while not os.path.exists(f'{d}/held') or not [f for f in os.listdir(d) if f == f'1.lock.{one_.pid}']: time.sleep(0.02)
    two = tool(f'{d}/2.lock'); time.sleep(0.6); ok([f for f in os.listdir(d) if f.endswith('.asked')] == [f'2.lock.{two.pid}.asked'], 'who waits is written down')
    a = time.time(); os.killpg(two.pid, signal.SIGTERM); two.wait(9); ok(alive(one_) and os.path.exists(f'{d}/held') and time.time() - a < 8, 'the one that waits goes, and the lock of the other stays')
    os.kill(one_.pid, signal.SIGTERM); one_.wait(5); ok(not os.path.exists(f'{d}/held') and one_.returncode == 143, f'a signal to the tool alone ends its command and frees the lock: {one_.returncode}'); time.sleep(0.2)
    one_ = tool(f'{d}/1.lock')
    while not [f for f in os.listdir(d) if f == f'1.lock.{one_.pid}']: time.sleep(0.02)
    os.killpg(one_.pid, signal.SIGTERM); one_.wait(5); ok(not os.path.exists(f'{d}/held'), 'and a signal to the whole group too'); shutil.rmtree(d)


def test_limits_of_time():
    """A step that hangs is told and stopped; its wait for the lock is no work. The wait for free memory ends when the run fails."""
    d = tempfile.mkdtemp(); keep = dict(L.LONGEST); R = L.Run(f'{d}/a', __file__, 2, 4); L.LONGEST['job'] = 0.4
    try:
        open(f"{R.env['REEL_LOCK']}.{os.getpid()}.asked", 'w').write('job'); ok(R.command(['/bin/sleep', '1.2'])[0] >= 1.2 and not R.failed, 'it waits for the lock: no work'); os.remove(f"{R.env['REEL_LOCK']}.{os.getpid()}.asked")
        f = R.env['REEL_LOCK']; me = os.getpid(); other = subprocess.Popen(['/bin/sleep', '60']); say = lambda path, t: open(path, 'w').write(t); seen_ = []
        for a_, h in ((None, None), ('job', None), ('job', 'job'), ('job', 'openings 2'), ('x', 'job')):      # who asks, who has it
            for path, t in ((f'{f}.{me}.asked', a_), (f'{f}.{other.pid}', h and f'1.5 77 {h}')): os.path.exists(path) and os.remove(path); t and say(path, t)
            seen_.append(R.waits('job'))
        say(f'{f}.{me}.asked', 'job'); say(f'{f}.{other.pid}', '1.5 77 job'); other.kill(); other.wait(); seen_.append(R.waits('job')); os.remove(f'{f}.{me}.asked'); os.remove(f'{f}.{other.pid}')
        ok(seen_ == [False, True, False, True, False, True], f'it waits when it asks and has not the lock itself; what a dead process left says nothing: {seen_}')
        # two reads of one step: one has the lock and hangs, the other asks for it
        tool = [sys.executable, '-ES', f'{HERE}/local_reel.py', '--tool', 'lock', '/bin/sleep', '8']; R2 = L.Run(f'{d}/two', __file__, 2, 4); a = time.time()
        try: R2.command([sys.executable, '-c', f'import subprocess; [p.wait() for p in [subprocess.Popen({tool!r}) for _ in range(2)]]'], env=R2.step_env('job', 2)); ok(False, 'it ended')
        except L.StepFailed as e: ok('hangs' in str(e) and time.time() - a < 5, f'the one that has the lock works, whoever waits: {time.time() - a:.1f} s {e}')
        R2.settle()
        # the openings with four sure names have an hour, and without names (portrait.py wrote portraits-sure.json) three
        hour, L.HOUR = L.HOUR, 0.4; L.LONGEST['openings'] = 3.6; L.LONGEST['job'] = 0.4; f = f'{d}/three/vol/job/work/match'; os.makedirs(f); worked = []
        try:
            for bare in (False, True):
                R3 = L.Run(f'{d}/three', __file__, 2, 4); open(f'{f}/portraits-sure.json', 'w').close() if bare else None; p = R3.start('openings', ['/bin/sleep', '9']); a = time.time(); R3.wait(p, 'openings', 'openings'); worked.append(time.time() - a); ok('hangs' in str(R3.failed), 'it is stopped'); R3.settle()
        finally: L.HOUR = hour
        ok(worked[0] < 3.4 < 3.6 < worked[1] and L.LONGEST['openings'] == 3.6, f'planted: openings that hang: with names they are stopped after the hour, without names after their own limit: {worked}')
        a = time.time()
        try: R.command(['/bin/sleep', '60']); ok(False, 'it hangs')
        except L.StepFailed as e: ok('step sleep' in str(e) and 'hangs' in str(e) and time.time() - a < 5, f'{e}')
    finally: L.LONGEST.clear(); L.LONGEST.update(keep)
    ok(L.LONGEST['film_points'] >= 10 * 516 + int(L.Run(f'{d}/e', __file__, 2, 4).step_env('film_points', 2)['POINT_BALL_LIMIT']) and L.LONGEST['players'] >= 10 * 440 and L.LONGEST['follow'] >= 10 * 330 and L.LONGEST['court_exact'] >= 10 * 347 and L.HOUR >= 10 * 75, 'wide enough for a slow computer')
    said = iter(['System-wide memory free percentage: 20%', 'System-wide memory free percentage: 60%']); slept = []; real = L.time.sleep, subprocess.run, shutil.which
    try:
        shutil.which = lambda x: x; subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout=next(said)); L.time.sleep = slept.append; L.ready_to_start(40, 3); ok(slept == [15], f'20% free: it waits once, 60%: it goes: {slept}')
        subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout='x: 20%'); L.time.sleep = real[0]; R.halt.set(); a = time.time(); L.ready_to_start(40, 3, R.halt); ok(time.time() - a < 1, 'a run that failed does not wait for memory')
    finally: L.time.sleep, subprocess.run, shutil.which = real
    shutil.rmtree(d)


def test_commands_of_the_job():
    """What the job runs itself is inside the budget, answers as `sh` of the job does, and stops the run when it fails."""
    d = tempfile.mkdtemp(); R = L.Run(f'{d}/a', __file__, 2, 4); R.budget.take(2, 1.0); w = L.Later(R.command, ['/bin/sh', '-c', 'echo out; echo err >&2']); time.sleep(0.3)
    ok(w.out is None and L.Later(R.command, ['/bin/cp', '/dev/null', f'{d}/x']).get()[1] == '', 'it waits for its cores, and a copy does not'); R.budget.give(2, 1.0); s, said = w.get(); ok(said == 'out\nerr\n' and R.budget.used == 0 and s < 5, said)
    ok(R.command(['/bin/sh', '-c', 'echo bad; exit 3'], check=False)[1] == 'bad\n' and not R.failed, 'a failure that the job looks at itself')
    ok(R.command(['/bin/sh', '-c', 'printf "WAY OUT {}"; echo err >&2'])[1] == 'WAY OUT {}\nerr\n', 'the errors begin on a line of their own, as in `both` of the job')
    try: R.command(['/bin/sh', '-c', 'echo bad; exit 3']); ok(False, 'no error')
    except L.StepFailed as e: ok('step sh' in str(e) and 'bad' in str(e) and R.failed, str(e))
    shutil.rmtree(d)


def test_stopped_before_the_clips():
    """A run that stops before its first step ends with its message, whatever stopped it."""
    E = engine(); was = dict(os.environ); real = L.job_module, [signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)], sys.stderr, sys.stdout
    try:
        for n, how in enumerate((lambda *a: os.kill(os.getpid(), signal.SIGTERM) or time.sleep(5), lambda *a: 1 / 0)):
            sys.stderr, sys.stdout = open(f"{E['d']}/err{n}", 'w'), open(os.devnull, 'w'); L.job_module = how
            try: code = L.main([E['film'], '--out', f"{E['d']}/early{n}", '--assets', E['assets'], '--disk', '1', '--cores', '1'])
            finally: sys.stderr.close(); sys.stdout.close(); sys.stderr, sys.stdout = real[2:]
            said = open(f"{E['d']}/err{n}").read(); ok(code == 1 and ('stopped by a signal' if not n else 'ZeroDivisionError') in said and 'Unbound' not in said, said)
    finally: L.job_module = real[0]; [signal.signal(s, h) for s, h in zip((signal.SIGTERM, signal.SIGINT), real[1])]; os.environ.clear(); os.environ.update(was)


def test_drawn_again():
    """A part drawn ahead is not taken when its plan, its tracks or its ball are not those of the job."""
    d = tempfile.mkdtemp(); V, W = f'{d}/v/match', f'{d}/w/match'
    for r in (V, W): [os.makedirs(f'{r}/{k}') for k in ('tracks', 'ball', 'reel')]; open(f'{r}/tracks/c4.json', 'w').write('{}'); open(f'{r}/ball/c4.npz', 'w').write('b'); json.dump({'t0': 1, 'track': f'{r}/tracks/c4.json'}, open(f'{r}/reel/03-point2.json', 'w'))
    m = types.SimpleNamespace(film_start=lambda M: '17:00', score_sets=lambda W: f'{W}/match/sets.json' if os.path.exists(f'{W}/match/sets.json') else '-')
    for r in (V, W): json.dump({'points': [{'id': 'c0'}, {'id': 'c1'}, {'id': 'c4'}]}, open(f'{r}/points.json', 'w')); json.dump({'stretches': [[k, k + 1] for k in range(5)]}, open(f'{r}/stretches.json', 'w')); json.dump({'clips': [[k * 9, k * 9 + 1] for k in range(5)]}, open(f'{r}/../film.json', 'w'))
    job = (f'{d}/w', f'{W}/reel/03-point2.json', False, 1.5); view = [f'{d}/v', f'{V}/reel/03-point2.json', False, 1.5]
    A = L.Ahead(None, m, {}); A.draw[4, False] = L.Later(lambda: (view, ['x', 9.0])); A.draw[1, False] = L.Later(lambda: 1 / 0)
    ok(A.part(job) == (f'{V}/reel/03-point2.mp4', ['x', 9.0]), 'the same plan, the same tracks: taken')
    ok(A.part((job[0], job[1], True, 1.5)) is None and A.part((job[0], f'{W}/reel/00-versus.json', False, 1.5)) is None, 'no such part ahead')
    c = L.corner_of(m, job[1]); ok(c == ['17:00', 4, [4, 5], [36, 37], None, None], f'the corner of a part: when its clip was: {c}'); json.dump({'clips': [{'grade': 'own', 'soft': k} for k in range(5)]}, open(f'{W}/../look.json', 'w')); ok(L.corner_of(m, job[1])[-1] == {'grade': 'own', 'soft': 4} and A.part(job) is None, 'the clip has its own colours in the job, and none in the part: drawn again'); os.remove(f'{W}/../look.json'); open(f'{W}/sets.json', 'w').write('{"s": 1}'); ok(A.part(job) is None, 'a score in the corner of the job, and none in the part: drawn again')
    parts = [f'{W}/reel/{q}.json' for q in ('03-point2', '04-replay2', '05-react2', '00-versus')]; c = lambda: [L.corner_of(m, q)[4] for q in parts]; keep = lambda text: open(f'{W}/film-plan.json', 'w').write(text); old = c()
    plan = {'stretches': [[k * 9, k * 9 + 1] for k in range(5)], 'serves': [[k * 9 + .5, k * 9 + 1] for k in range(5)], 'found': [k * 9 + .25 for k in range(5)]}; keep(json.dumps(plan)); new = c()
    ok(all(len(q) == 2 for q in old) and new == [[*q, plan['found']] for q in old], f'the row of the score is found by the start that was found first, and a replay shows the score of its point: other starts draw the corner of each part again: {new}')
    keep(json.dumps({**plan, 'found': [None, *plan['found'][1:]]})); ok(all(x != y for x, y in zip(c(), new)), 'a start that is not known any more, too')
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        for text in (json.dumps({'plan': 'longest'}), '{', '[1]', 'null', '{"found": 5}', json.dumps({**plan, 'found': plan['found'][:4]}), json.dumps({**plan, 'stretches': [[k, k + 1] for k in range(5)]})): keep(text); ok(c() == old, f'a plan with no such starts, or one that the score box does not use: as before: {text[:40]}')
    ok(said.getvalue() == '', 'and nothing is said for each part'); keep(json.dumps(plan)); os.remove(f'{W}/sets.json'); ok(c() == [None] * 4, 'no score, no starts'); os.remove(f'{W}/film-plan.json')
    for f, t in ((f'{W}/stretches.json', json.dumps({'stretches': [[k, k + 2] for k in range(5)]})), (f'{W}/../film.json', json.dumps({'clips': [[k * 8, k * 8 + 1] for k in range(5)]})), (f'{W}/tracks/c4.json', '{"a": 1}'), (f'{W}/ball/c4.npz', 'c'), (f'{W}/reel/03-point2.json', json.dumps({'t0': 2, 'track': f'{W}/tracks/c4.json'}))):
        old = open(f).read(); open(f, 'w').write(t); ok(A.part(job) is None, f'{f} is not the same: drawn again'); open(f, 'w').write(old)
    ok(A.part(job), 'and taken again'); shutil.rmtree(d)
    three = threading.Barrier(3, timeout=20); ok(L.Stand(None, None, lambda j: (three.wait(), j)[1]).map([1, 2, 3]) == [1, 2, 3], 'the jobs of a map run beside each other, and their answers keep the order')
    ok(not L.same_plan('{"track": "/a/match/tracks/c1.json"}', '{"track": "/b/match/tracks/c2.json"}') and L.same_plan('{"track": "/a/match/tracks/c1.json"}', '{"track": "/b/x/match/tracks/c1.json"}'), 'another clip is another plan')


def test_colours_ahead():
    """The colours of a clip are measured on all clips together: a clip of an HDR film is not drawn ahead, and the folder of the first clips gets no look.json."""
    import film_clips
    m = types.SimpleNamespace(look_on=lambda req: False); report = {'status': 'ok', 'court': {'accuracy': 'exact'}}; ahead = lambda trc: L.draws_ahead(m, {'plan': 'points'}, report, {'plan': 'points'}, {'trc': trc})
    ok(ahead('bt709') and ahead('') and not any(ahead(t) for t in film_clips.TONE) and film_clips.TONE, 'a film whose phone made the colours is drawn ahead, an HDR film is not')
    seen, real = [], film_clips.join; film_clips.join = lambda *a, **k: seen.append(k) or {'film': []}
    q = types.SimpleNamespace(write_json=lambda x, f: json.dump(x, open(f, 'w')), look_on=lambda req: True); d = tempfile.mkdtemp()
    try: r = L.clip_ready(q, 0, [['v', 0, 1, 2, {'trc': 'arib-std-b67'}, d]], [{'frames': 1}], None, {}, {}, f'{d}/v')
    finally: film_clips.join = real; shutil.rmtree(d)
    ok(r == {'tracks': False, 'draw': False} and seen == [{'stills': False, 'look': False}], f'the folder of a clip measures no colours: {r} {seen}')


def test_not_the_cloud():
    """The job in a run on this computer knows that it is not on Modal, though each folder of the images is there: it takes the ffmpeg of this computer."""
    m = L.job_module(tempfile.mkdtemp(), 'x', L.Direct); ok(m.on_cloud() is False and m.pinned_ffmpeg() is None, 'a run on this computer is no run of the cloud')


def test_no_slow_parts_ahead():
    """With "clean_half" the job takes the replays out of its plan; the plan of a clip that is drawn ahead loses them too, before its parts are made."""
    d = tempfile.mkdtemp(); M = f'{d}/match'; os.makedirs(M); p = {'id': 'c0', 'serve_t': 2, 'dead_t': 9, 'replay': {'t0': 5}}; write = lambda x, f: json.dump(x, open(f, 'w'))
    for x, f in (({'points': [p]}, 'points'), ({}, 'request'), ({'serves': [[2, 9]]}, 'film-plan'), ({'fps': 30000 / 1001, 'half': True}, 'stretches')): write(x, f'{M}/{f}.json')
    m = L.job_module(d, 'x', L.Direct); m.plan_env = lambda V: {}; m.points_of = m.refined = lambda *a: None; m.write_json = write; m.parts_of = lambda V, s, e: [('w', '01-point0.json', json.load(open(f'{M}/points.json'))['points'])]
    ok('replay' not in L.clip_plan(m, 0, True, 2, d)[0][2][0], 'no replay in a part drawn ahead of a clean file of half the pictures'); write({'fps': 60000 / 1001}, f'{M}/stretches.json'); write({'points': [p]}, f'{M}/points.json')
    ok('replay' in L.clip_plan(m, 0, True, 2, d)[0][2][0], 'and with all the pictures it stays'); shutil.rmtree(d)
    for k in ('modal', 'film_clips'): sys.modules.pop(k, None)


def test_titles_ahead():
    """The plan of one clip has the title that the job gives it when it looks at the whole reel: the honest rules, and one marathon, the longest rally."""
    d = tempfile.mkdtemp(); V = f'{d}/v'; M = f'{V}/match'; os.makedirs(M); m = L.job_module(d, 't', L.Direct); W = lambda doc, f: json.dump(doc, open(f, 'w'))
    long = [(20.0, 9, 'Long rally'), (15.0, 6, ''), (30.0, 20, 'Long rally'), (24.0, 20, 'Long rally'), (40.0, 25, 'Long rally')]; at = [60.0 * k for k in range(5)]      # seconds, hits, the title of fast_points.py
    S = [[a, a + 50] for a in at]; W({'plan': 'points', 'serves': [[a + 2, a + 2 + x[0]] for a, x in zip(at, long)]}, f'{M}/film-plan.json'); W({'matches': [{'code': 'X'}]}, f'{M}/request.json')
    def points(n): return {'outro': 1, 'points': [{'id': f'c{k}', 'match': 1, 'title': t, 'start_t': at[k], 'serve_t': at[k] + 2, 'last_t': at[k] + 1 + s, 'dead_t': at[k] + 2 + s, 'end': at[k] + 5 + s, 'hits': [at[k] + 2 + s * h / hits for h in range(hits)]} for k, (s, hits, t) in enumerate(long[:n + 1])]}
    whole = points(4); W({'stretches': S}, f'{M}/stretches.json'); W({'clips': S}, f'{V}/film.json'); m.refined(whole, V, M, {'matches': [{'code': 'X'}]}); want = [p['title'] for p in whole['points']]
    ok(want == ['', '', 'Long rally', 'Long rally', 'Marathon rally'], f'the titles of the job: {want}'); got = []
    for n in range(5):
        W({'stretches': S[:n + 1]}, f'{M}/stretches.json'); W({'clips': S[:n + 1]}, f'{V}/film.json'); m.plan_env = lambda V: {}; m.points_of = lambda V, env: W(points(n), f'{M}/points.json'); m.parts_of = lambda V, scale, env: [(V, f'{V}/match/reel/00-point0.json', False, scale), (V, 'match/reel/01-outro.json', False, scale)]
        ok(L.clip_plan(m, n, n == 4, 2, V) == [[V, f'{V}/match/reel/00-point0.json', False, 2]], 'the parts of the clip, not the end card'); P = json.load(open(f'{M}/points.json')); got += [p['title'] for p in P['points']]; ok(('outro' in P) == (n == 4), 'the end of the reel goes with its last clip')
    ok(got == want, f'made ahead: {got}, the job: {want}'); shutil.rmtree(d)


def test_budget():
    B = L.Budget(4, 6.0); most = []; now = [0, 0.0]; lock = threading.Lock()
    def work(c, gb, turn):
        B.take(c, gb, turn)
        with lock: now[0] += c; now[1] += gb; most.append(tuple(now))
        time.sleep(0.02)
        with lock: now[0] -= c; now[1] -= gb
        B.give(c, gb)
    th = [threading.Thread(target=work, args=x) for x in [(1, 1.5, 3)] * 9 + [(2, 0.7, 5)] * 6 + [(4, 2.0, 1)] * 2 + [(3, 2.5, 0)] * 2]; [t.start() for t in th]; [t.join() for t in th]
    ok(max(c for c, _ in most) <= 4 and max(g for _, g in most) <= 6.0 + 1e-9 and max(c for c, _ in most) == 4 and len(most) == 19 and B.used == 0 and abs(B.used_gb) < 1e-9, f'the cores and the memory hold, and are used: {most}')
    B = L.Budget(2, 1.0); L.Later(B.take, 1, 9.0).t.join(5); ok(B.used == 1, 'a step that needs more than all the memory goes alone'); w = L.Later(B.take, 1, 0.1); time.sleep(0.05); ok(w.out is None, 'and nothing beside it'); B.give(1, 9.0); w.get(); ok(B.used == 1, 'after it the next one'); B.give(1, 0.1)
    B = L.Budget(1, 9); B.take(1, 1); got = []; a, b = [threading.Thread(target=lambda k=k: (B.take(1, 1, k), got.append(k), B.give(1, 1))) for k in (5, 1)]
    a.start(); time.sleep(0.05); b.start(); time.sleep(0.05); B.give(1, 1); a.join(); b.join(); ok(got == [1, 5], f'the place in the queue decides, not who came first: {got}')
    B = L.Budget(1, 9); B.take(1, 1); w = L.Later(B.take, 1, 1); time.sleep(0.05); B.end(L.StepFailed('x')); w.t.join(2); ok(isinstance(w.out[1], L.StepFailed), 'a run that stops wakes the steps that wait')
    B = L.Budget(4, 9); B.PATIENCE = 0.3; B.take(1, 1); order = []
    def job(k, c, turn): B.take(c, 1, turn); order.append(k); time.sleep(0.15); B.give(c, 1)
    th = [threading.Thread(target=job, args=('big', 4, 0))]; th[0].start(); time.sleep(0.05)
    for i in range(12): th.append(threading.Thread(target=job, args=(i, 1, 4))); th[-1].start(); time.sleep(0.06)
    B.give(1, 1); [t.join() for t in th]; ok(0 < order.index('big') < 8 and len(order) == 13 and B.asked == {} and L.Budget.PATIENCE >= 60, f'small ones pass a big one for a time, and then it is the next: {order}')
    ok(L.cost('render_part', 8, 3840)[1] >= 2.7 and L.cost('openings', 8)[1] >= 7.6 and L.cost('opening_hits', 8)[:2] == (2, 2.6) and L.cost('opening', 8)[1] >= 1.4 and L.cost('finish_layout', 8)[1] >= 2.1, 'and so do a drawing from 3840, the cut of the portraits, the card and the sound of the look')
    ok(L.cost('render_part', 8)[:2] == (2, 1.6) and L.cost('render_part', 1)[0] == 1, 'a drawing counts for what it was measured to use')
    ok([L.cost(k, 8, w)[1] for k in ('render_part', 'finish_layout', 'film_stretch', 'follow') for w in (2880, 3840)] == [1.6, 2.8, 2.3, 4.1, 2.5, 4.4, 0.7, 0.7], 'a wider clean file needs more memory, and only where it is read')
    for n in range(1, 17):
        F = {k: int(v) for k, v in L.finder_env(n).items()}; ok(set(F) == {'POINT_PROCS', 'POINT_THREADS', 'POINT_READ_THREADS', 'POINT_TIMES_PROCS'} and min(F.values()) >= 1 and F['POINT_TIMES_PROCS'] <= n and F['POINT_PROCS'] * F['POINT_THREADS'] + F['POINT_READ_THREADS'] == max(2, n), f'the finder stays inside {n} cores: {F}')
    ok([L.finder_env(n)['POINT_PROCS'] for n in (1, 3, 5, 6, 8, 10, 16)] == ['1', '1', '1', '2', '3', '3', '3'], 'several processes find the bodies where there are cores for them')
    for n in (1, 2, 3, 8, 10, 16):
        C = {k: L.cost(k, n) for k in ('court_exact', 'film_points', 'film_stretch', 'follow', 'ball', 'render_part', 'finish_layout', 'opening', 'film_join', 'anything')}; ok(all(1 <= c[0] <= n and c[1] > 0 and c[3] for c in C.values()) and C['film_points'][1] >= 4.2 + int(L.finder_env(n)['POINT_TIMES_PROCS']) + .8, f'{n} cores, and the finder has a GB for each rally that it reads at once: {C}')
        ok(2 * C['finish_layout'][0] <= max(2, n) and (n < 6 or C['film_stretch'][0] <= n - 2) and C['film_stretch'][0] == min(4, n), f'{n} cores: both layouts fit beside each other, and from 6 cores a clip has room beside the cut: {C}')


def test_together():
    """The groups of the gate: never more cores than TEST_CORES together, and nothing stays when they are stopped. With a copy of this file in which each test only says that it runs."""
    d = os.path.realpath(tempfile.mkdtemp()); s = open(__file__).read(); at = s.rindex("\nif __name__ ==") + 1; says = f"""
def says():
    p = subprocess.Popen(['/bin/sleep', os.environ['NAP']], start_new_session=True)
    with open({d + '/log'!r}, 'a') as f: f.write(f'1 {{CORES}} {{p.pid}}\\n')
    p.wait()
    with open({d + '/log'!r}, 'a') as f: f.write(f'-1 {{CORES}} {{p.pid}}\\n')
for k in [k for k in globals() if k.startswith('test_')]: globals()[k] = says
HERE = {HERE!r}
"""
    open(f'{d}/copy.py', 'w').write(s[:at] + says + s[at:]); log = lambda: [[int(x) for x in l.split()] for l in open(f'{d}/log')] if os.path.exists(f'{d}/log') else []; most = []
    start = lambda cores, nap: subprocess.Popen([sys.executable, f'{d}/copy.py', '--together'], stdout=subprocess.PIPE, text=True, env=dict(os.environ, TEST_CORES=str(cores), NAP=str(nap), PYTHONPATH=HERE))
    for cores in (1, 2, 4, 6):
        if os.path.exists(f'{d}/log'): os.remove(f'{d}/log')
        p = start(cores, 0.1); said = p.communicate()[0]; now = top = 0
        for up, c, _ in log(): now += up * c; top = max(top, now)
        most.append(top); ok(p.returncode == 0 and 'checks of the runner' in said, f'{cores} cores: {said[-500:]}')
    ok(most == [1, 2, 3, 6], f'with 1, 2, 4 and 6 cores the groups use {most} at once')
    for sig in (signal.SIGTERM, signal.SIGINT):
        os.remove(f'{d}/log'); p = start(6, 60); end = time.time() + 20
        while len(log()) < 3 and time.time() < end: time.sleep(0.05)
        all_ = kin([p.pid]); ok(len(log()) == 3 and len(all_) >= 7, f'three groups, each with a command: {log()} {all_}'); p.send_signal(sig); end = time.time() + 30
        while p.poll() is None and time.time() < end: time.sleep(0.05)
        left = {k: v for k, v in kin(all_).items() if all_.get(k) == v}; [os.kill(k, signal.SIGKILL) for k in left]; p.communicate(); ok(p.returncode != 0 and left == {}, f'stopped by {sig.name}: nothing stays: {left}')
    shutil.rmtree(d)


def test_small_things():
    env = {'REEL_READ': '3', 'REEL_X264': '4', 'REEL_FF': '/ff'}
    ok(L.tool_args('ffmpeg', ['-threads', '0', '-i', 'a', '-c:v', 'libx264', 'o'], env) == ['/ff/ffmpeg', '-filter_threads', '3', '-filter_complex_threads', '3', '-threads', '3', '-i', 'a', '-c:v', 'libx264', '-threads', '4', 'o'], f"every core is not every core here: {L.tool_args('ffmpeg', ['-threads', '0', '-i', 'a', '-c:v', 'libx264', 'o'], env)}")
    chip = L.tool_args('ffmpeg', ['-hwaccel', 'videotoolbox', '-i', 'a', '-c:v', 'h264_videotoolbox', 'o'], {**env, 'REEL_THREADS': '7'}); ok(chip[1:7] == ['-filter_threads', '7', '-filter_complex_threads', '7', '-threads', '7'] and chip.count('-threads') == 1, f'a cut by the video chip has all threads of its step: {chip}')
    ok(L.tool_args('ffmpeg', ['-i', 'a', 'o'], env)[5:] == ['-threads', '3', '-i', 'a', 'o'] and L.tool_args('ffmpeg', ['-threads', '2', '-i', 'a', 'o'], env)[5:] == ['-threads', '2', '-i', 'a', 'o'] and L.tool_args('ffprobe', ['x'], env) == ['/ff/ffprobe', '-threads', '3', 'x'], 'a call with its own number keeps it, and ffprobe has the threads of its step')
    own = L.tool_args('ffmpeg', ['-y', '-threads', '2', '-i', 'a', '-threads', '0', 'o'], env); ok(own == ['/ff/ffmpeg', '-filter_threads', '2', '-filter_complex_threads', '2', '-y', '-threads', '2', '-i', 'a', '-threads', '3', 'o'], f'its filters have no more threads than it names: {own}')
    ok(L.tool_args('ffmpeg', ['-filter_threads', '9', '-threads', '9', '-i', 'a', '-threads', '9', 'o'], env) == ['/ff/ffmpeg', '-filter_threads', '3', '-filter_complex_threads', '3', '-filter_threads', '3', '-threads', '3', '-i', 'a', '-threads', '3', 'o'], 'and no number is above what the step has')
    R = L.Run(tempfile.mkdtemp(), __file__, 8, 6.0, wrap='x', width=3840); E = R.step_env('film_points', 8); ok([E[k] for k in ('POINT_PROCS', 'POINT_THREADS', 'POINT_READ_THREADS', 'REEL_READ', 'REEL_THREADS', 'OMP_NUM_THREADS', 'POINT_TIMES_PROCS')] == ['3', '2', '2', '2', '2', '2', '4'] and [L.finder_env(n)['POINT_TIMES_PROCS'] for n in (1, 3, 4, 12)] == ['1', '3', '4', '4'], f'the point finder: 3 times 2, and 2 for the read, of 8; and 4 rallies at once: {E}')
    ok(R.wide and R.env['REEL_CLEAN'] == '1' and [L.Run(R.root, __file__, 8, 6.0, wrap=w, width=x).env['REEL_CLEAN'] for w, x in (('', 3840), ('x', 2880), ('x', 3840))] == ['', '', '1'], 'a wide clean file is a 4K read when there is a lock command')
    ok([L.reads_clean(*x) for x in (('ffmpeg', ['-ss', '1', '-i', '/w/clean4k.mp4', 'o']), ('ffmpeg', ['-i', '/w/piece.mp4', 'o']), ('ffprobe', ['-v', 'error', '/w/parts/v4k-03.mp4']), ('ffmpeg', ['-i', '/w/proxy.mp4', '/w/clean4k.mp4']), ('ffmpeg', ['-i', '/w/film.mov', '/w/v4k-01.mp4']), ('ffmpeg', ['-ss', '4.6', '-i', '/w/match/versus-m1-wide.mp4', '-frames:v', '1', 'v.jpg']), ('ffprobe', ['/w/match/versus-m1-wide.mp4']), ('ffmpeg', ['-i', '/w/wide.mp4', 'v.jpg']))] == [True, True, True, False, False, True, False, False], 'what reads the clean file or an opening, and what only writes it')
    W = tempfile.mkdtemp(); os.makedirs(f'{W}/match'); got = []
    for size in ('1920x1080', '1080x1920', '2160x3840'): f = f'{W}/match/versus-m1-wide.mp4'; subprocess.run([f'{L.find_ffmpeg()}/ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=s={size}:d=0.1:r=10', '-c:v', 'libx264', '-preset', 'ultrafast', '-threads', '1', f], check=True); got.append(L.reads_clean('ffmpeg', ['-i', f, 'v.jpg']))
    ok(got == [False, False, True], f'an opening of 1080p, as the card of the look, waits for no lock: {got}'); job = [W, False, 'none', False, 2]; got = [L.works_in_4k('finish_layout', [job])]
    for q in ({'master4k': True}, {}): json.dump(q, open(f'{W}/match/request.json', 'w')); got.append(L.works_in_4k('finish_layout', [job]))
    said = {}; was = os.environ.get('REEL_FF'); os.environ['REEL_FF'] = W      # the size as each ffprobe writes it: an older one puts a comma behind it when the file has side data
    try:
        for text in ('1920,1080', '1920,1080,', '3840,2160', '3840,2160,', ''): open(f'{W}/ffprobe', 'w').write(f'#!/bin/sh\necho "{text}"\n'); os.chmod(f'{W}/ffprobe', 0o755); said[text] = L.is_wide('a.mp4')
    finally: os.environ.pop('REEL_FF') if was is None else os.environ.update(REEL_FF=was)
    ok(list(said.values()) == [False, False, True, True, True], f'a comma behind the size changes nothing: {said}')
    json.dump({'master4k': True}, open(f'{W}/match/request.json', 'w')); got += [L.works_in_4k('finish_layout', [job[:4] + [1]]), L.works_in_4k('render_part', [[]]), L.works_in_4k('follow', [[]])]; shutil.rmtree(W); ok(got == [False, True, False, False, True, False], f'a finish with the 4K master is 4K work from start to end: {got}')
    ok(int(R.step_env('openings', 2)['REEL_SEARCH_LIMIT']) < L.LONGEST['openings'], 'the search for the portraits without names ends itself before the run would stop it'); ok([R.step_env(k, 2).get('MallocLargeCache') for k in ('openings', 'opening-1-wide', 'follow-1')] == ['0', '0', None], 'the cut of a portrait gives its memory back'); shutil.rmtree(R.root)
    d = os.path.realpath(tempfile.mkdtemp()); open(f'{d}/f.mov', 'w').close(); os.symlink(f'{d}/f.mov', f'{d}/l.mov')
    ok(L.reads_film(['-i', f'{d}/l.mov'], f'{d}/f.mov') and not L.reads_film(['-i', f'{d}/other.mov'], f'{d}/f.mov') and not L.reads_film(['f.mov'], f'{d}/f.mov'), 'the film is known by where it is, not by its name')
    s = L.here("a = '/work'; b = f'/work/x'; c = '/tmp/y'; d = '/vol/z'; e = '/root/hl/rf-core.js'; f = '/root/hl'", '/V', '/H', '/T'); x = {}; exec(s, x)
    ok((x['a'], x['b'], x['c'], x['d'], x['f']) == ('/H', '/H/x', '/T/y', '/V/z', HERE) and os.path.isfile(x['e']), f'the fixed folders of the job: {s}')
    left = [w for w in ('/vol', '/root/hl', "'/work", '"/tmp', "'/tmp") if w in L.here(open(f'{HERE}/modal/fastreel.py').read(), 'V', 'H', 'T') + L.here(open(f'{HERE}/film_clips.py').read(), 'V', 'H', 'T')]; ok(left == [], f'no fixed folder of Modal is left in the source: {left}')
    k = L.key_of(['a', [1, 2.0]]); open(f'{d}/x', 'w').write('1'); k1 = L.key_of(['a'], [f'{d}/x']); open(f'{d}/x', 'w').write('2'); ok(k == L.key_of(['a', [1, 2.0]]) != L.key_of(['a', [1, 2.1]]) and k1 != L.key_of(['a'], [f'{d}/x']) and L.key_of(['a'], (), ['17:00']) != L.key_of(['a'], (), ['18:00']) != L.key_of(['a']) and L.key_of(['a'], [f'{d}/none']), 'an answer belongs to its arguments and to the files it reads')
    os.utime(f'{d}/x', (1, 1)); L.clone(f'{d}/x', f'{d}/n/y'); ok(open(f'{d}/n/y').read() == '2' and time.time() - os.path.getmtime(f'{d}/n/y') < 60 and os.listdir(f'{d}/n') == ['y'], 'a copy has a new time: the job skips a file that is newer than what it is made from')
    T = [L.now(1000005 + x) for x in (0.0, 0.9994, 0.9996, 1.0, 1.25)]; ok(T == sorted(T) and [t[-4:] for t in T] == ['.000', '.999', '.999', '.000', '.250'] and T[2][:-4] == T[0][:-4] != T[3][:-4], f'a time never goes back: {T}')
    line = lambda i, a, s, **k: dict({'step': i, 'id': i, 'start': f'2026-01-01T00:00:{a}.000', 'end': '2026-01-01T00:01:00.000', 'seconds': s, 'cores': 2, 'cores_used': 1.5, 'gb': 0.4, 'reads': 'x'}, **k)
    t = L.table([line('b', '20', 40.0, lock_wait_s=30.0), line('a', '10', 50.0), {'part': 'x'}, line('c', '30', 0, kept=True)]).split('\n')
    ok(len(t) == 4 and [r.split()[0] for r in t] == ['step', 'a', 'b', 'c'] and t[2].split()[3:6] == ['40', '30', '10'] and 'kept' in t[3], f'the table: {t}')
    a = types_of(['f.mov', '--out', f'{d}/o', '--assets', d]); os.makedirs(f'{d}/models'); b = types_of([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d]); os.makedirs(f'{d}/fonts'); open(f'{d}/kicksmash-music-x.mp3', 'w').close(); ok(b != 0 and types_of([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d]) == 0, 'the fonts are looked for too')
    ok(a != 0 and types_of([f'{d}/f.mov', '--out', f'{d}/o', '--assets', f'{d}/n']) != 0 and types_of([f'{d}/f.mov', '--out', f'{d}/o o', '--assets', d]) != 0 and types_of([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d, '--cores', '0']) != 0, 'a wrong call is refused')
    z = L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d]); r = L.request_of(z, d); ok(z.width == 3840 and not z.fast and 'reel' not in r and r['whole'] and (z.cores, z.memory) == L.of_this_computer(), f'without options: everything that the job makes, from the clean file of the job: {z} {r}')
    real = os.cpu_count, os.sysconf; got = []
    for n, gb in ((16, 48), (8, 16), (1, 2)): os.cpu_count, os.sysconf = lambda: n, lambda k: 4096 if k == 'SC_PAGE_SIZE' else gb * 2 ** 18; got.append(L.of_this_computer())
    os.cpu_count, os.sysconf = real; ok(got == [(12, 24.0), (6, 8.0), (1, 2.0)], f'three quarters of the cores and half of the memory: {got}')
    said = lambda z, m=False: [x.split(' (')[0].split(':')[0] for x in L.not_here(z, L.request_of(z, d), lambda name: m)]; ok(said(z) == ['the man/woman model of who.py', 'the known faces of players'], f'what this computer has not: {said(z)}')
    os.makedirs(f'{d}/gallery'); open(f'{d}/gallery/faces.json', 'w').close(); json.dump({'matches': [], 'crowd': False}, open(f'{d}/r.json', 'w')); z = L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d, '--request', f'{d}/r.json']); ok(said(z, True) == ['the man/woman model of who.py'] and 'CLIP' not in L.model_env(z), f'the package without the weights is no model: {said(z, True)}')
    os.makedirs(f'{d}/{L.CLIP}'); ok(said(z, True) == [] and L.model_env(z) == {'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1', 'CLIP': f'{d}/{L.CLIP}'}, f'what is there or was not asked is not in the list: {said(z, True)}')
    json.dump({'matches': [], 'crowd': False, 'ask_names': True}, open(f'{d}/r.json', 'w')); ok('ask_names' not in L.request_of(z, d) and 'the question to the players who is who' in said(z, True), 'nobody answers here who is who: the reel is made, and the run says it')
    for how, want in ((True, ['the paid reader of the serve']), ('true', []), (False, [])): json.dump({'matches': [], 'crowd': False, 'read_serves': how}, open(f'{d}/r.json', 'w')); ok(said(z, True) == want and L.request_of(z, d)['read_serves'] == how, f'the paid reader is missing here only when the request asks for it: {how} {said(z, True)}')
    m = types.SimpleNamespace(**{k: (lambda *a: 1 / 0) for k in ('court_exact', 'film_points', 'film_stretch', 'follow', 'ball', 'render_part', 'opening_hits', 'read_serve')}, sh=None, is_fast=lambda r: False); [setattr(getattr(m, k), '__name__', k) for k in ('read_serve',)]
    m.court_exact = L.Stand(None, m.court_exact); ran = []; L.hook(types.SimpleNamespace(command=None, step=lambda *a, **k: ran.append((a, k))), m, types.SimpleNamespace(follow={}, ball={})); got = dict(m.read_serve.map([['c0', 'x', 0, 1, 1]])); ok(got['c0']['result'] is None and got['c0']['cost'] == 0.0, f'and nobody is asked here, also when the request wants the reader: {got}')
    m.film_points.spawn('film.mov', {}, '/M', 1766999999.5).get(); ok(ran == [(('film_points', ['film.mov', {}, '/M']), {'keep': ([], ['/M/point-finder.json'])})], f'the time when the job stops to wait is another one in each start: with it a kept answer of the finder would never be found again: {ran}')
    other = f'{d}/other'; [os.makedirs(f'{other}/{x}') for x in ('models', 'fonts')]; z2 = L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', other]); link = lambda x: os.path.realpath(f'{d}/o/vol/{x}'); os.makedirs(f'{d}/o/vol')
    L.store(z, f'{d}/o'); L.store(z, f'{d}/o'); a = [link(x) for x in ('gallery', 'assets/models', 'assets/kicksmash-music-x.mp3')]; L.store(z2, f'{d}/o'); ok(a == [f'{d}/gallery', f'{d}/models', f'{d}/kicksmash-music-x.mp3'] and link('assets/models') == f'{other}/models' and not os.path.lexists(f'{d}/o/vol/gallery') and not os.path.lexists(f'{d}/o/vol/assets/kicksmash-music-x.mp3'), f'the links are of the assets of this start: {a}')
    r = L.request_of(L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d, '--fast', '--plan', 'points']), d); ok(r['reel'] == 'fast' and r['plan'] == 'points', 'a fast reel only when it is asked')
    os.makedirs(f'{d}/cheers'); open(f'{d}/cheers/a.mp3', 'w').close(); got = []
    for how in ({}, {'crowd': False, 'music': 'dnb'}, {'crowd': True}): json.dump({'matches': [], **how}, open(f'{d}/r.json', 'w')); r2 = L.request_of(L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d, '--request', f'{d}/r.json']), d); got.append((r2['crowd'], r2.get('music')))
    shutil.rmtree(f'{d}/cheers'); ok(r['crowd'] is False and got == [(False, None), (False, 'dnb'), (True, None)], f'no cheers when nobody asks; a wish goes on to the job, which leaves them out and says so, as on Modal: {got}')
    wish = lambda how, there: (json.dump({'matches': [], **how}, open(f'{d}/r.json', 'w')), there and (os.makedirs(f'{d}/cheers', exist_ok=True), open(f'{d}/cheers/a.mp3', 'w').close()), z3 := L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d, '--request', f'{d}/r.json']), q := L.request_of(z3, d, True), (q['crowd'], any('crowd' in x for x in L.not_here(z3, q, cheers=True))))[-1]
    a = [wish(h, False) for h in ({}, {'crowd': False}, {'crowd': True})], [wish(h, True) for h in ({}, {'crowd': False}, {'crowd': True})]; shutil.rmtree(f'{d}/cheers'); ok(a == ([(False, True), (False, False), (False, True)], [(True, False), (False, False), (True, False)]), f'when the timing is proven: the crowd is there when its sounds are, and else the run says so: {a}')
    z = L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d]); r = L.request_of(z, d); ok('reel' not in r and 'plan' not in r and r['dry'] and r['whole'] and r['video'] == 'film.mov' and not r['crowd'] and len(r['matches'][0]['players']) == 4, f'the request of a film alone: {r}')
    z = L.options([f'{d}/f.mov', '--out', f'{d}/o', '--assets', d, '--fast', '--plan', 'points']); r = L.request_of(z, d); ok(r['reel'] == 'fast' and r['plan'] == 'points', f'{r}'); shutil.rmtree(d)


def types_of(argv):
    """The exit code of a call that the options refuse, or 0."""
    err = sys.stderr; sys.stderr = open(os.devnull, 'w')
    try: L.options(argv); return 0
    except SystemExit as e: return e.code
    finally: sys.stderr.close(); sys.stderr = err


def ended(*_): raise SystemExit(143)      # so that a test stops the run that it waits for (`go`), and its folder goes


def kin(pids):
    """These processes and all below them now -> {number: when it began}. The time tells a process from a later one with the same number."""
    P = [l.split(None, 2) for l in subprocess.run(['ps', '-Ao', 'pid=,ppid=,lstart='], capture_output=True, text=True).stdout.splitlines()]; mine = {str(p) for p in pids}
    while more := {p for p, up, _ in P if up in mine} - mine: mine |= more
    return {int(p): began for p, _, began in P if p in mine}


def together(G):
    """Each group of tests in a process of its own, never more cores together than CORES: with 2 cores two groups at once with one core each, and the others after
    them -> (the exit codes, what each said). When this ends early, by a signal or an error, the groups stop, and all that they started."""
    n = min(3, len(G), CORES); P = []; out = [tempfile.TemporaryFile('w+') for _ in G]; both = (signal.SIGTERM, signal.SIGINT); was = [signal.signal(x, ended) for x in both]      # a shell starts a command in the background without SIGINT
    try:
        for g, f in zip(G, out):
            while sum(p.poll() is None for p in P) >= n: time.sleep(0.1)
            P.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), *g], stdout=f, stderr=subprocess.STDOUT, env=dict(os.environ, TEST_CORES=str(CORES // n))))
        [p.wait() for p in P]
    except BaseException:
        for x in both: signal.signal(x, signal.SIG_IGN)
        live = [p for p in P if p.poll() is None]; all_ = kin([p.pid for p in live]) if live else {}; [p.terminate() for p in live]; end = time.time() + 40      # a run needs 15 s for a step that takes no signal
        while any(p.poll() is None for p in live) and time.time() < end: time.sleep(0.1)
        now = kin(all_) if all_ else {}
        for p in all_:
            if now.get(p) == all_[p]:
                try: os.kill(p, signal.SIGKILL)
                except ProcessLookupError: pass
        raise
    finally: [signal.signal(x, w) for x, w in zip(both, was)]
    [f.seek(0) for f in out]; return [p.returncode for p in P], [f.read() for f in out]


if __name__ == '__main__':
    import faulthandler; faulthandler.dump_traceback_later(1500, exit=True)      # no test waits for ever
    if sys.argv[1:] == ['--together']:
        T = [k for k in list(globals()) if k.startswith('test_')]; G = [['test_whole_run'], [], ['test_failures'], ['test_with_the_look']]; G[1] = [k for k in T if k not in sum(G, [])]
        codes, said = together(G); print(''.join(said))
        if any(codes): sys.exit(1)
        print(f"ok {sum(int(t.split()[-2]) for t in said)} checks of the runner"); sys.exit(0)
    signal.signal(signal.SIGTERM, ended)
    want = sys.argv[1:] or [k for k in list(globals()) if k.startswith('test_')]
    try:
        for k in want: a = time.time(); globals()[k](); print(f'{k}: {time.time() - a:.1f} s', flush=True)
    finally:
        if _made and not os.environ.get('KEEP'): shutil.rmtree(_made['d'], ignore_errors=True)
        elif _made: print('kept', _made['d'])
    print(f'ok {n_ok} checks')
