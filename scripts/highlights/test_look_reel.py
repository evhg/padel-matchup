"""A made-up match through the look of the automatic reel, with the real functions of modal/fastreel.py: the beat of a made-up track, the opening without
faces, the plan, the parts, the mix and the check, wide and tall. The finished reels are measured here a second time; then faults are planted, and each one
must come back with its name.
run: HL_HOME=<folder with fonts/> python scripts/highlights/test_look_reel.py      (ffmpeg with drawtext; about 3 minutes on two cores; no voice model;
TEST_THREADS=2: a limit for each ffmpeg). The wide reel has the opening without faces, the tall reel the one with four names, three
portraits and a racket (fight_card.py), after three hits of the clips (opening_shots.py).
scripts/gate.sh runs it with GATE_LOOK=1."""
import concurrent.futures as cf, copy, json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.argv = [sys.argv[0], 'tools']
import test_finish_reel as F                     # its tools only: the job with a folder in the place of the volume
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt
import fight_open as FO, look_checks as LC, look_draw as LD, look_mix as LX, look_music as LM, look_plan as LP, round_sound as RS
check, ff, J, FPS, SR = F.check, F.ff, F.J, F.FPS, 48000; BPM = 170.0; BEAT = 60 / BPM; FIRST = 0.21; LONG = 19.0
RALLIES = [(2.4, 3.6), (8.4, 10.6), (14.4, 15.7)]           # serve and dead ball; the second one is the longest


def track(f):
    """60 s: a kick on each beat, little bass, then the bass comes in at beat 40 and again at beat 112."""
    t = np.arange(int(60 * SR)) / SR; b = (t - FIRST) / BEAT; k = np.floor(b); ph = (b - k) * BEAT; on = b >= 0; full = on & (((k >= 40) & (k < 104)) | (k >= 112))
    x = on * np.sin(2 * np.pi * 1800 * t) * np.exp(-ph * 60) * 0.10 + on * np.sin(2 * np.pi * 330 * t) * 0.04 + full * np.sin(2 * np.pi * 62 * ph) * np.exp(-ph * 9) * 0.6; sf.write(f + '.wav', np.stack([x, x], 1), SR); ff('-i', f + '.wav', '-b:a', '192k', f); os.remove(f + '.wav')


