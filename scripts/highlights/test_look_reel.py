"""A made-up match through the look of the automatic reel, with the real functions of modal/fastreel.py: the beat of a made-up track, the opening without
faces, the plan, the parts, the mix and the check, wide and tall. The finished reels are measured here a second time; then faults are planted, and each one
must come back with its name.
run: HL_HOME=<folder with fonts/> python scripts/highlights/test_look_reel.py      (ffmpeg with drawtext; about 3 minutes on two cores; no voice model)"""
import concurrent.futures as cf, copy, json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.argv = [sys.argv[0], 'tools']
import test_finish_reel as F                     # its tools only: the job with a folder in the place of the volume
import numpy as np, soundfile as sf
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
    for d in ('voices', 'voices-wide', 'voices-tall'): [FO.said(s, '', f'{R}/tmpa/{d}') for s in ('Saturday night!', 'One court, two teams!', 'Game on!', 'Round one!', 'Round two!', 'The final round!')]
    RS.announcer_line = keep
    return W, M


def sound(f, ch=1): return LM.decode(f, SR, ch)
def level(x, hz, a, b):
    """How much of this tone is in the seconds a to b."""
    q = x[int(a * SR):int(b * SR)]; return float(abs((q * np.exp(-2j * np.pi * hz * np.arange(len(q)) / SR)).mean())) if len(q) else 0.0


