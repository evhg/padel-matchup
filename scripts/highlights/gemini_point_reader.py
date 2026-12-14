"""Production-ready opt-in Gemini 4K point-end reader adapter (Step 33 Part 2 / Option 2C).

Never changes the default Roteo/Anthropic point-end reader until the owner approves switching;
activated only when explicitly selected by caller or `POINT_END_PROVIDER=gemini`.

Design constraints enforced directly in code:
  1. Standing Order 12: accepts unshrunk 4K cropped MP4 clips (`videoMetadata.fps=10`,
     `MEDIA_RESOLUTION_HIGH`) plus overview contact sheet and knocks.
  2. Thinking-token budget safety: enforces `max_output_tokens >= 8192` so thinking models
     (`gemini-3.8-flash`, `gemini-4-hydrogen`) never exhaust output tokens before emitting JSON.
  3. Honest rules scoring: maps `(last, touch, returned)` through `point_end.decide`, returning
     `winner=None` / `call='unsure'` whenever confidence is `'low'` or any answer is missing.
  4. Hard budget & quota discipline:
     - Tracks exact prompt/output/thought tokens and conservative USD cost per point.
     - Retries ONLY transient `HTTP 500/502/503/504` or network errors with bounded backoff.
     - HARD-STOPS immediately (0 retries) on `HTTP 429` (`quota_exhausted=True`) or `4xx`
       client/auth errors so daily free-tier limits never burn retries.

Pure Python, standard library only.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_pointend_helpers as bh
import point_end

DEFAULT_MODEL = 'gemini-3.8-flash'
MIN_THINKING_OUTPUT_TOKENS = 12288
DEFAULT_THINKING_BUDGET = 4096
DEFAULT_VIDEO_FPS = 10.0
DEFAULT_MEDIA_RESOLUTION = 'MEDIA_RESOLUTION_HIGH'
DEFAULT_BUDGET_USD = 1.50
GEMINI_API_BASE = 'https://generativelanguage.googleapis.com/v1beta/models'

# Calibrated from Step AA1 on truth-44 (13 right, 3 wrong = 81% precision on 'high'):
# capping 'high' at 0.78 (log-odds 1.27) ensures even 2 correlated wrong Gemini reads in one game
# stay at 2.53 < honest.GAME_SURE (2.94), while 1 Gemini 'high' (1.27) + 1 Opus 'medium' (1.73) = 3.00 >= 2.94.
_SURE_CONF = {'high': 0.78, 'medium': 0.72, 'low': 0.40}


def map_side_to_team(side, near_pair='A'):
    """Map `'near' | 'far' | 'A' | 'B'` to team `'A' | 'B' | None` using which pair is on the near side. Pure."""
    if side in ('A', 'B'):
        return side
    if near_pair not in ('A', 'B'):
        return None
    far_pair = 'B' if near_pair == 'A' else 'A'
    if side == 'near':
        return near_pair
    if side == 'far':
        return far_pair
    return None


def score_model_answer(parsed, near_pair='A', allow_low_sure=False):
    """Apply `point_end.decide` to a parsed Gemini JSON reply. Pure."""
    if not isinstance(parsed, dict):
        return {
            'call': 'unsure',
            'winner': None,
            'confidence': 0.0,
            'last_team': None,
            'first_touch': None,
            'returned': None,
            'sure': 'low',
            'why': 'unparseable_json',
        }
    sure = str(parsed.get('sure') or 'low').lower()
    if sure not in _SURE_CONF:
        sure = 'low'
    last_raw = str(parsed.get('last') or '').strip().lower()
    last_team = map_side_to_team(parsed.get('last'), near_pair=near_pair)
    touch = parsed.get('touch')
    touch_l = str(touch or '').strip().lower()
    returned = parsed.get('returned') if isinstance(parsed.get('returned'), bool) else None
    why = str(parsed.get('why') or '').strip()
    is_no_play = (touch_l == 'no_play' or last_raw == 'none' or bool(parsed.get('no_play'))) and (sure in ('high', 'medium') or allow_low_sure)

    if is_no_play:
        call = 'unsure'
    elif sure == 'low' and not allow_low_sure:
        call = 'unsure'
    else:
        decided = point_end.decide(last_team, touch, returned)
        call = decided if decided in ('A', 'B') else 'unsure'

    return {
        'call': call,
        'winner': call if call in ('A', 'B') else None,
        'confidence': _SURE_CONF[sure] if call in ('A', 'B') else 0.0,
        'last_team': last_team,
        'first_touch': 'no_play' if is_no_play else (touch if touch in point_end.TOUCHES else None),
        'returned': returned,
        'sure': sure,
        'why': why,
        'no_play': is_no_play,
    }


def read_point_end_gemini(
    clip_b64,
    overview_b64,
    user_text,
    sys_prompt,
    near_pair='A',
    api_key=None,
    model=DEFAULT_MODEL,
    fps=DEFAULT_VIDEO_FPS,
    media_resolution=DEFAULT_MEDIA_RESOLUTION,
    max_output_tokens=MIN_THINKING_OUTPUT_TOKENS,
    thinking_budget=DEFAULT_THINKING_BUDGET,
    budget_remaining_usd=DEFAULT_BUDGET_USD,
    max_retries=2,
    delays=(2, 6),
    timeout_s=180,
    urlopen_fn=None,
    sleep_fn=None,
):
    """Call Gemini `generateContent` for one unshrunk 4K point-end clip and score via `point_end.decide`."""
    key = api_key if api_key is not None else os.environ.get('GEMINI_API_KEY', '')
    if not key:
        return {
            'ok': False, 'call': 'unsure', 'winner': None, 'confidence': 0.0,
            'cost_usd': 0.0, 'usage': {'in': 0, 'out': 0, 'thoughts': 0, 'total': 0},
            'quota_exhausted': False, 'error': 'missing_api_key', 'model': model,
        }
    if float(budget_remaining_usd) <= 0.0:
        return {
            'ok': False, 'call': 'unsure', 'winner': None, 'confidence': 0.0,
            'cost_usd': 0.0, 'usage': {'in': 0, 'out': 0, 'thoughts': 0, 'total': 0},
            'quota_exhausted': False, 'error': 'budget_exceeded', 'model': model,
        }

    out_tokens = max(MIN_THINKING_OUTPUT_TOKENS, int(max_output_tokens))
    tb = int(thinking_budget) if thinking_budget is not None else None
    if tb is not None and tb >= out_tokens:
        out_tokens = tb + 4096
    body = bh.gemini_request_body(
        sys_prompt=sys_prompt,
        user_text=user_text + bh.JSON_SUFFIX,
        overview_b64=overview_b64,
        clip_b64=clip_b64,
        fps=float(fps),
        media_resolution=media_resolution,
        max_output_tokens=out_tokens,
        thinking_budget=tb,
    )
    url = f'{GEMINI_API_BASE}/{model}:generateContent?key={key}'
    payload = json.dumps(body).encode('utf-8')
    _urlopen = urlopen_fn or urllib.request.urlopen
    _sleep = sleep_fn or time.sleep

    t0 = time.time()
    resp_obj = None
    last_err = None
    quota_exhausted = False
    attempts = max(1, int(max_retries) + 1)

    for attempt in range(attempts):
        req = urllib.request.Request(
            url,
            data=payload,
            method='POST',
            headers={'Content-Type': 'application/json'},
        )
        try:
            with _urlopen(req, timeout=timeout_s) as r:
                resp_obj = json.loads(r.read().decode('utf-8'))
                last_err = None
                break
        except urllib.error.HTTPError as e:
            last_err = f'HTTP {e.code}'
            if e.code == 429:
                quota_exhausted = True
                break
            if e.code < 500 or attempt + 1 >= attempts:
                break
        except Exception as e:
            last_err = f'{type(e).__name__}: {str(e)[:120]}'
            if attempt + 1 >= attempts:
                break
        _sleep(delays[min(attempt, len(delays) - 1)])

    secs = round(time.time() - t0, 2)
    if resp_obj is None:
        return {
            'ok': False,
            'call': 'unsure',
            'winner': None,
            'confidence': 0.0,
            'last_team': None,
            'first_touch': None,
            'returned': None,
            'sure': 'low',
            'why': '',
            'usage': {'in': 0, 'out': 0, 'thoughts': 0, 'total': 0},
            'cost_usd': 0.0,
            'secs': secs,
            'quota_exhausted': quota_exhausted,
            'error': last_err or 'request_failed',
            'model': model,
        }

    usage = bh.gemini_usage(resp_obj)
    cost = bh.gemini_cost_usd(model, usage)
    text = bh.gemini_extract_text(resp_obj)
    parsed = bh.parse_json(text)
    scored = score_model_answer(parsed, near_pair=near_pair)
    return {
        'ok': parsed is not None,
        **scored,
        'usage': usage,
        'cost_usd': cost,
        'secs': secs,
        'quota_exhausted': False,
        'error': None if parsed is not None else 'bad_json',
        'model': model,
    }


def load_checkpoint(path):
    """Read completed Gemini point-end rows flushed line-by-line to a JSONL checkpoint file. Pure."""
    if not path or not os.path.isfile(path):
        return []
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


def to_escalate_row(job, gres):
    """Convert one `read_point_end_gemini` result into the row format `escalate.merge_escalations` expects. Pure."""
    w_letter = (gres or {}).get('winner')
    w_idx = 0 if w_letter == 'A' else (1 if w_letter == 'B' else None)
    err = (gres or {}).get('error')
    return {
        'serve_t': float(job['serve_t']),
        'dead_t': job.get('dead_t'),
        'winner': w_idx,
        'rules_winner': w_idx,
        'confidence': float(gres['confidence']) if (w_idx is not None and gres.get('confidence') is not None) else None,
        'cost': float((gres or {}).get('cost_usd') or 0.0),
        'sheets': 1,
        'provider': 'gemini',
        'model': (gres or {}).get('model'),
        'first_touch': (gres or {}).get('first_touch'),
        'returned': (gres or {}).get('returned'),
        'last_team': (gres or {}).get('last_team'),
        'sure': (gres or {}).get('sure'),
        'why': (gres or {}).get('why'),
        'no_play': bool((gres or {}).get('no_play')),
        'failures': [{'provider': 'gemini', 'error': err}] if err else None,
    }


def read_points_batch(
    items,
    sys_prompt,
    api_key=None,
    model=DEFAULT_MODEL,
    budget_usd=DEFAULT_BUDGET_USD,
    max_retries=2,
    delays=(2, 6),
    urlopen_fn=None,
    sleep_fn=None,
    checkpoint_path=None,
    on_row=None,
):
    """Run Gemini point-end reading across a list of point jobs with strict budget, 429 hard-stop, and optional JSONL checkpointing.

    Each item in `items` provides: `{'n', 'serve_t', 'clip_b64', 'overview_b64', 'user_text', 'near_pair'}`.
    """
    spent = 0.0
    results = []
    stopped_reason = 'completed'
    if checkpoint_path:
        os.makedirs(os.path.dirname(os.path.abspath(checkpoint_path)), exist_ok=True)

    for item in (items or []):
        remaining = round(float(budget_usd) - spent, 6)
        if remaining <= 0.0:
            stopped_reason = 'budget_cap'
            break
        res = read_point_end_gemini(
            clip_b64=item['clip_b64'],
            overview_b64=item.get('overview_b64'),
            user_text=item['user_text'],
            sys_prompt=sys_prompt,
            near_pair=item.get('near_pair', 'A'),
            api_key=api_key,
            model=model,
            budget_remaining_usd=remaining,
            max_retries=max_retries,
            delays=delays,
            urlopen_fn=urlopen_fn,
            sleep_fn=sleep_fn,
        )
        row = {'n': item.get('n'), 'serve_t': item.get('serve_t'), **res}
        results.append(row)
        if checkpoint_path:
            with open(checkpoint_path, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(row, sort_keys=True) + '\n')
                fh.flush()
                os.fsync(fh.fileno())
        if on_row is not None:
            on_row(row)
        spent = round(spent + float(res.get('cost_usd') or 0.0), 6)
        if res.get('quota_exhausted'):
            stopped_reason = 'quota_exhausted'
            break

    return {
        'model': model,
        'stopped_reason': stopped_reason,
        'evaluated': len(results),
        'total_cost_usd': round(spent, 4),
        'budget_usd': round(float(budget_usd), 4),
        'results': results,
    }