def world(R):
    """The store of a job that knows its rallies and no name."""
    W = f'{R}/vol/work'; M = f'{W}/match'; A = f'{R}/vol/assets'; os.makedirs(f'{M}/kf'); os.makedirs(f'{A}/models'); os.symlink(F.FONTS, f'{A}/fonts'); os.makedirs(f'{R}/bin')
    with open(f'{R}/bin/python', 'w') as fh: fh.write(f'#!/bin/bash\nexec {sys.executable} "$@"\n')
    os.chmod(f'{R}/bin/python', 0o755); tone = "aevalsrc='0.5*sin(2*PI*900*t)*lt(mod(t,1),0.1)+0.01*sin(2*PI*200*t)':s=48000"          # a tone of 0.1 s at each whole second
    for f, w, h, r in ((f'{W}/proxy.mp4', 1920, 1080, '30000/1001'), (f'{W}/clean4k.mp4', 2880, 1620, '60000/1001')):
        ff('-filter_complex', f"color=0x787878:s={w}x{h}:r={r}:d={LONG}[a];color=0x787878:s={w * 2}x{h}:r={r}:d={LONG},drawgrid=x=0:y=-99:w={w // 4}:h=9999:t={w // 16}:c=0x505050[b];[a][b]overlay=x='-mod(t*{w}/3,{w // 4})',format=yuv420p[v];{tone}:d={LONG}[s]", '-map', '[v]', '-map', '[s]', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', f)
    J({'clean4k.mp4': {'start': 0.0}}, f'{W}/index.json'); J({'clips': [[100.0, 106.0], [400.0, 406.0], [700.0, 707.0]]}, f'{W}/film.json'); J({'stretches': [[0.0, 6.0], [6.0, 12.0], [12.0, LONG]]}, f'{M}/stretches.json')
    J({'film_start': '2026-12-19T17:20:33+07:00', 'music': 'bounce'}, f'{M}/request.json'); J({'names': {str(i): '' for i in range(4)}, 'team': {}, 'pair_a': '', 'pair_b': '', 'score': '', 'date': '', 'venue': ''}, f'{M}/match-1.json'); J({}, f'{M}/portraits.json')
    J({'clips': [{'a': 6.0 * i, 'b': 6.0 * i + 6, 'match': 1} for i in range(3)]}, f'{M}/clips.json'); J({f'c{i}': {'serve_t': s, 'dead_t': d, 'sure': 0.9} for i, (s, d) in enumerate(RALLIES)}, f'{M}/plan-points.json')
    J({'t0': 0.0, 'fps': FPS, 'far': [], 'players': {}}, f'{M}/c.json'); J({'points': [{'id': f'c{i}', 'start_t': 6.0 * i, 'serve_t': s, 'last_t': d - 0.7, 'dead_t': d, 'track': f'{M}/c.json', 'title': '', 'planned': True} for i, (s, d) in enumerate(RALLIES)], 'outro': {'line1': 'Your match', 'line2': 'Your highlights', 'dur': 4.0}}, f'{M}/points.json')
    with open(f'{M}/kf_times.txt', 'w') as fh: fh.write('0\n')
    F.cv2.imwrite(f'{M}/kf/000001.jpg', np.tile(np.linspace(60, 200, 1920, dtype=np.uint8)[None, :, None], (1080, 1, 3))); track(f'{A}/kicksmash-music-bounce.mp3'); J({'DROP': 7.2, 'BPM': BPM, 'BARS': 4}, f'{A}/kicksmash-music-bounce.json')
    v = np.sin(2 * np.pi * 440 * np.arange(int(0.7 * SR)) / SR) * np.hanning(int(0.7 * SR)) ** 0.2         # the announcer of this test: a hum of 0.7 s, so no voice model is needed
    keep = RS.announcer_line
    def hum(text, models, cache=None): os.makedirs(os.path.dirname(cache), exist_ok=True); sf.write(cache, v, SR, subtype='FLOAT')
    RS.announcer_line = hum
    for d in ('voices', 'voices-wide', 'voices-tall'): [FO.said(s, '', f'{R}/tmpa/{d}') for s in ('Saturday night!', 'One court, two teams!', 'Nora and Emil, together!', 'Versus! Tom and Ada!', 'Game on!', 'Round one!', 'Round two!', 'The final round!')]
    RS.announcer_line = keep
    return W, M


def four(R, M):
    """Every player gets a name, and three of them a portrait that is cut out: a plain shape in one colour, no face."""
    os.makedirs(f'{M}/portraits', exist_ok=True); P = {}
    for i, c in enumerate(SHIRTS):
        im = np.zeros((900, 900, 4), np.uint8); F.cv2.ellipse(im, (450, 230), (100, 130), 0, 0, 360, (140, 170, 210, 255), -1); F.cv2.rectangle(im, (250, 380), (650, 900), (*c, 255), -1); F.cv2.imwrite(f'{M}/portraits/p{i}.png', im)
        P[str(i)] = [{'f': 'film', 'score': 1.0, 'cut': {'file': f'portraits/p{i}.png', 'face': [350, 110, 200, 240], 'open': [False, False]}}]
    P['3'] = [{'f': 'film', 'score': 0.0}]
    J(P, f'{M}/portraits.json'); J({'names': {'0': 'Nora', '1': 'Emil', '2': 'Tom', '3': 'Ada'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'Nora & Emil', 'pair_b': 'Tom & Ada', 'title_a': 'Nora & Emil', 'title_b': 'Tom & Ada', 'score': '', 'date': '19 December 2026', 'venue': ''}, f'{M}/match-1.json')


def swings(M):
    """The tracks of the three clips: one overhead in each, at a tone of the film (3, 9 and 15 s), inside its rally."""
    C = json.load(open(f'{M}/clips.json')); os.makedirs(f'{M}/tracks', exist_ok=True)
    for i, c in enumerate(C['clips']):
        f = list(range(int(6 * FPS))); hit = round(3.05 * FPS); Q = []; c['near'] = [0]
        for k in f:
            q = [[960, 400, 1.0]] * 5 + [[940, 400, .9], [980, 400, .9], [960, 400, .9], [960, 400, .9], [930 + (120 if k >= hit else 0), 310 + min(150, 5 * abs(k - hit)), .9], [990, 420, .9], [945, 500, .9], [975, 500, .9]] + [[960, 600, .9]] * 4; Q.append(q)
        J({'t0': 6.0 * i, 'players': {'0': {'f': f, 'kp': Q, 'box': [[860, 300, 1060, 800, 0.9]] * len(f)}}}, f'{M}/tracks/c{i}.json')
    J(C, f'{M}/clips.json')


SHIRTS = ((40, 40, 220), (60, 190, 40), (200, 60, 170), (0, 0, 0))          # BGR: Nora, Emil, Tom; Ada has no portrait
def sound(f, ch=1): return LM.decode(f, SR, ch)
def level(x, hz, a, b):
    """How much of this tone is in the seconds a to b."""
    q = x[int(a * SR):int(b * SR)]; return float(abs((q * np.exp(-2j * np.pi * hz * np.arange(len(q)) / SR)).mean())) if len(q) else 0.0


with tempfile.TemporaryDirectory(dir=os.environ.get('LOOK_TMP') or None) as R:
    W, M = world(R); os.environ['PATH'] = f'{R}/bin:' + os.environ['PATH']; os.environ.setdefault('OPEN_JOBS', '2'); m = F.job(R, 'a')
    m.look_track(M, 'bounce'); G = json.load(open(f'{M}/look-music.json')); check(abs(G['bpm'] - BPM) < 0.02 and all(abs(G[k] - (FIRST + n * BEAT)) < 0.02 for k, n in (('drop', 40), ('drop2', 112))), ('the beat and both drops of the track', G))
    r = m.look_of(W); check(r['rounds'] == ['c0', 'c2', 'c1'], ('the longest rally is the last round', r))
    ways = [m.opening((W, 1, tall, F.SCALE, 'glass'))[-1] for tall in (False, True)]; check(ways == ['card', 'card'], ('no names and no faces: the card', ways))        # the plan wants both, as in run_make
    check(m.opening_is_new(M, 1, True), 'both openings are on the beat of this track'); ops = [open(f'{M}/versus-m1-{k}.{e}', 'rb').read() for k in ('wide', 'tall') for e in ('mp4', 'json')]; got = m.opening_hits(W); check(got == 'no opening with the players: no shots' and ops == [open(f'{M}/versus-m1-{k}.{e}', 'rb').read() for k in ('wide', 'tall') for e in ('mp4', 'json')], ('the card has no hits before it: its files stay byte for byte', got))
    for tall in (False, True):
        lay = 'tall' if tall else 'wide'
        if tall:
            four(R, M); r = m.opening((W, 1, True, F.SCALE, 'glass')); check(r[-1] == 'players' and '3 portraits of 4' in ' '.join(r[3]), ('four names and three portraits', r)); swings(M)
            got = m.sh(['python', f'{HERE}/opening_shots.py', W, f'{M}/versus-m1-tall.mp4'], env=m.home(W))[1]; check('three shots: ' in got, ('three hits of the clips go before it', got))
        side = json.load(open(f'{M}/versus-m1-{lay}.json')); check(F.count(f'{M}/versus-m1-{lay}.mp4') == side['n'] == round(16 * side['beat'] * FPS) + (round(6 * side['beat'] * FPS) if tall else 0), ('the opening has 16 beats, and 6 more with its hits', side))
        check(side['named'] == tall and (side['words']['a'] == 'NORA & EMIL' and side['words']['hour'] == '19 DECEMBER 2026' if tall else side['words']['a'] == 'ONE COURT' and side['words']['day'] == ['SATURDAY', 'NIGHT']), ('no name in the opening without names, and the day of the film', side['words'])); check(abs(side['track_beat'] - BEAT) < 0.001 and [q['text'] for q in side['lines']][-1] == 'Game on!' and len(side['lines']) == 3 + tall, ('its beat and its lines', side))
        own = sound(f'{M}/versus-m1-{lay}.mp4'); check(max(own[int(0.02 * SR):int(0.1 * SR)].max(), 0) < 0.9 and abs(len(own) / SR - side['n'] / FPS) < 0.08, 'the sound of the opening is as long as its pictures')
        if tall:        # each player comes on an own beat, in the row of that player; Ada has the racket; and it has no music of its own beside the track
            f = f'{M}/versus-m1-tall.mp4'; b = side['beat']; pic = lambda k: LC.picture(f, round((side['card_at'] + k * b) * FPS), 1080, 1920).astype(int); near = lambda im, c: (np.abs(im - np.array(SHIRTS[c][::-1])).max(-1) < 70); rows = lambda im, c: (int(near(im[:735], c).sum()), int(near(im[875:1405], c).sum()))
            for k, up, low in ((4.85, 0, None), (6.9, 0, 1), (9.85, 2, None), (11.8, 2, None)):
                im = pic(k); q = [rows(im, c) for c in (0, 1, 2)]; check(all((q[c][0] > 8000) == (c == up) and (q[c][1] > 8000) == (c == low) for c in (0, 1, 2)), ('who is on the picture', k, q))
            im = pic(13.5); check(all(sum(rows(im, c)) > 4000 for c in (0, 1, 2)), ('all of them at the end', [rows(im, c) for c in (0, 1, 2)])); check([p['portrait'] for p in side['players']] == [True, True, True, False] and side['lines'][2]['text'] == 'Versus! Tom and Ada!', ('the list says who has a portrait', side['players']))
            low = sosfilt(butter(4, [45, 135], 'band', fs=SR, output='sos'), own[int(side['card_at'] * SR):]); r = lambda a, z: float(np.sqrt((low[int(a * b * SR):int(z * b * SR)] ** 2).mean())); q = [r(5.5, 5.8), r(10.5, 10.8), r(12, 12.3)], [r(6.6, 7.1), r(11.5, 11.9)]; check(max(q[1]) < 0.35 * min(q[0]), ('bass on the slams and no pulse of its own between them', q))
        work, segs = F.plan(m, W, tall); L = json.load(open(f'{work}/look.json')); check(LP.faults(L['parts']) == [], LP.faults(L['parts'])); [m.render_part((W, s, tall, F.SCALE)) for s in segs]
        fonts, LD.gfx.S = LD.gfx.S, '/nowhere'; os.environ.pop('HL_HOME')           # the job itself does not know where the fonts are: only its scripts are told
        k, times, _ = m.finish_layout((W, tall, 'bounce', False, F.SCALE)); os.environ['HL_HOME'] = LD.gfx.S = fonts; C = times['checks']['checks']; check(not [q for q, w in C.items() if w != 'pass' and not q.startswith('qa_')] and len(C) > 18, (lay, 'every check of a good reel passes', C)); check(C['qa_ending'] == 'pass' and ('qa_play' in C) == tall and all(w == 'pass' or w.startswith(('fail: ', 'not judged: ')) for w in C.values()), (lay, 'the house checks have their own verdicts', C)); reel = f'{W}/{lay}.mp4'; lens = [F.count(f'{s[:-5]}.mp4') for s in segs]
        start = LC.facts(f'{R}/tmpa/{lay}-m.mp4')[0]['start_time']; check(abs(float(start)) < 0.001, (lay, 'the mix itself starts the picture with the sound, before the last copy', start))
        # the pictures: as many as the plan, whatever title and wipe a part has
        check(lens == [p['to'] - p['from'] for p in L['parts']] and F.count(reel) == sum(lens), (lay, 'title and wipe change no count', lens, L['parts'])); at = np.cumsum([0] + lens); WW, HH = (1080, 1920) if tall else (1920, 1080)
        strip = F.pictures(reel, (0, HH // 2 + 300, WW, 4)).mean(1); colour = lambda i, c: float((np.abs(strip[i] - np.array(c, float)[::-1]).max(-1) < 60).mean()); lime, blue = LD.gfx.LIME, LD.gfx.BLUE; dark = tuple(v * 0.8 for v in lime), tuple(v * 0.8 for v in blue)
        if tall:      # the players' opening ends in its own flash, and the next picture is the rally: no wipe on either side
            after = [colour(at[1] + d, x) for d in (0, 1, 4) for x in (lime, dark[0])]; last = LC.picture(reel, int(at[1]) - 1, WW, HH).mean(); check(max(after) < 0.3 and last > 1.15 * LC.picture(reel, int(at[1]) - 8, WW, HH).mean(), (lay, 'from the flash of the opening straight into the first rally', after, last))
        for q, c in ((1, 0), (2, 0), (3, 1))[tall:]:
            now = [colour(at[q] + d, (lime, blue)[c]) + colour(at[q] + d, dark[c]) for d in (-1, 0)]; off = [colour(at[q] + d, (lime, blue)[c]) for d in (-LD.HALF - 2, LD.HALF + 2)]; check(min(now) > 0.85, (lay, 'the wipe covers both pictures at the cut', q, now)); check(max(off) < 0.3 or q == 1, (lay, 'and it is over after 0.3 s', q, off))
        check(colour(at[4] - 1, lime) + colour(at[4] - 1, blue) < 0.1, (lay, 'no wipe to the end card'))
        import round_title as RT
        place = [json.load(open(f'{work}/{q:02d}-point{q - 1}.json'))['look']['title'] for q in (1, 2, 3)]; check(all(t['clear'] and t['room'] == WW and any(v is not None for v in t['lane']) for t in place), (lay, 'each title has a clear place', place))
        def share(i, c, q): t = place[q - 1]; x = (WW - 900) // 2 + t['dx']; return float((np.abs(LC.picture(reel, i, WW, HH)[t['y']:t['y'] + 170, x:x + 900].astype(float) - np.array(c, float)).max(-1) < 50).mean())
        for q in (1, 2, 3): i = at[q] + 24; got = share(i, lime, q), share(i, blue, q); check((got[0] > 0.05) == (q == 3) and got[0] > 0.008, (lay, 'only the last clip has the title of the final round', q, got)); check(share(at[q] + 60, lime, q) + share(at[q] + 60, blue, q) < 0.003, (lay, 'the title is gone', q))
        # the sound: the tone of the film is where its second is, so nothing is played slower, and the drop is on the serve
        X = json.load(open(f'{R}/tmpa/{lay}-m-mix.json')); x = sound(reel); check(abs(len(x) / SR - F.count(reel) / FPS) < 0.1, (lay, 'the sound is as long as the picture')); hits = 0
        for p, a in zip(L['parts'], at):
            if p['kind'] != 'clip': continue
            for s in range(int(np.ceil(p['now'][0] + 0.3)), int(p['now'][1] - 0.3)):
                t = a / FPS + s - p['now'][0]; hits += 1; on, before = level(x, 900, t + 0.01, t + 0.09), level(x, 900, t - 0.11, t - 0.03); check(on > 3 * before, (lay, 'the sound of the match is at its place and speed', p['name'], s, on, before))
        check(hits >= 9, hits); LU = LX.loud(reel); check(abs(LU[0] + 14) < 0.5 and LU[1] <= -1.0, (lay, 'loudness', LU)); check(len(X['serves']) == 3 and len(X['voice']) == 3 + len(side['lines']) and min(q['over_rest_db'] for q in X['voice']) >= 6, (lay, 'every line is over the rest', X['voice']))
        s0 = X['serves'][0]; low = [max(level(x, h, s0 + a, s0 + a + 0.12) for h in (55, 62, 70)) for a in (-2 * BEAT + 0.01, 0.01)]; check(low[1] > 2.5 * low[0], (lay, 'the bass comes in on the first serve', low))
        rms = lambda a, b: float(np.sqrt((x[int(a * SR):int(b * SR)] ** 2).mean())); e = len(x) / SR; check(rms(e - 0.3, e) < 0.4 * rms(e - 2.0, e - 1.5), (lay, 'the music fades out at the end', rms(e - 0.3, e), rms(e - 2.0, e - 1.5)))
        print(lay, F.count(reel), 'pictures', C, flush=True)

        # the opening is the same in the reel as in its own file: drawn at 1080p and not made larger and small again, and its colours are read as what they are (every picture of a tall reel is about 3 of 255 darker than its part)
        o = LC.facts(f'{M}/versus-m1-{lay}.mp4')[0]; D = [LC.picture(reel, i, WW, HH) - F.cv2.resize(LC.picture(f'{M}/versus-m1-{lay}.mp4', i, o['width'], o['height']), (WW, HH), interpolation=F.cv2.INTER_AREA).astype(float) for i in (40, 90, 140)]; far = [float(np.abs(d).mean()) for d in D]
        # Where a file has other colour words than the reel, the scaler of ffmpeg goes through a picture of rgb with 8 bits (render.py, the last step of a part), and its quick way there rounds down: by how much hangs on the processor and on the width.
        # So the whole picture gets darker, in all colours alike: 0.4 of 255 in the wide reel of a Mac, 2.7 on a machine of the cloud, 3.2 in the tall reel of a Mac. Nobody sees that, so it has a limit of its own (`darker`). What is left without it (`rest`)
        # has the strict one, in both reels: a name that is not read changes the colours, not the light, and leaves 4.9
        darker, rest = [-float(d.mean()) for d in D], [float(np.abs(d - d.mean((0, 1))).mean()) for d in D]
        def how(d): m = d.mean((0, 1)); r, c = np.unravel_index(np.abs(d).max(-1).argmax(), d.shape[:2]); far8 = np.abs(d).max(-1) > 8; return f'mean {np.abs(d).mean():.2f}, red green blue {m.round(2).tolist()} (darker {-m.mean():.2f}, rest {np.abs(d - m).mean():.2f}), most {np.abs(d).max():.0f} in row {r} column {c}, {(d != 0).any(-1).mean():.1%} of the pixels differ, {far8.mean():.1%} by more than 8, by quarters of the height {[round(float(q.mean()) * 100, 1) for q in np.array_split(far8, 4)]} %'
        print(lay, 'the opening in the reel:', *(f'| {how(d)}' for d in D), flush=True); check(max(far) < 4.6 and max(map(abs, darker)) < 4 and max(rest) < 2.6, (lay, 'the opening changes on its way into the reel', far, [how(d) for d in D]))
        # both sounds of a moment with a voice: the hits near it are lower
        T = [q for q in X['voice'] if q['text'] in ('Round one!', 'Round two!', 'The final round!')]; check(len(T) == 3 and min(q['over_rest_db'] for q in T) >= 7.0, (lay, 'the line of a round is clear of the boom and of the hit of its title', T))

    # ---- planted faults, on the wide reel
    J({'names': {str(i): '' for i in range(4)}, 'team': {}}, f'{M}/match-1.json')          # the match of the wide reel again
    work = f'{M}/reel'; reel = f'{W}/wide.mp4'; mixf = f'{R}/tmpa/wide-m-mix.json'; keep = {f: open(f, 'rb').read() for f in (f'{work}/look.json', mixf, f'{M}/versus-m1-wide.json', f'{work}/01-point0.mp4')}
    def planted(name, what, f=None, change=None, film=reel):
        if change: d = json.loads(keep[f]); change(d); J(d, f)
        r = LC.check(film, work, mixf, f'{M}/match-1.json'); check(name in r['failed'] and r['checks'][name].startswith('fail: '), ('planted: ' + what, name, r['checks'])); [open(k, 'wb').write(v) for k, v in keep.items()]; return r
    lookf, openf, part = f'{work}/look.json', f'{M}/versus-m1-wide.json', f'{work}/01-point0.mp4'
    def swap(d): p = d['parts']; p[1]['round'], p[2]['round'] = p[2]['round'], p[1]['round']
    def late(d): d['parts'][2]['now'][1] = d['parts'][2]['film']['dead'] - 0.4
    def early(d): d['parts'][2]['now'][0] = d['parts'][2]['film']['serve'] - 0.3
    planted('title_on_the_wrong_clip', 'two titles changed places', lookf, swap); planted('cut_into_the_rally', 'a cut before the dead ball', lookf, late); planted('cut_into_the_serve', 'a cut into the serve', lookf, early)
    planted('names_the_match_does_not_have', 'names shown when the match has none', openf, lambda d: d.update(named=True, words=dict(d['words'], a='PLAYER 1')))
    planted('sound_not_at_its_own_speed', 'a source at 0.97 of its speed', mixf, lambda d: d['sound_sources'][-1].update(speed=0.97)); planted('voice_not_over_the_music', 'a line under the music', mixf, lambda d: d['voice'][-1].update(over_rest_db=2.0)); planted('a_round_without_its_line', 'the announcer is silent in one round', mixf, lambda d: d.update(lines_said=2)); planted('line_over_a_serve', 'a line over a serve', mixf, lambda d: d['voice'][-1].update(to_s=d['serves'][-1] + 0.4))
    # a wipe that makes a part longer: the same overlay without the count of its pictures, on a wipe that goes on
    ff('-i', part, '-loop', '1', '-framerate', '30000/1001', '-t', f'{(lens[1] + 4) / FPS + 0.01:.3f}', '-i', LD.wipe_picture(f'{R}/w.png', 'round', 1920, 1080, 1), '-filter_complex', f'[0:v][1:v]overlay=x=-3000:y=0:eof_action=repeat[v]', '-map', '[v]', '-map', '0:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'copy', f'{R}/long.mp4')
    check(F.count(f'{R}/long.mp4') > lens[1], 'the planted wipe adds pictures'); shutil.copy(f'{R}/long.mp4', part); r = planted('pictures_of_a_part', 'a wipe that changes the count of pictures'); check('broken' in r['failed'] or 'count_of_pictures' in r['failed'], r)
    # the sound of the opening stops after one second: the mix fills the reel with silence, so only the opening's own file says it. And a picture that stands
    keep[f'{M}/versus-m1-wide.mp4'] = open(f'{M}/versus-m1-wide.mp4', 'rb').read(); ff('-i', f'{M}/versus-m1-wide.mp4', '-map', '0:v', '-map', '0:a', '-c:v', 'copy', '-af', 'atrim=0:1', '-c:a', 'aac', f'{R}/1s.mp4'); shutil.copy(f'{R}/1s.mp4', f'{M}/versus-m1-wide.mp4'); r = planted('sound_not_as_long_as_the_picture', 'an opening with one second of sound'); check('versus-m1-wide.mp4' in r['checks']['sound_not_as_long_as_the_picture'], r)
    ff('-i', reel, '-map', '0:v', '-map', '0:a', '-c:v', 'copy', '-af', 'atrim=0:9', '-c:a', 'aac', f'{R}/silent.mp4'); planted('sound_not_as_long_as_the_picture', 'a reel whose sound ends early', film=f'{R}/silent.mp4')
    ff('-i', reel, '-i', reel, '-filter_complex', '[0:v][1:v]freezeframes=first=60:last=90:replace=59[v]', '-map', '[v]', '-map', '0:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12', '-c:a', 'copy', f'{R}/stands.mp4'); r = planted('still_picture_in_the_opening', 'a second of the opening stands still', film=f'{R}/stands.mp4'); check(r['checks']['still_picture'] == 'pass', ('the clips move', r))
    # a sound that is slow in truth: the measure of this test sees it
    p = json.load(open(lookf))['parts'][1]; a = p['from'] / FPS; one = sound(reel)[int(a * SR):]; slow = np.interp(np.arange(len(one)) * 0.9, np.arange(len(one)), one); s = int(np.ceil(p['now'][0] + 1.3)); t = s - p['now'][0]; check(level(one, 900, t + 0.01, t + 0.09) > 3 * level(one, 900, t - 0.11, t - 0.03) and not level(slow, 900, t + 0.01, t + 0.09) > 3 * level(slow, 900, t - 0.11, t - 0.03), 'planted: the sound of the film at 0.9 of its speed')
    ff('-i', reel, '-c:v', 'copy', '-af', 'volume=-8dB', '-c:a', 'aac', f'{R}/quiet.mp4'); planted('loudness', 'a reel 8 dB too quiet', film=f'{R}/quiet.mp4')
    ff('-itsoffset', f'{1 / FPS:.5f}', '-i', reel, '-i', reel, '-map', '0:v', '-map', '1:a', '-c', 'copy', f'{R}/late.mp4'); planted('picture_not_with_the_sound', 'each picture one picture after its sound', film=f'{R}/late.mp4')
    ff('-i', reel, '-t', '9', '-c', 'copy', f'{R}/short.mp4'); r = planted('count_of_pictures', 'the end of the reel is missing', film=f'{R}/short.mp4'); check(not r['broken'], ('a reel that plays is not a broken film', r));
    open(f'{R}/none.mp4', 'w').close(); check(LC.check(f'{R}/none.mp4', work, mixf)['broken'], 'an empty file is a broken reel')
    ff('-i', reel, '-an', '-c', 'copy', '-t', '3', f'{R}/mute.mp4'); open(f'{R}/text.mp4', 'w').write('no film ' * 999); check(LC.check(f'{R}/mute.mp4', work, mixf)['broken'] and LC.check(f'{R}/text.mp4', work, mixf)['broken'], 'no sound, or a file that cannot be decoded')
    try: m.look_check(W, 'wide', f'{R}/text.mp4'); stopped = False
    except RuntimeError: stopped = True
    check(stopped, 'a broken film stops the job'); J(dict(json.loads(keep[mixf]), voice=[dict(q, over_rest_db=1.0) for q in json.loads(keep[mixf])['voice']]), mixf); r = m.look_check(W, 'wide', reel); check([q for q in r['failed'] if not q.startswith('qa_')] == ['voice_not_over_the_music'] and r['failed'] == LC.failed(r['checks']), ('another failure is named, and the job goes on', r))
    # a report that cannot be read is no fault of the film
    mixed = set(LC.MIXED); open(mixf, 'w').write('{"voice": [{"te'); r = m.look_check(W, 'wide', reel)['checks']; check({q for q, w in r.items() if w.startswith('not judged') and not q.startswith('qa_')} == mixed and r['broken'] == 'pass' and r['loudness'] == 'pass', ('a mix.json that is cut off', r)); os.remove(openf); r = LC.check(reel, work, mixf)['checks']; check(r['names_the_match_does_not_have'].startswith('not judged') and r['black_pictures'] == 'pass', r)
    keepl = open(lookf).read(); open(lookf, 'w').write('nothing'); r = LC.check(reel, work, mixf); check(not r['broken'] and r['checks']['cut_off_the_beat'].startswith('not judged') and r['checks']['true_peak'] == 'pass', r); open(lookf, 'w').write(keepl); open(openf, 'wb').write(keep[openf]); open(mixf, 'wb').write(keep[mixf])
    # a title on a player, and one that hangs out of the picture: both are seen on the pictures of the reel, the plan says nothing
    t = json.load(open(f'{work}/01-point0.json'))['look']['title']; who = f'{M}/c.json'; was = open(who).read(); x = 960 + t['dx']; J({'t0': 0.0, 'fps': FPS, 'far': [2], 'players': {'2': {'f': list(range(600)), 'box': [[x - 20, t['y'] + 150, x + 20, t['y'] + 260]] * 600}}}, who); r = planted('title_covers_a_player', 'a player under the title'); check('point0' in r['checks']['title_covers_a_player'], r); open(who, 'w').write(was)
    ff('-i', reel, '-vf', 'crop=1280:1080:640:0,pad=1920:1080:0:0,setsar=1', '-t', '10', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'copy', f'{R}/side.mp4'); planted('title_off_the_picture', 'a title that hangs out of the picture', film=f'{R}/side.mp4')
    os.remove(mixf); check(LC.check(reel, work, mixf)['checks']['voice_not_over_the_music'].startswith('not judged'), 'no report of the mix: not judged')
V = LC.verdict; check([V({'ok': True}), V({'ok': False, 'failures': ['a', 'b']}), V({'verdict': 'PASS'}), V({'verdict': 'NOT JUDGED', 'reason': 'no track'}), V(None)] == ['pass', 'fail: a; b', 'pass', 'not judged: no track', 'not judged: this reel_qa.py gives no answer'] and V({'ok': None}).startswith('not judged'), 'the verdicts of reel_qa.py: what is not known is never a pass')
check(LC.house('/nowhere', 'tall')['qa_play'].startswith('not judged'), 'no work folder: not judged')
print('ok', F.n[0], 'checks')
