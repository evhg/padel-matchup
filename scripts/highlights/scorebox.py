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
A count from the film alone (honest.counted: "score_count" in the request of the job) has no final score to agree with. A point that it is not
sure of gets no box, and the run says which (honest.count_row; film-plan.json beside STRETCHES says where each rally was found first); "after": null: the box goes away when the ball is dead, and the replay has none. Its "pairs" are the
names of the two teams, which score_bridge.py puts there (teams_of_rows). A count without them is refused: the words of its states for the ends
of the court ("Near", "Far") are never drawn.
A sign in a name that no font here has (an emoji) is left out. A name of a count with a letter that no font has, or two names
that are the same when they are cut to the width of the box: no score box, and the run says why (script_fonts.no_font_for, gfx.same_rows). A typed score always has its box.
A row of the score file may carry "early" (seconds): the clip holds a second, short point after the one that
changed the score, and the box changes that long before the dead moment of the clip.

A part can also be drawn with its corner in it (render.py with FINAL=<points.json>; the fast reel does this, so that its
finish only joins). `part_corner` gives render.py the pictures and the filter of one part: the same numbers as here, with
the time counted from the start of the part. Such a part carries a tag, and this file never draws its corner again: when
every part has the tag, the pictures of the reel are copied. A reel with parts of two kinds or of two sizes, or with a part that
cannot be read, is refused by the names of the parts: each part says itself what it is, its place in the reel says nothing.
"""
import sys, os, glob, json, subprocess, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx, honest, stamp

CLOCK_H, BOX_H = 52, 122      # the corner, from the top: the clock, the score box, the mark (design pixels)
BOX_W = gfx.BOX_W             # 420, the widest box of a count: the titles of the clips keep this much of the corner free (look_place.corner), and the mark of the tall reel is beside it
TAG = 'corner drawn'          # the comment in the file of a part that has its corner (render.py writes it)


def probe(f, *what): return subprocess.run(['ffprobe', '-v', 'error', *what, '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip()
def length(f): return float(probe(f, '-show_entries', 'format=duration'))
def facts(f):
    """What a part says about itself: -> (its size, has it its corner, its seconds), or None when it cannot be read."""
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height:format=duration:format_tags=comment', '-of', 'json', f], capture_output=True, text=True); d = json.loads(r.stdout); v = d['streams'][0]
        return None if r.returncode else ((v['width'], v['height']), TAG in d['format'].get('tags', {}).get('comment', ''), float(d['format']['duration']))
    except (ValueError, KeyError, IndexError, TypeError): return None
def has_corner(f): return bool((facts(f) or (0, False))[1])
def segments(work): return [s for s in sorted(glob.glob(f'{work}/[0-9][0-9]-*.json')) if not s.endswith('.follow.json')]


def planned(work, P):
    """The segments of the plan that reel_points.py wrote last (its list.txt); a numbered file of an earlier plan is not one of them. With no
    list: every numbered file, but no clip of a point that the points file does not have."""
    segs = segments(work); stem = lambda f: os.path.splitext(os.path.basename(f))[0]
    if os.path.exists(f'{work}/list.txt'):
        names = {stem(l.strip()[6:-1]) for l in open(f'{work}/list.txt') if l.strip().startswith("file '")}; return [s for s in segs if stem(s) in names]
    return [s for s in segs if not (stem(s)[3:8] == 'point' and stem(s)[8:].isdigit() and int(stem(s)[8:]) >= len(P['points']))]


class Corner:
    """What stands in the corner of each part of a reel: read from the points file, the score file and the environment."""

    def __init__(self, pointsf, scoref):
        self.P = json.load(open(pointsf)); env = os.environ
        try: self.SC = SC = json.load(open(scoref)) if scoref != '-' else None
        except (OSError, ValueError, RecursionError): sys.exit('no score box: the log cannot be read')
        self.count = honest.counted(SC); verdict = SC.get('verdict') if isinstance(SC, dict) else None
        if scoref != '-' and verdict != 'agrees with the final score' and not self.count: sys.exit('no score box: the log ' + (verdict if isinstance(verdict, str) else 'has no verdict'))
        self.names = ((None if self.count else self.P.get('score_names')) or SC['pairs']) if SC else None
        if self.count and not honest.names_teams(self.names): sys.exit('no score box: the count has no names of the two teams')
        why = gfx.SF.no_font_for(self.names, gfx.house()) if self.count else None
        if self.count and not why: why = gfx.same_rows(self.names)
        if why: print(f'no score box: {why}'); self.SC = None      # the mark and the clock stay
        self.mark = env.get('MARK') == '1'; self.start = stamp.film_start(env.get('CLOCK_START')) if env.get('CLOCK_START') else None
        self.film = json.load(open(env['FILM']))['clips'] if env.get('FILM') and os.path.exists(env['FILM']) else []
        self.stretches = json.load(open(env['STRETCHES']))['stretches'] if env.get('STRETCHES') and os.path.exists(env['STRETCHES']) else []
        self.found = honest.first_found(os.path.dirname(env['STRETCHES'])) if self.count and env.get('STRETCHES') else []      # the plan of the clips lies beside their stretches: the file that the job reads

    def lay(self, segs, lens):
        """The corner of the parts `segs`, one after the other, with the lengths `lens`: -> (spans [(from, to, score, the row
        that won)] of the score box, marks [(from, to)], clock [(from, to, what to add to the time)], lines to print)."""
        P, SC, at, cur, spans, marks, clips, said = self.P, self.SC, 0.0, None, [], [], [], []
        STR, FILM = self.stretches, self.film
        for s, ln in zip(segs, lens):
            d = json.load(open(s)); n = os.path.basename(s)[3:-5]
            if d['kind'] in ('clip', 'replay') and self.mark: marks.append((at, at + ln))
            if d['kind'] == 'clip' and n.startswith('point') and str(P['points'][int(n[5:])].get('id', ''))[1:].isdigit():
                clips.append((at, int(P['points'][int(n[5:])]['id'][1:]), d['t0']))
            if not SC: at += ln; continue
            if d['kind'] == 'clip' and n.startswith('point'):
                c = P['points'][int(n[5:])]
                if self.count:      # no winner and no points; and never past the end of the part: the next one can be a rally with no box
                    row, t = honest.count_row(c, SC, P['points'], STR, FILM, self.found); end = at + ln; cur = row if row and row['after'] else None
                    if row: dead = min(stamp.change_time(at, d['t0'], d['dead']), end); spans.append((at, dead, row['before'], None))
                    else: said.append(f"no box on the point served at {t}: the count has no sure score for it")
                    if cur and dead < end: spans.append((dead, end, row['after'], None))
                    at = end; continue
                if not c.get('match_sure', True):      # who.py was not sure which match this is, and the box has the pairs of one match
                    said.append(f"no box on the point served at {c['serve_t']}: its match is not sure"); cur = None; at += ln; continue
                if not honest.own_score(c, SC, P['points']):      # an upload with more than one match: the box has the pairs and the count of one of them
                    said.append(f"no box on the point served at {c['serve_t']}: the score is not known to be of its match"); cur = None; at += ln; continue
                cid = str(c.get('id', ''))
                clip_idx = int(cid[1:]) if cid[1:].isdigit() else None
                row, _, matched_t = stamp.match_score_row(SC['points'], c['serve_t'], clip_idx, STR, FILM)
                if row is None and c.get('engine_serve_t') is not None:
                    row, _, matched_t = stamp.match_score_row(SC['points'], c['engine_serve_t'], clip_idx, STR, FILM)
                if row is None:
                    if os.environ.get('MISSING') != 'skip': sys.exit(f"no score box: the point served at {matched_t} is not in the log")
                    said.append(f"no box on the point served at {matched_t}: the log does not hold it"); cur = None; at += ln; continue
                if not row.get('sure'): sys.exit(f"no score box: the game of the point served at {matched_t} could not be counted")
                if c.get('won') in (0, 1) and row.get('won') in (0, 1) and c['won'] != row['won']:
                    sys.exit(f"no score box: the reel says pair {c['won']} won the point served at {matched_t}, the log says pair {row['won']}")
                dead = stamp.change_time(at, d['t0'], d['dead'], row.get('early'))
                spans += [(at, dead, row['before'], None), (dead, dead + 1.25, row['after'], row.get('won')), (dead + 1.25, at + ln, row['after'], None)]; cur = row
            elif d['kind'] == 'replay' and cur: spans.append((at, at + ln, cur['after'], None))
            else: cur = None
            at += ln
        ends = {a: b for a, b in marks}; offs = stamp.clock_offsets(clips, STR, FILM, self.start); clock = []
        for a, off in offs:       # the time of day of each point: the reel's time plus the clip's place in the film
            b = next((y for x, y in ends.items() if abs(x - a) < 0.01), None)
            clock.append((a, b if b is not None else next((x for x, _ in offs if x > a), a + 600), off))
        return spans, marks, clock, said

    def filters(self, spans, marks, clock, W, H, K, folder, first, last, low_box):
        """-> (the pictures, the ffmpeg inputs, the filters, the name of the last picture stream). W, H: the size of the reel; first: the
        number of the first of these inputs; last: the stream to draw on; low_box: the score box leaves room for a clock above it."""
        TALL = H > W; edge, top = (40, 36) if TALL else (48, 40); imgs = {}; ins = []; g = []

        def img(st, hot):
            key = json.dumps([st, hot]); pts = None if self.count else st.get('points')
            if key not in imgs:
                f = f'{folder}/score-{len(imgs):02d}.png'; cv2.imwrite(f, gfx.score_box(self.names, st.get('serving'), st['sets'], st.get('games'), pts, hot if pts else None, **({'teams': (None, None), 'maxw': BOX_W} if self.count else {}))); imgs[key] = f
            return imgs[key]

        boxes = [(a, b, img(st, hot)) for a, b, st, hot in spans]; files = sorted(set(f for _, _, f in boxes))
        for f in files: ins += ['-i', f]
        # The corner. Kicksmash logo stands at the top left on both wide and tall reels (owner, 13 December 2026).
        # Wide: mark + clock at top left, score box at top right. Tall: mark at top left, clock + score box at top right.
        mk = gfx.watermark(*stamp.MARK) if marks else None; mw = mk.shape[1] if mk is not None else 0; mh = mk.shape[0] if mk is not None else 0
        y_box = top + (CLOCK_H if low_box and TALL else 0)
        for k, (a, b, f) in enumerate(boxes):
            w = cv2.imread(f, cv2.IMREAD_UNCHANGED).shape[1]
            g.append(f"[{last}][{files.index(f) + first}:v]overlay={W - w - int(edge * K)}:{int(y_box * K)}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[v{k}]"); last = f'v{k}'
        if marks:       # the mark keeps top-left on every point and replay (both tall and wide)
            mf = f'{folder}/mark.png'; cv2.imwrite(mf, mk); ins += ['-i', mf]
            on = '+'.join(f'between(t,{a:.3f},{b - 0.001:.3f})' for a, b in marks)
            g.append(f"[{last}][{len(files) + first}:v]overlay={int(edge * K)}:{int(top * K)}:enable='{on}'[vm]"); last = 'vm'
        font = f'{gfx.S}/fonts/BarlowCondensed-ExtraBold.ttf'
        if clock and not os.path.isfile(font): sys.exit(f'no font for the clock: {font}')      # drawtext would take another one and say nothing
        fs = int(36 * K); pad = int(10 * K)
        cx, cy = (f'w-tw-{int((edge + 8) * K)}', int((top + 8) * K)) if TALL else (str(int(edge * K) + mw + int(12 * K) + pad), int(top * K) + (mh - fs) // 2 if mh else int((top + 8) * K))
        for k, (a, b, off) in enumerate(clock):
            g.append(f"[{last}]drawtext=fontfile={font}:text='%{{pts\\:gmtime\\:{off:.3f}\\:%H\\\\\\:%M\\\\\\:%S}}':fontsize={fs}:fontcolor=white:"
                     f"box=1:boxcolor=0x14161A@0.9:boxborderw={pad}:x={cx}:y={cy}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[c{k}]"); last = f'c{k}'
        return boxes, ins, g, last


def part_corner(seg, pointsf, scoref, W, H, K, folder, first, last):
    """The corner of one part of the reel, for the encoder of render.py: -> (the ffmpeg inputs, the filters, the last stream). The
    time counts from the start of the part. The parts before it are read too: a replay shows the score of its point, and
    on the tall reel the box stands lower when any clip has a clock."""
    c = Corner(pointsf, scoref); segs = planned(os.path.dirname(os.path.abspath(seg)), c.P); have = [os.path.basename(s) for s in segs]; FAR = 36000.0
    if os.path.basename(seg) not in have: sys.exit(f'{os.path.basename(seg)} is not in the plan of its folder (list.txt): make the plan again')
    i = have.index(os.path.basename(seg))
    spans, marks, clock, said = c.lay(segs, [FAR] * len(segs)); a0 = i * FAR
    own = lambda rows: [(a - a0, b - a0, *rest) for a, b, *rest in rows if a0 <= a < a0 + FAR]
    clock_here = [(a, b, off + a0) for (a, b, off) in own(clock)]
    _, ins, g, last = c.filters(own(spans), own(marks), clock_here, W, H, K, folder, first, last, bool(clock))
    return ins, g, last


def main(reel, work, pointsf, scoref, out, crf='22'):
    K = gfx.reel_scale(); c = Corner(pointsf, scoref); RW, RH = map(int, probe(reel, '-select_streams', 'v:0', '-show_entries', 'stream=width,height').split(',')[:2])
    segs = segments(work); of = {os.path.basename(s)[:-5]: facts(s[:-5] + '.mp4') for s in segs}; again = 'draw the parts again, all in one way'
    if not segs: sys.exit('no part in the folder of the reel')
    lost = [n for n, f in of.items() if f is None]; done = [n for n, f in of.items() if f and f[1]]; bare = [n for n, f in of.items() if f and not f[1]]
    if lost: sys.exit(f"these parts are missing or broken: {', '.join(lost)}: draw them again")
    if done and bare: sys.exit(f"{len(done)} of {len(segs)} parts have their corner and these have none: {', '.join(bare)}: {again}")
    sizes = {}; [sizes.setdefault('%dx%d' % f[0], []).append(n) for n, f in of.items()]
    if len(sizes) > 1: sys.exit(f"parts of {len(sizes)} sizes: {'; '.join(f'{k}: ' + ', '.join(v) for k, v in sizes.items())}: {again}")
    spans, marks, clock, said = c.lay(segs, [f[2] for f in of.values()])
    for line in said: print(line)
    if not done and not spans and not marks and not clock: sys.exit('no point of the reel has a score')
    # The sound of a joined reel is a little longer than its picture (each part ends on a whole block of sound). A player
    # shows black for that last half second, so the output stops with the last picture.
    vd = float(probe(reel, '-select_streams', 'v:0', '-show_entries', 'stream=duration').strip(','))
    af = os.environ.get('AF'); sound = ['-af', af, '-ar', '48000', '-c:a', 'aac', '-b:a', '192k'] if af else ['-c:a', 'copy']; end = [*sound, '-t', f'{vd:.3f}', '-movflags', '+faststart', out]
    if done:
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', reel, '-map', '0:v:0', '-map', '0:a:0', '-c:v', 'copy', *end], check=True)
        print('SCOREBOX_DONE', 'every part has its corner: the pictures are copied'); return
    boxes, ins, g, last = c.filters(spans, marks, clock, RW, RH, K, work, 1, '0:v', bool(clock))
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', reel, *ins, '-filter_complex', ';'.join(g), '-map', f'[{last}]', '-map', '0:a:0', '-c:v', 'libx264', '-preset', 'medium',
                    '-crf', crf, '-pix_fmt', 'yuv420p', *end], check=True)
    for a, b, f in boxes: print('%7.2f - %7.2f  %s' % (a, b, os.path.basename(f)))
    print('SCOREBOX_DONE', len(boxes), 'spans', len(set(f for _, _, f in boxes)), 'pictures')


if __name__ == '__main__': main(*sys.argv[1:7])
