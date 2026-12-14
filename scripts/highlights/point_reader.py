"""The point-end reader for production: how a padel point ended, from the 4K film (roadmap item 5, building block
"decide how each point ended"). Claude Opus answers the referee's three questions with crops of real 4K pixels and
the sound; `point_end.decide` (not the model) applies the rules. The method is the Mac's recipe
(scripts/pointend/RECIPE.md on mac/pointend: steps, the ten rules, the sound test of rule 10), made into one agent
that runs alone on Roteo, with Anthropic as the fallback (`serve_reader.providers`).

usage (a test):  read_point(video, serve_t, dead_t, last_hit_t, env) -> {'result': {...}, 'cost', 'sheets', ...}
The answer: last ('near' | 'far' | 'unsure'), touch (point_end.TOUCHES or 'unsure'), returned (bool or None), sure
('low' | 'medium' | 'high'), why. The caller maps 'near' to a team (the serve end tells which pair is near) and calls
`decide`. A 'low' answer counts as "not sure": on the Mac all 4 wrong held-out answers were 'low'.
"""
import base64, json, os, subprocess, time
import numpy as np
import serve_reader as sr

MAX_SHEETS = 12
MIN_SHEETS = 3
# Version 2 (2 December 2026): the first test spent most of its 12 sheets looking for the end of the point (31 of 38
# answers at the cap, 28 "low"). Now two sheets come ready in the first message: the end of the point, and the last hit
# when the sound gives one. The agent's own sheets go on real-pixel boxes.
PREPARED = True
KNOCK_OVER = 9.0          # dB over the 0.4 s median (rule 10)
KNOCK_DECAY_MS = 300      # falls 15 dB within this time (rule 10)

