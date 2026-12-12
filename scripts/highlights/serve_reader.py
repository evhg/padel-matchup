"""The serve that starts each clip's point, read from the picture by a model (the owner, 28 November 2026, after the
trials: "2", the Opus reader). The sound alone opens most clips of a whole film 9 to 32 s before the serve (the knocks,
bounces and talk before a point sound like a rally) or after it; the picture rules tried on 25 serves marked by eye
(the last run of hits, of ball flights, of still feet; a bounce at the feet and a swing) were all worse. One sheet per
moment to a small model was wrong most of the time. A reader that scans the clip, zooms on the moment before the rally
and checks that the receiver plays the ball found 4 of 6 serves right and none wrong, at $0.15 a clip (Opus, effort
medium); where it is not sure it says nothing, and the clip keeps the sound's opening.

It reads the 4K film (the owner, 30 November 2026: "Stop using 1080p, unless you can prove the result is as reliable
as using the 4k resolution"). On the 24 marked clips through Roteo, the reader on real 4K pixels at up to 60 fps found
the serve time within 0.5 s in 16 of 20 serves and within 3 frames (0.05 s) in 12; the same reader on the 1080p
30 fps proxy, 15 and 7. Right and used: 14 against 11; wrong and used: 4 against 3. Its wrong answers take the serve of
another point or a later hit, not a blurred contact.

`read_clip` asks the model through Roteo first (the owner, 29 November 2026: "use roteo API instead but keep an eye out
on reliability"; the key is the Modal secret "roteo-secret") and through Anthropic when Roteo gives no answer (the Modal
secret "anthropic-secret"). Each answer names the provider that gave it and the failures before it, so the reel's clock
shows how reliable each one is. `apply_serves` is pure: it moves a clip's
opening to SERVE_LEAD before the serve the reader found, when the serve is inside the clip and at least BEFORE_LAST
before the point's last shot.
"""
import base64, json, os, re, subprocess, time

MODEL = 'claude-opus-5-5'
EFFORT = 'medium'
MAX_SHEETS = 14
MIN_SHEETS = 5
SERVE_LEAD = 1.5        # the clip opens this long before the serve: the bounce and the hit
BEFORE_LAST = 3.0       # a "serve" this close to the last shot is not the serve of the point
MIN_CONFIDENCE = 0.5

BRIEF = """You find the SERVE that starts the point shown in a clip of a padel doubles match. The video is from one phone
behind the middle of the NEAR back glass.

A serve: a player stands behind the service line in their own half, still for a moment, bounces the ball on the floor
beside the feet, and hits it UNDERHAND (racket below the waist) diagonally over the net, while the other three wait in
their places. The receiver then plays the ball and a rally follows. A near server is big and often partly out of the
picture at the bottom or a side; a far server is small (use the "far" view).
NOT a serve: sending or knocking the ball back to the server between points (nobody plays it back; the server catches
it), a shot in a running rally, bouncing the ball while walking, juggling, a warm-up hit.

There are ALWAYS four players in a point, two in each half. The far pair is small in the "full" view: if you see only
two players, look at the far half with the "far" view before you decide anything. The far half also holds people of
other courts behind the glass; the players of this court are inside its lines.

The video is the 4K film: 3840x2160 pixels, 60 frames a second. The tool `frames` gives one sheet of frames, each
labelled with its time in hundredths of a second (12345 = 123.45 s). Two views:
- "full": the whole frame, shrunk to 640x360 (1/6), at most 12 frames a sheet. Thin grid lines mark every 480 pixels
  of the 4K frame, so you can read positions for a box: the first vertical line is x=480, the first horizontal y=480.
- "box": a box of the 4K frame that you choose (x, y, w, h in 4K pixels), at its REAL pixels when it fits in
  2560x1440 (a 640x360 box gives 16 frames a sheet, a 960x540 box 4, a 1280x720 box 2). Use a tight box around the
  server and the ball to see the contact sharply.
Only the newest two sheets stay in the conversation; older ones are removed to keep each request small. So after each
sheet, write down in one or two lines what you saw (times, who stands where, the ball) before you ask for the next.
Work like this:
1. Scan the clip from its start to the point's last shot at 1 frame a second ("full" view), to see where play stops and
   starts, and where the players take serve places.
2. Zoom with a "box" on the server just before the rally begins: 10 to 15 frames a second over 1 to 2 s, then up to 60
   frames a second over 0.2 to 0.4 s, and find the CONTACT of the serve. Check that the receiver plays the ball after
   it; if not, it was a feed: look later.
3. If the clip starts inside a rally that is already running (players already moving and hitting at its first frames,
   with no serve before), the clip has no serve: say so.
Use at least 5 sheets before you answer, and at most 14. Finish by calling `answer` once."""

