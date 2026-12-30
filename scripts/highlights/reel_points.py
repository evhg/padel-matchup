"""Build a reel from points that are already described: where each one starts, ends, who reacts, what to replay.

usage: reel_points.py <video> <points.json> <match.json> <workdir> <out.mp4> [plan]

build.py chooses the points by the length of a rally and cuts a fixed stretch before its end. The owner watched
that (19 November 2026) and named what is wrong with it: a clip must start with the serve and stop before the next
one; a highlight is a point that players react to, not a long rally; after the point comes the face of the player
who reacts, and then the replay. A reel of a professional editor has the same order: the rally in one wide shot
with no cut, then a close look at a reaction (1.2 to 3.2 s), then the replay.

points.json: {"points": [{
    "serve_t": s, "last_t": s,            the serve hit and the last shot of the point
    "dead_t": s,                          the moment the point is decided: the ball in the net, out, the second bounce
                                          (default: 1.0 s after the last shot). The winner is named after it.
    "end": s,                             optional: where the clip stops (default and least: 2.6 s after the dead moment)
    "next_serve_t": s,                    optional: the clip never reaches the next serve
    "start_t": s,                         optional: where the clip starts, for a moment late in an ordinary rally
                                          (default: 1.5 s before the serve). "serve_t" stays the true serve: the score needs it.
    "sub": "...",                         optional: the small line under the title (default: the rally length and the time)
    "track": "file.json",                 the players through this point (track.py)
    "title": "...", "won": 0 | 1,         optional: the words under the clip, and the team that won the point
    "react":  {"who": id, "t0": s, "t1": s},                 optional: a slow close look at one player after the point
    "replay": {"who": id, "t": s, "before": 1.7, "after": 1.0},   optional: the moment to show again, slowly
    "says":   [{"t0": s, "t1": s, "who": id, "text": "..."}]      optional: words a viewer can HEAR in the clip
    "notes":  [{"t0": s, "t1": s, "who": id, "value": 157, "unit": "bpm", "label": "..."}]   optional: a measured number over a head
}], "outro": "Your match. Your highlights.",          or {"line1", "line2", "shot": "screenshot.png", "shot_title", "shot_sub" (a line or a list of lines), "dur"}: the end card
 "meter": {"label": "<NAME> BPM", "series": [[s, value], ...]},      optional: a measured number shown on every clip
 "card": {"title": "...", "rows": [[value, "label"], ...], "dur": 4.0}}   optional: a card of numbers before the outro;
                                 rows of [value, "label", "who", team] make a grid of six (cards.py)
 "final_score": {"names", "sets": [[6, 4], ...], "decided", "open"}      optional: the card "final score", the typed result (score_bridge.final_score_card)
 "last_score": {"names", "sets", "running", "clock"}       optional: the card "the last sure score on film", in the place of the card of numbers (score_bridge.last_score_card)
 "score_box": true                                                    optional: scorebox.py draws the score later; the "Replay" badge moves to the left

An item of "points" can also be {"file": "wide.mp4", "file_tall": "tall.mp4"}: a part made elsewhere (review.py),
shown at that place.

A line in "says" is only for words that are audible in the reel. A recogniser's guess is not enough: the owner
could not hear the words of one bubble, and a bubble a viewer cannot check against the sound reads as a mistake.

Environment, as for build.py: VERSUS (the opening of versus.py), TALL=1, SCALE and HIRES (render.py), CACHE.
The shot counter is off here (COUNTER=0 for render.py): its numbers were wrong in three reels.

What the owner saw in the fifth reel (19 November 2026), and the rules that came of it:
- "Team X wins the point" stood on screen while the rally went on, twice. The line belongs to the moment the ball is
  dead ("dead_t"), not to the last hit somebody found, and the clip runs 2.6 s past it.
- A close look at a player at the far end is a blur: the camera has about 300 pixels for that player. A window is
  never narrower than half the picture (closeup.ZMAX), and a reaction or replay is chosen at the near end where there is one.
- A replay opened on empty grass for two seconds, because its player walked into the picture late. A replay starts
  when the tracker has its player; if less than 1.2 s is left, there is no replay.
- A replay shows its shot whole (closeup.fit_shot): the head, both hands and the racket of the hitter are in each picture of the swing, and the top
  edge cuts no head. The look gets wider until that is so; when also the whole picture of the film cannot show it, there is no replay.
"""
import sys, os, json, subprocess, numpy as np, cv2, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import film_clips, gfx, hdr, honest, teams, closeup, join_parts, scorebox, score_card, ways_out

