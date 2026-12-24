"""Draw the score box on a finished reel: the score before each point, and the new score when the ball is dead.

usage: scorebox.py <reel.mp4> <workdir of reel_points.py> <points.json> <score.json of score_log.py | -> <out.mp4> [crf=22]

The reel is made first and the score is added last, like the cheers: a score is a fact that needs its own proof
(score_log.py), and that proof can come later than the pictures. This file refuses to draw when
- score.json does not agree with the final score of the match,
- a point of the reel is not in the log, or its game could not be counted,
- the reel and the log name different winners for a point.
The owner asked for the score in a corner instead of a shot counter (19 November 2026), and a wrong line in the
fifth reel showed what a guess costs: a box that is sometimes wrong is worse than no box.

The box is at the top right ("score_box": true in points.json keeps that corner free). In the clip of a point it
shows the score before the point; 0.35 s after the dead moment it changes, and the row that won is white for a
moment. It stays through the close look and the replay of that point. Other parts (opening, review, cards) have none.
Environment: SCALE as for the reel; AF (an ffmpeg sound filter for the same pass; default: the sound is copied).
MISSING=skip: a point of the reel that the log does not hold gets no box, and the run says which. This is for a log
that is proven for some sets only (score_log.py was then run on those sets with their final score): the first real
log agreed with the typed score in two sets of four, and the box stands only on the points of those two.

The same pass draws two more things in that corner (the owner, 6 December 2026; stamp.py):
- MARK=1: the mark of the reel under the score box, on every point and replay (not on the opening and the cards);
- CLOCK_START=<the time the film began, ISO, with its offset>, FILM=<film.json>, STRETCHES=<stretches.json>: the time
  of day above the score box, in 24 hours, on each point clip. No start, or a clip with no place in the film: no clock.
A point whose match is not sure ("match_sure": false) gets no box either, and its replay none: the box names two pairs.
The same for a point of another match than the one the score file is of (honest.own_score).
With "-" for the score file there is no score box: the mark and the clock alone.
A row of the score file may carry "early" (seconds): the clip holds a second, short point after the one that
changed the score, and the box changes that long before the dead moment of the clip.
"""
import sys, os, glob, json, subprocess, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx, honest, stamp

reel, work, pointsf, scoref, out = sys.argv[1:6]; crf = sys.argv[6] if len(sys.argv) > 6 else '22'
P = json.load(open(pointsf)); SC = json.load(open(scoref)) if scoref != '-' else None; K = gfx.reel_scale()
if SC and SC['verdict'] != 'agrees with the final score': sys.exit('no score box: the log ' + SC['verdict'])
names = (P.get('score_names') or SC['pairs']) if SC else None
MARK = os.environ.get('MARK') == '1'; START = stamp.film_start(os.environ.get('CLOCK_START')) if os.environ.get('CLOCK_START') else None
FILM = json.load(open(os.environ['FILM']))['clips'] if os.environ.get('FILM') and os.path.exists(os.environ['FILM']) else []
STR = json.load(open(os.environ['STRETCHES']))['stretches'] if os.environ.get('STRETCHES') and os.path.exists(os.environ['STRETCHES']) else []


def length(f): return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip())


r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', reel], capture_output=True, text=True).stdout.strip().split(',')
RW, RH = int(r[0]), int(r[1]); TALL = RH > RW; edge, top = (40, 36) if TALL else (48, 40)
segs = [s for s in sorted(glob.glob(f'{work}/[0-9][0-9]-*.json')) if not s.endswith('.follow.json')]; at = 0.0; spans = []; imgs = {}; marks = []; clips = []
CLOCK_H, BOX_H = 52, 122      # the corner, from the top: the clock, the score box, the mark (design pixels)


def img(st, hot=None):
    key = json.dumps([st, hot])
    if key not in imgs:
        f = f'{work}/score-{len(imgs):02d}.png'; cv2.imwrite(f, gfx.score_box(names, st.get('serving'), st['sets'], st.get('games'), st.get('points'), hot if st.get('points') else None)); imgs[key] = f
    return imgs[key]


