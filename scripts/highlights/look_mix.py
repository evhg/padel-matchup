"""The sound of the look: the match, the music on its beats, the announcer and the whooshes, at the level of the hand-made reel 5.1 (-14 LUFS).

    python look_mix.py <reel.mp4> <workdir of reel_points.py> <track, or -> <out.mp4>          env: BPM, DROP (the track, from the job), HL_HOME, VOICES

<workdir>/look.json is the plan (look_plan.py). The pictures are copied. Every sound plays at the speed that it was made at. The music plays under the opening;
its drop is on the first serve and the second drop on the serve of the final round (look_music.py). It goes down under the announcer and during a rally.
A hit within 0.4 s of a line is 7 dB lower: right after "Game on!" the first round had its line, the boom of the cut and the thump of the title at once.
It writes <out>-mix.json: the level of each line of the announcer over the rest, the loudness, the pieces of the track, the speed of each sound.
"""
import json, os, subprocess, sys
import numpy as np, soundfile as sf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fight_open as FO, fightnight as FN, look_music as LM, look_plan as LP, round_sound as RS                  # noqa: E402

SR, FPS = 48000, LP.FPS
# LUFS before the master, and dB. The numbers of the hand-made reel 5.1 (its lib/finish.py, LV), but under a line of the opening the music goes down 14 dB, not 10:
# "Versus!" and "Game on!" have a slam under them too, and were 5 dB over the rest
LV = {'match': -18.5, 'music_open': -12.0, 'music_bed': -24.5, 'music_up': -15.5, 'voice_over': 7.5, 'duck_card_db': -14.0, 'duck_db': -7.0, 'whoosh': -23.0, 'title': -20.0, 'boom': -17.5, 'hit_by_voice_db': -7.0, 'impact': -15.0, 'lufs': -14.0, 'tp': -1.0}
T_VOICE, T_HIT, T_OUT, UP, RISE, DROP_UP = 0.10, 0.30, 1.34, 1.45, 1.0, 2.5       # s after a cut: the line, the hit of the title, the title leaves; the music up at a start, before an end, after a drop
FF = os.environ.get('FFMPEG', 'ffmpeg')