video, pointsf, matchf, work, out = sys.argv[1:6]
P = json.load(open(pointsf)); MT = teams.fill(teams.whole(json.load(open(matchf))))
names = [MT['names'][str(i)] for i in range(4)]; team = [MT['team'].get(str(i)) for i in range(4)]      # who.py: '' and None where it is not sure
S = os.environ.get('HL_HOME') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.makedirs(work, exist_ok=True); os.environ['COUNTER'] = '0'
TALL = os.environ.get('TALL') == '1'
gfx.reel_scale()
def titles(mt): return [mt.get('title_a') or (('Team ' + mt['team_a']) if mt.get('team_a') else mt['pair_a']), mt.get('title_b') or (('Team ' + mt['team_b']) if mt.get('team_b') else mt['pair_b'])]
TEAMS = titles(MT)
# A point can name its own match file ("match": "match-2.json"): one video with two matches in it, where the pairs,
# the team names and the score of the foot change. The ids of the players stay the same in both files.
MTS = {}
def match_of(c):
    if not c.get('match'): return MT, TEAMS
    if c['match'] not in MTS: m = teams.fill(teams.whole(json.load(open(c['match'])))); MTS[c['match']] = (m, titles(m))
    return MTS[c['match']]
LEAD, HOLD = 1.5, 2.6                              # before the serve hit; after the moment the ball is dead
segs, TEXT = [], {}


def add(seg, name, mt=None):
    mt, tt = mt or (MT, TEAMS)
    seg['venue'] = mt.get('venue') or ''
    foot_score = '' if P.get('score_box') else mt['score']
    seg['foot'] = [tt[0], tt[1], foot_score] if tt else ['', '', '']
    p = f'{work}/{len(segs):02d}-{name}.json'
    TEXT[p] = json.dumps(seg, indent=1); segs.append(p)      # written below, when the whole plan is known


def mmss(t): return f'{int(t // 60)}:{int(t % 60):02d}'


def zoom_for(trf, who, a, b):
    return closeup.zoom_for(json.load(open(trf)), who, a, b)


def framed(i, trf, who, a, b, zoom, what):
    """A close look is drawn only when its player is in its window for most of it, and not small (closeup.py).
    Else it is left out: the clip before it stays, and the reel stays fair (replays stay shared between the pairs)."""
    q = closeup.framed(json.load(open(trf)), who, a, b, zoom)
    if not q['ok']:
        print(f"point {i}: no {what}, player {who} is in the window in {q['share']:.0%} of {a}-{b} at {q['tall']:.2f} of its height "
              f"(at least {closeup.SHARE:.0%} and {closeup.TALL})")
    return q['ok']


def seen_from(trf, who, a, b):
    """The first moment in [a, b] at which the tracker has the player, or None."""
    tr = json.load(open(trf)); p = tr['players'].get(str(who))
    if not p: return None
    f = np.array(p['f']) / tr['fps'] + tr['t0']; m = (f >= a) & (f <= b)
    return float(f[m][0]) if m.any() else None


# The look of the automatic reel (modal/fastreel.py, look_of): a look.json beside the points file says the beat of the music. Then look_plan.py puts
# each cut on a beat and gives the parts their round titles and wipes. Without that file nothing changes.
LOOKF = os.path.join(os.path.dirname(os.path.abspath(pointsf)), 'look.json')
LOOK = json.load(open(LOOKF)) if os.path.exists(LOOKF) and os.environ.get('LOOK') != '0' else None        # LOOK=0: a caller that does not make the sound of the look (local_finish.py)
BADGE_LEFT = True      # the top right corner is the score box's and, on the tall reel, the mark's and the clock's (scorebox.py)

vs = os.environ.get('VERSUS')
if vs and os.path.exists(vs + '-wide.mp4') and os.path.exists(vs + '-tall.mp4'):
    add({'kind': 'file', 'path': vs + '-wide.mp4', 'path_tall': vs + '-tall.mp4'}, 'versus')