TOOLS = [
    {'name': 'frames', 'description': 'A sheet of video frames, each labelled with its time in hundredths of a second.',
     'input_schema': {'type': 'object', 'properties': {'t': {'type': 'number', 'description': 'start, seconds'}, 'dur': {'type': 'number', 'description': 'seconds'},
                                                       'fps': {'type': 'number', 'description': 'frames a second, 0.5 to 60'},
                                                       'view': {'type': 'string', 'enum': ['full', 'box']},
                                                       'x': {'type': 'integer'}, 'y': {'type': 'integer'}, 'w': {'type': 'integer'}, 'h': {'type': 'integer'}},
                      'required': ['t', 'dur', 'fps', 'view'], 'additionalProperties': False}},
    {'name': 'answer', 'description': 'The serve that starts the point shown, or none. Call once, at the end.',
     'input_schema': {'type': 'object', 'properties': {'serve_t': {'type': ['number', 'null'], 'description': 'the contact time in seconds, or null when the clip has no serve'},
                                                       'end': {'type': ['string', 'null'], 'enum': ['near', 'far', None]}, 'confidence': {'type': 'number'}, 'why': {'type': 'string'}},
                      'required': ['serve_t', 'end', 'confidence', 'why'], 'additionalProperties': False}},
]
PRICE = {'claude-opus-5-5': (4.0, 20.0, 5.0, 0.20), 'claude-sonnet-5-5': (2.0, 10.0, 2.5, 0.10)}      # $ per 1M: in, out, cache write, cache read
# Roteo's prices as it bills them (x-roteo-cost-usd on calls of known size, 30 November 2026): Opus 5.5 input 0.51,
# output 2.42, cache write 1.01 (twice the input, the same for 5 minutes and 1 hour), cache read 0.039, and at least
# $0.001 a request (Sonnet: its list price times the same 0.78, not measured). Only an estimate for a call without
# the header; the reader reports the billed figure.
ROTEO_PRICE = {'claude-opus-5-5': (0.51, 2.42, 1.01, 0.039), 'claude-sonnet-5-5': (0.27, 1.21, 0.55, 0.021)}
# media.roteo.ai takes request bodies up to 32 MB with the same key (Roteo, 30 November 2026); api.roteo.ai refuses
# anything over 4 MB (413). This file said api.roteo.ai until 3 December 2026, three days after the roadmap, an X article
# and a Substack post said media: 43 of 44 point-reader requests then got 413. Measured on 3 December 2026: 9.5 MB to
# media answered in 3.9 s ($0.006); the same request to api got 413. test_serve_reader.py fails if this goes back.
ROTEO_URL = 'https://media.roteo.ai'
# Roteo's gateway answers 403 "This gateway currently supports Claude Code only." to any other user agent, its own SDK
# example included: a leftover check, not a rule. Its developer asked us on 29 November 2026 to send a Claude Code user
# agent until the fix, about two weeks later. Take this out when a request without it answers 200.
ROTEO_USER_AGENT = 'claude-cli/2.1.251 (external, cli)'
# A conversation sends its earlier sheets again in each turn, so `prune` keeps only the newest sheets that fit in the
# provider's budget, and one sheet is SHEET_MAX bytes at most. Both services take 32 MB; the budget keeps the cost of a
# turn down, not under a limit.
ROTEO_MAX_BODY = 12_000_000
ANTHROPIC_MAX_BODY = 12_000_000
SHEET_MAX = 1_200_000
# Roteo answers 429 with a retry-after of 1 to 3 s from about 2 requests at a time (29 November 2026: 24 of 24 passed
# one at a time, 16 of 24 two at a time, 6 of 24 four at a time). The SDK waits as retry-after says; more retries let
# a busy minute pass instead of handing the clip to Anthropic.
ROTEO_RETRIES = 8
READER_TIMEOUT_S = float(os.environ.get('READER_TIMEOUT_S', 180.0))   # hard per-request HTTP timeout (prevents 60+ min hangs)


