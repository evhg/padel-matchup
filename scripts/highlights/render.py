"""Render one segment of the reel to an mp4 (H.264, AAC 48 kHz stereo, 30000/1001 fps; 1920x1080, or 1080x1920 with TALL=1).

Segments (JSON, one per call):
  {"kind": "card", "image": "x.jpg", "dur": 3.5}       optional "hold_end": true: no fade to black at the end (the last card of a reel)
  {"kind": "clip", "t0", "t1", "track": "clip.json", "names": [...], "team": [...], "title", "sub", "tags_until": 4.0}
      optional "won": {"team": 0|1, "name": "Team X", "at": seconds of the video}: who won the point, and the moment the
          ball is dead (in the net, out, the second bounce). The line appears just after that moment, never before it.
      optional "notes": [{"t0", "t1", "who": player, "value", "unit", "label"}]: a measured number over that player's head
  {"kind": "replay", "t0", "t1", "track": "clip.json", "focus": id or null, "zoom": 2.2, "speed": 0.5, "title"}
usage: render.py <video> <segment.json> <out.mp4>
Environment: TALL=1 (the vertical reel). SCALE (K: the output is K times as large; 2 gives 3840x2160). HIRES (a folder
of 4K pieces of the match with their index.json: a segment that lies inside one piece takes its pictures from it, and
a replay at half speed then shows only real pictures; its look.json has the colours of each clip, reel_colour.py). SRMIX and CACHE (replays). COUNTER=0 (a clip without the shot
counter). FIRE_BALL=1 (the ball on fire, fireball.py: on the real observed ball points of a clip, and on the
3D-verified points of a replay instead of the lime trail). FINAL=<points.json> (the part as it goes out: with the corner of
scorebox.py in it, at 1080p, in the setting of the delivered reel; the finish then only joins. FINAL_SCORE: the score file,
or "-"; MARK, CLOCK_START, FILM, STRETCHES and MISSING as for scorebox.py). Each run prints one line that says where its pictures came from.
The file is written beside its place (<out>.<process>.part.mp4) and takes its place only when it is whole.
"""
import sys, os, json, atexit, subprocess, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx
from people import read_frames
import hdr
import film_clips
import exposure
import reel_colour
import court_file
import ways_out
# where a player is at a frame, and where the window of a close look goes: one copy, which the plan's guard reads too
from closeup import track_at, centres

GRAD_ND = os.environ.get('GRAD_ND', '1') != '0'
def _court_net_y_frac():
    hl = os.environ.get('HL_HOME') or ''
    if hl:
        cf = os.path.join(hl, 'court.json')
        if os.path.isfile(cf):
            try:
                return max(0.25, min(0.75, float(court_file.load_court(cf).get('NET_FOOT_Y', 560.0)) / 1080.0))
            except Exception:
                pass
    return 560.0 / 1080.0
NET_Y_FRAC = _court_net_y_frac()

video, segf, target = sys.argv[1], sys.argv[2], sys.argv[3]
# A file that a broken encoder leaves has a fresh time, and the next run took it for a finished part (25 December 2026). So
# the part is written under another name and moved (place) when it is whole; however this run ends, the other name is gone.
out = f'{os.path.splitext(target)[0]}.{os.getpid()}.part.mp4'
atexit.register(lambda: os.path.exists(out) and os.remove(out))
seg = json.load(open(segf))
FPS_N, FPS_D = 30000, 1001
FPS = FPS_N / FPS_D
W, H = 1920, 1080
# The vertical reel: default 920 of 1920 columns (1840x2160 native 4K -> 1080x1268 tall stage, 326 px ambient blur bands,
# +13.6% wider horizontal court view than 810 with zero upscaling); TALL_VIEW=608 gives full-bleed 9:16 (VY=0);
# TALL_FILL=blur fills top/bottom bands with a darkened blurred mirror of the live court frame.
TALL = os.environ.get('TALL') == '1'
OW, OH = (1080, 1920) if TALL else (W, H)
TALL_VIEW = int(os.environ.get('TALL_VIEW') or 920)
TALL_FILL = (os.environ.get('TALL_FILL') or 'blur').strip().lower()
def check_view(w):
    """Refuse a width of the window that cannot be drawn right: a wider one than the picture has nothing at its sides, and a
    narrower one than 9:16 needs more height than the picture has (up to 6 lines too many are only a snap, see VH)."""
    if not 0 < w <= W or H * 1080.0 / w > OH + 6:
        raise SystemExit(f'TALL_VIEW: a window of {w:g} columns cannot be drawn: from {int(np.ceil(H * 1080.0 / (OH + 6)))} to {W} only')