# Resolve serving team per clip from score-sets.json (falling back to score-engine.json on sets-only games)
def _serving_team_map():
    out_m = {}
    mdir = os.path.dirname(os.path.abspath(pointsf))
    wdir = os.path.dirname(mdir)
    try:
        import stamp
        str_list = json.load(open(os.path.join(mdir, 'stretches.json'))).get('stretches') or [] if os.path.isfile(os.path.join(mdir, 'stretches.json')) else []
        film_list = []
        for fp in (os.path.join(wdir, 'film.json'), os.path.join(mdir, 'film.json')):
            if os.path.isfile(fp):
                film_list = json.load(open(fp)).get('clips') or []
                break
        sources = []
        for fn in ('score-sets.json', 'score-engine.json'):
            sp = os.path.join(mdir, fn)
            if os.path.isfile(sp):
                sources.append(json.load(open(sp)))
        sources = [d for d in sources if d.get('verdict') != honest.COUNTED]      # the rows of a count are not in the order of the teams, and it knows no server
        of = next((d['match'] for d in sources if d.get('match') is not None), None)      # an upload with more matches: which one the count is of
        for c_i in P.get('points') or []:
            if not isinstance(c_i, dict) or 'id' not in c_i or c_i.get('serve_t') is None:
                continue
            cid_i = str(c_i['id'])
            cidx = int(cid_i[1:]) if cid_i[1:].isdigit() else None
            for doc in sources:
                s_pts = doc.get('points') or []
                if not s_pts or not honest.own_score(c_i, dict(doc, match=of), P['points']):
                    continue
                row, _, _ = stamp.match_score_row(s_pts, float(c_i['serve_t']), cidx, str_list, film_list)
                if row is None and c_i.get('engine_serve_t') is not None:
                    row, _, _ = stamp.match_score_row(s_pts, float(c_i['engine_serve_t']), cidx, str_list, film_list)
                st_val = ((row or {}).get('before') or {}).get('serving')
                if st_val in (0, 1):
                    out_m[cid_i] = int(st_val)
                    break
    except Exception:
        pass
    return out_m


SERVING_BY_CLIP = _serving_team_map()

