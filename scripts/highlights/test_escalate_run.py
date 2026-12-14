"""Unit checks for escalate_run.py (Option A, stage 2): python3 scripts/highlights/test_escalate_run.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import escalate
import escalate_run as er
from point_end import decide

checks = 0


def ok(cond, msg=''):
    global checks
    checks += 1
    if not cond:
        raise AssertionError(f'check {checks}: {msg}')


ok(er.pair_letter(0) == 'A' and er.pair_letter(1) == 'B' and er.pair_letter('b') == 'B', 'pairs as letters or 0 / 1')
ok(er.pair_letter(True) is None and er.pair_letter(None) is None and er.pair_letter('near') is None, 'nothing else is a pair')

PLAN = {'selected': [{'serve_t': 100.0, 'dead_t': 112.0, 'priority': 1, 'reasons': ['weak_game_unsure']},
                     {'serve_t': 200.0, 'dead_t': None, 'priority': 2, 'reasons': ['weak_game_flip']},
                     {'serve_t': 300.0, 'dead_t': 310.0, 'priority': 3, 'reasons': ['weak_game']},
                     {'serve_t': 400.0, 'dead_t': 390.0, 'priority': 4, 'reasons': ['unsure_point']}]}
ROWS = [{'serve_t': 100.4, 'dead_t': 112.0, 'near_pair': 'A', 'winner': None, 'confidence': None},
        {'serve_t': 201.0, 'dead_t': 215.5, 'near_pair': 1, 'winner': 'A', 'confidence': 0.6},
        {'serve_t': 300.0, 'dead_t': 310.0, 'winner': 'B', 'confidence': 0.6},
        {'serve_t': 400.0, 'near_pair': 'B'}]
jobs, skipped = er.jobs_of(PLAN, ROWS, '/vol/x/clean4k.mp4')
ok([j['serve_t'] for j in jobs] == [100.0, 200.0], jobs)
ok(jobs[0]['near_pair'] == 'A' and jobs[1]['near_pair'] == 'B' and jobs[1]['dead_t'] == 215.5, 'the first-pass row lends the end and the near pair')
ok(skipped == [{'serve_t': 300.0, 'why': 'no_near_pair'}, {'serve_t': 400.0, 'why': 'dead_before_serve'}], skipped)
ok(er.jobs_of({}, ROWS, 'v') == ([], []) and er.jobs_of(None, None, 'v') == ([], []), 'no plan: no jobs')


def read(last, touch, returned, sure, cost=0.06):
    return {'result': {'last': last, 'touch': touch, 'returned': returned, 'sure': sure, 'why': 'w'}, 'cost': cost, 'provider': 'roteo'}


J = jobs[0]     # pair A is near
r = er.row_of(J, read('far', 'net', None, 'high'), decide)
ok(r['winner'] == 0 and r['confidence'] == 0.95 and r['last_team'] == 'B' and r['first_touch'] == 'net', r)
r = er.row_of(J, read('near', 'floor_in', False, 'medium'), decide)
ok(r['winner'] == 0 and r['confidence'] == 0.85, 'a ball that is not played back wins the point for its hitter')
r = er.row_of(J, read('near', 'wall_direct', None, 'low'), decide)
ok(r['winner'] is None and r['confidence'] is None and r['cost'] == 0.06, 'a low answer is not sure, and still costs')
ok(er.row_of(J, read('unsure', 'net', None, 'high'), decide)['winner'] is None, 'no last hitter: no winner')
ok(er.row_of(J, read('near', 'floor_in', True, 'high'), decide)['winner'] is None, 'a ball played back is no end')
r = er.row_of(J, {'result': None, 'cost': 0.03, 'failures': [{'provider': 'roteo', 'error': 'x'}]}, decide)
ok(r['winner'] is None and r['failed'] is True and r['cost'] == 0.03, 'a failed read')

# the hard money stop
JJ = [dict(J, serve_t=float(100 * k)) for k in range(1, 11)]
calls = []


def reader(cost):
    def f(part):
        calls.append(len(part)); return [read('far', 'net', None, 'high', cost) for _ in part]
    return f


calls.clear(); res = er.run(JJ, reader(0.06), decide, 2.00)
ok(res['read'] == 10 and res['stopped'] == 'done' and res['deferred'] == 0 and calls == [4, 4, 2] and res['spent_usd'] == 0.6, res)
calls.clear(); res = er.run(JJ, reader(0.19), decide, 1.00)
ok(calls == [4, 1] and res['read'] == 5 and res['deferred'] == 5 and res['stopped'] == 'budget', (calls, res))
ok(res['spent_usd'] <= 1.00, 'the money spent never passes the money left')
calls.clear(); res = er.run(JJ, reader(0.06), decide, 0.15)
ok(calls == [] and res['read'] == 0 and res['deferred'] == 10 and res['stopped'] == 'budget', 'under one reserve: no read at all')
calls.clear(); res = er.run(JJ, reader(0.5), decide, 0.85)
ok(res['spent_usd'] <= 0.85 + 4 * 0.5 and calls == [4], 'a read dearer than the reserve stops the run at the next batch')
ok(er.run([], reader(0.06), decide, 2.0)['stopped'] == 'done', 'no jobs: done')

# the rows merge with escalate.merge_escalations
res = er.run(jobs, lambda part: [read('far', 'net', None, 'high'), read('near', 'net', None, 'medium')], decide, 2.0)
m = escalate.merge_escalations(ROWS, res['rows'])
ok(m['applied'] == 2 and m['points'][0]['winner'] == 0 and m['points'][0]['escalated'] is True, m['points'][0])
ok(m['points'][1]['winner'] == 0 and m['points'][1]['first_pass_winner'] == 'A' and m['points'][1]['first_pass_confidence'] == 0.6 and m['points'][1]['confidence'] == 0.85, m['points'][1])
s = er.summary(res, skipped, PLAN)
ok(s == {'planned': 4, 'skipped': 2, 'skipped_why': ['dead_before_serve', 'no_near_pair'], 'read': 2, 'decided': 2, 'not_sure': 0,
         'deferred': 0, 'spent_usd': 0.12, 'stopped': 'done', 'usd_per_read': 0.06}, s)

# the score is counted again only where the folder can be counted
import tempfile
with tempfile.TemporaryDirectory() as d:
    ok(er.engine_cmd(d, '', '/hl') == (None, 'no_score') and er.engine_cmd(d, '6-3', '/hl') == (None, 'no_match_json'), 'no score, no match.json')
    open(os.path.join(d, 'match.json'), 'w').write('{}')
    ok(er.engine_cmd(d, '6-3', '/hl') == (None, 'no_reader_points'), 'no rows')
    open(os.path.join(d, 'reader-points.json'), 'w').write('{"points": []}')
    (cmd, env), why = er.engine_cmd(d, ' 6-3 6-2 ', '/hl')
    ok(why is None and cmd == ['python', '/hl/score_engine.py', f'{d}/score-engine.json', '6-3 6-2', f'{d}/reader-points.json'] and env == {'HL_MATCH': f'{d}/match.json'}, cmd)

    # Incremental JSONL checkpoint saves each completed read to disk immediately (survives mid-run interruption).
    ckpt = os.path.join(d, 'escalation-checkpoint.jsonl')
    seen_cb = []
    res_ck = er.run(jobs, lambda part: [read('far', 'net', None, 'high', 0.36), read('near', 'net', None, 'medium', 0.36)], decide, 2.0,
                    on_row=lambda r: seen_cb.append(r['serve_t']), checkpoint_path=ckpt)
    loaded = er.load_checkpoint(ckpt)
    ok(len(seen_cb) == 2 and len(loaded) == 2 and [r['serve_t'] for r in loaded] == [100.0, 200.0], (seen_cb, loaded))
    ok(res_ck['spent_usd'] == 0.72 and loaded[0]['winner'] == 0, loaded)

# Provider-aware default cost: Anthropic direct ($0.36) when ANTHROPIC_API_KEY is set, else Roteo ($0.058).
ok(escalate.default_cost_per_point({'ANTHROPIC_API_KEY': 'k', 'ROTEO_API_KEY': 'r'}) == escalate.ANTHROPIC_ESCALATE_COST_USD, 'Anthropic direct cost')
ok(escalate.default_cost_per_point({'ROTEO_API_KEY': 'r'}) == escalate.ROTEO_ESCALATE_COST_USD, 'Roteo fallback cost')

# Structured Opus no_play flows cleanly from row_of -> combine_independent_reads -> merge_escalations (dropped_no_play).
r_np = er.row_of(J, read('none', 'no_play', None, 'high', 0.14), decide)
ok(r_np['no_play'] is True and r_np['winner'] is None and r_np['first_touch'] == 'no_play', r_np)
comb_np = escalate.combine_independent_reads([], [r_np])
ok(comb_np['no_play_verified'] == 1, comb_np)
m_np = escalate.merge_escalations(ROWS, comb_np['rows'])
ok(m_np['dropped_no_play'] == 1 and len(m_np['points']) == len(ROWS) - 1, m_np)
print(f'ok {checks} checks')

