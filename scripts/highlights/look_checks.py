"""A short check of a finished reel: no person and no list of hand-made answers is needed. Each check has a name and its own verdict:
pass, fail, or not judged with the reason. The job writes them in its result and its log; there is no overall answer.

    python look_checks.py <reel.mp4> <workdir of reel_points.py> <mix.json> [match.json]        -> a line for each check

Only a broken film stops the job ("broken": it does not open, or pictures are missing). Everything else goes out, with its verdicts.
"""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import look_plan as LP, reel_checks as RC                                                    # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); SOUND = ('look_mix.py', 'look_music.py', 'fight_open.py', 'round_sound.py')


def facts(f):
    r = subprocess.run([RC.ffprobe_bin(), '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,sample_rate', '-of', 'json', f], capture_output=True, text=True); s = json.loads(r.stdout or '{}').get('streams', [])
    return next((x for x in s if x['codec_type'] == 'video'), {}), next((x for x in s if x['codec_type'] == 'audio'), {})


PLAN = ('cut_into_the_serve', 'cut_into_the_rally', 'cut_off_the_beat', 'title_on_the_wrong_clip')


def judge(m):
    """m: what was measured (measure()). -> {name: "pass", "fail: what" or "not judged: why"}: each check by its own name, and no sum of them. Pure."""
    bad = {}; v, a = m['video'], m['audio']; out = {}

    def need(ok, name, what):
        out.setdefault(name, 'pass'); None if ok else bad.setdefault(name, []).append(what)
    for name in PLAN: need(True, name, '')
    for name, what in m['plan_faults']: need(False, name, what)
    need(m['pictures'] >= m['planned'] - 2, 'broken', f"{m['pictures']} pictures, the plan has {m['planned']}"); need(m['pictures'] == m['planned'], 'count_of_pictures', f"{m['pictures']} pictures, the plan has {m['planned']}")
    need((v.get('width'), v.get('height')) in ((1920, 1080), (1080, 1920)) and v.get('pix_fmt') == 'yuv420p' and v.get('codec_name') == 'h264' and v.get('r_frame_rate') == '30000/1001' and a.get('codec_name') == 'aac', 'format', f'{v} {a}')
    need(m['longest_step'] <= 1.5 / LP.FPS and m['shortest_step'] >= 0.5 / LP.FPS, 'times_of_pictures', f"steps from {m['shortest_step']:.4f} to {m['longest_step']:.4f} s")
    need(not m['wrong_parts'], 'pictures_of_a_part', f"{m['wrong_parts']}"); need(m['black'] == 0, 'black_pictures', f"{m['black']} pictures"); need(m['still_s'] <= 0.4, 'still_picture', f"{m['still_s']} s without movement in a clip, at {m['still_at']} s")
    need(abs(m['lufs'] + 14) <= 0.5, 'loudness', f"{m['lufs']} LUFS, wanted -14"); need(m['true_peak'] <= -1.0, 'true_peak', f"{m['true_peak']} dBTP"); V = m['voice']
    if m['mixed']:
        for name in ('voice_not_over_the_music', 'two_lines_at_once', 'line_over_a_serve'): need(True, name, '')
        for q in V: need(q['over_rest_db'] >= 6, 'voice_not_over_the_music', f"{q['text']} is {q['over_rest_db']:.1f} dB over the rest"); need(not any(q['from_s'] < s < q['to_s'] for s in m['serves']), 'line_over_a_serve', q['text'])
        for q, n in zip(V, V[1:]): need(q['to_s'] <= n['from_s'] + 0.02, 'two_lines_at_once', f"{q['text']} and {n['text']}")
        need(m['lines'][0] >= m['lines'][1], 'a_round_without_its_line', f"{m['lines'][0]} of {m['lines'][1]} lines"); need(all(s.get('speed') == 1.0 for s in m['sources']) and not m['speed_words'], 'sound_not_at_its_own_speed', f"{[s for s in m['sources'] if s.get('speed') != 1.0]} {m['speed_words']}")
    else: out.update({k: 'not judged: the mix left no report' for k in ('voice_not_over_the_music', 'two_lines_at_once', 'line_over_a_serve', 'a_round_without_its_line', 'sound_not_at_its_own_speed')})
    if m['named'] is None: out['names_the_match_does_not_have'] = 'not judged: the opening left no list of its words'
    else: need(not m['named'] or m['may_name'], 'names_the_match_does_not_have', f"{m['words']}")
    return {**out, **{k: 'fail: ' + '; '.join(w) for k, w in bad.items()}}