for i, c in enumerate(P['points']):
    if c.get('file'):
        if not all(os.path.exists(x) for x in (c['file'], c.get('file_tall') or c['file'])): print('no opening for this match:', os.path.basename(c['file'])); continue
        add({'kind': 'file', 'path': c['file'], 'path_tall': c.get('file_tall') or c['file']}, f'part{i}'); continue
    mt, TEAMS_ = match_of(c); team = [mt['team'].get(str(k)) for k in range(4)]
    if not c.get('match_sure', True): TEAMS_, team = None, [None] * 4      # who.py was not sure which match this is: no pairs and no score under it
    M_ = (mt, TEAMS_)
    # who.py was not sure who is who in this clip (its near pair were not partners): no names at all, not a guess
    cn_ = names if c.get('names_sure', True) else [''] * len(names)
    trf = c['track']; t0 = round(c['start_t'] if c.get('start_t') else c['serve_t'] - LEAD, 2); dead = c.get('dead_t') or c['last_t'] + 1.0
    t1 = max(c.get('end') or 0, dead + HOLD)
    if c.get('next_serve_t'): t1 = min(t1, c['next_serve_t'] - 1.0)
    t1 = round(t1, 2)
    # the length of the rally is a fact (serve to last shot); the number of shots was wrong too often to show
    seg = {'kind': 'clip', 't0': t0, 't1': t1, 'track': trf, 'names': cn_, 'team': team, 'title': c.get('title'),
           'sub': c.get('sub') or None if c.get('planned') else c.get('sub') or (f"late in a {int(round(c['last_t'] - c['serve_t']))} s rally · {mmss(c['last_t'])}" if c.get('start_t') else f"{int(round(c['last_t'] - c['serve_t']))} s rally · {mmss(c['last_t'])}"), 'tags_until': 4.5, 'hits': []}
    if isinstance(c.get('hits'), list) and c['hits']:
        seg['hit_times'] = [round(float(h), 2) for h in c['hits'] if isinstance(h, (int, float))]
    if str(c.get('id') or '') in SERVING_BY_CLIP and None not in team:      # the window looks for the server in that team: not in a guess
        seg['serving_team'] = SERVING_BY_CLIP[str(c['id'])]
    if BADGE_LEFT: seg['score_box'] = True        # render.py keeps a number over a head out of that corner
    if P.get('meter'):
        seg['meter'] = {'label': P['meter']['label'], 'points': [q for q in P['meter']['series'] if t0 - 90 <= q[0] <= t1 + 90]}
    if c.get('won') in (0, 1) and TEAMS_: seg['won'] = {'team': c['won'], 'name': TEAMS_[c['won']], 'at': dead, 'what': c.get('won_what')}
    if c.get('says'): seg['says'] = c['says']
    if c.get('notes'): seg['notes'] = c['notes']
    seg['dead'] = dead
    seg['serve_t'] = c['serve_t']
    if LOOK: seg.update({k: c[k] for k in ('room', 'round', 'next_serve_t') if c.get(k)})
    add(seg, f'point{i}', M_)
    r = c.get('react')
    if r:   # the player who reacts, close and slow, with the name and no "Replay" badge: it is the same moment, seen closer
        z = r.get('zoom') or zoom_for(trf, r['who'], r['t0'], r['t1'])
        if framed(i, trf, r['who'], r['t0'], r['t1'], z, 'reaction'):
            add({'kind': 'replay', 't0': round(r['t0'], 2), 't1': round(r['t1'], 2), 'track': trf, 'speed': film_clips.SLOW, 'focus': r['who'], 'focus_name': cn_[r['who']],
                 'focus_team': team[r['who']], 'zoom': z, 'title': r.get('title') or cn_[r['who']] or None, 'sub': None, 'badge': None}, f'react{i}', M_)
    r = c.get('replay')
    if r and r.get('on') == 'ball':
        a = round(float(r['t0']) if r.get('t0') is not None else float(r['t']) - float(r.get('before', 1.7)), 2)
        b = round(float(r['t1']) if r.get('t1') is not None else float(r['t']) + float(r.get('after', 1.0)), 2)
        if b - a < 1.2:
            ways_out.say('replay', 'no replay of this shot', f'point {i}: ball replay span {a}-{b} is shorter than 1.2 s')
        else:
            add({'kind': 'replay', 'on': 'ball', 't0': a, 't1': b, 'track': trf, 'speed': film_clips.SLOW, 'focus': None, 'focus_name': None,
                 'focus_team': None, 'zoom': r.get('zoom'), 'title': None, 'sub': None, 'badge_left': BADGE_LEFT, **({'start_room': r['start_room']} if r.get('start_room') else {})}, f'replay{i}', M_)
    elif r:
        a, b = round(r['t'] - r.get('before', 1.7), 2), round(r['t'] + r.get('after', 1.0), 2)
        first = seen_from(trf, r['who'], a, b)
        if first is None or b - max(a, first) < 1.2: print(f'point {i}: no replay, the tracker has player {r["who"]} for less than 1.2 s of {a}-{b}')
        else:
            a = round(max(a, first), 2); z, why = closeup.fit_shot(json.load(open(trf)), r['who'], a, b, r['t'], r.get('zoom'), wide=bool(r.get('wide')))      # "wide": a far player's winner, not a close look
            if why: ways_out.say('replay', 'no replay of this shot', f'point {i}: {why}')
            else:
                add({'kind': 'replay', 't0': a, 't1': b, 'track': trf, 'speed': film_clips.SLOW, 'focus': r['who'], 'focus_name': cn_[r['who']], 'focus_team': team[r['who']],
                     'zoom': z, 'hit': r['t'], 'title': r.get('title') or cn_[r['who']] or None, 'sub': r.get('sub'), 'badge_left': BADGE_LEFT}, f'replay{i}', M_)

def picture(path, img):
    """Write a card's picture only when it is not the same as the file: a part is built again when its picture is newer."""
    ok, buf = cv2.imencode(os.path.splitext(path)[1], img); new = buf.tobytes()
    if not os.path.exists(path) or open(path, 'rb').read() != new: open(path, 'wb').write(new)


def backdrop():
    kf_times = [float(x) for x in open(f'{S}/match/kf_times.txt')]; HDRK = hdr.kind(video)
    first = next(c for c in P['points'] if not c.get('file'))
    im = cv2.imread(f"{S}/match/kf/{int(np.argmin(np.abs(np.array(kf_times) - (first['serve_t'] + 4)))) + 1:06d}.jpg")
    return hdr.sdr(im, HDRK) if HDRK else im


