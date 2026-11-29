"""The serve that starts each clip's point, read from the picture by a model (the owner, 28 November 2026, after the
trials: "2", the Opus reader). The sound alone opens most clips of a whole film 9 to 32 s before the serve (the knocks,
bounces and talk before a point sound like a rally) or after it; the picture rules tried on 25 serves marked by eye
(the last run of hits, of ball flights, of still feet; a bounce at the feet and a swing) were all worse. One sheet per
moment to a small model was wrong most of the time. A reader that scans the clip, zooms on the moment before the rally
and checks that the receiver plays the ball found 4 of 6 serves right and none wrong, at $0.15 a clip (Opus, effort
medium); where it is not sure it says nothing, and the clip keeps the sound's opening.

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
VIEWS = {'full': 'scale=480:-2', 'near': 'crop=1920:760:0:320,scale=480:-2', 'far': 'crop=960:360:480:200,scale=480:-2'}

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

The tool `frames` gives one sheet of up to 24 frames, each labelled with its time in hundredths of a second
(12345 = 123.45 s). Work like this:
1. Scan the clip from its start to the point's last shot at 1 frame a second ("full" view), to see where play stops and
   starts, and where the players take serve places.
2. Zoom on the moment just before the rally begins: 5 to 10 frames a second over 2 to 4 s, "near" or "far" view, and
   find the CONTACT of the serve. Check that the receiver plays the ball after it; if not, it was a feed: look later.
3. If the clip starts inside a rally that is already running (players already moving and hitting at its first frames,
   with no serve before), the clip has no serve: say so.
Use at least 5 sheets before you answer, and at most 14. Finish by calling `answer` once."""

TOOLS = [
    {'name': 'frames', 'description': 'A sheet of video frames, each labelled with its time in hundredths of a second.',
     'input_schema': {'type': 'object', 'properties': {'t': {'type': 'number', 'description': 'start, seconds'}, 'dur': {'type': 'number', 'description': 'seconds'},
                                                       'fps': {'type': 'number', 'description': 'frames a second, 0.5 to 15; 24 frames at most'},
                                                       'view': {'type': 'string', 'enum': ['full', 'near', 'far']}}, 'required': ['t', 'dur', 'fps', 'view'], 'additionalProperties': False}},
    {'name': 'answer', 'description': 'The serve that starts the point shown, or none. Call once, at the end.',
     'input_schema': {'type': 'object', 'properties': {'serve_t': {'type': ['number', 'null'], 'description': 'the contact time in seconds, or null when the clip has no serve'},
                                                       'end': {'type': ['string', 'null'], 'enum': ['near', 'far', None]}, 'confidence': {'type': 'number'}, 'why': {'type': 'string'}},
                      'required': ['serve_t', 'end', 'confidence', 'why'], 'additionalProperties': False}},
]
PRICE = {'claude-opus-5-5': (4.0, 20.0, 5.0, 0.20), 'claude-sonnet-5-5': (2.0, 10.0, 2.5, 0.10)}      # $ per 1M: in, out, cache write, cache read
# Roteo's prices (its live list, 29 November 2026): a cache write costs twice the input; the cache read of Opus 5.5 is
# not listed, so it is taken as a tenth of the input, as at Anthropic. Check it against the wallet after a run.
ROTEO_PRICE = {'claude-opus-5-5': (0.65, 3.10, 1.30, 0.065), 'claude-sonnet-5-5': (0.35, 1.55, 0.70, 0.035)}
ROTEO_URL = 'https://api.roteo.ai'
# Roteo's gateway answers 403 "This gateway currently supports Claude Code only." to any other user agent, its own SDK
# example included: a leftover check, not a rule. Its developer asked us on 29 November 2026 to send a Claude Code user
# agent until the fix, about two weeks later. Take this out when a request without it answers 200.
ROTEO_USER_AGENT = 'claude-cli/2.1.251 (external, cli)'
# Roteo refuses a request body over about 4.5 MB (413; 3.5 MB passes, 5.3 MB does not, 29 November 2026). The reader
# sends every sheet again in each turn, so on Roteo each sheet gets a share of this budget (see sheet_cap).
ROTEO_MAX_BODY = 3_300_000
QUALITIES = (5, 8, 11, 14, 17, 20, 23, 26, 29, 31)     # ffmpeg -q:v, best first
# Roteo answers 429 with a retry-after of 1 to 3 s from about 2 requests at a time (29 November 2026: 24 of 24 passed
# one at a time, 16 of 24 two at a time, 6 of 24 four at a time). The SDK waits as retry-after says; more retries let
# a busy minute pass instead of handing the clip to Anthropic.
ROTEO_RETRIES = 8