if TALL: check_view(TALL_VIEW)
VS = 1080.0 / float(TALL_VIEW)
_vh_raw = int(round(H * VS))
VH = OH if _vh_raw >= OH - 6 else min(OH, _vh_raw)
VY = max(0, (OH - VH) // 2)
YS = VH / float(H) if VY <= 0 else VS    # down the picture: as VS, but a picture that nearly fills the height is stretched to fill it (0.1 to 0.3%)
VX = (W - TALL_VIEW) // 2
# The scale. Every position and size in this file is a design number: it belongs to the 1920x1080 picture (the
# vertical reel: 1080x1920), and the boxes of a track file do too. SCALE=K makes the output K times as large. Only
# this block knows K: px() (a design number -> pixels of the output), fit() (a picture -> the size of the output
# picture), Art and put() (a graphic of gfx.py: drawn K times as large, measured and placed in design numbers), and
# stage(). The replay has one more number of this kind, the pixels of a 4K piece for one design unit.
K = gfx.reel_scale()
def px(v): return int(round(v * K))
PW, PH = px(W), px(H)                    # the picture of the match, in pixels of the output
def fit(img):
    """A picture at the size of the output picture."""
    h, w = img.shape[:2]
    return img if (w, h) == (PW, PH) else cv2.resize(img, (PW, PH), interpolation=cv2.INTER_CUBIC if PW > w else cv2.INTER_AREA)
class Art:
    """A graphic of gfx.py. `shape` is its design size: the layout below measures with it."""
    def __init__(self, img): self.img = img; self.shape = (img.shape[0] / K, img.shape[1] / K)
def put(fr, a, x, y, alpha=1.0):
    """Blend a graphic onto the frame, its top left corner at the design point (x, y)."""
    gfx.blit(fr, a.img, px(x), px(y), alpha)
PLAY = None                              # TALL_FOLLOW=1: (left edge, width) of the window of this frame, in columns of the source
def set_window(x, w):
    """The window of the vertical reel for one frame: any place, any width. The picture is 1080 wide, so a wider window is a
    lower picture with higher bands. Everything that stands on a place of the match (pt, fire_px) follows."""
    global PLAY, VX, VS, VH, VY, YS
    check_view(w)
    PLAY = (float(x), float(w)); VX = float(x); VS = 1080.0 / float(w)
    VH = OH if H * VS >= OH - 6 else H * VS
    VY = 0.5 * (OH - VH); YS = VH / float(H)
def window_columns():
    """The columns of the output-size picture that the stage shows in this frame, 4 more at each side for the resampling, out to a
    whole 64: OpenCV works on 16 at a time on a Mac and on up to 64 on a machine of the cloud, and what is left over at the end of a row comes out one level different."""
    if not TALL: return 0, PW
    x, w = PLAY if PLAY is not None else (VX, TALL_VIEW)
    return max(0, int(np.floor(x * K)) - 4) // 64 * 64, min(PW, -(-(int(np.ceil((x + w) * K)) + 4) // 64) * 64)
def far_light(img, plan):
    """exposure.py on the columns that the stage shows: the rest of a wide picture never gets to the vertical reel."""
    a, b = window_columns()
    if (a, b) == (0, PW): return exposure.apply_graduated_nd(img, plan, net_y_frac=NET_Y_FRAC)
    img = img.copy(); img[:, a:b] = exposure.apply_graduated_nd(img[:, a:b], plan, net_y_frac=NET_Y_FRAC)
    return img
# The bands of the vertical reel: a mirror of the court, darkened and with a blur of 22 design pixels. After such a blur a quarter
# of the design size holds everything, so the blur is made there: at SCALE=1.5 3 ms for one band and not 120 to 170.
BAND, BAND_BLUR, BAND_LIGHT = 4, 22.0, 0.42
def band(strip, h):
    """The band from the lines of the picture beside it: strip -> h lines, as wide as the strip. Its small picture has the same
    size at every SCALE. The light is taken off when it is large again, from float: no steps in a dark even part."""
    n, w = strip.shape[:2]; sw, sh = max(8, int(round(w / K / BAND))), max(2, int(round(h / K / BAND)))
    # half the size first, when that is exact: the mean of 2 x 2 pixels costs almost nothing, any other size does
    if n % 2 == 0 and w % 2 == 0 and n >= 4 * sh and w >= 4 * sw: strip = cv2.resize(strip, (w // 2, n // 2), interpolation=cv2.INTER_AREA)
    small = cv2.flip(cv2.resize(strip, (sw, sh), interpolation=cv2.INTER_AREA), 0).astype(np.float32)
    small = cv2.GaussianBlur(small, (0, 0), BAND_BLUR * K * sw / w, sigmaY=BAND_BLUR * K * sh / h)
    return cv2.convertScaleAbs(cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR), alpha=BAND_LIGHT, beta=-0.5)      # -0.5: rounded down, as always
BASE = gfx.tall_base(seg.get('venue', ''), *seg.get('foot', ['', '', ''])) if TALL else None
def stage(fr, frame=False):
    """The picture (PW x PH) on its stage: itself (wide), or cropped and set into the vertical frame."""
    if not TALL:
        if frame: cv2.rectangle(fr, (0, 0), (PW - 1, PH - 1), gfx.LIME[::-1], px(10))
        return fr
    top_h, crop_h = px(VY), px(VH)
    if PLAY is None:
        crop = cv2.resize(fr[:, px(VX):px(VX) + px(TALL_VIEW)], (px(OW), px(VH)), interpolation=cv2.INTER_AREA)
    else:
        # the window moves and widens by parts of a pixel: whole pixels would make a slow move shake
        crop_h = px(VY + VH) - top_h
        crop = cv2.warpAffine(fr, np.float64([[VS, 0, -VX * K * VS + 0.5 * (VS - 1)], [0, YS, VY * K - top_h + 0.5 * (YS - 1)]]), (px(OW), crop_h),
                              flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if VY <= 0 and VH >= OH:
        c = crop
        if frame: cv2.rectangle(c, (0, 0), (px(OW) - 1, px(OH) - 1), gfx.LIME[::-1], px(8))
        return c
    if TALL_FILL == 'blur':
        c = np.zeros((px(OH), px(OW), 3), np.uint8)
        bot_y = top_h + crop_h
        bot_h = px(OH) - bot_y
        if top_h > 0:
            c[:top_h] = band(crop[:min(crop.shape[0], top_h * 2)], top_h)
        if bot_h > 0:
            c[bot_y:] = band(crop[max(0, crop.shape[0] - bot_h * 2):], bot_h)
        c[top_h:bot_y] = crop
    else:
        c = BASE.copy()
        c[top_h:top_h + crop_h] = crop
    if frame: cv2.rectangle(c, (0, top_h), (px(OW) - 1, top_h + crop_h - 1), gfx.LIME[::-1], px(8))
    return c
def pt(x, y): return (x, y) if not TALL else ((x - VX) * VS, y * YS + VY)
FIRE = os.environ.get('FIRE_BALL') == '1'
def fire_px(u, v):
    """A point of the 1920x1080 source -> pixels of the staged output frame (what stage() returns), at the current VX."""
    if not TALL: return u * K, v * K
    if PLAY is not None: return (u - VX) * VS * K, (v * YS + VY) * K
    return (u * K - px(VX)) * px(OW) / float(px(TALL_VIEW)), v * K * px(VH) / float(PH) + px(VY)
FIRE_SCALE = K * (px(OW) / float(px(TALL_VIEW)) if TALL else 1.0)      # output px for one source px
# where the standing graphics go
BUG = (48, 40) if not TALL else (40, 36)
BADGE_L = (48, 128) if not TALL else (40, 128)      # wide: under the mark of the reel, which has the top left corner (scorebox.py)
LT = (48, 900) if not TALL else (40, 1650 if VY <= 0 else 1700)
def right(img, y=None): return (OW - img.shape[1] - (48 if not TALL else 40), (40 if not TALL else 36) if y is None else y)
# the name tags (name_tags.py) are planned before the first picture is drawn, from the same window and the same graphics as the drawing
def window(): return VX, VS, VY, YS
def boxes_of(arts):
    """The boxes of graphics [(graphic, x, y, ...)] on the reel."""
    return [(x, y, x + a.shape[1], y + a.shape[0]) for a, x, y, *_ in arts]
def film_on_reel(top=0):
    """The box in which the reel shows the film now; the bands of the vertical reel are no part of it. top: a wide picture keeps this much free at its upper side."""
    (x0, y0), (x1, y1) = pt(0, 0), pt(W, H); return max(0, x0), max(top, y0 + 4), min(OW, x1), min(OH, y1)
def tags_now(tag_at, planned, n):
    """The name tags of picture n. planned: the window that the plan had for each picture. In any other window a tag stands over somebody else: then there is none."""
    if n >= len(tag_at) or not tag_at[n]: return {}
    if planned.get(n) == window(): return tag_at[n]
    print(f'name tags: picture {n} is drawn in another window than the plan had, so it has no tag'); return {}

X264 = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p']      # one setting for every segment: build.py joins them with a stream copy
# FINAL: every part as it goes out (modal/fastreel.py, final_env). The parts are drawn at SCALE as before, get their corner at that
# size, and are made small by the filter that made the whole reel small. One encode in place of three: against the picture
# without loss it is about 1 dB nearer than the reel of three encodes (veryfast 19, medium 16, medium 20), for a third of the
# time that medium 20 takes, and the file is about 15% larger (25 December 2026).
FINAL = os.environ.get('FINAL') or None
FINAL_X264 = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
              '-color_range', 'tv', '-x264-params', 'colorprim=bt709:transfer=bt709:colormatrix=bt709']      # the names of the colours also in the stream, as local_finish.py: ffmpeg 9 leaves two of them out
LOOK = seg.get('look') or None        # the round title, the wipes and the count of pictures of this part (look_plan.py)
def look_layers(folder, first, last, k=None):
    """k: the size of the picture that they go on, when it is not the size of the drawing."""
    if not LOOK: return [], [], last
    import look_draw
    return look_draw.overlays(LOOK, OW, OH, k or K, folder, first, last)
def own_length(audio):
    """The output words of the sound of a part with a look: it ends just before the picture, so that the file is as long as its pictures and the next part starts on its beat."""
    if not (LOOK and LOOK.get('n')): return audio, ['-shortest']
    cut = f"atrim=end={LOOK['n'] / FPS - 0.03:.4f}"; audio = list(audio)
    if '-af' in audio: audio[audio.index('-af') + 1] += ',' + cut
    else: audio += ['-af', cut]
    return audio, []
def final_args(first, folder):
    """-> (more inputs, the filter graph, the output arguments) of a FINAL part. first: the number of the first of these inputs."""
    import scorebox
    k = probe(seg['path_tall'] if TALL else seg['path'])[0] / OW if LOOK and seg['kind'] == 'file' else K      # an opening keeps the size that it was drawn at: 1080p made larger and small again is soft
    ins, g, last = scorebox.part_corner(segf, FINAL, os.environ.get('FINAL_SCORE') or '-', int(round(OW * k)), int(round(OH * k)), k, folder, first, 'p')
    # The colours in the old order: first the plain yuv of a drawn part, which carries no name of its colours, then the
    # corner, then the size with the colours of the reel. Without the first two words ffmpeg makes one step of it and other numbers.
    # The last step names the colours of the reel itself (film_clips.TO709): an older ffmpeg does not take them from the output arguments.
    more, h, last = look_layers(folder, first + ins.count('-i'), last, k); small = ('scale=flags=bicubic' if LOOK and k == 1 else f'scale={OW}:{OH}:flags=lanczos') + film_clips.TO709
    # out_h_chr_pos: the colour samples of this step stand at the left of each two pixels, as the file says it (-chroma_sample_location). Without it they stand in the middle, and every colour of a part is 0.5 pixels to the left of its light.
    plain = 'scale=flags=bicubic' + film_clips.EXACT + ':out_h_chr_pos=0' + (':out_color_matrix=bt601' if seg['kind'] == 'file' else '')      # fight_open.py names the colours of its file (bt709): without this step its lime came out as (202, 254, 60) and not (200, 241, 53), also in a reel that got no look after all. A file without a name (versus.py) is bt601 already: nothing changes
    g = [f'[0:v]{plain},format=yuv420p,setparams=colorspace=unknown:range=unknown[p]', *g, *h, f"[{last}]{small}[out]"]; ins = [*ins, *more]
    return ins, ';'.join(g), ['-map', '[out]', *FINAL_X264, '-chroma_sample_location', 'left', '-metadata', f'comment={scorebox.TAG}']
def encoder(out, audio_args, speed=1.0):
    """ffmpeg that takes raw BGR frames (feed) and the given audio input, and writes the mp4. speed: how fast that sound is played."""
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{px(OW)}x{px(OH)}', '-r', f'{FPS_N}/{FPS_D}', '-i', '-']
    sound = ['-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2']; audio_args, stop = own_length(audio_args); end = [*stop, '-movflags', '+faststart', out]
    # what audio_args says after its input belongs to the output (-af), so more inputs stand before that
    k = audio_args.index('-i') + 2
    folder = None
    if FINAL or LOOK: import tempfile
    if FINAL:
        folder = tempfile.TemporaryDirectory(prefix='corner-'); ins, graph, args = final_args(2, folder.name)
        cmd = [*cmd, *audio_args[:k], *ins, '-filter_complex', graph, *audio_args[k:], *args, '-map', '1:a:0', *sound, *end]
    elif LOOK:       # a part at the full size, for a 4K master: the same title and wipes
        folder = tempfile.TemporaryDirectory(prefix='look-'); ins, h, last = look_layers(folder.name, 2, '0:v')
        cmd = [*cmd, *audio_args[:k], *ins, '-filter_complex', ';'.join([*h, f'[{last}]format=yuv420p[out]']), *audio_args[k:], '-map', '[out]', '-map', '1:a:0', *X264, *sound, *end]
    else: cmd = [*cmd, *audio_args, '-map', '0:v:0', '-map', '1:a:0', *X264, *sound, *end]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    p.pictures = folder       # the pictures of the corner live as long as the encoder
    p.sound = (audio_args[k - 1], float(audio_args[audio_args.index('-ss') + 1]) if '-ss' in audio_args else 0.0, float(audio_args[audio_args.index('-t') + 1]), speed)
    atexit.register(drop, p)      # after the folder was made: what is registered last runs first, so the encoder ends before its pictures go
    return p
def drop(enc):
    """The end of an encoder, however this run ends: it is stopped if it still runs, and only then its pictures are removed."""
    if enc.poll() is None: enc.kill(); enc.wait()
    if enc.pictures: enc.pictures.cleanup()
def feed(enc, frame):
    """One more picture for the encoder. It can end before the pictures do, with success, when the sound of the film is over: `finish` counts."""
    if enc.stdin.closed: return
    try: enc.stdin.write(frame.tobytes())
    except BrokenPipeError: shut(enc)
def shut(enc):
    try: enc.stdin.close()
    except BrokenPipeError: pass      # it has ended already: its code says how
def finish(enc, lost=0):
    """The last picture is in: wait for the file, and stop with an error when ffmpeg could not make it, or when it is shorter than the plan of the
    part. Only a film that ends before the part explains a short one. lost: pictures that the way of drawing takes off the end."""
    shut(enc)
    if enc.wait(): raise SystemExit(f'render.py: ffmpeg failed on {target}')
    source, at, secs, speed = enc.sound; want = lambda s: int(s / speed * FPS) - lost
    if count(out) < want(secs) - SLACK and source == video: secs = min(secs, max(0.0, min(sound_end(video), probe(video)[3] or 1e9) - at))
    place(want(secs))
SLACK = 2      # pictures: the last block of the sound
def place(want):
    """The part is written: it takes its place when it has the pictures that it should have."""
    got = count(out)
    if got < max(1, want - SLACK): raise SystemExit(f'render.py: {target} has {got} pictures and should have {want}: not kept')
    os.replace(out, target)

def ease(x): x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)

HDR = hdr.kind(video) if seg['kind'] in ('clip', 'fast', 'replay') else None; SDRVF = hdr.vf(HDR) if HDR else None

# Where the pictures come from: the working video (1920x1080, 30 pictures a second), or a 4K piece of the same match.
# HIRES names the folder of the pieces. Its index.json says for each file at which second of the match its first
# picture is ("start"): the picture of the match time t is at the time t - start of the piece. A piece is used only
# when the whole window of the segment can be read from it. If none does, the working video is read as before and enlarged.
from types import SimpleNamespace
def probe(path):
    """-> (width, height, pictures a second, seconds) of the video in a file."""
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate,duration:format=duration', '-of', 'json', path], capture_output=True, text=True)
    j = json.loads(r.stdout); s = j['streams'][0]; a, b = s['r_frame_rate'].split('/')
    # a file kind that keeps no length with its video stream (mkv) has it with the file
    return s['width'], s['height'], float(a) / float(b), float(s.get('duration') or j.get('format', {}).get('duration') or 0)
def pictures_end(path, near, fps):
    """Where the pictures of a file end that can really be read, in seconds from its start: its last pictures, from a second before `near`, are decoded.
    0.0 when there is none. The length that a file states can be longer: its sound's, or that of a file that was cut off."""
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-read_intervals', f'{max(0.0, near - 1):.3f}%', '-show_entries', 'frame=best_effort_timestamp_time:format=start_time', '-of', 'json', path], capture_output=True, text=True)
    j = json.loads(r.stdout or '{}'); first = j.get('format', {}).get('start_time'); T = [float(f['best_effort_timestamp_time']) for f in j.get('frames') or [] if f.get('best_effort_timestamp_time') not in (None, 'N/A')]
    return max(T) + 1 / fps - (float(first) if first not in (None, 'N/A') else 0.0) if T else 0.0
def source(t0, t1, rate=FPS, quiet=False):
    """The source of the pictures of [t0, t1] of the match, and one line that says which it is.
    rate: the pictures a second that the segment needs (a replay at half speed needs 60); a piece with fewer is not used. For a slow part the real pictures count, not the clock
    (film_clips.folder_rate, the number by which the plan says "real" or "twice"): a film of 30 in a container of 60 has each picture twice."""
    d = os.environ.get('HIRES'); why = ''
    if d and os.path.exists(os.path.join(d, 'index.json')):
        why = ', no 4K piece holds this window'
        for name, e in sorted(json.load(open(os.path.join(d, 'index.json'))).items()):
            f = os.path.join(d, name)
            if not (e['start'] <= t0 and os.path.exists(f)): continue
            w, h, fps, dur = probe(f); has = min(fps, film_clips.folder_rate(d) or fps) if rate > FPS else fps
            # near the end of the piece the stated length is no proof, and a clip ends 0.05 s after its part: the last pictures are read
            end = t1 - e['start']
            if end > dur - 1.0 and end > pictures_end(f, end, fps) + 0.001: continue
            if has < 0.99 * rate: why = f', the 4K piece {name} has {has:.2f} pictures a second and the segment needs {rate:.2f}'; continue
            print(f'source: 4K piece {name} ({w}x{h}, {fps:.2f} pictures a second) for {t0:.2f}-{t1:.2f} -> {PW}x{PH}')
            return SimpleNamespace(hires=True, file=f, shift=e['start'], w=w, h=h, fps=fps, trc=hdr.kind(f), look=reel_colour.sure(d, t0, t1, f, e['start']) if name == 'clean4k.mp4' else None)
    if not quiet:
        print(f'source: working video for {t0:.2f}-{t1:.2f} -> {PW}x{PH}' + (f' (enlarged {K} times)' if K != 1 else '') + why)
        if K != 1: ways_out.say('4K source', f'the working copy of 1080 lines, enlarged {K:g} times', f'{t0:.2f}-{t1:.2f}: ' + (why[2:] or 'there is no 4K file of the clips'))      # a soft picture
    return SimpleNamespace(hires=False, file=video, shift=0.0, w=W, h=H, fps=FPS, trc=HDR, look=None if HDR else reel_colour.sure(d, t0, t1, video))
def coloured(src, size, cut=None):
    """The filters of the clip's own colours (reel_colour.py), for the read of the film; [] is the house tone. cut: (width, height, x, y), the part of `size` that is read."""
    return [reel_colour.filters(src.look, size, cut, NET_Y_FRAC)] if src.look else []
def as_bgr(src):
    """The last filter of a read of the film: R, G, B with exact rounding (film_clips.EXACT), so a picture is the same on each machine. The clip's own colours (`coloured`) end in R, G, B already."""
    return [] if src.look else [f'scale=flags=bicubic{film_clips.EXACT},format=bgr24']
def own_ball(src, read, high, rate):
    """The pictures that read(src, i, n) gives (n of them from the i-th on; None: all), and a large ball in them without the extra colour that a small one gets (reel_colour.py `calm`). high: the lines of the whole picture."""
    if not (src.look and src.look.get('ball')): return read(src, 0, None)
    bare = SimpleNamespace(**{**vars(src), 'look': {**src.look, 'ball': 0}}); return reel_colour.calm(read(src, 0, None), lambda i, n: read(bare, i, n), high, 1 / rate)
def pictures(src, t0, dur, fps=None, columns=None):
    """`all_pictures`, with a large ball in its own colour."""
    r = fps or FPS; return own_ball(src, lambda s, i, n: all_pictures(s, t0 + i / r, dur if n is None else n / r, fps, columns), PH, r)
def all_pictures(src, t0, dur, fps=None, columns=None):
    """The pictures of [t0, t0 + dur) of the match with their times, in normal colours (hdr.py) and at PW x PH. columns: asked at the first picture, it gives the columns
    (from, to) that this part ever shows: with the clip's own colours only these are read and coloured, and the rest stays black."""
    if not src.hires:
        for t, img in read_frames(video, t0, dur, fps=fps, vf=','.join(coloured(src, (W, H)) or ([SDRVF] if SDRVF else []) + as_bgr(src))): yield t, fit(img)
        return
    # the size first, the colours after it: this is the order in which the working video itself was made
    a, b = columns() if columns and src.look else (0, PW); cut = None if (a, b) == (0, PW) else (b - a, PH, a, 0)
    vf = ([] if (src.w, src.h) == (PW, PH) else [f'scale={PW}:{PH}:flags=lanczos{film_clips.EXACT}']) + ([hdr.vf(src.trc)] if src.trc else []) + (['crop=%d:%d:%d:%d' % cut] if cut else []) + coloured(src, (PW, PH), cut) + as_bgr(src)
    if cut:
        for t, part in read_frames(src.file, t0 - src.shift, dur, fps=fps or FPS, size=(b - a, PH), vf=','.join(vf)): img = np.zeros((PH, PW, 3), np.uint8); img[:, a:b] = part; yield t + src.shift, img
        return
    for t, img in read_frames(src.file, t0 - src.shift, dur, fps=fps or FPS, size=(PW, PH), vf=','.join(vf)): yield t + src.shift, img
def count(path):
    """How many pictures a video file has; 0 for a file that cannot be read."""
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', path], capture_output=True, text=True)
    return int(r.stdout.strip().strip(',') or 0) if not r.returncode else 0
def sound_end(path):
    """Where the sound of a file ends, in seconds."""
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=duration:format=duration', '-of', 'default=nw=1:nk=1', path], capture_output=True, text=True)
    return next((float(x) for x in r.stdout.split() if x != 'N/A'), 0.0)

bugimg = Art(gfx.bug(seg.get('venue', '')))
COUNTER = os.environ.get('COUNTER') != '0'       # COUNTER=0: a clip without the shot counter (build.py then leaves "N shots" out of its sub-title)
_cnt = {}
def counter_art(hits, t, calm=False):
    """The rally counter at t, or None: it rises with each shot heard; after the last one it shows the total."""
    if not hits: return None
    k = sum(1 for h in hits if h <= t)
    if k == 0 or t > hits[-1] + 4.0: return None
    final = k == len(hits) and t > hits[-1] + 0.5
    pop = max(0.0, 1 - (t - hits[k - 1]) / 0.22) if not final else max(0.0, 1 - (t - hits[-1] - 0.5) / 0.3)
    if calm: final, pop = False, 0.0       # at six times the speed the number only counts: no jump at each shot
    key = (k, final, round(pop, 1))
    if key not in _cnt: _cnt[key] = Art(gfx.counter(k, final, key[2]))
    return _cnt[key]
def draw_counter(fr, hits, t, last_extra=1.6, calm=False):
    """The counter at the top right."""
    c = counter_art(hits, t, calm)
    if c is not None: put(fr, c, *right(c))

_met = {}
def meter_art(m, t):
    """A measured number for the top right, where the counter was, or None: {"label": "<NAME> BPM", "points": [[t, value], ...]}.
    The value at t is read off the line between the two nearest points. Only a number that was measured belongs here."""
    if not m or not m.get('points'): return None
    v = int(round(float(np.interp(t, [q[0] for q in m['points']], [q[1] for q in m['points']]))))
    if v not in _met: _met[v] = Art(gfx.counter(v, False, 0.0, m.get('label', '')))
    return _met[v]

if seg['kind'] == 'card':
    print('source: the card', seg['image'])
    img = cv2.imread(seg['image']); n = int(round(seg['dur'] * FPS))
    if img.shape[:2] != (px(OH), px(OW)): img = cv2.resize(img, (px(OW), px(OH)), interpolation=cv2.INTER_CUBIC)      # a card that was made at another scale
    enc = encoder(out, ['-f', 'lavfi', '-t', f"{seg['dur']:.3f}", '-i', 'anullsrc=r=48000:cl=stereo'])
    black = np.zeros_like(img)
    floor_a = 0.38 if seg.get('hold_end') else 0.0
    for i in range(n):
        # the last card of a reel stays to its last picture and eases gently in from a soft dim (no black flash!)
        a = floor_a + (1.0 - floor_a) * ease(i / 6) if seg.get('hold_end') else min(ease(i / 8), ease((n - 1 - i) / 8))
        feed(enc, cv2.addWeighted(img, a, black, 1 - a, 0) if a < 1 else img)
    finish(enc)

elif seg['kind'] == 'stats_card':
    import cards
    print('source: animated stats card', seg['image'], len(seg.get('rows') or []), 'stats')
    bg = cv2.imread(seg['image'])
    rows = seg.get('rows') or []
    base, tiles = cards.stats_card_layers(bg, seg.get('title') or 'Player stats', rows, tall=TALL, foot=seg.get('card_foot') or '')
    if base.shape[:2] != (px(OH), px(OW)):
        base = cv2.resize(base, (px(OW), px(OH)), interpolation=cv2.INTER_CUBIC)
    sched = cards.stats_card_schedule(
        len(tiles),
        lead=float(seg.get('lead', 0.45)),
        stagger=float(seg.get('stagger', 0.55)),
        slide=float(seg.get('slide', 0.42)),
        hold_after=float(seg.get('hold_after', 2.0)),
        fade_out=float(seg.get('fade_out', 0.25)),
    )
    dur = sched['dur']
    n = int(round(dur * FPS))
    enc = encoder(out, ['-f', 'lavfi', '-t', f'{dur:.3f}', '-i', 'anullsrc=r=48000:cl=stereo'])
    black = np.zeros_like(base)
    fade_in_f = max(1, int(round(0.25 * FPS)))
    fade_out_f = max(1, int(round(sched['fade_out'] * FPS)))
    for i in range(n):
        t = i / FPS
        fr = base.copy()
        for tile, (t0_tile, t1_tile) in zip(tiles, sched['tiles']):
            if t < t0_tile:
                continue
            u = min(1.0, (t - t0_tile) / max(1e-3, t1_tile - t0_tile))
            e = 1.0 - (1.0 - u) ** 3
            alpha = min(1.0, u / 0.65)
            tx = px(tile['x'] + tile['dx'] * (1.0 - e))
            ty = px(tile['y'] + tile['dy'] * (1.0 - e))
            gfx.blit(fr, tile['bgra'], tx, ty, alpha)
        # Ease from/to 0.38 dimmed canvas (never pitch black!) so clip->stats_card->outro has zero black flash.
        a_raw = min(ease(i / fade_in_f), ease((n - 1 - i) / fade_out_f))
        a_fade = 0.38 + 0.62 * a_raw
        feed(enc, cv2.addWeighted(fr, a_fade, black, 1 - a_fade, 0) if a_fade < 1.0 else fr)
    finish(enc)

elif seg['kind'] == 'clip':
    t0, t1 = seg['t0'], seg['t1']
    tr = json.load(open(seg['track'])) if seg.get('track') else None
    off = int(round((t0 - tr['t0']) * FPS)) if tr else 0
    tags = {i: Art(gfx.name_tag(nm, seg['team'][i])) for i, nm in enumerate(seg.get('names', [])) if nm}
    lt = Art(gfx.lower_third(seg['title'], seg.get('sub'))) if seg.get('title') else None
    pointed = {}
    def tag_art(k, tip):
        """The tag of player k with its pointer `tip` px from the left side: a tag that stands a little aside still points at its own player."""
        q = (k, px(tip))
        if q not in pointed: pointed[q] = Art(gfx.name_tag(seg['names'][k], seg['team'][k], tip=q[1] / K))
        return pointed[q]
    def aim(q):
        """The window of the vertical reel in picture q, as the drawing below sets it again (`tags_now` compares the two)."""
        global VX
        if follow_w is not None: q = min(q, len(follow) - 1); set_window(follow[q], follow_w[q])
        elif follow is not None: VX = int(round(follow[min(q, len(follow) - 1)]))
    bubble_at = []
    def bubbles(n):
        """The bubbles over the heads in picture n: [(graphic, x, y, alpha)]. A bubble follows its head softly, so the pictures before n are worked out first."""
        while len(bubble_at) <= n:
            m = len(bubble_at); s = m / FPS; aim(m); got = []; bubble_at.append(got)
            for q in says:
                if not (q['t0'] <= t0 + s <= q['t1'] + 0.3) or not tr: continue
                b = track_at(tr, m + off).get(q['who'])
                if b is not None:
                    tx, ty = pt(b[4], b[5]); old = say_at.get(id(q)); say_at[id(q)] = (tx, ty) if old is None else (0.8 * old[0] + 0.2 * tx, 0.8 * old[1] + 0.2 * ty)
                # a measured number belongs to one body: when the tracker does not have that player, it is not shown
                # (a bubble with a heart rate once stood over empty grass, and then over a player of the other pair)
                if id(q) not in say_at or (b is None and 'value' in q): continue
                tx, ty = say_at[id(q)]; im = q['img']; a = min(ease((t0 + s - q['t0']) / 0.25), ease((q['t1'] + 0.3 - t0 - s) / 0.3))
                x = int(min(max(tx - im.shape[1] / 2, 8), OW - im.shape[1] - 8)); y = int(max(96 if not TALL else VY + 4, ty - im.shape[0] - 28))
                if seg.get('score_box') and not TALL and y < 168 and x + im.shape[1] > OW - 48 - 440: y = 168      # the score box has that corner
                got.append((im, x, y, a))
        return bubble_at[n]
    def over(n):
        """Everything that is drawn over the film and the name tags in picture n, [(graphic, x, y, alpha)]: the drawing puts it, and the plan of the tags keeps clear of it."""
        s = n / FPS; got = []
        if lt is not None and s < 4.5:
            got.append((lt, int(LT[0] - 60 * (1 - ease((s - 0.2) / 0.4))), LT[1], min(ease((s - 0.2) / 0.4), ease((4.5 - s) / 0.5))))
        if wb is not None and s >= w_at:
            got.append((wb, int(LT[0] - 60 * (1 - ease((s - w_at) / 0.35))), LT[1], min(ease((s - w_at) / 0.35), ease((t1 - t0 - s) / 0.3))))
        return got + bubbles(n) + [(c, *right(c), 1.0) for c in (counter_art(seg.get('hits'), t0 + s) if COUNTER else None, meter_art(seg.get('meter'), t0 + s)) if c is not None]
    tag_window = {}
    def place_tags():
        """Where each name tag stands, for every picture of the clip (name_tags.py)."""
        import look_place, name_tags
        fixed = look_place.corner(TALL, bool(seg.get('score_box'))) + boxes_of([(bugimg, *BUG)]); title = LOOK and LOOK.get('title'); band = lambda q: []
        if title:
            import look_draw
            try: band = look_draw.title_box(title, OW, OH)
            except Exception as e: print(f'name tags: the place of the title is not known, so no tag shows while it does: {type(e).__name__}: {e}'); band = lambda q: [(0, 0, OW, OH)] if q <= look_place.TO * FPS else []
        def view(q, x, y): aim(q); return pt(x, y)
        def room(q): aim(q); tag_window[q] = window(); return film_on_reel(top=96 if not TALL else 0)
        def closed(q): return fixed + band(q) + boxes_of(over(q))
        late = [x['t0'] - t0 for x in says]      # who came late keeps the tag until the first bubble over a head, and not longer
        got = name_tags.plan(tr, off + np.arange(int(np.ceil((t1 - t0) * FPS)) + 1), {k: (a.shape[1], a.shape[0]) for k, a in tags.items()}, view, room, seg.get('tags_until', 4.0) + 0.5, FPS,
                             blocks=closed, stop=min(late) if late else None)
        for k in sorted(tags):
            on = [q for q, d in enumerate(got) if k in d]; print(f'name tag of player {k}: ' + (f'{on[0] / FPS:.2f}-{(on[-1] + 1) / FPS:.2f} s' if on else 'none (name_tags.py: no second of a clear head with room for the tag)'))
        return got
    wb = None
    if seg.get('won'):
        # after the ball is dead, never before: the picture tells the end, the line only names it
        wn = seg['won']; wb = Art(gfx.lower_third(wn['name'], wn.get('what') or 'wins the point', gfx.LIME if wn['team'] == 0 else (120, 160, 255)))
        # 'at' is the moment the ball is dead. The line once came 1.4 s after the last HIT, and at most 1.8 s before the
        # end of the clip: it named the winner while a player was still running for the ball. reel_points.py now gives
        # the dead moment and makes the clip long enough after it.
        w_at = min(max(4.7, wn['at'] - t0 + 0.35), max(0.5, (t1 - t0) - 1.4))
    # "says": [{"t0", "t1" (seconds of the video), "who": player, "text"}]: a bubble over that player's head
    says = [dict(x, img=Art(gfx.speech(x['text'], seg['team'][x['who']]))) for x in seg.get('says', [])]; say_at = {}
    says += [dict(x, img=Art(gfx.stat_bubble(x['value'], x.get('unit', ''), x.get('label'), seg['team'][x['who']]))) for x in seg.get('notes', [])]
    src = source(t0, t1)
    if src.look: GRAD_ND = False      # the clip's own colours have the far light in them (`far_light` of reel_colour.py): a second one makes the sky grey
    # TALL_FOLLOW=1: the window of the vertical reel follows the play instead of standing in the middle: its place and its
    # width for each frame come from tallfollow.plan_play (the near player who hits, and the ball). When that plan cannot
    # be made, or with TALL_PLAN=ball (local_finish.py, whose check before the drawing knows only that planner),
    # tallfollow.window gives the place and the width stays TALL_VIEW. The log and the follow file say which one it was, and why.
    follow = follow_w = None
    def shown():
        """The columns of the picture that the window shows in this part, 32 more at each side, on whole 32: there the points of the dither lie as in the whole picture."""
        if not TALL: return 0, PW
        a, b = (VX, VX + TALL_VIEW) if follow is None else (min(follow), max(np.asarray(follow) + (TALL_VIEW if follow_w is None else follow_w)))
        return max(0, int(a * K) // 32 - 1) * 32, min(PW, (-int(-b * K // 32) + 1) * 32)
    pics = pictures(src, t0, t1 - t0, columns=shown)
    if TALL and tr and os.environ.get('TALL_FOLLOW') == '1':
        import tallfollow
        nf = int(np.ceil((t1 - t0) * FPS)) + 2
        far = set(tr.get('far', []))
        for idx_u, urec in enumerate(tr.get('unlabelled') or []):
            if urec.get('zone') == 'far':
                far.add(int(urec.get('id', -1 - idx_u)))
        frames_tr = tallfollow.track_frames_with_unlabelled(tr, off, nf, track_at_fn=track_at)
        want = tallfollow.active_player_x(frames_tr, fps=FPS, far=far, w=W)
        los, his = [], []
        for fmap in frames_tr:
            xs = [(b[0] + b[2]) / 2 for k, b in fmap.items() if k not in far]
            los.append(min(xs) if xs else np.nan)
            his.append(max(xs) if xs else np.nan)
        # Follow the ball first (tallfollow.py): prefer 3D/4K 60 fps ball npz, drop body-interior false flights,
        # and pass ALL 4 tracked players (named + unlabelled) + full server boxes + hit anchors (v9 6-rule overhaul).
        srv_f = max(0, int(round((float(seg['serve_t']) - t0) * FPS))) if seg.get('serve_t') is not None else None
        bf = tallfollow.prefer_ball_path(seg.get('track'))
        fl_raw, bt0, bfps, trouble = tallfollow.flights_to_draw(bf)
        if trouble: ways_out.say('ball', 'a tall window without the ball', trouble)
        is_b3d = os.path.basename(os.path.dirname(bf or '')) == 'ball3d'
        fl = fl_raw if is_b3d else (tallfollow.filter_body_flights(fl_raw, frames_tr, t0, bt0, fps=FPS, bfps=bfps) if fl_raw else [])
        bx = tallfollow.ball_x(fl, nf, int(round((t0 - bt0) * bfps)), fps=FPS, bfps=bfps, serve_frame=srv_f) if fl else None
        srv_players = []
        srv_players_xy = []
        sp_xy = []
        ball_launch_xy = None
        if srv_f is not None and frames_tr:
            w_lo = max(0, srv_f - 10)
            w_hi = min(len(frames_tr), srv_f + 10)
            by_pid_all = {}
            by_pid_box = {}
            for q_i in range(w_lo, w_hi):
                for pk, pb in (frames_tr[q_i] or {}).items():
                    pid_i = int(pk)
                    by_pid_all.setdefault(pid_i, []).append((0.5 * (float(pb[0]) + float(pb[2])), float(pb[3])))
                    by_pid_box.setdefault(pid_i, []).append([float(pb[0]), float(pb[1]), float(pb[2]), float(pb[3])])
            srv_t_abs = float(seg['serve_t'])
            unlab_by_id = {int(u.get('id', -1 - iu)): u for iu, u in enumerate(tr.get('unlabelled') or [])}
            for pid, pts_p in by_pid_all.items():
                if not pts_p:
                    continue
                mx = float(np.median([p[0] for p in pts_p]))
                my = float(np.median([p[1] for p in pts_p]))
                boxes_p = by_pid_box.get(pid) or []
                med_box = [
                    round(float(np.median([b[0] for b in boxes_p])), 1),
                    round(float(np.median([b[1] for b in boxes_p])), 1),
                    round(float(np.median([b[2] for b in boxes_p])), 1),
                    round(float(np.median([b[3] for b in boxes_p])), 1),
                ] if boxes_p else None
                ws_p = 0.0
                pl_rec = (tr.get('players') or {}).get(str(pid)) or unlab_by_id.get(pid)
                if pl_rec and pl_rec.get('kp') and pl_rec.get('f'):
                    fs_p = np.array(pl_rec['f'], float)
                    fr_srv = (srv_t_abs - float(tr['t0'])) * float(tr.get('fps') or FPS)
                    mk = np.abs(fs_p - fr_srv) <= 10.0
                    if int(mk.sum()) >= 3:
                        kp_p = np.array(pl_rec['kp'], float)[mk]
                        bx_p = np.array(pl_rec['box'], float)[mk]
                        ff_p = fs_p[mk]
                        hgt_p = float(np.median(bx_p[:, 3] - bx_p[:, 1]))
                        for w_idx in (9, 10):
                            ok_w = kp_p[:, w_idx, 2] > 0.3
                            if int(ok_w.sum()) >= 3:
                                dw = np.linalg.norm(np.diff(kp_p[ok_w][:, w_idx, :2], axis=0), axis=1) / np.maximum(np.diff(ff_p[ok_w]), 1.0)
                                ws_p = max(ws_p, float(dw.max() / max(hgt_p, 1.0)))
                rec_s = {'id': pid, 'x': mx, 'y': my, 'far': pid in far, 'wrist_spd': round(ws_p, 3)}
                if med_box is not None:
                    rec_s['box'] = med_box
                srv_players_xy.append(rec_s)
                if pid not in far:
                    sp_xy.append((mx, my))
            srv_players = [p[0] for p in sp_xy]
            # Find earliest clean open-air ball launch near serve_t in 2D (x, y)
            best_dt = 999.0
            for fl_i in fl:
                pts_fl = fl_i.get('pts') or []
                if len(pts_fl) < 4:
                    continue
                t_st = bt0 + float(pts_fl[0][0]) / bfps
                dt = t_st - srv_t_abs
                if -0.35 <= dt <= 1.15 and abs(dt) < best_dt:
                    best_dt = abs(dt)
                    ball_launch_xy = (float(pts_fl[0][1]), float(pts_fl[0][2]))
        raw_hits = seg.get('hit_times') or seg.get('hits') or []
        hits_f = [int(round((float(h) - t0) * FPS)) for h in raw_hits if isinstance(h, (int, float))]
        wrist_hits = tallfollow.wrist_speeds_at_hits(tr, hits_f, t0, fps=FPS) if hits_f else None
        seg_team = seg.get('team')
        team_of_map = {i: int(v) for i, v in enumerate(seg_team) if v is not None} if isinstance(seg_team, list) else (
            {int(k): int(v) for k, v in seg_team.items()} if isinstance(seg_team, dict) else None
        )
        dead_t_seg = seg.get('dead') if seg.get('dead') is not None else seg.get('dead_t')
        dead_f = min(nf, max((srv_f or 0) + 1, int(round((float(dead_t_seg) - t0) * FPS)))) if dead_t_seg is not None else None
        # the boxes and the ball are in the columns of the picture that is drawn: ask the first picture how many it has
        head = next(pictures(src, t0, 0.05), None)      # a read of its own: `pics` starts when the window is known (`shown`)
        columns = W if head is None else head[1].shape[1] / K
        note = {'why': 'TALL_PLAN=ball'}
        played = tallfollow.plan_play(
            bx, frames_tr, fl, fl_raw, heard=wrist_hits, fps=FPS, view=TALL_VIEW, far=far, t0=t0, bt0=bt0, bfps=bfps,
            serve_frame=srv_f, dead_frame=dead_f, players=srv_players_xy, launch=ball_launch_xy,
            serving_team=seg.get('serving_team'), team_of=team_of_map, width=columns, note=note, strong=tallfollow.strong_flights(bf, columns),
        ) if os.environ.get('TALL_PLAN') != 'ball' else None
        follow, follow_w = played if played is not None else (tallfollow.window(
            want, bx, FPS, los, his, view=TALL_VIEW, ball_first=True,
            serve_frame=srv_f, serve_players=srv_players,
            serve_players_xy=srv_players_xy, ball_launch_xy=ball_launch_xy,
            hits_frames=hits_f or None, track_frames=frames_tr,
            wrist_by_hit=wrist_hits, serving_team=seg.get('serving_team'),
            team_of=team_of_map, dead_frame=dead_f,
        ), None)
        planner, planner_why = ('play', None) if played is not None else ('ball', note['why'])
        if planner == 'ball' and os.environ.get('TALL_PLAN') != 'ball': ways_out.say('tall window', 'the older window, which goes after the ball alone', planner_why)
        sp_str = [(int(round(p['x'])), int(round(p['y'])), 'F' if p['far'] else 'N') for p in sorted(srv_players_xy, key=lambda q: q['x'])]
        first_b = None
        if bx is not None and srv_f is not None:
            for qi in range(max(0, srv_f - 3), min(len(bx), srv_f + int(round(2.5 * FPS)))):
                if not np.isnan(bx[qi]):
                    first_b = (round((qi - srv_f) / FPS, 2), int(round(float(bx[qi]))))
                    break
        wide_s = '' if follow_w is None else f', width {follow_w.min():.0f}-{follow_w.max():.0f}'
        by_s = 'plan_play: the near player who hits, and the ball' if planner == 'play' else f'window: ball-first, because {planner_why}'
        print(f'tall window by tallfollow.{by_s} ({os.path.basename(os.path.dirname(bf))}/{os.path.basename(bf)}, {len(fl)}/{len(fl_raw)} flights' + (f', {int((~np.isnan(bx)).sum())} of {nf} ball frames' if bx is not None else '') + f'): VX {follow.min():.0f}-{follow.max():.0f}{wide_s} (start VX={follow[0]:.0f}, srv_f={srv_f}, players={sp_str}, launch={ball_launch_xy}, first_b={first_b})')
        if segf.endswith('.json'):
            try:
                f_dir = os.path.join(os.path.dirname(os.path.abspath(segf)), 'follow')
                os.makedirs(f_dir, exist_ok=True)
                f_path = os.path.join(f_dir, os.path.basename(segf)[:-5] + '.follow.json')
                with open(f_path, 'w', encoding='utf-8') as f_out:
                    json.dump({
                        't0': round(float(t0), 3),
                        't1': round(float(t1), 3),
                        'fps': round(float(FPS), 4),
                        'view': int(TALL_VIEW),
                        'width': round(float(columns), 3),      # the columns of the wide picture that `vx` is in
                        'serve_frame': srv_f,
                        'planner': planner,
                        'planner_why': planner_why,
                        # six decimals: with two, the file would break the limits of the plan (tallfollow.plan_faults)
                        'vx': [round(float(x), 1 if follow_w is None else 6) for x in follow],
                        **({} if follow_w is None else {'views': [round(float(x), 6) for x in follow_w]}),
                    }, f_out)
            except OSError:
                pass
    fire_fl = None
    fire_b3d = None
    fire_cam = None
    fire_t0 = float(seg['serve_t']) if seg.get('serve_t') is not None else None
    fire_t1 = float(seg['dead_t']) if seg.get('dead_t') is not None else None
    fire_clip_y = (px(VY), px(VY) + px(VH)) if TALL else None
    if FIRE and seg.get('track'):
        import tallfollow, fireball
        tr_p = str(seg['track'])
        b3d_jp = os.path.join(os.path.dirname(os.path.dirname(tr_p)), 'ball3d', os.path.splitext(os.path.basename(tr_p))[0] + '.json')
        if os.path.isfile(b3d_jp):
            try:
                _b3d = json.load(open(b3d_jp))
                if _b3d.get('continuous_arcs') and _b3d.get('camera'):
                    fire_b3d = _b3d
                    fire_cam = fireball._cam_from_b3d_doc(_b3d)
                    _sm = _b3d.get('sim_metrics') or {}
                    print(
                        f"fire ball (3D continuous): {len(_b3d['continuous_arcs'])} arcs, "
                        f"cont={_sm.get('continuity_pct')}% obs={_sm.get('obs_pct')}% "
                        f"g4k={_sm.get('guided_4k_pct')}% sim={_sm.get('sim_pct')}%"
                    )
            except Exception:
                fire_b3d = None
                fire_cam = None
        if fire_b3d is None or fire_cam is None:
            # Fallback to 2D observed flights only when ball3d/<cid>.json is absent
            nf_fire = int(np.ceil((t1 - t0) * FPS)) + 2
            frames_fire = tallfollow.track_frames_with_unlabelled(tr, off, nf_fire, track_at_fn=track_at) if tr else []
            fl_fire_raw, bt0_fire, bfps_fire, trouble = tallfollow.flights_to_draw(tallfollow.prefer_ball_path(seg['track']))
            if trouble: ways_out.say('ball', 'no fire on the ball', trouble)
            fire_fl = tallfollow.filter_body_flights(fl_fire_raw, frames_fire, t0, bt0_fire, fps=FPS, bfps=bfps_fire) if fl_fire_raw else []
            print(f'fire ball (2D fallback): {len(fire_fl)}/{len(fl_fire_raw)} flights')
    clip_dur = max(0.1, float(t1) - float(t0))
    audio_args = ['-ss', f'{t0:.3f}', '-t', f'{clip_dur:.3f}', '-i', video]
    fd_out = float(seg.get('fade_audio_out') or 0.0)
    if fd_out > 0.05 and clip_dur > fd_out + 0.5:
        audio_args += ['-af', f'afade=t=out:st={clip_dur - fd_out:.3f}:d={fd_out:.3f}']
    enc = encoder(out, audio_args)
    tag_at = place_tags() if tr and tags else []
    nd_params = None
    n = 0
    for t, img in pics:
        if GRAD_ND:
            if nd_params is None:
                nd_params = exposure.plan_exposure_from_frames([img], net_y_frac=NET_Y_FRAC)
                if nd_params.get('active'):
                    print(f"graduated ND active: gain={nd_params['gain_top']} gamma={nd_params['gamma_top']} yellow_boost={nd_params['yellow_boost']} delta_p90={nd_params['delta_p90']}")
        if follow_w is not None:
            q = min(n, len(follow) - 1); set_window(follow[q], follow_w[q])
            fire_clip_y = (px(VY), px(VY + VH))
        elif follow is not None: VX = int(round(follow[min(n, len(follow) - 1)]))
        # the light after the window: it is changed only where the window is
        if GRAD_ND and nd_params.get('active'): img = far_light(img, nd_params)
        fr = stage(img if TALL or img.flags.writeable else img.copy()); s = n / FPS      # the wide stage is the picture itself: it is drawn on
        if fire_b3d is not None and fire_cam is not None:
            trail_f, st_f, dp_f = fireball.fire_trail_3d(fire_b3d, t, play_t0=fire_t0, play_t1=fire_t1, cam=fire_cam)
            if trail_f:
                fireball.draw_fireball(
                    fr, [(a, *fire_px(u, v)) for a, u, v in trail_f],
                    scale=(FIRE_SCALE if PLAY is None else K * VS) * dp_f, seed=fireball.seed_of(t), strength=st_f, clip_y=fire_clip_y,
                )
        elif fire_fl:
            boxes_f = list(frames_fire[min(n, len(frames_fire) - 1)].values()) if frames_fire else None
            trail_f, st_f, dp_f = fireball.fire_trail(fire_fl, t, bt0_fire, bfps_fire, boxes=boxes_f)
            if trail_f:
                fireball.draw_fireball(
                    fr, [(a, *fire_px(u, v)) for a, u, v in trail_f],
                    scale=(FIRE_SCALE if PLAY is None else K * VS) * dp_f, seed=fireball.seed_of(t), strength=st_f, clip_y=fire_clip_y,
                )
        put(fr, bugimg, *BUG)
        for k, (x, y, tip, a) in tags_now(tag_at, tag_window, n).items(): put(fr, tag_art(k, tip), x, y, ease(a))
        for im, x, y, a in over(n): put(fr, im, x, y, a)
        feed(enc, fr); n += 1
    finish(enc)

elif seg['kind'] == 'fast':
    # the long middle of a rally at several times the speed, with the counter racing
    t0, t1 = seg['t0'], seg['t1']; sp = seg.get('speed', 6)
    chain = []; r = float(sp)
    while r > 2.0: chain.append('atempo=2.0'); r /= 2.0
    chain.append(f'atempo={r:.4f}')
    enc = encoder(out, ['-ss', f'{t0:.3f}', '-t', f'{t1 - t0:.3f}', '-i', video, '-af', ','.join(chain) + ',volume=0.6'], sp)
    ff = Art(gfx.badge(f'x{sp}', gfx.INK, gfx.LIME, 44)); lt = Art(gfx.lower_third(seg['title'], seg.get('sub'))) if seg.get('title') else None
    n = 0
    for t, img in pictures(source(t0, t1), t0, t1 - t0, fps=FPS / sp):
        fr = stage(img.copy()); s = n / FPS
        put(fr, bugimg, *BUG); put(fr, ff, *BADGE_L)
        if lt is not None and s < 4.5:
            a = min(ease((s - 0.2) / 0.4), ease((4.5 - s) / 0.5)); put(fr, lt, LT[0], LT[1], a)
        draw_counter(fr, seg.get('hits'), t, calm=True)
        feed(enc, fr); n += 1
    finish(enc)

elif seg['kind'] == 'file':
    # a part made elsewhere (the versus opening): taken as it is. versus.py makes it at the design size; at another
    # scale it is enlarged and encoded like every other segment, or the join of build.py would not hold.
    import shutil, tempfile; part = seg['path_tall'] if TALL else seg['path']; copied = not FINAL and not LOOK and probe(part)[:2] == (px(OW), px(OH))
    if FINAL:
        print(f'source: the file {part}, at {OW}x{OH}')
        with tempfile.TemporaryDirectory(prefix='corner-') as folder:
            ins, graph, args = final_args(1, folder); sound = [*own_length([])[0], '-c:a', 'aac', '-b:a', '256k'] if LOOK else ['-c:a', 'copy']
            subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', part, *ins, '-filter_complex', graph, *args, '-map', '0:a:0?', '-r', f'{FPS_N}/{FPS_D}', *sound, '-movflags', '+faststart', out], check=True)
    elif LOOK:
        print(f'source: the file {part}, enlarged {K} times')
        with tempfile.TemporaryDirectory(prefix='look-') as folder:
            ins, h, last = look_layers(folder, 1, 'p')
            subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', part, *ins, '-filter_complex', ';'.join([f'[0:v]scale={px(OW)}:{px(OH)}:flags=lanczos[p]', *h, f'[{last}]format=yuv420p[out]']), '-map', '[out]', '-map', '0:a:0?', '-r', f'{FPS_N}/{FPS_D}', *X264, *own_length([])[0], '-c:a', 'aac', '-b:a', '256k', '-movflags', '+faststart', out], check=True)
    elif copied: print('source: the file', part); shutil.copyfile(part, out)
    else:
        print(f'source: the file {part}, enlarged {K} times')
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', part, '-vf', f'scale={px(OW)}:{px(OH)}:flags=lanczos', '-r', f'{FPS_N}/{FPS_D}', *X264, '-c:a', 'copy', '-movflags', '+faststart', out], check=True)
    place(count(part) if copied else LOOK['n'] if LOOK and LOOK.get('n') else int(probe(part)[3] * FPS))

elif seg['kind'] == 'replay':
    is_ball = seg.get('on') == 'ball'
    t0, t1 = seg['t0'], seg['t1']; speed = seg.get('speed', 0.5); zoom = float(seg.get('zoom') or (1.4 if is_ball else 2.0))
    if TALL and not is_ball:
        # The 810-col tall stage already adds 2.37x horizontal / 1.33x vertical zoom; keep shot replays at 1.0x
        # (full 810-col crisp 4K width) so both the hitter AND outgoing ball path stay clearly visible (AH57).
        zoom = min(zoom, 1.0 if seg.get('badge', 'Replay') else 1.15)
    tr = json.load(open(seg['track'])) if seg.get('track') else None
    off = int(round((t0 - tr['t0']) * FPS)) if tr else 0
    # 'badge': null in the segment = no badge (a close look at a reaction is not a replay of a shot)
    rb = Art(gfx.badge(seg.get('badge', 'Replay'))) if seg.get('badge', 'Replay') else None; lt = Art(gfx.lower_third(seg['title'], seg.get('sub'))) if seg.get('title') and not is_ball else None
    # the name stands once: the line at the bottom has it for the whole replay, so a tag shows only when that line says something else
    # (reel_points.py and build.py make that line of the name itself, or of the words of the plan). A replay of a place, with no player to follow, has nobody to hang a name on,
    # and a replay that follows the ball names nobody: no line and no tag
    import name_tags
    tag = Art(gfx.name_tag(seg['focus_name'], seg.get('focus_team'))) if seg.get('focus_name') and seg.get('focus') is not None and seg.get('on') != 'ball' and not name_tags.says(seg.get('title'), seg['focus_name']) else None
    steps = int(round(1 / speed)); want = int(round((t1 - t0) * FPS * steps))      # the pictures of the replay
    # True slow motion: a 4K piece has 60 pictures a second, so at half speed every picture of the replay is a real one.
    # A film near 30 has every second one: each real picture then stands `hold` times (film_clips.py SLOW_UNDER_60), and none is made up.
    src = source(t0, t1, FPS * steps, quiet=True); hold = 1
    if not src.hires: src = source(t0, t1, FPS); hold = steps
    if src.look: GRAD_ND = False
    rate = FPS * steps if src.fps > 1.05 * FPS * steps else None      # a piece with more pictures than the replay shows (a film of 120): only so many are read, or it would play too slowly
    if hold > 1 and src.hires: rate = FPS      # a film of 30 in a container of 60 has each picture twice already: each one is read once
    n_in = int(np.ceil((t1 - t0) * FPS)) + (2 if hold > 1 else 0)
    REPLAY_TRAIL = os.environ.get('REPLAY_TRAIL') == '1'
    fl_trail, bt0_trail, bfps_trail = [], 0.0, 60.0
    ball_sw = float(TALL_VIEW if TALL else W)
    if is_ball:
        import closeup, fast_points, tallfollow
        bf_b = seg.get('ball') or (tallfollow.prefer_ball_path(seg['track']) if seg.get('track') else None)
        fl_b, bt0_b, bfps_b = fast_points.ball_for_replay(bf_b) if bf_b else ([], 0.0, FPS)      # the flights that chose this replay
        bw = closeup.ball_window(tr, fl_b, bfps_b, bt0_b, t0, t1, fps=FPS, view_w=(TALL_VIEW if TALL else None), w=W, h=H, zoom=seg.get('zoom'))
        c, cw, ch, ball_sw, zoom, first = bw['c'], bw['cw'], bw['ch'], bw['sw'], bw['zoom'], None
        if seg.get('track') and (REPLAY_TRAIL or FIRE):
            fl_r, bt0_r, bfps_r, trouble = tallfollow.flights_to_draw(bf_b)
            if trouble: ways_out.say('ball', 'a replay without the ball', trouble)
            if fl_r and tr:
                frames_r = [track_at(tr, q + off) for q in range(len(c))]
                fl_r = tallfollow.filter_body_flights(fl_r, frames_r, t0, bt0_r, fps=FPS, bfps=bfps_r)
            fl_trail, bt0_trail, bfps_trail = fl_r, bt0_r, bfps_r
    else:
        # the window follows the focus player (or the given point), smoothed
        cw, ch = int(W / zoom) // 2 * 2, int(H / zoom) // 2 * 2
        # Before the tracker has the player, the window waits where the player will be found, not at the middle of the
        # picture: a replay once opened on two seconds of empty grass, because the track began late. Where the tracker
        # loses the player, the window holds the last place; the plan draws a close look only when the player is in this
        # window for most of it (closeup.py, `framed`).
        c, first = centres(tr, seg.get('focus'), off, n_in, (seg.get('cx', W / 2), seg.get('cy', H / 2)))
        if seg.get('track') and (TALL or REPLAY_TRAIL or FIRE):
            import tallfollow
            bf_r = tallfollow.prefer_ball_path(seg['track'])
            fl_r, bt0_r, bfps_r, trouble = tallfollow.flights_to_draw(bf_r)
            if trouble: ways_out.say('ball', 'a replay without the ball', trouble)
            if fl_r and tr:
                frames_r = [track_at(tr, q + off) for q in range(len(c))]
                fl_r = tallfollow.filter_body_flights(fl_r, frames_r, t0, bt0_r, fps=FPS, bfps=bfps_r)
            fl_trail, bt0_trail, bfps_trail = fl_r, bt0_r, bfps_r
        if TALL and seg.get('track') and len(c) > 0:
            import tallfollow
            if fl_trail:
                bx_r = tallfollow.ball_x(fl_trail, len(c), int(round((t0 - bt0_trail) * bfps_trail)), fps=FPS, bfps=bfps_trail)
                bx_r, wt_r = tallfollow.bridge_ball(bx_r, fps=FPS)
                # Visible tall stage shows 920/1920 = 47.9% (+-24.0%) of cw; lead toward the ball up to 24% of cw
                # so contact AND outgoing shot direction remain in view while keeping the hitter framed.
                max_shift = cw * 0.24
                shifts = np.zeros(len(c), float)
                for qi in range(len(c)):
                    if wt_r[qi] > 0.0 and not np.isnan(bx_r[qi]):
                        diff = float(bx_r[qi]) - float(c[qi][0])
                        dist = abs(diff)
                        prox = max(0.0, 1.0 - max(0.0, dist - cw * 0.35) / max(cw * 0.35, 1.0))
                        shifts[qi] = float(np.clip(diff * 0.45 * float(wt_r[qi]) * prox, -max_shift, max_shift))
                if len(shifts) >= 5:
                    shifts = np.convolve(np.pad(shifts, 2, mode='edge'), np.ones(5) / 5.0, mode='valid')
                c[:, 0] = c[:, 0] + shifts
            # Guarantee the focus player stays inside the visible 920/1920 tall stage even during fast lunges.
            focus_id = seg.get('focus')
            if tr and focus_id is not None:
                keep_r = cw * 0.21
                for qi in range(len(c)):
                    bf_p = track_at(tr, qi + off).get(focus_id)
                    if bf_p is not None:
                        px_f = 0.5 * (float(bf_p[0]) + float(bf_p[2]))
                        c[qi][0] = float(np.clip(c[qi][0], px_f - keep_r, px_f + keep_r))
        if tr and seg.get('hit') is not None and seg.get('focus') is not None:      # a replay of a shot: the hitter is whole in the window during the swing, and no head is cut (closeup.py)
            import closeup
            at_hit = (float(seg['hit']) - tr['t0']) * FPS; shown = TALL_VIEW * cw / W if TALL else cw
            for c_ in (c, centres(tr, seg['focus'], off, len(c))[0]):      # the way to the ball of the tall window, or the player alone
                held, why = closeup.hold(tr, int(seg['focus']), c_, off, at_hit, cw, ch, shown)
                if not why: c = held; break
            else: ways_out.say('replay', 'a replay with a player at its edge', f'{os.path.basename(segf)}: {why}')      # reel_points.py asks the same before it plans the part: it does not come here
    def _subcrop(img, fx0, fy0, sw_s, sh_s, ow_, oh_):
        """Sub-pixel crop (fx0, fy0, sw_s, sh_s) -> (ow_, oh_) so slow ball pans never stair-step."""
        sx = float(ow_) / float(sw_s); sy = float(oh_) / float(sh_s)
        mat = np.float64([[sx, 0.0, -float(fx0) * sx + 0.5 * (sx - 1.0)], [0.0, sy, -float(fy0) * sy + 0.5 * (sy - 1.0)]])
        return cv2.warpAffine(img, mat, (int(ow_), int(oh_)), flags=cv2.INTER_CUBIC if ow_ > sw_s else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    def origin(cc, r=1):
        """The top left corner of the window around a centre. r: the pixels of the source for one design unit."""
        return int(np.clip((cc[0] - cw / 2) * r, 0, (W - cw) * r)), int(np.clip((cc[1] - ch / 2) * r, 0, (H - ch) * r))
    def origin_f(cc, r=1.0):
        return float(np.clip((cc[0] - cw / 2.0) * r, 0.0, (W - cw) * r)), float(np.clip((cc[1] - ch / 2.0) * r, 0.0, (H - ch) * r))
    def centre(nf):
        """The centre of the window at the (broken) frame number nf of the working video."""
        n = min(int(nf), len(c) - 1); wgt = nf - n
        return (1 - wgt) * c[n] + wgt * c[min(n + 1, len(c) - 1)]
    # 1. the zoomed pictures of the real frames. The upscale model makes cloth, lines and rackets crisper; it is mixed
    #    in at half strength and kept off the heads, where it paints over what little of a face the camera recorded.
    #    At a scale above 1 the model is off unless SRMIX asks for it: it is far too slow there on a processor.
    SRMIX = float(os.environ.get('SRMIX') or ('0.5' if K == 1 else '0'))
    import hashlib
    cdir = os.environ.get('CACHE') or os.path.join(os.path.dirname(os.path.abspath(out)), 'cache'); os.makedirs(cdir, exist_ok=True)
    ball_static = is_ball and not src.hires
    key = [t0, t1, zoom, seg.get('focus'), seg.get('cx'), seg.get('cy'), speed, SRMIX] + ([first] if first else []) + ([f"whole swing at {seg['hit']}"] if seg.get('hit') is not None else [])
    if is_ball: key += ['on-ball', round(ball_sw, 1)] + (['static-src'] if ball_static else [])
    if TALL: key += ['tall-bias-v6']
    # An entry of the cache belongs to one scale and one source: an entry of a 1080p render is never taken for a 4K
    # render. (The plain entry, scale 1 from the working video, keeps the key that it always had.)
    if K != 1 or src.hires: key += [f'scale {K}', 'piece ' + os.path.basename(src.file) if src.hires else 'working video']
    if src.look: key += [reel_colour.name_of(src.look)]
    if rate: key += [f'{rate:.2f} of {src.fps:.2f} pictures a second']
    if hold > 1: key += [f'each {hold} times', f'{want} pictures']
    cfile = os.path.join(cdir, 'replay-' + hashlib.md5(json.dumps(key).encode()).hexdigest()[:12] + '.mkv')
    CACHE_X264 = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '8', '-pix_fmt', 'yuv444p']
    if src.hires:
        # The real pictures, each one cut from the 4K picture where the window is at its own moment. They arrive in
        # normal colours, nothing is invented, and the upscale model has nothing to add. One picture at a time goes
        # through memory (a 4K picture is 25 MB): into the cache, and then from the cache onto the stage.
        if not os.path.exists(cfile):
            r = src.w / W; cws, chs = int(round(cw * r)), int(round(ch * r))
            # ffmpeg hands over only the part of the picture that the window ever touches (and 4 pixels around it,
            # for the colour samples at its edge): less to convert
            xs, ys = zip(*(origin(cc, r) for cc in c)); ux, uy = max(0, min(xs) - 4) // 2 * 2, max(0, min(ys) - 4) // 2 * 2
            uw, uh = min(src.w - ux, (max(xs) + cws - ux + 5) // 2 * 2), min(src.h - uy, (max(ys) + chs - uy + 5) // 2 * 2)
            # setpts: each picture of the piece exactly once (a phone does not keep the time between two pictures exactly even)
            vf = lambda s: ','.join([f'crop={uw}:{uh}:{ux}:{uy}'] + ([hdr.vf(s.trc)] if s.trc else []) + coloured(s, (s.w, s.h), (uw, uh, ux, uy)) + as_bgr(s) + ['setpts=N/FRAME_RATE/TB'])
            real = own_ball(src, lambda s, i, n: read_frames(s.file, t0 - s.shift + i / (rate or s.fps), t1 - t0 + (2 / FPS if hold > 1 else 0) if n is None else n / (rate or s.fps), fps=rate, size=(uw, uh), vf=vf(s)), src.h, rate or src.fps)
            wr = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{PW}x{PH}', '-r', f'{FPS_N}/{FPS_D}', '-i', '-', *CACHE_X264, '-f', 'matroska', cfile + '.part'], stdin=subprocess.PIPE)
            for m, (t, img) in enumerate(real):
                if is_ball and cw < W:
                    fx0, fy0 = origin_f(centre(m * hold / steps), r)
                    v = _subcrop(img, fx0 - ux, fy0 - uy, cws, chs, PW, PH)
                else:
                    x0, y0 = origin(centre(m * hold / steps), r)
                    v = cv2.resize(img[y0 - uy:y0 - uy + chs, x0 - ux:x0 - ux + cws], (PW, PH), interpolation=cv2.INTER_CUBIC if PW > cws else cv2.INTER_AREA)
                for _ in range(min(hold, want - m * hold) if hold > 1 else 1): wr.stdin.write(v.tobytes())
            wr.stdin.close(); wr.wait(); os.replace(cfile + '.part', cfile)
        total = count(cfile); slow = (img for t, img in read_frames(cfile, 0, 36000, size=(PW, PH)))
    else:
        # No clean file holds this part: the working video, at 30 pictures a second, each picture `hold` times.
        if not os.path.exists(cfile):
            if SRMIX > 0 and not ball_static: import sr
            wr = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', f'{FPS_N}/{FPS_D}', '-i', '-', *CACHE_X264, '-f', 'matroska', cfile + '.part'], stdin=subprocess.PIPE)
            stream = own_ball(src, lambda s, i, n: read_frames(video, t0 + i / FPS, t1 - t0 + 2 / FPS if n is None else n / FPS, vf=','.join(coloured(s, (W, H)) + as_bgr(s))), H, FPS)
            for n, (t, img) in enumerate(stream):
                if ball_static: v = np.ascontiguousarray(img)      # the whole picture: the smooth window of a ball replay is cut from it below
                else:
                    x0, y0 = origin(c[min(n, len(c) - 1)]); crop = np.ascontiguousarray(img[y0:y0 + ch, x0:x0 + cw])
                    v = cv2.resize(crop, (W, H), interpolation=cv2.INTER_CUBIC)
                    if SRMIX > 0:
                        u = cv2.resize(sr.up4(crop), (W, H), interpolation=cv2.INTER_AREA)
                        w = np.full((H, W), SRMIX, np.float32)
                        for bx in (track_at(tr, n + off).values() if tr else []):
                            hx, hy = (bx[4] - x0) * W / cw, (bx[5] + 0.11 * (bx[3] - bx[1]) - y0) * H / ch; rr = max(14.0, 0.11 * (bx[3] - bx[1]) * W / cw)
                            cv2.circle(w, (int(hx), int(hy)), int(rr * 1.5), 0.0, -1)
                        w = cv2.GaussianBlur(w, (0, 0), 12)[:, :, None]
                        v = (v * (1 - w) + u * w).astype(np.uint8)
                for _ in range(min(hold, want - n * hold)): wr.stdin.write(v.tobytes())
            wr.stdin.close()
            if wr.wait(): raise SystemExit(f'render.py: ffmpeg failed on the slow pictures of {target}')
            os.replace(cfile + '.part', cfile)
        sdr_vf = (f"scale=out_color_matrix=bt2020:out_range=tv,format=yuv444p10le,setparams=color_primaries=bt2020:color_trc={HDR}:colorspace=bt2020nc:range=tv,"
                  f"zscale=tin={HDR}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,{hdr._TAIL},format=yuv444p{hdr._grade()}") if HDR else None
        total = count(cfile); slow = (img for t, img in read_frames(cfile, 0, 36000, size=(W, H), vf=sdr_vf))
    atempo = f'atempo={speed}' if speed >= 0.5 else f'atempo=0.5,atempo={speed / 0.5}'
    enc = encoder(out, ['-ss', f'{t0:.3f}', '-t', f'{t1 - t0:.3f}', '-i', video, '-af', f'{atempo},volume={0 if LOOK else 0.45}'], speed)      # with a look no sound plays slowly: the music and one hit (look_mix.py)
    r = src.w / W if src.hires else 1
    nd_rep = None
    b3d_mod = None
    fire_rep = FIRE and bool(fl_trail or seg.get('track'))
    rep_b3d = None
    rep_cam = None
    if fire_rep:
        import fireball
        if seg.get('track'):
            _tr_r = str(seg['track'])
            _b3d_r = os.path.join(os.path.dirname(os.path.dirname(_tr_r)), 'ball3d', os.path.splitext(os.path.basename(_tr_r))[0] + '.json')
            if os.path.isfile(_b3d_r):
                try:
                    _doc_r = json.load(open(_b3d_r))
                    if _doc_r.get('continuous_arcs') and _doc_r.get('camera'):
                        rep_b3d = _doc_r
                        rep_cam = fireball._cam_from_b3d_doc(_doc_r)
                except Exception:
                    rep_b3d = None
                    rep_cam = None
    if REPLAY_TRAIL and fl_trail and not fire_rep:
        import ball_3d as b3d_mod
    def look_at(m):
        """Sets the window of picture m of the replay, and gives the top left corner of its cut of the film. The drawing and the plan of the name tag both come here."""
        global VX
        cc_m = centre(m // hold * hold / steps)      # the window stands still with a picture that stands twice
        if is_ball:      # the window follows the ball (closeup.ball_window)
            if not TALL: return origin_f(cc_m, 1.0)
            set_window(float(np.clip(float(cc_m[0]) - ball_sw / 2.0, 0.0, W - ball_sw)), ball_sw); return 0.0, 0.0
        x0, y0 = (v / r for v in origin(cc_m, r))
        if TALL:
            # Map desired centre into the 1920-wide rescaled replay frame so players near the
            # left (<267 px) or right (>1653 px) court edge stay centred instead of being sliced by fixed VX=360.
            VX = int(np.clip(round((float(cc_m[0]) - x0) * W / cw - TALL_VIEW / 2), 0, W - TALL_VIEW))
        return x0, y0
    # "badge_left": the top right corner is kept free (scorebox.py)
    under, on_top = [(rb, *(BADGE_L if seg.get('badge_left') else right(rb)))] if rb else [], [(lt, *LT)] if lt is not None else []
    tag_at, tag_window = [], {}
    if tag is not None and tr:      # by the rules of a clip: only over a head that is surely there (name_tags.py)
        import look_place
        def seen(m, x, y):
            """A point of the film -> its place on the reel in picture m of the replay."""
            x0, y0 = look_at(m); return pt((x - x0) * W / cw, (y - y0) * H / ch)
        def room(m): look_at(m); tag_window[m] = window(); return film_on_reel(top=60 if not TALL else 0)
        closed = look_place.corner(TALL, bool(seg.get('badge_left'))) + boxes_of([(bugimg, *BUG)] + under + on_top)
        tag_at = name_tags.plan(tr, off + np.arange(total) / steps, {seg['focus']: (tag.shape[1], tag.shape[0])}, seen, room, total / FPS, FPS, blocks=lambda m: closed)
    for m, pic in enumerate(slow):
        nf = m // hold * hold / steps; x0, y0 = look_at(m)      # a picture that stands twice stands still, with all that is drawn on it
        pic_fit = _subcrop(pic, x0, y0, cw, ch, PW, PH) if is_ball and ball_static and not TALL else fit(pic).copy()
        if GRAD_ND:
            if nd_rep is None:
                nd_rep = exposure.plan_exposure_from_frames([pic_fit], net_y_frac=NET_Y_FRAC)
            if nd_rep.get('active'):
                pic_fit = far_light(pic_fit, nd_rep)
        if b3d_mod is not None:
            t_cur = t0 + nf / FPS
            raw_trail = b3d_mod.verified_replay_trail_points(fl_trail, t_cur, bt0_trail, bfps=bfps_trail)
            if len(raw_trail) >= 2:
                sx_p = pic_fit.shape[1] / float(cw)
                sy_p = pic_fit.shape[0] / float(ch)
                trail_px = [(age, (u - x0) * sx_p, (v - y0) * sy_p) for age, u, v in raw_trail]
                pic_fit = b3d_mod.draw_replay_trail(pic_fit, trail_px, scale=pic_fit.shape[1] / float(W))
        if fire_rep:
            t_cur = t0 + nf / FPS
            if rep_b3d is not None and rep_cam is not None:
                trail_f, st_f, dp_f = fireball.fire_trail_3d(rep_b3d, t_cur, tail_s=0.18, cam=rep_cam)
            elif fl_trail:
                trail_f, st_f, dp_f = fireball.fire_trail(fl_trail, t_cur, bt0_trail, bfps_trail, tail_s=0.18, verified_only=True)
            else:
                trail_f, st_f, dp_f = [], 0.0, 1.0
            if trail_f:
                sx_p = pic_fit.shape[1] / float(cw)
                sy_p = pic_fit.shape[0] / float(ch)
                pic_fit = fireball.draw_fireball(pic_fit, [(age, (u - x0) * sx_p, (v - y0) * sy_p) for age, u, v in trail_f], scale=sx_p * dp_f, seed=fireball.seed_of(t_cur), strength=st_f)
        fr = stage(pic_fit, frame=True)       # a thin lime frame marks the replay
        put(fr, bugimg, *BUG)
        for a, x, y in under: put(fr, a, x, y)
        for x, y, tip, a in tags_now(tag_at, tag_window, m).values(): put(fr, Art(gfx.name_tag(seg['focus_name'], seg.get('focus_team'), tip=tip)), x, y, ease(a))
        s = m / FPS; a2 = min(ease((s - 0.2) / 0.4), ease((total / FPS - s) / 0.5))
        for a, x, y in on_top: put(fr, a, x, y, a2)
        feed(enc, fr)
    finish(enc)
print('wrote', target)
