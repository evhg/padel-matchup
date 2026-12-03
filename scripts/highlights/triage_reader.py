"""The serve triage reader: is each stage-1 mark of the serve finder a serve? Four marks on one sheet, one plain call
(no agent, no tools to look further), Roteo first and Anthropic as the fallback (`serve_reader.providers`).

Why (issue 374, steps 9 to 12, 3 December 2026): the serve finder on the Mac finds 91-96% of serves within 1 s, but it
leaves 450-800 marks a film. The agent reader at $0.079 a mark would cost $43-65 a film, against $2 for a whole reel.
Neither the sound (the phone hears the serve for about one serve in three) nor a decoder over time brings the marks
near one a point. So a cheaper look at every mark: the Mac's triage sheet, which sorted 1,474 marks of match4 by eye.

The sheet (the Mac's `scripts/spotter/triage_sheet.py` on mac/spotter, commit 87bec61, the layout rounds 2-4 measured):
for each mark two rows. Row 1: the far court, a 1792x640 crop of the 4K frame shrunk 2x (896x320 a tile). Row 2: the
near half, frame rows 860-2156 shrunk 6x (640x216 a tile), then a black box with the mark number. Each row at t-0.5 s
and t+0.3 s. One mark is 1792x536 px; four marks are 1792x2144 px, under the 2576 px that the API keeps. JPEG by ffmpeg
-q:v 3 (4:2:0, about 1 MB).

Order 12 (CLAUDE.md): this is a shrunk picture, so it decides nothing on a line, and it is only a first pass. On the
Mac (by eye, the same sheet at JPEG quality 85): of the marks called "serve", 83-94% were serves at 4K; of "maybe",
41-57%; of a blind 4K check of 64 "no" marks of match4, no match serve (one warm-up serve). So "serve" and "maybe" go on
to a check at 4K; "no" is dropped. The production reader's own error is measured on match4 against the Mac's labels
before any step trusts it.

usage (a test):  read_marks(video, times, far_xy, env=...) -> {'marks': [{'n', 't', 'verdict', 'end'}], 'cost', ...}
"""
import base64, json, os, re, subprocess, time
import numpy as np
import serve_reader as sr

W, H = 3840, 2160
BEFORE, AFTER = -0.5, 0.3
NEAR_Y = (860, 2156)                                       # 1296 rows = 6 x 216
FAR_W, FAR_H = 1792, 640
PER_SHEET = 4                                              # 1792 x 2144 px: the only measured layout under 2576 px
QV = 3
# The far crop's top-left corner of each film so far (geo.py on mac/spotter). A new film needs the court finder's
# answer (roadmap: court lines found automatically in each film) before this reader can run on it.
FAR_XY = {'zetn': (1024, 330), 'match2': (1024, 330), 'match4': (960, 760)}
VERDICTS = ('serve', 'maybe', 'no')
ENDS = ('near', 'far', 'unsure')
DIG = {'1': ' # ##  #  # ###', '2': '##   # # #  ###', '3': '##   # #   ### ', '4': '# ## ####  #  #'}   # 3x5, row by row

BRIEF = """You sort moments of a padel doubles match: is each one a SERVE? The film is from one phone behind the middle of
the NEAR back glass. The sheet shows up to four numbered moments, one below the other. Each moment has two rows:
- the top row is the FAR half of the court (beyond the net), shrunk 2x, at 0.5 s before the moment (left) and 0.3 s
  after it (right), with a red line between the two pictures;
- the bottom row is the NEAR half (close to the camera), shrunk 6x, at the same two times, then a black box with the
  moment's number in yellow.

A padel serve: the server stands behind the service line, at one side of the centre line, bounces the ball once on the
ground and hits it at or below waist height, underhand or side-arm, diagonally into the opposite service box. The
receiver waits diagonally across. Then the rally starts.

The camera is low and close to the near glass, so the NEAR players are often cut by the edge of the picture, very
large, blurred, or not in the picture at all. An empty or half-empty near row is normal and is NOT evidence against a
serve. Judge first from the far row: a far player bouncing the ball or swinging low behind the far service line, or the
far pair standing still and ready to receive, means "serve" or "maybe".

Say "no" only when the moment clearly shows something else: a rally with players spread and running, an overhead or
smash, players walking off or changing ends, balls being collected with nobody ready, or an empty court on both rows.

For each moment give:
- verdict: "serve" when you see a serve; "maybe" when it could be one or you cannot tell; "no" only as above;
- end: which half the server is in ("near" or "far"), or "unsure".
Answer with the tool `marks`, one entry per moment, in order. A missed serve costs much more than a "maybe" too many:
when in doubt, say "maybe"."""