with tempfile.TemporaryDirectory(dir=os.environ.get('LOOK_TMP') or None) as R:
    W, M = world(R); os.environ['PATH'] = f'{R}/bin:' + os.environ['PATH']; os.environ.setdefault('OPEN_JOBS', '2'); m = F.job(R, 'a')
    m.look_track(M, 'bounce'); G = json.load(open(f'{M}/look-music.json')); check(abs(G['bpm'] - BPM) < 0.02 and all(abs(G[k] - (FIRST + n * BEAT)) < 0.02 for k, n in (('drop', 40), ('drop2', 112))), ('the beat and both drops of the track', G))
    r = m.look_of(W); check(r['rounds'] == ['c0', 'c2', 'c1'], ('the longest rally is the last round', r))
    for tall in (False, True): m.opening((W, 1, tall, F.SCALE, 'glass'))        # the plan wants both, as in run_make
    for tall in (False, True):
        lay = 'tall' if tall else 'wide'; side = json.load(open(f'{M}/versus-m1-{lay}.json')); check(F.count(f'{M}/versus-m1-{lay}.mp4') == side['n'] == round(16 * BEAT * FPS), ('the opening has 16 beats', side))
        check(not side['named'] and side['words']['a'] == 'ONE COURT' and side['words']['day'] == ['SATURDAY', 'NIGHT'], ('no name in the opening, and the day of the film', side['words']))
        work, segs = F.plan(m, W, tall); L = json.load(open(f'{work}/look.json')); check(LP.faults(L['parts']) == [], LP.faults(L['parts'])); [m.render_part((W, s, tall, F.SCALE)) for s in segs]
        k, times, _ = m.finish_layout((W, tall, 'bounce', False, F.SCALE)); C = times['checks']['checks']; check(not [q for q, w in C.items() if w != 'pass' and not q.startswith('qa_')] and len(C) > 18, (lay, 'every check of a good reel passes', C)); check(C['qa_ending'] == 'pass' and ('qa_play' in C) == tall and all(w == 'pass' or w.startswith(('fail: ', 'not judged: ')) for w in C.values()), (lay, 'the house checks have their own verdicts', C)); reel = f'{W}/{lay}.mp4'; lens = [F.count(f'{s[:-5]}.mp4') for s in segs]
        # the pictures: as many as the plan, whatever title and wipe a part has
        check(lens == [p['to'] - p['from'] for p in L['parts']] and F.count(reel) == sum(lens), (lay, 'title and wipe change no count', lens, L['parts'])); at = np.cumsum([0] + lens); WW, HH = (1080, 1920) if tall else (1920, 1080)
        strip = F.pictures(reel, (0, HH // 2 + 300, WW, 4)).mean(1); colour = lambda i, c: float((np.abs(strip[i] - np.array(c, float)[::-1]).max(-1) < 60).mean()); lime, blue = LD.gfx.LIME, LD.gfx.BLUE; dark = tuple(v * 0.8 for v in lime), tuple(v * 0.8 for v in blue)
        for q, c in ((1, 0), (2, 0), (3, 1)):
            now = [colour(at[q] + d, (lime, blue)[c]) + colour(at[q] + d, dark[c]) for d in (-1, 0)]; off = [colour(at[q] + d, (lime, blue)[c]) for d in (-LD.HALF - 2, LD.HALF + 2)]; check(min(now) > 0.85, (lay, 'the wipe covers both pictures at the cut', q, now)); check(max(off) < 0.3 or q == 1, (lay, 'and it is over after 0.3 s', q, off))
        check(colour(at[4] - 1, lime) + colour(at[4] - 1, blue) < 0.1, (lay, 'no wipe to the end card'))
        import round_title as RT
        y = LD.TITLE_Y[tall]; band = F.pictures(reel, ((WW - 900) // 2, y, 900, 170)); share = lambda i, c: float((np.abs(band[i] - np.array(c, float)[::-1]).max(-1) < 50).mean())
        for q in (1, 2, 3): i = at[q] + 24; got = share(i, lime), share(i, blue); check((got[0] > 0.05) == (q == 3) and got[0] > 0.008, (lay, 'only the last clip has the title of the final round', q, got)); check(share(at[q] + 60, lime) + share(at[q] + 60, blue) < 0.003, (lay, 'the title is gone', q))
        # the sound: the tone of the film is where its second is, so nothing is played slower, and the drop is on the serve
        X = json.load(open(f'{R}/tmpa/{lay}-m-mix.json')); x = sound(reel); check(abs(len(x) / SR - F.count(reel) / FPS) < 0.1, (lay, 'the sound is as long as the picture')); hits = 0
        for p, a in zip(L['parts'], at):
            if p['kind'] != 'clip': continue
            for s in range(int(np.ceil(p['now'][0] + 0.3)), int(p['now'][1] - 0.3)):
                t = a / FPS + s - p['now'][0]; hits += 1; on, before = level(x, 900, t + 0.01, t + 0.09), level(x, 900, t - 0.11, t - 0.03); check(on > 3 * before, (lay, 'the sound of the match is at its place and speed', p['name'], s, on, before))
        check(hits >= 9, hits); LU = LX.loud(reel); check(abs(LU[0] + 14) < 0.5 and LU[1] <= -1.0, (lay, 'loudness', LU)); check(len(X['serves']) == 3 and len(X['voice']) == 3 + len(side['lines']) and min(q['over_rest_db'] for q in X['voice']) >= 6, (lay, 'every line is over the rest', X['voice']))
        s0 = X['serves'][0]; low = [max(level(x, h, s0 + a, s0 + a + 0.12) for h in (55, 62, 70)) for a in (-2 * BEAT + 0.01, 0.01)]; check(low[1] > 2.5 * low[0], (lay, 'the bass comes in on the first serve', low))
        print(lay, F.count(reel), 'pictures', C, flush=True)

    # ---- planted faults, on the wide reel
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
    # a sound that is slow in truth: the measure of this test sees it
    p = L['parts'][1]; a = p['from'] / FPS; one = sound(reel)[int(a * SR):]; slow = np.interp(np.arange(len(one)) * 0.9, np.arange(len(one)), one); s = int(np.ceil(p['now'][0] + 1.3)); t = s - p['now'][0]; check(level(one, 900, t + 0.01, t + 0.09) > 3 * level(one, 900, t - 0.11, t - 0.03) and not level(slow, 900, t + 0.01, t + 0.09) > 3 * level(slow, 900, t - 0.11, t - 0.03), 'planted: the sound of the film at 0.9 of its speed')
    ff('-i', reel, '-c:v', 'copy', '-af', 'volume=-8dB', '-c:a', 'aac', f'{R}/quiet.mp4'); planted('loudness', 'a reel 8 dB too quiet', film=f'{R}/quiet.mp4')
    ff('-i', reel, '-t', '9', '-c', 'copy', f'{R}/short.mp4'); r = planted('broken', 'the end of the reel is missing', film=f'{R}/short.mp4'); check(r['broken'], r); open(f'{R}/none.mp4', 'w').close(); check(LC.check(f'{R}/none.mp4', work, mixf)['broken'], 'an empty file is a broken reel')
    try: m.look_check(W, 'wide', f'{R}/short.mp4'); stopped = False
    except RuntimeError: stopped = True
    check(stopped, 'a broken film stops the job'); J(dict(json.loads(keep[mixf]), voice=[dict(q, over_rest_db=1.0) for q in json.loads(keep[mixf])['voice']]), mixf); check(m.look_check(W, 'wide', reel)['failed'] == ['voice_not_over_the_music'], 'another failure is named, and the job goes on'); os.remove(mixf); check(LC.check(reel, work, mixf)['checks']['voice_not_over_the_music'].startswith('not judged'), 'no report of the mix: not judged')
V = LC.verdict; check([V({'ok': True}), V({'ok': False, 'failures': ['a', 'b']}), V({'verdict': 'PASS'}), V({'verdict': 'NOT JUDGED', 'reason': 'no track'}), V(None)] == ['pass', 'fail: a; b', 'pass', 'not judged: no track', 'not judged: this reel_qa.py gives no answer'] and V({'ok': None}).startswith('not judged'), 'the verdicts of reel_qa.py: what is not known is never a pass')
check(LC.house('/nowhere', 'tall')['qa_play'].startswith('not judged'), 'no work folder: not judged')
print('ok', F.n[0], 'checks')