BRIEF = """You are the referee of one point of a padel doubles match, filmed by one phone behind the middle of the NEAR
back glass (4K, 60 frames a second). The point is over. Answer three questions about how it ended; a rule then gives
the winner, so answer what you SEE and HEAR, never who you think won.

1. last: which pair hit the ball last, the "near" pair (big, close to the camera) or the "far" pair (small, beyond
   the net)?
2. touch: after that last hit, what did the ball touch FIRST?
   - "net": the net, and it stayed on the hitter's side (a ball that clips the net and goes over is "floor_in");
   - "wall_direct": the glass or the fence on the full, before any bounce in the other half;
   - "floor_out": the floor outside the court (through a door or an open side), or the hitter's own half;
   - "floor_in": the floor of the other half;
   - "player": the body of a player of the other pair before a bounce.
3. returned: only for "floor_in": did the other pair play the ball back before its second bounce (true), or not (false)?
   A ball that bounces and then hits the glass or the fence is still in play: only the second bounce counts.
Say "unsure" (or null) when you cannot see it, and set sure honestly:
- "high": you directly saw the last hit AND the ending contact (net rebound, clear second bounce, or ball hitting glass/fence before bouncing) in 4K box crops, AND the players' reaction agrees.
- "medium": the ending is clearly supported by 4K crops plus matching player out-call gesture or knock sound, even if one frame was partly occluded.
- "low": you did NOT clearly see the ending contact (bounce, net, or glass) and are guessing only from players celebrating, relaxing, or walking. Never set "medium" or "high" from body language alone without a seen contact or explicit out-call gesture.
A wrong sure answer costs much more than an "unsure": the score is also checked against the final set scores.

The tool `frames` gives a sheet of frames, each labelled with its time in hundredths of a second (12345 = 123.45 s).
- "full": the whole frame shrunk to 640x360 (1/6), up to 12 frames, with thin grid lines every 480 px of the 4K frame
  (the first vertical line is x=480, the first horizontal y=480), to place a box.
- "box": a box of the 4K frame (x, y, w, h in 4K pixels) at its REAL pixels when it fits in 2560x1440 (640x360 gives
  16 frames a sheet, 768x432 gives 9, 960x540 gives 4). Use boxes for every decision.
Only the newest two sheets stay in the conversation: after each sheet write one or two lines of what you saw.
The tool `knocks` lists the sound events of a span: time, dB over the 0.4 s median, the decay time, and KNOCK when it
passes the knock test (9 dB or more, 15 dB decay within 300 ms).

Work like this:
1. The first message already holds the end of the point in the "full" view (and the last hit, when the sound gives
   one): start from them, do not scan again. The given end is often 1 to 4 s late. Find the LAST real shot: the
   players stop and relax 0.3 to 1 s after it, and someone may catch the ball in the hand (then the point was already
   over).
2. Zoom with boxes on that last hit (who swings, at 10 to 20 frames a second), then follow the ball along its path to
   where it ends: at the net foot, along the floor, at the far back glass foot, down to the bottom of the frame.
3. Ask `knocks` from the last hit to 2.5 s after it.
4. Check the reactions, from the last hit to 3 s after it (a high five or a raised fist: that pair won; a player who
   points a finger UP or raises a free hand: he calls the ball OUT; a pair that walks to its next places without a
   word accepts the call). When the ball's path at the glass or fence is not clear in your crops, the players' call
   DECIDES (the owner, 3 December 2026): a lob that drops at the far back glass, slides down it, or seems to bounce
   within a few pixels of the glass foot, and a player of the receiving pair points up or catches it calmly = the
   ball was out: "wall_direct", sure "medium", and say in why that the players called it.

Rules learnt on our films (each one fixed a wrong answer):
- A far shot that grows fast and leaves the frame at the bottom with no bounce in the near half went into the near back
  glass (the camera's glass): "wall_direct". A near touch after it does not count.
- A far ball that reaches the near glass usually bounced first: say "wall_direct" only when the floor crops along the
  whole path show no ball on the floor AND the near pair's reaction 0.5 to 2 s after the dead moment confirms OUT (if
  they slump or turn away without calling OUT, it bounced in: "floor_in", returned false).
- Before answering "floor_in" with returned false, verify which pair struck that last shot on a 10 to 20 fps box: a
  second bounce on the near floor is always last "far" (never "near"), and a second bounce on the far floor is always
  last "near".
- A hitter and the ball's bounce in the same half: the ball went into the net.
- Net side: a ball in the air shows above its ground point. Measure in one crop: a ball 60 px or more below the line
  of the net's foot is on the near side; 20 px or less cannot tell the side: follow the ball after the bounce.
- Calling "net" on a far shot: a soft drop or low scoop that clears the net can bounce right beside the net foot behind
  the net mesh. Call "net" only when you see the ball rebound back into the far half or shake the net tape (with hit
  timing matching `knocks` and any far-ball track), AND the players' reaction 0.5 to 2 s later confirms the far pair
  lost; if the ball drops within 20 px of the net foot with no clear net rebound and no reaction settles who won, set
  sure to "low".
- A ball seen in front of the side mesh is no proof of a fence touch or of out; it can fly along the side in the air.
  Say so only when the ball changes direction at the fence or is seen beyond it.
- A net player whose racket meets the ball, after which the ball drops at his feet, volleyed into the net.
- A still ball in a corner or at the net foot is a loose ball: follow the moving ball.
- Sound: a far shot, then a KNOCK 0.3 to 2 s later with no swing at that moment and no bounce in the crops before it =
  "wall_direct" into the near glass. A knock after a bounce the crops show = a bounced ball that then hit a near fence
  or glass: keep "floor_in". No knock proves nothing (a ball on the far glass is not heard). Racket hits are events
  too: check the frames at a knock's time.
- If NO real point is played in the clip (empty court with nearby-court sound, players stretching or walking between points,
  players tapping rackets or chatting at the net, or picking up loose balls with no rally), answer last "none", touch
  "no_play", returned null, sure "high" (or "medium"), and say what you saw in why.
Use at least 3 sheets and at most 12. Finish by calling `answer` once."""

TOOLS = [
    sr.TOOLS[0],
    {'name': 'knocks', 'description': 'The sound events of a span of the film, with KNOCK marked.',
     'input_schema': {'type': 'object', 'properties': {'t': {'type': 'number', 'description': 'start, seconds'},
                                                       'dur': {'type': 'number', 'description': 'seconds, at most 6'}},
                      'required': ['t', 'dur'], 'additionalProperties': False}},
    {'name': 'answer', 'description': 'How the point ended. Call once, at the end.',
     'input_schema': {'type': 'object', 'properties': {
         'last': {'type': 'string', 'enum': ['near', 'far', 'none', 'unsure']},
         'touch': {'type': 'string', 'enum': ['net', 'wall_direct', 'floor_out', 'floor_in', 'player', 'no_play', 'unsure']},
         'returned': {'type': ['boolean', 'null']},
         'last_hit_t': {'type': ['number', 'null'], 'description': 'the time of the last hit, seconds'},
         'sure': {'type': 'string', 'enum': ['low', 'medium', 'high']},
         'why': {'type': 'string'}},
         'required': ['last', 'touch', 'returned', 'last_hit_t', 'sure', 'why'], 'additionalProperties': False}},
]