TOOL = {'name': 'marks', 'description': 'The verdict for each numbered moment on the sheet, in order.',
        'input_schema': {'type': 'object', 'required': ['marks'], 'properties': {'marks': {'type': 'array', 'items': {
            'type': 'object', 'required': ['n', 'verdict', 'end'], 'properties': {
                'n': {'type': 'integer', 'description': 'the moment number on the sheet, 1 to 4'},
                'verdict': {'type': 'string', 'enum': list(VERDICTS)},
                'end': {'type': 'string', 'enum': list(ENDS)},
                'why': {'type': 'string', 'description': 'a few words'}}}}}}}


def batches(times, n=PER_SHEET):
    """The mark times in sheets of n, in time order. Pure."""
    ts = sorted(float(t) for t in times)
    return [ts[i:i + n] for i in range(0, len(ts), n)]


def parse_marks(answer, times):
    """The tool's answer as one verdict per mark of the sheet. A mark the answer leaves out, or gives twice, or with a
    value outside the lists, is "maybe" with end "unsure": never a "no" the reader did not say. Pure."""
    got = {}
    for m in (answer or {}).get('marks', []) if isinstance(answer, dict) else []:
        if not isinstance(m, dict) or not isinstance(m.get('n'), int) or not 1 <= m['n'] <= len(times): continue
        if m['n'] in got: got[m['n']] = None; continue
        v, e = m.get('verdict'), m.get('end')
        got[m['n']] = {'verdict': v if v in VERDICTS else 'maybe', 'end': e if e in ENDS else 'unsure', 'why': str(m.get('why', ''))[:200]}
    out = []
    for k, t in enumerate(times, 1):
        m = got.get(k) or {'verdict': 'maybe', 'end': 'unsure', 'why': 'no answer for this mark'}
        out.append({'n': k, 't': t, **m})
    return out


def _frame(video, t):
    """The 4K frame at t s (RGB) and its real time from the stream timestamps, with the Mac's contrast stretch."""
    p = subprocess.run(['ffmpeg', '-v', 'info', '-nostdin', '-ss', f'{max(0.0, t):.3f}', '-i', video, '-frames:v', '1', '-map', '0:v:0',
                        '-vf', 'showinfo', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True)
    m = re.findall(rb'pts_time:([0-9.]+)', p.stderr)
    if len(p.stdout) < W * H * 3: return np.zeros((H, W, 3), np.uint8), None
    im = np.frombuffer(p.stdout[:W * H * 3], np.uint8).reshape(H, W, 3).astype(np.float32)
    return np.clip(im * 1.25 - 70, 0, 255).astype(np.uint8), (max(0.0, t) + float(m[0])) if m else None


def _shrink(a, k):
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w].reshape(h // k, k, w // k, k, 3).mean(axis=(1, 3)).round().astype(np.uint8)


def _digit(box, ch, y0, x0, s=14):
    for i, c in enumerate(DIG[ch].ljust(15)):
        if c == '#': r, q = divmod(i, 3); box[y0 + r * s:y0 + (r + 1) * s, x0 + q * s:x0 + (q + 1) * s] = (255, 230, 0)


def mark_rows(frames, far_xy, k):
    """The two rows of mark k from its two 4K frames (before, after): 1792 x 536 px. Pure."""
    fx = max(0, min(int(far_xy[0]), W - FAR_W)); fy = max(0, min(int(far_xy[1]), H - FAR_H))
    far = np.hstack([_shrink(f[fy:fy + FAR_H, fx:fx + FAR_W], 2) for f in frames])
    far[:, 895:897] = (255, 0, 0)
    near = np.hstack([_shrink(f[NEAR_Y[0]:NEAR_Y[1]], 6) for f in frames])
    box = np.zeros((216, FAR_W - near.shape[1], 3), np.uint8); _digit(box, str(k), 70, 230)
    return np.vstack([far, np.hstack([near, box])])


def sheet(video, times, far_xy, out):
    """One triage sheet of up to four marks as a JPEG at `out`. Returns the sheet's facts: pixels, bytes, frame times."""
    if not 1 <= len(times) <= PER_SHEET: raise ValueError(f'1 to {PER_SHEET} marks a sheet')
    rows, real = [], []
    for k, t in enumerate(times, 1):
        fr = [_frame(video, t + o) for o in (BEFORE, AFTER)]
        rows.append(mark_rows([f for f, _ in fr], far_xy, k)); real.append([round(x, 4) if x is not None else None for _, x in fr])
    S = np.vstack(rows); h, w = S.shape[:2]
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-i', '-',
                    '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-q:v', str(QV), out], input=S.tobytes(), check=True)
    return {'px': [w, h], 'bytes': os.path.getsize(out), 'frame_t': real, 'far_xy': list(far_xy), 'jpeg': f'ffmpeg mjpeg 4:2:0 -q:v {QV}'}


