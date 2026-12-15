"""Zero-API spoken score-call parser and constraint matcher (`score_calls.py`).

Consumes dual-pass Whisper output from `hear_calls2.py` (`calls.json`) and extracts ONLY high-precision
score calls where BOTH the unhinted (`plain`) and hinted (`hint`) passes independently parse to the
EXACT same score pair:
  1. Point-score calls before a serve (`0/15/30/40`, `love`, `all`, `deuce`, `advantage`) ->
     `(srv_pts, rcv_pts)` in server-first order, mapped to `(pair0_pts, pair1_pts)` via `st` (`0` or `1`).
  2. Game-score calls before the start of a game (`0..7` vs `0..7`, e.g. `"four three"`, `"three all"`) ->
     `(srv_games, rcv_games)` in server-first order, strictly self-verified by checksum `g0 + g1 == game_idx`.

Pure Python, standard library only.
"""
import re

_PT_WORD = {
    'love': 0, 'zero': 0, 'nil': 0, '0': 0,
    'fifteen': 1, '15': 1,
    'thirty': 2, '30': 2,
    'forty': 3, 'fourty': 3, '40': 3,
}

_GM_WORD = {
    'love': 0, 'zero': 0, 'nil': 0, '0': 0,
    'one': 1, '1': 1,
    'two': 2, '2': 2,
    'three': 3, '3': 3,
    'four': 4, '4': 4,
    'five': 5, '5': 5,
    'six': 6, '6': 6,
    'seven': 7, '7': 7,
}

_PT_TOK = r'(?:love|zero|nil|fifteen|thirty|forty|fourty|0|15|30|40)'
_GM_TOK = r'(?:love|zero|nil|one|two|three|four|five|six|seven|[0-7])'

_RE_PT_PAIR = re.compile(rf'\b({_PT_TOK})[\s,\-–:]+({_PT_TOK}|all)\b', re.I)
_RE_DEUCE = re.compile(r'\bdeuce\b', re.I)
_RE_GM_PAIR = re.compile(rf'\b({_GM_TOK})[\s,\-–:]+({_GM_TOK}|all)\b', re.I)
_RE_LOOP_PHRASE = re.compile(r'\b([a-z0-9]+(?:\s+[a-z0-9]+){0,2})(?:[\s.,!?;:\-–]+\1){2,}\b', re.I)


def strip_whisper_loops(text):
    """Drop Whisper hallucination loops (any 1..3-word phrase repeated >= 3 times, e.g. 'Five. Five. Five.'). Pure."""
    s = str(text or '')
    if not s:
        return ''
    return _RE_LOOP_PHRASE.sub(' ', s)


def normalize_score_homophones(text):
    """Conservative score-context homophone cleanup for unhinted Whisper transcripts (AH44a measured findings).

    Only rewrites homophones (`or two` -> `four two`, `for <num>` -> `four <num>`, `<num> to/too` -> `<num> two`,
    `fife` -> `five`) when immediately paired with a real score word; dual-pass agreement still gates every call. Pure."""
    s = str(text or '')
    if not s:
        return ''
    s = re.sub(r'\bfife\b', 'five', s, flags=re.I)
    s = re.sub(r'\bor[\s,\-–:]+(one|two|three|four|five|six|seven|love|zero|all)\b', r'four \1', s, flags=re.I)
    s = re.sub(r'\bfor[\s,\-–:]+(love|zero|nil|one|two|three|four|five|six|seven|all|15|30|40|fifteen|thirty|forty)\b', r'four \1', s, flags=re.I)
    s = re.sub(r'\b(love|zero|nil|one|two|three|four|five|six|seven)[\s,\-–:]+(to|too)\b', r'\1 two', s, flags=re.I)
    return s


def call_window_for_point(prev_dead_t, serve_t, min_before=12.0, max_before=28.0, after=0.4):
    """Compute `[start_s, end_s]` audio scan window before `serve_t`, reaching back to `prev_dead_t` (up to `max_before` s)
    so score calls spoken right after the previous point finishes (e.g. 16-19 s before the next serve) are captured. Pure."""
    st = float(serve_t)
    lo = st - float(min_before)
    if prev_dead_t is not None:
        pd = float(prev_dead_t)
        if pd < st:
            lo = min(lo, max(st - float(max_before), pd - 0.5))
    return (round(max(0.0, lo), 2), round(st + float(after), 2))


def parse_point_call(text):
    """Parse a spoken padel point score from `text` -> `(srv_pts, rcv_pts)` in `{0..3} x {0..3}` or `None`.

    Only accepts unmistakable tennis/padel point calls (`15`, `30`, `40`, `deuce`); rejects bare `0-0`/`love all`
    to avoid confusing with game scores. Pure.
    """
    s = strip_whisper_loops(text)
    if not s:
        return None
    found = []
    for m in _RE_PT_PAIR.finditer(s):
        a_tok = m.group(1).lower()
        b_tok = m.group(2).lower()
        a = _PT_WORD.get(a_tok)
        b = a if b_tok == 'all' else _PT_WORD.get(b_tok)
        if a is None or b is None:
            continue
        # Must include at least one tennis point token (15/30/40) so bare "0-0" is not treated as a point call.
        if a == 0 and b == 0:
            continue
        found.append((m.end(), (a, b)))
    for m in _RE_DEUCE.finditer(s):
        found.append((m.end(), (3, 3)))
    if not found:
        return None
    # Take the latest score call in the pre-serve window (closest to the serve).
    found.sort(key=lambda x: x[0])
    return found[-1][1]