def providers(env=None):
    """The providers to ask, in order (owner decision, 12 December 2026): Anthropic direct API first when its key
    is set, then Roteo as fallback when its key is set. Pure."""
    env = os.environ if env is None else env; out = []
    timeout_s = float(env.get('READER_TIMEOUT_S') or READER_TIMEOUT_S)
    if env.get('ANTHROPIC_API_KEY'):
        ah = {'anthropic-workspace-id': env['ANTHROPIC_WORKSPACE_ID']} if env.get('ANTHROPIC_WORKSPACE_ID') else {}
        out.append({'name': 'anthropic', 'base_url': None, 'key': 'ANTHROPIC_API_KEY', 'price': PRICE,
                    'headers': ah, 'max_body': ANTHROPIC_MAX_BODY, 'retries': 2, 'timeout': timeout_s})
    if env.get('ROTEO_API_KEY'):
        out.append({'name': 'roteo', 'base_url': ROTEO_URL, 'key': 'ROTEO_API_KEY', 'price': ROTEO_PRICE,
                    'headers': {'User-Agent': ROTEO_USER_AGENT}, 'max_body': ROTEO_MAX_BODY, 'retries': ROTEO_RETRIES, 'timeout': timeout_s})
    return out


def layout(view, box=None):
    """The ffmpeg filter and the tiles of a sheet. "full": the whole 4K frame at 640x360 (1/6) with a grid line every
    480 px, 12 tiles at most. "box": the box of the 4K frame at its real pixels when it fits in 2560x1440, else shrunk to
    fit; as many tiles as fit, 24 at most. Returns (filter, tile w, tile h, cols, rows, most tiles, note). Pure."""
    if view == 'box' and box and all(k in box for k in ('x', 'y', 'w', 'h')):
        w = max(64, min(int(box['w']), 3840)); h = max(36, min(int(box['h']), 2160))
        x = max(0, min(int(box['x']), 3840 - w)); y = max(0, min(int(box['y']), 2160 - h))
        sc = min(1.0, 2560 / w, 1440 / h); tw, th = int(w * sc) // 2 * 2, int(h * sc) // 2 * 2
        cols = max(1, 2560 // tw); rows = max(1, 1440 // th)
        vf = f'crop={w}:{h}:{x}:{y}' + (f',scale={tw}:{th}' if sc < 1 else '')
        note = f'box {w}x{h} at {x},{y}, ' + ('real pixels' if sc >= 1 else f'shrunk to {int(sc * 100)}% to fit')
        return vf, tw, th, cols, rows, min(24, cols * rows), note
    return 'drawgrid=w=480:h=480:t=3:c=white@0.35,scale=640:360', 640, 360, 4, 3, 12, 'full frame at 1/6'


GONE = {'type': 'text', 'text': '[this sheet was removed to keep the request small]'}


def prune(msgs, budget, max_images=None):
    """Keep the images of the newest sheets whose base64 fits in `budget` bytes (and at most `max_images` sheets when set),
    replacing older ones with a short text so a request stays small. Changes msgs in place; returns the bytes kept."""
    kept = 0
    kept_imgs = 0
    for m in reversed(msgs):
        if m['role'] != 'user' or not isinstance(m['content'], list): continue
        for i in range(len(m['content']) - 1, -1, -1):
            blk = m['content'][i]
            if not isinstance(blk, dict): continue
            if blk.get('type') == 'image':
                size = len(blk['source']['data'])
                if kept + size <= budget and (max_images is None or kept_imgs < max_images):
                    kept += size
                    kept_imgs += 1
                else:
                    m['content'][i] = dict(GONE)
                continue
            if blk.get('type') != 'tool_result' or not isinstance(blk.get('content'), list): continue
            imgs = [c for c in blk['content'] if isinstance(c, dict) and c.get('type') == 'image']
            if not imgs: continue
            size = sum(len(c['source']['data']) for c in imgs)
            if kept + size <= budget and (max_images is None or kept_imgs + len(imgs) <= max_images):
                kept += size
                kept_imgs += len(imgs)
                continue
            blk['content'] = [c if not (isinstance(c, dict) and c.get('type') == 'image') else dict(GONE) for c in blk['content']]
    return kept


_SIZES = {}


def _size(video):
    """The film's width and height (ffprobe), once for each file."""
    if video not in _SIZES:
        o = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', video],
                           capture_output=True, text=True).stdout.strip().split(',')
        _SIZES[video] = tuple(int(v) for v in o[:2]) if len(o) >= 2 and all(v.isdigit() for v in o[:2]) else None
    return _SIZES[video]