if P.get('card'):
    rows = [list(r) for r in P['card']['rows']]
    animate = P['card'].get('animate', any(len(r) > 2 for r in rows) or len(rows) > 2)
    if animate and rows:
        picture(f'{work}/card-bg.jpg', backdrop())
        add({
            'kind': 'stats_card',
            'image': f'{work}/card-bg.jpg',
            'title': P['card']['title'],
            'rows': rows[:6],
            'card_foot': P['card'].get('foot', ''),
            'stagger': float(P['card'].get('stagger', 0.55)),
            'hold_after': float(P['card'].get('hold_after', 2.0)),
        }, 'card')
    else:
        t_rows = [tuple(r) for r in rows]
        if any(len(r) > 2 for r in t_rows) or len(t_rows) > 4:      # rows with a name: [value, label, who, team], six to a card
            import cards; card = (cards.stats_grid_tall if TALL else cards.stats_grid)(backdrop(), P['card']['title'], t_rows)
        else: card = (gfx.stats_card_tall if TALL else gfx.stats_card)(backdrop(), P['card']['title'], t_rows)
        picture(f'{work}/card.jpg', card)
        add({'kind': 'card', 'image': f'{work}/card.jpg', 'dur': P['card'].get('dur', 4.0)}, 'card')
if score_card.part(P):      # the score of the match: its typed result, or the last sure score on film
    import cards; key, name, seg = score_card.part(P); q = P[key]
    picture(f'{work}/{name}.png', cards.final_score(backdrop(), q['names'], q['sets'], q['decided'], q['open'], TALL) if key == 'final_score' else cards.last_score(backdrop(), q['names'], q['sets'], q.get('running'), q.get('clock'), TALL))
    add(dict(seg, image=f'{work}/{name}.png'), name)
if isinstance(P.get('outro'), dict):
    o = P['outro']; shot = cv2.imread(o['shot']) if o.get('shot') else None
    picture(f'{work}/outro.png', (gfx.end_card_tall if TALL else gfx.end_card)(backdrop(), o['line1'], o['line2'], shot, o.get('shot_title'), o.get('shot_sub')))
    add({'kind': 'card', 'image': f'{work}/outro.png', 'dur': o.get('dur', 5.0), 'hold_end': True}, 'outro')
elif P.get('outro'):
    bg = backdrop()
    picture(f'{work}/outro.jpg', (gfx.outro_card_tall if TALL else gfx.outro_card)(bg, P['outro'], ' · '.join(x for x in (MT.get('venue'), MT['date']) if x)))
    add({'kind': 'card', 'image': f'{work}/outro.jpg', 'dur': 2.6, 'hold_end': True}, 'outro')

# Smooth court-audio settle on the final clip before stats_card/outro so audio never drops abruptly at clip->card cut.
if P.get('card') or score_card.part(P) or P.get('outro'):
    for sf in reversed(segs):
        sd = json.loads(TEXT[sf])
        if sd.get('kind') == 'clip':
            sd['fade_audio_out'] = 0.8; TEXT[sf] = json.dumps(sd, indent=1)
            break

if LOOK:
    import look_place, look_plan, share
    plan = [(os.path.basename(p)[3:-5], json.loads(TEXT[p])) for p in segs]
    for _, d in plan:
        if d['kind'] == 'file':
            f = d['path_tall'] if TALL else d['path']; d['n'] = share.frames(f); own = os.path.splitext(f)[0] + '.json'
            if os.path.exists(own) and json.load(open(own)).get('kind') == 'players': d['own_end'] = True      # fight_card.py ends in its own zoom and flash
    laid = look_plan.lay(plan, LOOK); courtf, scoref = (f'{os.path.dirname(LOOKF)}/{f}.json' for f in ('court', 'score-sets'))
    look_place.titles(plan, json.load(open(courtf)) if os.path.exists(courtf) else None, TALL, look_place.score_width(json.load(open(scoref)) if os.path.exists(scoref) else None, P)); TEXT.update({p: json.dumps(d, indent=1) for p, (_, d) in zip(segs, plan)})
    for row, (_, d) in zip(laid['parts'], plan):
        if d['kind'] == 'file': row['side'] = os.path.splitext(d['path_tall'] if TALL else d['path'])[0] + '.json'      # what fight_open.py wrote beside its film
    json.dump(dict(laid, grid=LOOK.get('grid')), open(f'{work}/look.json', 'w'), indent=1)
    for name, why in look_plan.faults(laid['parts']): print('LOOK', name, why)