def _ask(prov, data, n, model, effort, env):
    import anthropic
    use = {'in': 0, 'out': 0}; billed = None; error = None; answer = None
    try:
        client = anthropic.Anthropic(api_key=env[prov['key']], default_headers=prov['headers'] or None, max_retries=prov['retries'], timeout=180,
                                     **({'base_url': prov['base_url']} if prov['base_url'] else {}))
        content = [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': data}},
                   {'type': 'text', 'text': f'This sheet has {n} moment{"s" if n > 1 else ""}. Sort each one.'}]
        for k in range(3):
            try:
                # No forced tool_choice: Roteo answers 503 "overloaded" at once to every request that forces a tool (3 December
                # 2026, with and without effort; "auto" answered in 1.7 s), and the SDK's retries then spent minutes a sheet.
                raw = client.messages.with_raw_response.create(model=model, max_tokens=4000, system=BRIEF, tools=[TOOL],
                                                               messages=[{'role': 'user', 'content': content}], output_config={'effort': effort})
                r = raw.parse(); b = raw.headers.get('x-roteo-cost-usd'); billed = float(b) if b is not None else None
                use['in'] += r.usage.input_tokens; use['out'] += r.usage.output_tokens
                answer = next((blk.input for blk in r.content if blk.type == 'tool_use' and blk.name == 'marks'), None)
                error = None if answer is not None else 'no tool answer'
                break
            except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as e:
                error = f"{type(e).__name__} {getattr(e, 'status_code', '')}"; time.sleep(10 * (k + 1))
    except Exception as e:
        error = f"{type(e).__name__}: {getattr(e, 'status_code', '')} {str(e)[:600]}"
    table = prov['price']; pin, pout = table.get(model, table[sr.MODEL])[:2]
    cost = billed if billed is not None else use['in'] / 1e6 * pin + use['out'] / 1e6 * pout
    return answer, round(cost, 5), use, error


def read_marks(video, times, far_xy, model=sr.MODEL, effort='low', tmp='/tmp/triage-sheet.jpg', env=None):
    """Up to four marks of one film: one sheet, one call. Never raises. A sheet no provider answers leaves every mark
    "maybe" (so a failure never drops a serve) with `error` set."""
    env = os.environ if env is None else env
    times = [float(t) for t in times]
    facts = sheet(video, times, far_xy, tmp)
    data = base64.standard_b64encode(open(tmp, 'rb').read()).decode(); os.remove(tmp)
    spent, failures = 0.0, []
    for prov in sr.providers(env):
        answer, cost, use, error = _ask(prov, data, len(times), model, effort, env)
        spent += cost
        if error is None:
            return {'marks': parse_marks(answer, times), 'cost': round(spent, 5), 'provider': prov['name'], 'usage': use, 'sheet': facts, 'failures': failures, 'error': None}
        failures.append({'provider': prov['name'], 'error': error})
    return {'marks': parse_marks(None, times), 'cost': round(spent, 5), 'provider': None, 'usage': None, 'sheet': facts, 'failures': failures, 'error': 'no provider answered'}