def _median(x, k):
    """The running median of x over k frames (k odd), edges padded. numpy only."""
    h = k // 2; p = np.pad(x, h, mode='edge')
    return np.median(np.lib.stride_tricks.sliding_window_view(p, k), axis=1)


def sound_events(y, sr_hz=48000, t0=0.0, thr=8.0):
    """The onsets of mono samples y (float): 5 ms frames `thr` dB over the 0.4 s median, local peaks 60 ms apart, with
    the decay to 15 dB under the peak (capped at 500 ms) and the knock test of rule 10. Pure."""
    hop = sr_hz // 200
    n = len(y) // hop
    if n < 3: return []
    e = 10 * np.log10(np.square(y[:n * hop].astype(np.float64)).reshape(n, hop).mean(axis=1) + 1e-12)
    c = e - _median(e, 81)
    cand = [i for i in range(1, n - 1) if c[i] >= thr and e[i] >= e[i - 1] and e[i] >= e[i + 1]]
    keep = []
    for i in sorted(cand, key=lambda i: -c[i]):
        if all(abs(i - j) >= 12 for j in keep): keep.append(i)
    out = []
    for i in sorted(keep):
        d = next((k for k in range(i, min(i + 100, n)) if e[k] < e[i] - 15), i + 100) - i
        over, decay = round(float(c[i]), 1), d * 5
        out.append({'t': round(t0 + i * hop / sr_hz, 3), 'over': over, 'decay_ms': decay, 'knock': over >= KNOCK_OVER and decay <= KNOCK_DECAY_MS})
    return out


def knocks(video, t, dur):
    """The sound events of [t, t + dur] of the film (its first sound track, mixed to mono at 48 kHz), as text."""
    dur = max(0.5, min(float(dur), 6.0)); t = max(0.0, float(t))
    r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{t:.3f}', '-t', f'{dur:.3f}', '-i', video, '-map', '0:a:0',
                        '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True)
    y = np.frombuffer(r.stdout, dtype=np.float32)
    ev = sound_events(y, 48000, t)
    if not ev: return f'no sound events from {t:.2f} to {t + dur:.2f} s'
    return '\n'.join(f"t={e['t']:.2f} s  over={e['over']} dB  decay={e['decay_ms']} ms" + ('  KNOCK' if e['knock'] else '') for e in ev)


def read_point(video, serve_t, dead_t, last_hit_t=None, model=sr.MODEL, effort='high', tmp='/tmp/point-sheet.jpg', env=None, ball=None, max_sheets=MAX_SHEETS):
    """One point: the answer (or None), its cost, the provider and the failures before it. Never raises."""
    failures = []; spent = 0.0; sheets = 0
    for prov in sr.providers(env):
        r = _read_with(prov, video, serve_t, dead_t, last_hit_t, model, effort, tmp, env, ball, max_sheets=max_sheets)
        spent += r['cost']; sheets += r['sheets']
        if r['error'] is None:
            return {**r, 'cost': round(spent, 4), 'sheets': sheets, 'provider': prov['name'], 'failures': failures}
        failures.append({'provider': prov['name'], 'error': r['error']})
    return {'result': None, 'sheets': sheets, 'usage': None, 'cost': round(spent, 4), 'provider': None, 'failures': failures}


def prepared_sheets(dead_t, last_hit_t=None):
    """The sheets the reader gets before it asks: (start, seconds, frames a second) of the full view. The end of the
    point (3.5 s before the given end to 2.0 s after, 2.2 a second, ~12 frames so post-point reactions show on turn 0)
    and, when the sound gives the last hit, 0.4 s before it to 0.8 s after at 10 a second (12 frames). Pure."""
    out = [(max(0.0, dead_t - 3.5), 5.5, 2.2)]
    if last_hit_t: out.append((max(0.0, last_hit_t - 0.4), 1.2, 10))
    return out