def sheet(video, t, dur, fps, view, out, box=None, max_bytes=SHEET_MAX):
    """One sheet of the 4K film as a JPEG at `out` (`layout`), at JPEG quality 2 (about 95) or the best quality under
    max_bytes. Returns (frames, note)."""
    fps = max(0.5, min(float(fps), 60.0)); t = max(0.0, float(t))
    vf, tw, th, cols, rows, cap, note = layout(view, box)
    if _size(video) != (3840, 2160): vf = 'scale=3840:2160,' + vf       # a film that is not 4K keeps the 4K coordinates
    n = max(1, min(cap, int(float(dur) * fps))); cols = min(cols, n); rows = -(-n // cols)
    fs = max(16, min(28, tw // 14))
    lab = "drawtext=text='%{eif\\:(t+" + f"{t:g}" + ")*100\\:d}':x=4:y=4:fontsize=" + str(fs) + ":fontcolor=yellow:box=1:boxcolor=black"
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{t:g}', '-i', video, '-t', f'{n / fps + 0.05:g}', '-vf',
                        f"fps={fps:g},{vf},{lab},tile={cols}x{rows}", '-frames:v', '1', '-q:v', '2', out], capture_output=True, text=True)
    if max_bytes and os.path.exists(out) and os.path.getsize(out) > max_bytes:
        # too big: encode the sheet image again at lower qualities; the video is decoded only once (a decode per try made
        # a clip three times slower, 29 November 2026)
        src = out + '.best.jpg'; os.replace(out, src)
        for q in (3, 4, 5, 6, 8, 10, 12):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-q:v', str(q), out], capture_output=True)
            if os.path.exists(out) and os.path.getsize(out) <= max_bytes: break
        os.remove(src)
    return n, note + (f'; {r.stderr[-200:]}' if r.stderr else '')


def read_clip(video, a, b, last_t, model=MODEL, effort=EFFORT, tmp='/tmp/serve-sheet.jpg', env=None):
    """One clip: the reader's answer (or None), what it cost, the provider that answered and the failures before it.
    Never raises. A provider that gives no answer (an error, no network, an empty wallet) hands the clip to the next one,
    which starts the clip again; with no provider left the clip keeps the sound's opening."""
    failures = []; spent = 0.0; sheets = 0
    for prov in providers(env):
        r = _read_with(prov, video, a, b, last_t, model, effort, tmp, env)
        spent += r['cost']; sheets += r['sheets']
        if r['error'] is None:          # the provider worked, even when the model found no answer
            return {**r, 'cost': round(spent, 4), 'sheets': sheets, 'provider': prov['name'], 'failures': failures}
        failures.append({'provider': prov['name'], 'error': r['error']})
    return {'result': None, 'sheets': sheets, 'usage': None, 'cost': round(spent, 4), 'provider': None, 'failures': failures}


def _read_with(prov, video, a, b, last_t, model, effort, tmp, env):
    import anthropic
    env = os.environ if env is None else env
    task = (f"The clip runs from {a:.2f} s to {b:.2f} s. The point it shows ends with its last shot at about {last_t:.2f} s. "
            "Find the serve that starts this point, or say the clip has none.")
    msgs = [{'role': 'user', 'content': task}]; use = {'in': 0, 'out': 0, 'cw': 0, 'cr': 0}; calls = 0; result = None; error = None; sent = 0
    try:
        client = anthropic.Anthropic(api_key=env[prov['key']], default_headers=prov['headers'] or None, max_retries=prov['retries'],
                                     timeout=float(prov.get('timeout', READER_TIMEOUT_S)),
                                     **({'base_url': prov['base_url']} if prov['base_url'] else {}))
        for _ in range(MAX_SHEETS + 3):
            prune(msgs, prov['max_body'] - 300_000); r = None
            for k in range(4):
                try:
                    raw = client.messages.with_raw_response.create(model=model, max_tokens=16000, system=BRIEF, tools=TOOLS, messages=msgs,
                                                                   output_config={'effort': effort}, cache_control={'type': 'ephemeral'})
                    r = raw.parse(); billed = raw.headers.get('x-roteo-cost-usd')
                    if billed is not None: use['billed'] = use.get('billed', 0.0) + float(billed)
                    else: use['unbilled'] = use.get('unbilled', 0) + 1
                    break
                except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as e:
                    error = f'{type(e).__name__}'; time.sleep(15 * (k + 1))
            if r is None: break
            error = None            # a retry that came through clears the error before it
            u = r.usage; use['in'] += u.input_tokens; use['out'] += u.output_tokens
            use['cw'] += u.cache_creation_input_tokens or 0; use['cr'] += u.cache_read_input_tokens or 0
            msgs.append({'role': 'assistant', 'content': r.content})
            if r.stop_reason != 'tool_use': break
            out = []
            for blk in r.content:
                if blk.type != 'tool_use': continue
                if blk.name == 'answer' and calls < MIN_SHEETS:
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': f'Too early: you used {calls} sheets. Look again (at least {MIN_SHEETS}), then answer.', 'is_error': True}); continue
                if blk.name == 'answer':
                    result = blk.input; out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': 'ok'}); continue
                calls += 1
                if calls > MAX_SHEETS:
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': 'No more sheets: call answer now.', 'is_error': True}); continue
                n, err = sheet(video, blk.input['t'], blk.input['dur'], blk.input['fps'], blk.input.get('view', 'full'), tmp, box=blk.input)
                if os.path.exists(tmp) and os.path.getsize(tmp) > 1000:
                    data = base64.standard_b64encode(open(tmp, 'rb').read()).decode(); os.remove(tmp); sent += len(data)
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': [
                        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': data}}, {'type': 'text', 'text': f'{n} frames, {err}'}]})
                else: out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': f'no frames: {err}', 'is_error': True})
            msgs.append({'role': 'user', 'content': out})
            if result is not None: break
    except Exception as e:          # an error, an empty wallet, no network: the next provider gets the clip
        error = f"{type(e).__name__}: {getattr(e, 'status_code', '')} {str(e)[:600]}"
        print('serve reader failed on', prov['name'], error, flush=True)
    table = prov['price']; pin, pout, pcw, pcr = table.get(model, table[MODEL])
    cost = use['in'] / 1e6 * pin + use['out'] / 1e6 * pout + use['cw'] / 1e6 * pcw + use['cr'] / 1e6 * pcr
    if 'billed' in use and not use.get('unbilled'): use['estimate'] = round(cost, 4); cost = use['billed']   # Roteo's x-roteo-cost-usd
    return {'result': result, 'sheets': calls, 'usage': use, 'cost': round(cost, 4), 'error': error if result is None else None, 'image_mb': round(sent / 1e6, 2)}


def apply_serves(points, windows, answers):
    """Move each clip's opening to SERVE_LEAD before the serve its reader found. `points`: points.json's list (None or a
    dict with an id "c<n>", start_t, serve_t, last_t); `windows`: {n: (a, b)}; `answers`: {id: the reader's answer}. A
    serve outside the clip, too near the last shot, or with a confidence under MIN_CONFIDENCE changes nothing. Pure but
    for the change in place; answers the ids it moved."""
    moved = []
    for p in points:
        if not isinstance(p, dict) or 'id' not in p: continue
        ans = answers.get(p['id']) or {}
        t = ans.get('serve_t'); conf = ans.get('confidence') or 0
        a, b = windows.get(int(p['id'][1:]), (None, None))
        if t is None or a is None or conf < MIN_CONFIDENCE: continue
        t = float(t)
        if not a <= t <= p['last_t'] - BEFORE_LAST: continue
        p['serve_t'] = round(t, 2); p['start_t'] = round(max(a + 0.05, t - SERVE_LEAD), 2); p['serve_by'] = 'reader'
        moved.append(p['id'])
    return moved