cur = None
for s in segs:
    d = json.load(open(s)); n = os.path.basename(s)[3:-5]; ln = length(s[:-5] + '.mp4')
    if d['kind'] in ('clip', 'replay') and MARK: marks.append((at, at + ln))
    if d['kind'] == 'clip' and n.startswith('point') and str(P['points'][int(n[5:])].get('id', ''))[1:].isdigit():
        clips.append((at, int(P['points'][int(n[5:])]['id'][1:]), d['t0']))
    if not SC: at += ln; continue
    if d['kind'] == 'clip' and n.startswith('point'):
        c = P['points'][int(n[5:])]
        if not c.get('match_sure', True):      # who.py was not sure which match this is, and the box has the pairs of one match
            print(f"no box on the point served at {c['serve_t']}: its match is not sure"); cur = None; at += ln; continue
        if not honest.own_score(c, SC, P['points']):      # an upload with more than one match: the box has the pairs and the count of one of them
            print(f"no box on the point served at {c['serve_t']}: the score is not known to be of its match"); cur = None; at += ln; continue
        cid = str(c.get('id', ''))
        clip_idx = int(cid[1:]) if cid[1:].isdigit() else None
        row, _, matched_t = stamp.match_score_row(SC['points'], c['serve_t'], clip_idx, STR, FILM)
        if row is None and c.get('engine_serve_t') is not None:
            row, _, matched_t = stamp.match_score_row(SC['points'], c['engine_serve_t'], clip_idx, STR, FILM)
        if row is None:
            if os.environ.get('MISSING') != 'skip': sys.exit(f"no score box: the point served at {matched_t} is not in the log")
            print(f"no box on the point served at {matched_t}: the log does not hold it"); cur = None; at += ln; continue
        if not row.get('sure'): sys.exit(f"no score box: the game of the point served at {matched_t} could not be counted")
        if c.get('won') in (0, 1) and row.get('won') in (0, 1) and c['won'] != row['won']:
            sys.exit(f"no score box: the reel says pair {c['won']} won the point served at {matched_t}, the log says pair {row['won']}")
        dead = stamp.change_time(at, d['t0'], d['dead'], row.get('early'))
        spans += [(at, dead, img(row['before'])), (dead, dead + 1.25, img(row['after'], row.get('won'))), (dead + 1.25, at + ln, img(row['after']))]; cur = row
    elif d['kind'] == 'replay' and cur: spans.append((at, at + ln, img(cur['after'])))
    else: cur = None
    at += ln
clock = stamp.clock_offsets(clips, STR, FILM, START)
if not spans and not marks and not clock: sys.exit('no point of the reel has a score')
files = sorted(set(f for _, _, f in spans)); ins = []; g = []; last = '0:v'
for f in files: ins += ['-i', f]
# The corner. Kicksmash logo stands at the top left on both wide and tall reels (owner, 13 December 2026).
# Wide: mark + clock at top left, score box at top right. Tall: mark at top left, clock + score box at top right.
mk = gfx.watermark(*stamp.MARK) if marks else None; mw = mk.shape[1] if mk is not None else 0; mh = mk.shape[0] if mk is not None else 0
y_box = top + (CLOCK_H if clock and TALL else 0)
for k, (a, b, f) in enumerate(spans):
    w = cv2.imread(f, cv2.IMREAD_UNCHANGED).shape[1]
    g.append(f"[{last}][{files.index(f) + 1}:v]overlay={RW - w - int(edge * K)}:{int(y_box * K)}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[v{k}]"); last = f'v{k}'
if marks:       # the mark keeps top-left on every point and replay (both tall and wide)
    mf = f'{work}/mark.png'; cv2.imwrite(mf, mk); ins += ['-i', mf]
    on = '+'.join(f'between(t,{a:.3f},{b - 0.001:.3f})' for a, b in marks)
    mx, my = int(edge * K), int(top * K)
    g.append(f"[{last}][{len(files) + 1}:v]overlay={mx}:{my}:enable='{on}'[vm]"); last = 'vm'
ends = {a: next((b for x, b in marks if abs(x - a) < 0.01), None) for a, _ in clock}
fs = int(36 * K); pad = int(10 * K)
cx, cy = (f'w-tw-{int((edge + 8) * K)}', int((top + 8) * K)) if TALL else (str(int(edge * K) + mw + int(12 * K) + pad), int(top * K) + (mh - fs) // 2 if mh else int((top + 8) * K))
for k, (a, off) in enumerate(clock):       # the time of day of each point: the reel's time plus the clip's place in the film
    b = ends[a] if ends[a] is not None else next((x for x, _ in clock if x > a), a + 600)
    g.append(f"[{last}]drawtext=fontfile={gfx.S}/fonts/BarlowCondensed-ExtraBold.ttf:text='%{{pts\\:gmtime\\:{off:.3f}\\:%H\\\\\\:%M\\\\\\:%S}}':fontsize={fs}:fontcolor=white:"
             f"box=1:boxcolor=0x14161A@0.9:boxborderw={pad}:x={cx}:y={cy}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[c{k}]"); last = f'c{k}'
# The sound of a joined reel is a little longer than its picture (each part ends on a whole block of sound). A player
# shows black for that last half second, so the output stops with the last picture.
vd = float(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=duration', '-of', 'csv=p=0', reel], capture_output=True, text=True).stdout.strip().strip(','))
af = os.environ.get('AF'); sound = ['-af', af, '-ar', '48000', '-c:a', 'aac', '-b:a', '192k'] if af else ['-c:a', 'copy']
subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', reel, *ins, '-filter_complex', ';'.join(g), '-map', f'[{last}]', '-map', '0:a:0', '-c:v', 'libx264', '-preset', 'medium',
                '-crf', crf, '-pix_fmt', 'yuv420p', *sound, '-t', f'{vd:.3f}', '-movflags', '+faststart', out], check=True)
for a, b, f in spans: print('%7.2f - %7.2f  %s' % (a, b, os.path.basename(f)))
print('SCOREBOX_DONE', len(spans), 'spans', len(files), 'pictures')