def providers(env=None):
    """The providers to ask, in order: Roteo when its key is set, then Anthropic when its key is set. Pure."""
    env = os.environ if env is None else env; out = []
    if env.get('ROTEO_API_KEY'): out.append({'name': 'roteo', 'base_url': ROTEO_URL, 'key': 'ROTEO_API_KEY', 'price': ROTEO_PRICE,
                                             'headers': {'User-Agent': ROTEO_USER_AGENT}, 'max_body': ROTEO_MAX_BODY, 'retries': ROTEO_RETRIES})
    if env.get('ANTHROPIC_API_KEY'): out.append({'name': 'anthropic', 'base_url': None, 'key': 'ANTHROPIC_API_KEY', 'price': PRICE,
                                                 'headers': {}, 'max_body': None, 'retries': 2})
    return out


def sheet_cap(max_body, sent, calls):
    """The most bytes the next sheet's JPEG may take, so that every later turn still fits under max_body; None means no
    limit. `sent`: base64 bytes of the sheets already in the conversation; `calls`: sheets so far. The next sheet and all
    later ones share what is left (0.3 MB kept for the text), and base64 makes a file 4/3 larger. Pure."""
    if not max_body: return None
    left = max_body - 300_000 - sent
    return max(0, int(left / max(1, MAX_SHEETS - calls) * 3 / 4))


def sheet(video, t, dur, fps, view, out, max_bytes=None):
    """One sheet of frames as a JPEG at `out`: quality 5, or the best quality under max_bytes."""
    fps = max(0.5, min(float(fps), 15.0)); n = max(1, min(24, int(float(dur) * fps))); cols = 6 if n > 12 else 4; rows = -(-n // cols)
    lab = "drawtext=text='%{eif\\:(t+" + f"{max(0.0, float(t)):g}" + ")*100\\:d}':x=5:y=5:fontsize=22:fontcolor=yellow:box=1:boxcolor=black"
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{max(0.0, float(t)):g}', '-i', video, '-t', f'{n / fps + 0.05:g}', '-vf',
                        f"fps={fps:g},{VIEWS.get(view, VIEWS['full'])},{lab},tile={cols}x{rows}", '-frames:v', '1', '-q:v', str(QUALITIES[0]), out], capture_output=True, text=True)
    if max_bytes and os.path.exists(out) and os.path.getsize(out) > max_bytes:
        # too big: encode the sheet image again at lower qualities; the video is decoded only once (a decode per try made
        # a clip three times slower, 29 November 2026)
        src = out + '.best.jpg'; os.replace(out, src)
        for q in QUALITIES[1:]:
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-q:v', str(q), out], capture_output=True)
            if os.path.exists(out) and os.path.getsize(out) <= max_bytes: break
        os.remove(src)
    return n, r.stderr[-300:]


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
                                     **({'base_url': prov['base_url']} if prov['base_url'] else {}))
        for _ in range(MAX_SHEETS + 3):
            r = None
            for k in range(4):
                try:
                    r = client.messages.create(model=model, max_tokens=16000, system=BRIEF, tools=TOOLS, messages=msgs,
                                               output_config={'effort': effort}, cache_control={'type': 'ephemeral'}); break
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
                cap = sheet_cap(prov['max_body'], sent, calls - 1)
                if cap is not None and cap < 60_000:      # no room left for a readable sheet under the provider's limit
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': 'No more sheets: call answer now.', 'is_error': True}); continue
                n, err = sheet(video, blk.input['t'], blk.input['dur'], blk.input['fps'], blk.input.get('view', 'full'), tmp, max_bytes=cap)
                if os.path.exists(tmp) and os.path.getsize(tmp) > 1000:
                    data = base64.standard_b64encode(open(tmp, 'rb').read()).decode(); os.remove(tmp); sent += len(data)
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': [
                        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': data}}, {'type': 'text', 'text': f'{n} frames'}]})
                else: out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': f'no frames: {err}', 'is_error': True})
            msgs.append({'role': 'user', 'content': out})
            if result is not None: break
    except Exception as e:          # an error, an empty wallet, no network: the next provider gets the clip
        error = f"{type(e).__name__}: {getattr(e, 'status_code', '')} {str(e)[:120]}"
        print('serve reader failed on', prov['name'], error, flush=True)
    table = prov['price']; pin, pout, pcw, pcr = table.get(model, table[MODEL])
    cost = use['in'] / 1e6 * pin + use['out'] / 1e6 * pout + use['cw'] / 1e6 * pcw + use['cr'] / 1e6 * pcr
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