def _read_with(prov, video, serve_t, dead_t, last_hit_t, model, effort, tmp, env, ball=None, max_sheets=MAX_SHEETS):
    import anthropic
    env = os.environ if env is None else env
    hint = f" The sound puts the last racket hit at about {last_hit_t:.2f} s (it can be wrong)." if last_hit_t else ''
    task = (f"The point starts with the serve at {serve_t:.2f} s and is over by {dead_t:.2f} s (that time can be 1 to 4 s "
            f"late).{hint} How did it end?")
    first = [{'type': 'text', 'text': task}]
    # The far-end ball track (ball_far.describe), when the caller has one (3 December 2026: 6 of the 8 wrong answers of
    # the fair run were lobs to the far half, where the reader could not tell whether the far pair played the ball back).
    if ball:
        first.append({'type': 'text', 'text': ball + "\nUse this track to see where the ball went at the far end, above all whether "
                      "the far pair played it back. It can miss the ball or, rarely, mark something else: check with sheets "
                      "where the answer depends on it."})
    for t0, dur, fps in (prepared_sheets(dead_t, last_hit_t) if PREPARED else []):
        n, err = sr.sheet(video, t0, dur, fps, 'full', tmp)
        if os.path.exists(tmp) and os.path.getsize(tmp) > 1000:
            first += [{'type': 'text', 'text': f'Ready: the full view from {t0:.2f} s for {dur:.1f} s at {fps:g} frames a second ({n} frames).'},
                      {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': base64.standard_b64encode(open(tmp, 'rb').read()).decode()}}]
            os.remove(tmp)
    msgs = [{'role': 'user', 'content': first}]; use = {'in': 0, 'out': 0, 'cw': 0, 'cr': 0}; calls = sum(1 for b in first if b['type'] == 'image'); result = None; error = None
    sheet_limit = int(max_sheets)
    try:
        client = anthropic.Anthropic(api_key=env[prov['key']], default_headers=prov['headers'] or None, max_retries=prov['retries'],
                                     timeout=float(prov.get('timeout', sr.READER_TIMEOUT_S)),
                                     **({'base_url': prov['base_url']} if prov['base_url'] else {}))
        for _ in range(sheet_limit + 6):
            # Keep prompt-cache prefix intact (mutating earlier turns with max_images=2 broke ephemeral caching and
            # dropped the full-court overview on Turn 1, causing 6/6 not_sure at $0.107/read in Step J2).
            sr.prune(msgs, prov['max_body'] - 300_000); r = None
            for k in range(4):
                try:
                    raw = client.messages.with_raw_response.create(model=model, max_tokens=16000, system=BRIEF, tools=TOOLS, messages=msgs,
                                                                   output_config={'effort': effort}, cache_control={'type': 'ephemeral'})
                    r = raw.parse(); billed = raw.headers.get('x-roteo-cost-usd')
                    if billed is not None: use['billed'] = use.get('billed', 0.0) + float(billed)
                    else: use['unbilled'] = use.get('unbilled', 0) + 1
                    break
                except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as e:
                    error = type(e).__name__; time.sleep(15 * (k + 1))
            if r is None: break
            error = None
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
                if blk.name == 'knocks':
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': knocks(video, blk.input['t'], blk.input['dur'])}); continue
                calls += 1
                if calls > sheet_limit:
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': 'No more sheets: call answer now.', 'is_error': True}); continue
                n, err = sr.sheet(video, blk.input['t'], blk.input['dur'], blk.input['fps'], blk.input.get('view', 'full'), tmp, box=blk.input)
                if os.path.exists(tmp) and os.path.getsize(tmp) > 1000:
                    data = base64.standard_b64encode(open(tmp, 'rb').read()).decode(); os.remove(tmp)
                    out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': [
                        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': data}}, {'type': 'text', 'text': f'{n} frames, {err}'}]})
                else: out.append({'type': 'tool_result', 'tool_use_id': blk.id, 'content': f'no frames: {err}', 'is_error': True})
            msgs.append({'role': 'user', 'content': out})
            if result is not None: break
    except Exception as e:
        error = f"{type(e).__name__}: {getattr(e, 'status_code', '')} {str(e)[:600]}"
        print('point reader failed on', prov['name'], error, flush=True)
    table = prov['price']; pin, pout, pcw, pcr = table.get(model, table[sr.MODEL])
    cost = use['in'] / 1e6 * pin + use['out'] / 1e6 * pout + use['cw'] / 1e6 * pcw + use['cr'] / 1e6 * pcr
    if 'billed' in use and not use.get('unbilled'): use['estimate'] = round(cost, 4); cost = use['billed']
    return {'result': result, 'sheets': calls, 'usage': use, 'cost': round(cost, 4), 'error': error if result is None else None}


def winner(answer, near_team):
    """The winning team ('A' / 'B'), 'unsure' or 'play on' from the reader's answer and the team at the near end. A 'low'
    answer is 'unsure'. Pure."""
    from point_end import decide
    if not answer or answer.get('sure') == 'low': return 'unsure'
    team = {'near': near_team, 'far': {'A': 'B', 'B': 'A'}.get(near_team)}.get(answer.get('last'))
    return decide(team, answer.get('touch'), answer.get('returned'))