def house(work_dir, layout):
    """The checks of reel_qa.py that need no ball and no hand-made answer, each with its own verdict: the end of the reel, the light, the words of the match, and for the
    tall reel "play" (is the player who hits in the picture?). Its other checks read ball data that is not good enough yet, so they and its overall "ok" are not used."""
    names = ('ending', 'exposure', 'integrity') if layout == 'wide' else ('ending', 'integrity', 'play')
    try: import reel_qa; q = reel_qa.evaluate_reel(work_dir, layouts=(layout,), write_report=False); c = q['checks']
    except Exception as e: return {f'qa_{n}': f'not judged: reel_qa.py stopped: {type(e).__name__}: {str(e)[:200]}' for n in names}
    if isinstance(c.get('play'), dict): c['play'] = dict(c['play'], reason='; '.join(f for f in [*q.get('failures', []), *q.get('not_judged', [])] if ' play] ' in f))          # its sum has the numbers, the list has the clips
    return {f'qa_{n}': verdict((c.get('ending') or {}).get(layout) if n == 'ending' else c.get(n)) for n in names}


def verdict(r):
    """An answer of reel_qa.py -> "pass", "fail: what" or "not judged: why". What is not known is never a pass. Pure."""
    if not isinstance(r, dict): return 'not judged: this reel_qa.py gives no answer'
    word = str(r.get('verdict') or {True: 'pass', False: 'fail'}.get(r.get('ok'), 'not judged')).lower().replace('_', ' '); why = r.get('reason') or r.get('failures') or r.get('not_judged') or ''; why = '; '.join(map(str, why)) if isinstance(why, (list, tuple)) else str(why)
    return 'pass' if word == 'pass' else f"{word if word == 'fail' else 'not judged'}: {why or json.dumps({k: q for k, q in r.items() if isinstance(q, (int, float, str)) and k != 'verdict'})}"[:600]


def measure(reel, work, mixf, matchf=None):
    L = json.load(open(f'{work}/look.json')); X = json.load(open(mixf)) if os.path.exists(mixf) else {}; v, a = facts(reel); t, end = RC.frame_times(reel) if v else (np.zeros(0), 0.0); import share
    files = [l.strip()[6:-1] for l in open(f'{work}/list.txt') if l.strip().startswith("file '")]; got = [share.frames(f) for f in files]; at = np.r_[0, np.cumsum(got)]; diffs, means = RC.frame_diffs(reel); still = (0, 0)
    for row, n0, n1 in zip(L['parts'], at, at[1:]):
        if row['kind'] == 'clip': s, n = RC.longest_still(diffs, int(n0) + 1, min(len(diffs), int(n1))); still = max(still, (n, s))
    step = np.diff(t) if len(t) > 1 else np.zeros(1); import fight_open, look_mix; LU = look_mix.loud(reel); ops = [o for o in map(look_mix.side, L['parts']) if o]
    words = [w for s in SOUND for w in RC.SPEED_WORDS if w in open(f'{HERE}/{s}').read()]
    return {'video': v, 'audio': a, 'pictures': len(means), 'planned': int(at[-1]), 'wrong_parts': [[r['name'], int(g), r['to'] - r['from']] for r, g in zip(L['parts'], got) if r.get('to') is not None and r['to'] - r['from'] != g], 'longest_step': float(step.max()), 'shortest_step': float(step.min()),
            'black': int((means < 6).sum()), 'still_s': round((still[0] + 1) / LP.FPS, 2) if still[0] else 0.0, 'still_at': round(still[1] / LP.FPS, 2), 'plan_faults': LP.faults(L['parts']), 'lufs': LU[0], 'true_peak': LU[1], 'voice': X.get('voice', []), 'serves': X.get('serves', []), 'sources': X.get('sound_sources', []), 'speed_words': words,
            'mixed': bool(X), 'named': any(o.get('named') for o in ops) if ops else None, 'words': [o.get('words') for o in ops], 'lines': [X.get('lines_said', 0), X.get('lines_wanted', 0)], 'may_name': bool(matchf and os.path.exists(matchf) and fight_open.pairs_of(json.load(open(matchf))))}


def check(reel, work, mixf, matchf=None):
    """-> {"checks": {name: verdict}, "failed": the names that failed, "broken": is the film itself broken, and a few of the numbers}"""
    try: m = measure(reel, work, mixf, matchf); out = judge(m)
    except (RuntimeError, OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as e: m = None; out = {'broken': f'fail: {type(e).__name__}: {e}'}
    return {'checks': out, 'failed': [n for n, w in out.items() if w.startswith('fail')], 'broken': out['broken'] != 'pass', **({k: m[k] for k in ('pictures', 'lufs', 'true_peak', 'still_s')} if m else {})}


if __name__ == '__main__':
    r = check(*sys.argv[1:5]); [print('CHECK', n, w) for n, w in r['checks'].items()]; sys.exit(1 if r['broken'] else 0)
