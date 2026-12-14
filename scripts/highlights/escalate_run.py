"""Option A, stage 2 (9 December 2026): run the selective escalation of `escalate-queue.json` and merge it back.

The first pass (option2c_runner.run_work_dir) writes the plan: the points whose game is weak or whose winner is not
read, cut to the reel's budget. This file turns that plan into reader jobs, runs them with a HARD money stop, and
maps each answer of the 4K point reader (point_reader.read_point: last, touch, returned, sure) to a row that
`escalate.merge_escalations` takes (the winner as 0 for pair A and 1 for pair B, which score_engine.py also reads). The reader is passed in as a function, so everything here is pure and is tested
with no API call; modal/option2c_job.py `--mode escalate` passes the real one.

The money rule: the plan's estimate is a mean ($0.058 a point), a single read can cost three times that. So before
each batch the run needs `RESERVE_USD` for every read in it, and it stops at the first batch it cannot cover. What
was read stays; what was not read is reported as "deferred". A reader answer with no winner still costs its money.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

RESERVE_USD = 0.20          # what one read may cost at worst (12 sheets; the dearest of 44 was under this)
BATCH = 4                   # reads at a time: Roteo passed 24 of 24 calls at 4 at a time
CONFIDENCE = {'high': 0.95, 'medium': 0.85}      # a 'low' answer is "not sure": no winner
_PAIRS = ('A', 'B')


def pair_letter(v):
    """'A' or 'B' from a pair given as a letter or as 0 / 1; None for anything else. Pure."""
    if isinstance(v, bool): return None
    if v in (0, 1): return _PAIRS[v]
    s = str(v).strip().upper() if v is not None else ''
    return s if s in _PAIRS else None


def _nearest(rows, t, window=4.0):
    best = None
    for r in rows or []:
        if r.get('serve_t') is None: continue
        d = abs(float(r['serve_t']) - float(t))
        if d <= window and (best is None or d < best[0]): best = (d, r)
    return best[1] if best else None


def jobs_of(plan, reader_rows, video):
    """The reader jobs of an escalation plan, in the plan's order, and the points it cannot read, each with its
    reason. A job needs the end of the point (`dead_t`) and the pair at the near end (`near_pair`), from the plan's
    row or from the first-pass row at the same serve. Pure."""
    jobs, skipped = [], []
    for c in (plan or {}).get('selected') or []:
        base = _nearest(reader_rows, c['serve_t']) or {}
        dead = c.get('dead_t') if c.get('dead_t') is not None else base.get('dead_t')
        near = pair_letter(c.get('near_pair') if c.get('near_pair') is not None else base.get('near_pair'))
        if dead is None: skipped.append({'serve_t': c['serve_t'], 'why': 'no_dead_t'}); continue
        if near is None: skipped.append({'serve_t': c['serve_t'], 'why': 'no_near_pair'}); continue
        if float(dead) <= float(c['serve_t']): skipped.append({'serve_t': c['serve_t'], 'why': 'dead_before_serve'}); continue
        jobs.append({'serve_t': float(c['serve_t']), 'dead_t': float(dead), 'near_pair': near, 'video': video,
                     'priority': c.get('priority'), 'reasons': c.get('reasons') or []})
    return jobs, skipped


def row_of(job, read, decide):
    """One reader answer as a row for `escalate.merge_escalations`. `read` is point_reader.read_point's result;
    `decide(team, touch, returned)` is point_end.decide. No answer, a 'low' answer or 'play on' give no winner (the
    first-pass row then stays as it is). Pure."""
    ans = (read or {}).get('result') or {}
    out = {'serve_t': job['serve_t'], 'dead_t': job.get('dead_t'), 'winner': None, 'confidence': None,
           'cost': float((read or {}).get('cost') or 0.0), 'sheets': (read or {}).get('sheets'),
           'provider': (read or {}).get('provider'), 'failures': (read or {}).get('failures') or None,
           'sure': ans.get('sure'), 'why': ans.get('why')}
    if not ans: return dict(out, failed=bool((read or {}).get('failures')))
    last_raw = str(ans.get('last') or '').strip().lower()
    touch_raw = str(ans.get('touch') or '').strip().lower()
    is_no_play = (touch_raw == 'no_play' or last_raw == 'none' or bool(ans.get('no_play'))) and (
        ans.get('sure') in CONFIDENCE or (touch_raw == 'no_play' and last_raw == 'none')
    )
    last = {'near': job['near_pair'], 'far': {'A': 'B', 'B': 'A'}[job['near_pair']]}.get(ans.get('last'))
    out.update(first_touch=ans.get('touch'), returned=ans.get('returned'), last_team=last, model=(read or {}).get('model'))
    if is_no_play:
        out['no_play'] = True
        return out
    if ans.get('sure') not in CONFIDENCE or last is None: return out
    w = decide(last, ans.get('touch'), ans.get('returned'))
    if w in _PAIRS: out.update(winner=_PAIRS.index(w), rules_winner=_PAIRS.index(w), confidence=CONFIDENCE[ans['sure']])       # 0 / 1: score_engine.py reads it
    return out


def load_checkpoint(path):
    """Read completed escalation rows previously flushed line-by-line to a JSONL checkpoint file. Pure."""
    if not path or not os.path.isfile(path):
        return []
    import json
    out = []
    with open(path, 'r', encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if isinstance(row, dict):
                    out.append(row)
            except json.JSONDecodeError:
                continue
    return out


def run(jobs, read_batch, decide, budget_left, reserve=RESERVE_USD, batch=BATCH, on_row=None, checkpoint_path=None):
    """Read the jobs in batches under a hard money stop. `read_batch(list of jobs)` returns one point_reader result
    for each job, in order. Before a batch the money left must cover `reserve` for every read in it; a batch is cut
    to what the money covers, and the run stops when it covers none. When `checkpoint_path` is given, each completed
    row is appended and fsynced to disk immediately so a later hang or crash never loses paid reads. Returns the rows,
    the money spent, the count of points not read and the reason the run ended ('done' or 'budget')."""
    import json
    rows, spent, i = [], 0.0, 0
    left = max(0.0, float(budget_left))
    if checkpoint_path:
        os.makedirs(os.path.dirname(os.path.abspath(checkpoint_path)), exist_ok=True)
    while i < len(jobs):
        n = min(batch, len(jobs) - i, int((left - spent + 1e-9) // reserve))
        if n <= 0: break
        part = jobs[i:i + n]
        for job, read in zip(part, read_batch(part)):
            r = row_of(job, read, decide); rows.append(r); spent += r['cost']
            if checkpoint_path:
                with open(checkpoint_path, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(r, sort_keys=True) + '\n')
                    fh.flush()
                    os.fsync(fh.fileno())
            if on_row is not None:
                on_row(r)
        i += n
    return {'rows': rows, 'spent_usd': round(spent, 4), 'read': len(rows), 'deferred': len(jobs) - i,
            'decided': sum(1 for r in rows if r['winner'] is not None), 'stopped': 'done' if i >= len(jobs) else 'budget'}


def summary(res, skipped, plan):
    """What a run did, with no times of a single point and no names: for the log and for issue 374. Pure."""
    return {'planned': len((plan or {}).get('selected') or []), 'skipped': len(skipped),
            'skipped_why': sorted({s['why'] for s in skipped}), 'read': res['read'], 'decided': res['decided'],
            'not_sure': res['read'] - res['decided'], 'deferred': res['deferred'], 'spent_usd': res['spent_usd'],
            'stopped': res['stopped'], 'usd_per_read': round(res['spent_usd'] / res['read'], 4) if res['read'] else None}


def engine_cmd(work_dir, score, hl, python='python'):
    """The command and the environment that count the score again from the merged rows (score_engine.py is a
    script: it reads `reader-points.json` and writes `score-engine.json`), or None with the reason when the folder
    cannot be counted: no typed score, or no `match.json` (the pairs and the players' names). Pure."""
    if not (score or '').strip(): return None, 'no_score'
    match = os.path.join(work_dir, 'match.json')
    if not os.path.isfile(match): return None, 'no_match_json'
    if not os.path.isfile(os.path.join(work_dir, 'reader-points.json')): return None, 'no_reader_points'
    cmd = [python, os.path.join(hl, 'score_engine.py'), os.path.join(work_dir, 'score-engine.json'), score.strip(), os.path.join(work_dir, 'reader-points.json')]
    env = {'HL_MATCH': match}
    calls = os.path.join(work_dir, 'calls.json')
    if os.path.isfile(calls):
        env['CALLS'] = calls
    return (cmd, env), None