def loud(f):
    """-> (integrated LUFS, true peak dBTP) of a file."""
    s = subprocess.run([FF, '-nostdin', '-i', f, '-map', '0:a:0', '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr.split('Summary:')[1]
    return float(s.split('I:')[1].split('LUFS')[0]), float(s.split('Peak:')[1].split('dBFS')[0])


def add_db(*v): return 10 * np.log10(sum(10 ** (x / 10) for x in v))


def places(work, L):
    """The parts of the plan with the pictures that their files really have: [(row, look, from (s), to (s))]."""
    import share
    files = [l.strip()[6:-1] for l in open(f'{work}/list.txt') if l.strip().startswith("file '")]; at = 0; out = []
    for f, row in zip(files, L['parts']): n = share.frames(f); d = json.load(open(f[:-4] + '.json')); out.append((row, d, at / FPS, (at + n) / FPS)); at += n
    return out


def side(row):
    """What fight_open.py or versus.py wrote beside an opening, or {}: an opening without it, or with one that cannot be read, still plays."""
    f = row.get('side')
    try: d = json.load(open(f)) if f else {}
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}


def near(t, spans, reach=0.4):
    """Is a line of the announcer heard within `reach` seconds of t? spans: [(from, to)]. Pure."""
    return any(a - reach <= t <= b + reach for a, b in spans)


def track_grid(L, track):
    """The grid that the cuts were laid on. Another track would put every cut off the beat, so that is an error with a clear text; a plan without a grid gets the
    grid of the track, and a track that cannot be measured plays from its start (look_music.lay)."""
    G = L.get('grid'); name = os.path.basename(track)
    if G and G.get('file'):
        if os.path.basename(G['file']) != name: raise SystemExit(f"look_mix.py: the cuts of this reel are on the beat of {os.path.basename(G['file'])}, not of {name}: make the plan again for that track")
        return G
    try: return LM.grid(track, float(os.environ.get('BPM') or 120), float(os.environ.get('DROP') or 0))
    except (ValueError, IndexError, subprocess.SubprocessError) as e: print('LOOK_MIX no grid of the track:', type(e).__name__, str(e)[:200]); return {'file': name, 'seconds': len(LM.decode(track, 8000, 1)) / 8000}


# The joined parts start 0.021 s after their sound (the lead-in of the sound of the first part), and the copy to whole pictures made that one picture: each cut and
# each hit was seen 0.033 s after it was heard. The first picture belongs at 0.
FROM_ZERO = 'setts=pts=PTS-STARTPTS:dts=DTS-STARTPTS'


def master(pre, out_wav, tmp):
    """The whole reel to -14 LUFS with its true peak under -1 dBTP: one gain, and a limiter on four times the samples. -> the report of each round."""
    g = LV['lufs'] - loud(pre)[0]; lim = 10 ** (-1.7 / 20); rep = []
    for _ in range(6):
        subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-i', pre, '-af', f'volume={g:.3f}dB,aresample=192000,alimiter=limit={lim:.4f}:attack=2:release=80:level=false:asc=1,aresample=48000', '-c:a', 'pcm_f32le', out_wav], check=True)
        subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-i', out_wav, '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', f'{tmp}/m.m4a'], check=True); I, TP = loud(f'{tmp}/m.m4a'); rep.append({'gain_db': round(g, 2), 'lufs': I, 'true_peak': TP})
        if abs(I - LV['lufs']) <= 0.3 and TP <= LV['tp'] - 0.1: break
        if TP > LV['tp'] - 0.1: lim *= 10 ** ((LV['tp'] - 0.35 - TP) / 20)
        g += LV['lufs'] - I
    return rep


class NoParts(ValueError):
    """There is nothing to mix."""


def mix(reel, work, track, out):
    tmp = out + '.tmp'; os.makedirs(tmp, exist_ok=True); L = json.load(open(f'{work}/look.json')); P = places(work, L)
    if not P: raise NoParts(f'{work}/list.txt names no part of a reel: there is nothing to mix')
    dur = P[-1][3]; N = int(round(dur * SR)); at = lambda t: int(round(t * SR)); models = f'{FN.HL}/models'; voices = os.environ.get('VOICES') or f'{tmp}/voices'
    film = LM.decode(reel, SR, 2).copy(); film = np.pad(film[:N], ((0, max(0, N - len(film))), (0, 0))); fx = np.zeros((N, 2), np.float32); rng = np.random.default_rng(3); src = []; edge = at(0.006); r = np.linspace(0, 1, edge)[:, None]
    def put(x, t, lv): x = np.asarray(x); x = x * RS.gain_to(x[:int(0.5 * SR)], lv); i = at(t); o = max(0, -i); i = max(0, i); j = min(N, i + len(x) - o); fx[i:j] += x[o:o + j - i, None].astype(np.float32) if j > i else 0
    swoosh, down, boom, th = FN.whoosh(rng, 0.45), FN.whoosh(rng, 0.40, up=False), FN.impact(rng, 1.6, 1.0, 0.25, 0.6), RS.thump(); env = np.zeros(N); clips = [q for q in P if q[0]['kind'] == 'clip']; serves = [a + q['serve'] - q['from'] / FPS for q, _, a, _ in clips if q.get('serve') is not None]
    OL = [dict(q, **{'from': q['from'] + t0, 'to': q['to'] + t0}) for row, _, t0, _ in P for q in side(row).get('lines', [])]      # the lines of each opening
    lines = [(t0 + T_VOICE, d['look']['say']) for row, d, t0, _ in P if row['kind'] == 'clip' and d['look'].get('say')]
    said = [(t, v, s) for t, s in lines for v in [FO.said(s, models, voices)] if v is not None] if os.environ.get('VOICE', '1') == '1' else []
    talk = [(t, t + RS.audible_end(v, 30)) for t, v, _ in said] + [(q['from'], q['to']) for q in OL]; hit = lambda x, t, lv: put(x, t, lv + (LV['hit_by_voice_db'] if near(t, talk) else 0))
    ups, bed = 10 ** (LV['music_up'] / 20), 10 ** (LV['music_bed'] / 20)
    for i, (row, d, t0, t1) in enumerate(P):
        a, b, k = at(t0), min(N, at(t1)), row['kind']; first = clips and row is clips[0][0]; last = len(clips) > 1 and row is clips[-1][0]
        if k == 'file':
            env[a:b] = 10 ** (LV['music_open'] / 20); src.append({'source': row['name'] + ': the sound of the part itself', 'speed': 1.0})
        elif k == 'clip':
            x = film[a:b]; lv = RS.loudness(x) if len(x) else -99; g = float(np.clip(10 ** ((LV['match'] - lv) / 20), 0.25, 5.0)); x *= g; x[:edge] *= r[:len(x)]; x[-edge:] *= r[::-1][-len(x):]; src.append({'source': f"{row['name']}: the sound of the match", 'speed': 1.0, 'gain_db': round(20 * np.log10(g), 1)})
            s = t0 + row['serve'] - row['from'] / FPS if row.get('serve') is not None else t0
            env[a:b] = bed; env[a:min(b, at(s + DROP_UP if first or last else t0 + UP))] = ups; env[max(a, b - at(RISE)):b] = ups * 0.75
            if d['look'].get('say'): hit(th, t0 + T_HIT, LV['title']); put(down, t0 + T_OUT, LV['whoosh'] - 5)
            if first or last: hit(boom, t0 - 0.005, LV['boom'])
        elif k == 'replay': env[a:b] = ups; film[a:b] = 0; put(boom, (t0 + t1) / 2, LV['impact'])            # no slow sound of the match: the music and one hit
        else: env[a:b] = ups; src.append({'source': f"{row['name']}: a card", 'speed': 1.0})
        if d['look'].get('wipe_in'): put(swoosh, t0 - 0.36, LV['whoosh'])
    music = np.zeros((N, 2), np.float32); plan = []; G = None; duck = np.ones(N); how = 'no music'
    spans = [(t, t + RS.audible_end(v, 30), LV['duck_db']) for t, v, _ in said] + [(q['from'], q['to'], LV['duck_card_db']) for q in OL]
    for a, b, g in spans: duck[max(0, at(a - 0.05)):at(b)] = 10 ** (g / 20)
    from scipy.signal import fftconvolve
    k = int(0.16 * SR); w = np.hanning(k); w /= w.sum(); smooth = lambda v: fftconvolve(np.pad(v, (k // 2, k - k // 2 - 1), 'edge'), w, 'valid')
    if track != '-':
        G = track_grid(L, track); s0 = serves[0] if serves else (clips[0][2] if clips else 0.0); plan, how = LM.lay(G, s0, serves[-1] if len(serves) > 1 else None, dur)
    if plan:
        M = LM.render(track, plan, dur); ref = RS.loudness(M[at(s0):at(min(dur, s0 + 20))])
        if not ref > -60: plan, how = [], 'no music: the track is silent'
    if plan:
        fo = min(N, at(1.3)); fade = np.ones(N); fade[N - fo:] = np.cos(np.linspace(0, np.pi / 2, fo)) ** 1.5; fi = at(0.02); fade[:fi] = np.linspace(0, 1, fi)
        music = (M * (10 ** (-ref / 20) * smooth(env) * smooth(duck) * fade)[:, None]).astype(np.float32); src.append({'source': f"{os.path.basename(track)}: the track", 'speed': 1.0})
    voice = np.zeros((N, 2), np.float32); under = film + music + fx; VL = []
    for q in OL:       # the announcer of the opening is in its own sound: the level of the line from the whole, and the rest with the music
        a, b = at(q['from']), at(q['to']); own = RS.loudness(film[a:b]); f = q['over_fx']; v = own - add_db(0, -f); rest = add_db(v - f, RS.loudness(music[a:b])) if plan else v - f; VL.append({'text': q['text'], 'from_s': q['from'], 'to_s': q['to'], 'over_rest_db': round(v - rest, 1)})
    for t, v, s in said:
        e = RS.audible_end(v, 30); a, b = at(t), min(N, at(t + e)); u = RS.loudness(under[a:b]); lv = RS.loudness(v[:b - a]); g = 10 ** ((max(u + LV['voice_over'], -15.0) - lv) / 20); j = min(N, a + len(v)); voice[a:j] += (v[:j - a, None] * g).astype(np.float32)
        VL.append({'text': s, 'from_s': round(t, 3), 'to_s': round(t + e, 3), 'over_rest_db': round(lv + 20 * np.log10(g) - u, 1)})
    src += [{'source': 'effects made from numbers', 'speed': 1.0}, {'source': f'the announcer, {RS.VOICE}', 'speed': 1.0}]
    pre, wav = f'{tmp}/pre.wav', f'{tmp}/mix.wav'; sf.write(pre, film + music + fx + voice, SR, subtype='FLOAT'); rep = master(pre, wav, tmp)
    subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-i', reel, '-i', wav, '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-bsf:v', FROM_ZERO, '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-t', f'{dur:.4f}', '-movflags', '+faststart', out], check=True)
    for f in (pre, wav, f'{tmp}/m.m4a'): os.remove(f) if os.path.exists(f) else None
    J = {'lufs': rep[-1]['lufs'], 'true_peak': rep[-1]['true_peak'], 'master': rep, 'lines_wanted': len(lines) if os.environ.get('VOICE', '1') == '1' else 0, 'lines_said': len(said), 'voice': sorted(VL, key=lambda q: q['from_s']), 'serves': [round(s, 3) for s in serves], 'music': plan, 'music_how': how, 'grid': G, 'sound_sources': src, 'seconds': round(dur, 3)}
    with open(out[:-4] + '-mix.json', 'w') as f: json.dump(J, f, indent=1, default=float)
    print('LOOK_MIX', {k: J[k] for k in ('lufs', 'true_peak', 'seconds', 'music_how')}); [print(q) for q in J['voice']]; return J


if __name__ == '__main__':
    try: mix(*sys.argv[1:5])
    except NoParts as e: sys.exit(f'look_mix.py: {e}')