elif os.path.exists(f'{work}/look.json'): os.remove(f'{work}/look.json')

# A segment file is written once, and only when it changed: the renderer makes a segment again when its file is newer. The last clip was written
# twice (without its fade and with it), so every run drew it again.
for sf, new in TEXT.items():
    if not os.path.exists(sf) or open(sf).read() != new: open(sf, 'w').write(new)

# A numbered file that this plan does not use is from an older plan (one more replay moves every number after it).
# scorebox.py and cheers.py read the folder, so such a file would put a second "point 7" into their count. It goes before the
# plan is given out: the drawer of one part reads the folder too (scorebox.part_corner), and list.txt tells it the plan.
parts = [s[:-5] + '.mp4' for s in segs]
with open(f'{work}/list.txt', 'w') as fh:
    for p in parts: fh.write(f"file '{os.path.abspath(p)}'\n")
keep = {os.path.basename(p)[:-4] for p in parts}
for f in glob.glob(f'{work}/[0-9][0-9]-*'):
    bn = os.path.basename(f)
    stem = bn[:-12] if bn.endswith('.follow.json') else os.path.splitext(bn)[0]
    if stem not in keep: os.remove(f)

print('segments', len(segs)); [print(' ', os.path.basename(s)) for s in segs]
if len(sys.argv) > 6 and sys.argv[6] == 'plan': sys.exit(0)

# A part is built again when its plan is newer than its file, and also when the code that draws it is: a
# correction in gfx.py reached two parts of thirty, because only those two had a new plan.
HERE = os.path.dirname(os.path.abspath(__file__)); code = max(os.path.getmtime(os.path.join(HERE, f)) for f in ('render.py', 'gfx.py', 'cards.py', 'score_card.py', 'tallfollow.py', 'exposure.py', 'ball_4k.py', 'ball_3d.py') + (('scorebox.py', 'stamp.py', 'honest.py') if os.environ.get('FINAL') else ()) + (('look_draw.py', 'round_title.py') if LOOK else ()))      # a FINAL part has its corner in it
def as_wanted(mp4):
    """Is this file a whole part of the kind that this run makes: a FINAL part (1080p, with its corner), or a part at SCALE without one? A join copies the
    pictures, so parts of two kinds make a broken film; a job that goes on after a change of the code, or with another wish, can have them."""
    k = 1 if os.environ.get('FINAL') else gfx.K; size = tuple(int(round(v * k)) for v in ((1080, 1920) if TALL else (1920, 1080)))
    f = scorebox.facts(mp4); return bool(f) and f[:2] == (size, bool(os.environ.get('FINAL')))
def newest(s):
    """The newest thing a part is made from: its plan, the drawing code, any 3D/4K ball file, and a picture or video file that the plan names."""
    d = json.load(open(s))
    im = d.get('image'); im = im if im and os.path.isabs(im) else (f'{S}/{im}' if im else None)
    src = (d.get('path_tall') if TALL else d.get('path')) if d.get('kind') == 'file' else None
    b4k = None
    b3d = None
    if d.get('track'):
        _trb = os.path.basename(d['track'])
        _stem = _trb[:-5] if _trb.endswith('.json') else _trb
        _mdir = os.path.dirname(os.path.dirname(d['track']))
        _c4k = os.path.join(_mdir, 'ball4k', _stem + '.npz')
        if TALL and os.path.exists(_c4k):
            b4k = _c4k
        _c3d = os.path.join(_mdir, 'ball3d', _stem + '.npz')
        if os.path.exists(_c3d):
            b3d = _c3d
    return max(
        os.path.getmtime(s),
        code,
        os.path.getmtime(im) if im and os.path.exists(im) else 0,
        os.path.getmtime(src) if src and os.path.exists(src) else 0,
        os.path.getmtime(b4k) if b4k else 0,
        os.path.getmtime(b3d) if b3d else 0,
    )
for s in segs:
    mp4 = s[:-5] + '.mp4'
    if not os.path.exists(mp4) or os.path.getmtime(mp4) < newest(s) or not as_wanted(mp4):
        subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'render.py'), video, s, mp4], check=True)
join_parts.join(parts, f'{work}/list.txt', out)
print('wrote', out)