def parse_game_call(text):
    """Parse a spoken set game score from `text` -> `(srv_games, rcv_games)` in `{0..7} x {0..7}` or `None`.

    Ignores tennis point calls (`15/30/40`) and requires `1 <= a + b <= 12`. Pure.
    """
    s = strip_whisper_loops(text)
    if not s:
        return None
    # Strip tennis point-call phrases first so "fifteen love" doesn't match "love".
    cleaned = _RE_PT_PAIR.sub(' ', s)
    found = []
    for m in _RE_GM_PAIR.finditer(cleaned):
        a_tok = m.group(1).lower()
        b_tok = m.group(2).lower()
        a = _GM_WORD.get(a_tok)
        b = a if b_tok == 'all' else _GM_WORD.get(b_tok)
        if a is None or b is None:
            continue
        if not (1 <= a + b <= 12):
            continue
        if max(a, b) > 6 and abs(a - b) > 2:
            continue
        found.append((m.end(), (a, b)))
    if not found:
        return None
    found.sort(key=lambda x: x[0])
    return found[-1][1]


def _join_pass_text(entries, min_prob=0.30, max_no_speech=0.65):
    """Join Whisper pass segments from `hear_calls2.py` (`[(t, text, prob, no_speech), ...]`) or plain string,
    filtering low-probability / high-no-speech segments and Whisper repeat loops."""
    if isinstance(entries, str):
        return strip_whisper_loops(entries)
    parts = []
    for seg in (entries or []):
        if isinstance(seg, str):
            parts.append(seg)
        elif isinstance(seg, (list, tuple)) and len(seg) >= 2:
            prob = float(seg[2]) if len(seg) >= 3 and seg[2] is not None else 1.0
            nsp = float(seg[3]) if len(seg) >= 4 and seg[3] is not None else 0.0
            if prob >= float(min_prob) and nsp <= float(max_no_speech):
                parts.append(str(seg[1]))
    return strip_whisper_loops(' '.join(parts))


def extract_verified_calls(raw_calls):
    """Extract dual-pass agreed point calls and game calls from `hear_calls2.py` output list.

    A call is accepted ONLY when BOTH `plain` (after conservative score-context homophone cleanup) and `hint`
    independently parse to the EXACT same score tuple after stripping Whisper repeat loops.
    Returns `{'point_calls': [{t, score}], 'game_calls': [{t, score}]}`. Pure.
    """
    pts = []
    gms = []
    for row in (raw_calls or []):
        if not isinstance(row, dict) or row.get('t') is None:
            continue
        t = float(row['t'])
        tp = _join_pass_text(row.get('plain'))
        th = _join_pass_text(row.get('hint'))
        if not tp or not th:
            continue
        tp_norm = normalize_score_homophones(tp)
        pp, ph = parse_point_call(tp_norm), parse_point_call(th)
        if pp is not None and pp == ph:
            pts.append({'t': round(t, 2), 'score': list(pp)})
        gp, gh = parse_game_call(tp_norm), parse_game_call(th)
        if gp is not None and gp == gh:
            gms.append({'t': round(t, 2), 'score': list(gp)})
    pts.sort(key=lambda x: x['t'])
    gms.sort(key=lambda x: x['t'])
    return {'point_calls': pts, 'game_calls': gms}


def match_point_calls_for_game(game_points, point_calls, tol_s=4.5):
    """Map verified point calls onto indices `0..len(game_points)-1` in `(pair0_pts, pair1_pts)` order.

    Returns `{point_idx: (a, b)}` where `a` is Pair 0's points and `b` is Pair 1's points before `point_idx`. Pure.
    """
    if not game_points or not point_calls:
        return {}
    out = {}
    for idx, pt in enumerate(game_points):
        st_t = pt.get('serve_t')
        srv_team = pt.get('st')
        if st_t is None or srv_team not in (0, 1):
            continue
        best = min(point_calls, key=lambda c: abs(float(c['t']) - float(st_t)))
        if abs(float(best['t']) - float(st_t)) > float(tol_s):
            continue
        sa, sb = int(best['score'][0]), int(best['score'][1])
        # Point call before point idx cannot exceed idx total points (unless deuce/adv at idx >= 6).
        if idx < 6 and (sa + sb) > idx + 1:
            continue
        out[idx] = (sa, sb) if srv_team == 0 else (sb, sa)
    return out


def match_game_calls_for_set(set_games, game_calls, tol_s=18.0):
    """Map verified game-score calls onto game indices `1..len(set_games)-1` with exact checksum `a + b == gi`.

    Checks calls near the start of game `gi` (in `[first_serve_t - tol_s, first_serve_t + 3.0]`) and accepts
    ONLY when `sa + sb == gi` (mathematical checksum eliminating false-positive numbers!).
    Returns `{gi: (pair0_games, pair1_games)}`. Pure.
    """
    if not set_games or not game_calls:
        return {}
    out = {}
    for gi in range(1, len(set_games)):
        g = set_games[gi]
        if not g:
            continue
        st_t = g[0].get('serve_t')
        srv_team = g[0].get('st')
        if st_t is None or srv_team not in (0, 1):
            continue
        cands = [
            c for c in game_calls
            if float(st_t) - float(tol_s) <= float(c['t']) <= float(st_t) + 3.0
            and int(c['score'][0]) + int(c['score'][1]) == gi
        ]
        if not cands:
            continue
        best = min(cands, key=lambda c: abs(float(c['t']) - float(st_t)))
        sa, sb = int(best['score'][0]), int(best['score'][1])
        out[gi] = (sa, sb) if srv_team == 0 else (sb, sa)
    return out
