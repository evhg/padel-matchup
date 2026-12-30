"""The opening of the reel: the two teams face each other, like the start of a round in an arcade fighting game.

usage: versus.py <match.json> <faces.json> <frames_dir> <out.mp4> [still seconds ...]     (TALL=1 for the vertical reel)

An original design in Kicksmash colours: team A slides in from the left on lime, "VS" hits the middle, team B slides in
from the right on blue, the score sets, "GAME ON". Every sound is made here from numbers (no samples): whooshes, thumps,
a boom, a short chord. The announcer's lines are spoken by an offline voice when one is installed (VOICE=0 turns it off).
With a look (BEAT, the beat of the track: modal/fastreel.py) every hit is on a beat, the opening is 16 beats long, it makes no pulse and no chord of its own (the
track is the only music), and it writes <out>.json as fight_open.py does: the lines and where they are, so that the mix goes down under them.
With times after the output name, it writes those frames as <out>.jpg and no video (to look before rendering).
Environment: TALL=1 (the vertical reel). SCALE (K: the output is K times as large; 2 gives 3840x2160). KF4K (a folder of
4K frames with the names of the sampled frames: a portrait whose frame is there is cut from it, so at SCALE=2 a face has
the detail of the camera and is not an enlarged picture). Each run prints one line for each portrait that says where it
came from. <faces.json> of portrait.py: the first entry of each player is the portrait, cut from its own camera frame
("hi"); of faces.py: the largest sharp face that looks to the camera.
"""
import sys, os, json, subprocess, tempfile, numpy as np, cv2
from PIL import Image, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx, script_fonts as SF
S = os.environ.get('HL_HOME') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
matchf, facesf, frames, out = sys.argv[1:5]; stills = [float(x) for x in sys.argv[5:]]
import teams; MT = teams.whole(json.load(open(matchf))); FACES = {k: [o for o in v or [] if 'no' not in o] for k, v in json.load(open(facesf)).items()}          # "no": why a player has no portrait (portrait_search.py)
TALL = os.environ.get('TALL') == '1'
W, H = (1080, 1920) if TALL else (1920, 1080)
FPS = 30000 / 1001; DUR = 6.5
LOOKED = bool(os.environ.get('BEAT'))         # the opening of a reel with the look: on the beat of its track
LIME, INK, BLUE, WHITE = gfx.LIME, gfx.INK, (60, 110, 255), (255, 255, 255)
# "roster": who.py was not sure of every name. The title and the plates are the text of the match, so they stay. A player
# has a face here only when the name is sure: a face always has its own plate under it, and no plate is left over for it.
ROSTER = MT.get('roster') or MT; NAMED = {k: 'roster' not in MT or bool(MT['names'][str(k)]) for k in range(4)}
HOUSE = f'{gfx.S}/fonts/BarlowCondensed-ExtraBoldItalic.ttf'
def drawn(s): return SF.drawable(s, HOUSE) if s and os.path.exists(HOUSE) else s          # a name without the signs that no font here has
names = [drawn(ROSTER['names'][str(i)]) for i in range(4)]; team = [ROSTER['team'].get(str(i)) for i in range(4)]
A = sorted([k for k in range(4) if team[k] == 0], key=lambda k: names[k]); B = sorted([k for k in range(4) if team[k] == 1], key=lambda k: names[k])
MT = teams.fill(dict(MT, **{q: ROSTER[q] for q in ('names', 'team')}))
title_a = ('Team ' + MT['team_a']) if MT.get('team_a') else MT['pair_a']; title_b = ('Team ' + MT['team_b']) if MT.get('team_b') else MT['pair_b']
# "title_a" and "title_b" in match.json: the whole title of a team as the players say it ("The girls"), with no "Team"
title_a, title_b = MT.get('title_a') or title_a, MT.get('title_b') or title_b
if LOOKED:                              # no empty plate and no half pair: then the job makes the card, which has words for such a pair (open_with_look)
    import fight_open as FO
    gone = [s for s in (ROSTER['names'][str(i)] for i in range(4)) if s and not FO.can_draw(s)] + [s for s in (title_a, title_b) if not FO.pair_text(s or '')]
    if gone: sys.exit(f'versus.py: no font here can draw {len(gone)} of the names and titles: no opening with portraits')
title_a, title_b = drawn(title_a), drawn(title_b)
# The scale. Every position and size in this file is a design number: it belongs to the 1920x1080 picture (the vertical
# reel: 1080x1920). SCALE=K makes the output K times as large. Only this block knows K: px() (a design number -> pixels
# of the output), dw() and dh() (the design size of a picture that is drawn K times as large), sheet() and ital() (a
# canvas and a font of gfx.py: the text and the plates are drawn sharp at the final size, and measured in design
# numbers), and put() below (a picture at a design point). With K = 1 each of them does what the file did before.
K = gfx.reel_scale()
def px(v): return int(round(v * K))
def dw(im): return im.width / K
def dh(im): return im.height / K
def sheet(size, mode='RGBA', colour=(0, 0, 0, 0)): return gfx._sheet(mode, size, colour)
def ital(size, text=None):
    """The house font, or for a name that it has no letters for (Thai, Cyrillic) the first font that has them all."""
    if text is None or not os.path.exists(HOUSE) or SF.has_glyphs(HOUSE, text): return gfx.font(size, 'ExtraBoldItalic')
    p, i = SF.pick(text, HOUSE); return SF.ScaledFont(p, i, size, K)

# ---- the portraits: the best face of each player, cut out of its background ----
KF4K = os.environ.get('KF4K')
def face_again(im, face, m):
    """The face of a sampled frame, in a frame m times as large that the camera took up to a second before or after:
    the player moved. -> the nearest face of about the same size around the old place (x, y, w, h, how far in faces,
    how much to the camera), or None. The same detector as faces.py (YuNet, MIT licence), on the frame as stored."""
    x, y, w, h = (v * m for v in face); cx, cy = x + w / 2, y + h / 2; R = 6 * max(w, h)
    x0, y0 = int(max(0, cx - R)), int(max(0, cy - R)); cr = im[y0:int(cy + R), x0:int(cx + R)]
    det = cv2.FaceDetectorYN.create(f'{S}/models/yunet.onnx', '', (cr.shape[1], cr.shape[0]), 0.6, 0.3, 50)
    best = None; found = det.detect(cr)[1]
    for f in ([] if found is None else found):
        d = float(np.hypot(x0 + f[0] + f[2] / 2 - cx, y0 + f[1] + f[3] / 2 - cy)) / max(w, h)
        if 0.5 <= f[2] / w <= 2 and d <= 3 and (best is None or d < best[4]): best = (x0 + float(f[0]), y0 + float(f[1]), float(f[2]), float(f[3]), d, float(abs(f[4] - f[6]) / f[2]))
    return best
def portrait(k, height):
    """-> the portrait of player k, px(height) high, and the design place of the face inside it; None when the frames of
    this match hold no face of the player (28 November 2026: a film of two matches, whose first match had one clip, gave
    one player no face, and the opening failed on an empty list). The name plate then shows alone."""
    if not FACES.get(str(k)):
        print(f"portrait {k} {names[k]}: no face in this match's frames; the name plate shows alone"); return None
    if FACES[str(k)][0].get('hi'):
        # portrait.py chose it (best first): its frame of the camera file, and the face in that frame
        o = FACES[str(k)][0]; hi = o['hi']
        im = cv2.imread(os.path.join(os.path.dirname(os.path.abspath(facesf)), hi['file'])); x, y, w, h = hi['face']
        said = f"{hi['file']} ({hi['t']:.2f} s), score {o.get('score', 0):.3f}"
    else:
        c = [o for o in FACES[str(k)] if o['sharp'] >= 220] or FACES[str(k)]
        o = max(c, key=lambda o: o['face'][2] ** 1.5 * min(o['sharp'], 450) * o['eyes'] ** 2)
        im = cv2.imread(f"{frames}/{o['f']}"); x, y, w, h = o['face']; said = f"sampled frame {o['f']}"
    if KF4K and not o.get('hi') and os.path.exists(f"{KF4K}/{o['f']}"):      # the same name, not the same moment: find the player again
        big = cv2.imread(f"{KF4K}/{o['f']}"); f = face_again(big, o['face'], big.shape[1] / im.shape[1])
        if f is None: said += ' (the 4K frame has no face near the old place)'
        else:
            im = big; x, y, w, h = f[:4]; said = f"4K frame {KF4K}/{o['f']}, the face {f[4]:.1f} faces from its old place"
            if f[5] < 0.6 * o['eyes']: said += f", and turned away more (eyes {f[5]:.2f} of the face width; sampled frame: {o['eyes']:.2f})"
    cx = x + w / 2; r = max(w, h)
    if os.environ.get('HDR'):      # the frames of an HDR video are stored as read
        import hdr; im = hdr.sdr(im, os.environ['HDR'])
    x0, x1 = int(max(0, cx - 2.1 * r)), int(min(im.shape[1], cx + 2.1 * r)); y0, y1 = int(max(0, y - 1.1 * r)), int(min(im.shape[0], y + 3.9 * r))
    cr = im[y0:y1, x0:x1]
    from rembg import remove, new_session
    global _ses
    try: _ses
    except NameError:
        # CUTOUT names the model that cuts the person out. The first one (u2net_human_seg) keeps a fence or a net
        # behind the player; birefnet-general-lite (MIT licence, about 7 seconds a portrait) does not.
        # Without the memory arena of the runtime: with it the process kept 12 GB from the second portrait to the end
        # (and the kernel killed it); without it, 7 GB while one portrait is cut and under 1 GB after. The mask is the same.
        import onnxruntime; so = onnxruntime.SessionOptions(); so.enable_cpu_mem_arena = False
        os.environ.setdefault('U2NET_HOME', f'{S}/models/u2net'); _ses = new_session(os.environ.get('CUTOUT', 'u2net_human_seg'), sess_opts=so)
    if os.environ.get('GRADE'):      # under the lamps of a hall a face is pale and blue: a little warmer
        cr = np.clip(cr.astype(np.float32) * np.array([0.93, 1.0, 1.06], np.float32), 0, 255).astype(np.uint8)
    rgba = np.array(remove(cv2.cvtColor(cr, cv2.COLOR_BGR2RGB), session=_ses, post_process_mask=os.environ.get('CUTOUT', 'u2net_human_seg').startswith('u2net')))
    # only the person: a loose hand of somebody else, or a piece of a racket, goes.
    # Bridge thin vertical net/cage posts before component grouping so a single player is never split in half.
    al = (rgba[:, :, 3] > 100).astype(np.uint8)
    bridge = cv2.morphologyEx(al, cv2.MORPH_CLOSE, np.ones((3, max(3, int(round(r * 0.22)))), np.uint8))
    nlab, lab, stats, _ = cv2.connectedComponentsWithStats(bridge, 8)
    if nlab > 2:
        fx_i = int(np.clip(round(cx - x0), 0, rgba.shape[1] - 1))
        fy_i = int(np.clip(round(y + h / 2 - y0), 0, rgba.shape[0] - 1))
        main_lab = int(lab[fy_i, fx_i])
        if main_lab == 0:
            main_lab = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        keep = (lab == main_lab)
        largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        if largest != main_lab:
            keep |= (lab == largest)
        rgba[:, :, 3] = np.where(keep, rgba[:, :, 3], 0)
    # the cut at the chest fades out, so no hard edge shows
    fade = np.ones(rgba.shape[0], np.float32); n = int(rgba.shape[0] * 0.14); fade[-n:] = np.linspace(1, 0, n) ** 0.7
    rgba[:, :, 3] = (rgba[:, :, 3] * fade[:, None]).astype(np.uint8)
    print(f"portrait {k} {names[k]}: {said}; face {w:.0f} pixels wide, cut {rgba.shape[1]}x{rgba.shape[0]} -> {px(height)} high ({px(height) / rgba.shape[0]:.2f} times)")
    p = Image.fromarray(rgba).resize((int(rgba.shape[1] * height * K / rgba.shape[0]), px(height)), Image.LANCZOS)
    rgb = p.convert('RGB').filter(ImageFilter.UnsharpMask(radius=2.2 * K, percent=70, threshold=2))      # real pixels, a little crisper; no invented detail
    p = Image.merge('RGBA', (*rgb.split(), p.split()[3]))
    # the face's place inside the portrait, so two portraits can stand with their heads level
    return p, ((cx - x0) * height / rgba.shape[0], (y + h / 2 - y0) * height / rgba.shape[0])

def put(canvas, img, x, y):
    """alpha_composite at the design point (x, y) that also takes a place partly outside the canvas."""
    x, y = px(x), px(y); cx0, cy0 = max(0, x), max(0, y); cx1, cy1 = min(canvas.width, x + img.width), min(canvas.height, y + img.height)
    if cx1 <= cx0 or cy1 <= cy0: return
    canvas.alpha_composite(img.crop((cx0 - x, cy0 - y, cx1 - x, cy1 - y)), (cx0, cy0))
def tint(img, colour):
    a = img.split()[3]; s = Image.new('RGBA', img.size, colour + (255,)); s.putalpha(a); return s
def plate(text, bg, fg, size, pad=26, skew=16):
    f = ital(size, text); text = SF.ltr(text); tw = int(f.getlength(text)); h = int(size * 1.18)
    im, d = sheet((tw + 2 * pad + skew, h))
    d.polygon([(skew, 0), (tw + 2 * pad + skew, 0), (tw + 2 * pad, h), (0, h)], fill=bg + (255,))
    d.text((pad + skew // 2, -int(size * 0.06)), text, font=f, fill=fg + (255,)); return im
def words(text, size, fill, shadow=None, off=8):
    f = ital(size, text); text = SF.ltr(text); tw = int(f.getlength(text)); h = int(size * 1.2)
    im, d = sheet((tw + 40, h + 20))
    if shadow: d.text((10 + off, off), text, font=f, fill=shadow + (255,))
    d.text((10, 0), text, font=f, fill=fill + (255,)); return im
def fit_words(text, size, maxw, fill, shadow=None):
    while size > 44 and ital(size, text).getlength(text) > maxw: size -= 6
    return words(text, size, fill, shadow, off=max(4, size // 14))
def e_out(x): x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3
def e_back(x):
    x = min(1.0, max(0.0, x)); c = 1.70158; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2

# ---- the layout ----
if TALL:
    PH = 600
    SLOT = {A[0]: (280, 800), A[1]: (800, 800), B[0]: (280, 1660), B[1]: (800, 1660)}       # the middle of the feet line of each portrait
    TITLE_A, TITLE_B = (60, 70, 'l'), (W - 60, 990, 'r'); VS_AT, VS_SIZE = (540, 905), 250; SCORE_Y = 1765; MAXW = W - 120
    PANEL_A = [(0, 0), (W, 0), (W, 860), (0, 980)]; PANEL_B = [(0, 1000), (W, 880), (W, H), (0, H)]
else:
    PH = 560
    SLOT = {A[0]: (195, 800), A[1]: (625, 800), B[0]: (1295, 800), B[1]: (1725, 800)}
    TITLE_A, TITLE_B = (70, 36, 'l'), (W - 70, 36, 'r'); VS_AT, VS_SIZE = (960, 450), 300; SCORE_Y = 940; MAXW = 800
    PANEL_A = [(0, 0), (1030, 0), (870, H), (0, H)]; PANEL_B = [(1050, 0), (W, 0), (W, H), (890, H)]
P = {k: portrait(k, PH) if NAMED[k] else None for k in range(4)}
def panel(poly, colour, phase):
    im, d = sheet((W, H))
    base = tuple(int(INK[i] * 0.72 + colour[i] * 0.28) for i in range(3)); d.polygon(poly, fill=base + (255,))
    st, ds = sheet((W, H))
    for x in range(-H, W + H, 90): ds.polygon([(x + phase, 0), (x + 34 + phase, 0), (x + 34 - H * 0.3 + phase, H), (x - H * 0.3 + phase, H)], fill=colour + (26,))
    mask, dm = sheet((W, H), 'L', 0); dm.polygon(poly, fill=255); im.paste(st, (0, 0), Image.composite(st.split()[3], Image.new('L', im.size, 0), mask))
    return im
VS_IMG = words('VS', VS_SIZE, WHITE, INK, off=VS_SIZE // 16)
GO = plate('GAME ON', LIME, INK, 96 if not TALL else 112, pad=30, skew=24 if not TALL else 30)
GO_AT = (W // 2, 205) if not TALL else (VS_AT[0], VS_AT[1] + 22)      # wide: above the faces and below team titles; vertical: below Team A plates
T_A = fit_words(title_a.upper(), 104, MAXW, WHITE, INK); T_B = fit_words(title_b.upper(), 104, MAXW, WHITE, INK)
_score_text = 'MATCH HIGHLIGHTS' if os.environ.get('NO_SCORE_SPOILER') == '1' else MT['score'].replace('   ', '  ·  ')
_sc_size = 84 if not TALL else (54 if len(_score_text) > 10 else 66)
SC = plate(_score_text, INK, LIME, _sc_size, pad=42, skew=24) if _score_text.strip() else None      # no score yet: no empty plate, and no sound for it
META = words('  ·  '.join(x for x in (drawn(MT.get('venue')), MT['date']) if x).upper(), 34, (200, 205, 212))      # a match can have no venue
NAME = {k: plate(names[k].upper(), LIME if team[k] == 0 else BLUE, INK if team[k] == 0 else WHITE, 62) for k in range(4)}
# A match where nobody said who is who has the team's name for each player: the title says it once, so no plate under the portrait.
PLATE = {k: names[k].strip().lower() not in ('', str(MT.get('team_a', '')).lower(), str(MT.get('team_b', '')).lower()) for k in range(4)}

# when things happen (seconds)
T_IN = {A[0]: 0.30, A[1]: 0.52, B[0]: 2.70, B[1]: 2.92}; T_VS = 2.0; T_SCORE = 4.35; T_GO = 5.05
if LOOKED:                              # the same order on the beats of the track: a name plate lands 0.22 s after its player comes in. The line of a team starts with its first plate
    B_ = FO.beats(float(os.environ['BEAT'])); DUR = round(16 * B_ * FPS) / FPS; T_IN = {A[0]: B_ - 0.22, A[1]: 2 * B_ - 0.22, B[0]: 6 * B_ - 0.22, B[1]: 7 * B_ - 0.22}; T_VS, T_SCORE, T_GO = 5 * B_, 12 * B_, 14 * B_
T_PA, T_PB = T_IN[A[0]] - 0.15, T_IN[B[0]] - 0.15          # the field of each team
def frame(t):
    c = sheet((W, H), colour=INK + (255,))[0]
    ka = e_out((t - T_PA) / 0.35); kb = e_out((t - T_PB) / 0.35)
    shake = (0, 0)
    for t0, amp in ((T_VS, 16), (T_GO, 10)):
        if 0 <= t - t0 < 0.32: shake = (int(amp * np.sin((t - t0) * 95) * (1 - (t - t0) / 0.32)), int(amp * np.cos((t - t0) * 80) * (1 - (t - t0) / 0.32)))
    if ka > 0: put(c, panel(PANEL_A, LIME, int(t * 60) % 90), (-W * (1 - ka) if not TALL else 0) + shake[0], (0 if not TALL else -H * 0.5 * (1 - ka)) + shake[1])
    if kb > 0: put(c, panel(PANEL_B, BLUE, -int(t * 60) % 90), (W * (1 - kb) if not TALL else 0) + shake[0], (0 if not TALL else H * 0.5 * (1 - kb)) + shake[1])
    for k in A + B:
        x = e_back((t - T_IN[k]) / 0.36)
        if t < T_IN[k]: continue
        if P[k] is not None:
            img, (fx, fy) = P[k]; side = -1 if team[k] == 0 else 1
            rest_x = max(8.0, min(W - dw(img) - 8.0, SLOT[k][0] - fx))
            px = rest_x + side * (1 - x) * 900 + shake[0]; py = SLOT[k][1] - PH + shake[1]
            put(c, tint(img, LIME if team[k] == 0 else BLUE), px + side * 18, py)            # a flat shadow in the team's colour
            put(c, img, px, py)
        n = e_back((t - T_IN[k] - 0.22) / 0.2)
        if t >= T_IN[k] + 0.22 and PLATE[k]:
            pl = NAME[k]; s = 1.6 - 0.6 * n; q = pl.resize((int(pl.width * s), int(pl.height * s)), Image.BILINEAR) if s != 1 else pl
            put(c, q, SLOT[k][0] - dw(q) / 2 + shake[0], SLOT[k][1] - 8 - (dh(q) - dh(pl)) / 2 + shake[1])
    for (x, y, al), img, t0 in ((TITLE_A, T_A, T_IN[A[0]] + 0.45), (TITLE_B, T_B, T_IN[B[0]] + 0.45)):
        k = e_out((t - t0) / 0.3)
        if k > 0:
            im2 = img.copy(); im2.putalpha(im2.split()[3].point(lambda v: int(v * k)))
            put(c, im2, (x if al == 'l' else x - dw(img)) + (-60 if al == 'l' else 60) * (1 - k), y)
    if t >= T_VS and t < T_GO + 0.1:
        k = min(1.0, (t - T_VS) / 0.16); s = 3.4 - 2.4 * k if k < 1 else 1 + 0.06 * np.exp(-(t - T_VS - 0.16) * 9) * np.cos((t - T_VS) * 30)
        v = VS_IMG.resize((int(VS_IMG.width * s), int(VS_IMG.height * s)), Image.BILINEAR)
        if t > T_GO: v.putalpha(v.split()[3].point(lambda a: int(a * max(0, 1 - (t - T_GO) / 0.1))))
        put(c, v, VS_AT[0] - dw(v) / 2 + shake[0], VS_AT[1] - dh(v) / 2 + shake[1])
    k = e_out((t - T_SCORE) / 0.3)
    if k > 0:
        if SC: s2 = SC.crop((0, 0, max(2, int(SC.width * k)), SC.height)); put(c, s2, W / 2 - dw(SC) / 2, SCORE_Y - dh(SC) / 2)
        m = META.copy(); m.putalpha(m.split()[3].point(lambda v: int(v * e_out((t - T_SCORE - 0.25) / 0.3)))); put(c, m, W / 2 - dw(META) / 2, SCORE_Y + (dh(SC) / 2 + 10 if SC else -dh(META) / 2))
    if t >= T_GO:
        k = min(1.0, (t - T_GO) / 0.14); s = 2.6 - 1.6 * k
        g = GO.resize((int(GO.width * s), int(GO.height * s)), Image.BILINEAR); put(c, g, GO_AT[0] - dw(g) / 2 + shake[0], GO_AT[1] - dh(g) / 2 + shake[1])
    a = np.array(c.convert('RGB'))[:, :, ::-1].astype(np.float32)
    for t0, peak, d in ((T_VS, 0.85, 0.28), (T_GO, 0.6, 0.22), (DUR - 0.12, 1.0, 0.12)):          # white flashes; the last one is the cut to the first point
        if t0 <= t < t0 + d: a += (255 - a) * peak * ((1 - (t - t0) / d) if t0 < DUR - 0.2 else (t - t0) / d)
    return np.clip(a, 0, 255).astype(np.uint8)

if stills:
    cv2.imwrite(out, (np.hstack if TALL else np.vstack)([cv2.resize(frame(t), (px(W) // 2, px(H) // 2)) for t in stills]), [cv2.IMWRITE_JPEG_QUALITY, 88]); sys.exit(0)

# ---- the sound, made from numbers ----
SR = 48000; N = int((DUR - 0.03 * LOOKED) * SR); rng = np.random.default_rng(5); mix = np.zeros(N)
from scipy.signal import butter, lfilter
def band(x, lo, hi):
    b, a = butter(2, [lo / (SR / 2), min(0.99, hi / (SR / 2))], btype='band'); return lfilter(b, a, x)
def add(sig, t, gain=1.0):
    i = int(t * SR); j = min(N, i + len(sig))
    if i < N: mix[i:j] += sig[:j - i] * gain
def whoosh(d=0.42, up=True):
    n = int(d * SR); x = rng.standard_normal(n); tt = np.linspace(0, 1, n); env = np.sin(np.pi * tt) ** 1.5
    lo, hi = band(x, 300, 1200), band(x, 1500, 6000); w = tt if up else 1 - tt
    return (lo * (1 - w) + hi * w) * env * 0.5
def thump(d=0.32, f0=130, f1=48):
    n = int(d * SR); tt = np.arange(n) / SR; f = f1 + (f0 - f1) * np.exp(-tt * 22); ph = 2 * np.pi * np.cumsum(f) / SR
    click = band(rng.standard_normal(n), 1200, 5000) * np.exp(-tt * 90) * 0.5
    return np.sin(ph) * np.exp(-tt * 11) + click
def boom(d=1.3):
    n = int(d * SR); tt = np.arange(n) / SR; f = 30 + 70 * np.exp(-tt * 9); ph = 2 * np.pi * np.cumsum(f) / SR
    low = np.tanh(2.2 * np.sin(ph) * np.exp(-tt * 3.2)); crash = band(rng.standard_normal(n), 2500, 11000) * np.exp(-tt * 4.5) * 0.35
    body = band(rng.standard_normal(n), 80, 700) * np.exp(-tt * 14) * 0.9
    return low + crash + body
def riser(d=0.45):
    n = int(d * SR); tt = np.linspace(0, 1, n); x = rng.standard_normal(n)
    return (band(x, 500, 2000) * (1 - tt) + band(x, 3000, 10000) * tt) * tt ** 2 * 0.6
def chord(d=0.9, notes=(110.0, 164.81, 220.0, 329.63)):
    n = int(d * SR); tt = np.arange(n) / SR; s = np.zeros(n)
    for f in notes:
        for h, g in ((1, 1.0), (2, 0.5), (3, 0.33), (4, 0.2), (5, 0.14)): s += g * np.sin(2 * np.pi * f * h * tt)   # a bright, saw-like tone
    return np.tanh(s * 0.35) * np.exp(-tt * 3.5) * 0.7
def kick():
    n = int(0.22 * SR); tt = np.arange(n) / SR; f = 45 + 90 * np.exp(-tt * 35); return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 16)
add(whoosh(), max(0.0, T_IN[A[0]] - 0.18), 0.8); add(whoosh(), T_IN[B[0]] - 0.18, 0.8)
for k in A + B: add(thump(), T_IN[k] + 0.22, 0.9)
add(riser(), T_VS - 0.45, 0.8); add(boom(), T_VS, 1.0)
if SC: add(whoosh(0.3), T_SCORE - 0.05, 0.5); add(thump(0.25, 220, 90), T_SCORE + 0.28, 0.5)
add(boom(0.9), T_GO, 0.7)
if not LOOKED:                          # the only music of the opening; a reel with the look has its track
    add(chord(), T_GO, 0.6)
    for b in np.arange(0.30, T_GO - 0.1, 60 / 140):                  # a quiet pulse under it all, 140 beats a minute
        if abs(b - T_VS) > 0.25: add(kick(), b, 0.28)
# the announcer
T_LA, T_LB = T_IN[A[0]] + 0.42, T_IN[B[0]] + 0.42
lines = [(T_LA, f"{' and '.join(names[k] for k in A) if not MT.get('team_a') else 'Team ' + MT['team_a']}!"), (T_VS - 0.02, 'Versus!'),
         (T_LB, f"{' and '.join(names[k] for k in B) if not MT.get('team_b') else 'Team ' + MT['team_b']}!"), (T_GO - 0.02, 'Game on!')]
if MT.get('title_a'): lines[0] = (T_LA, MT['title_a'].replace('&', 'and') + '!')
if MT.get('title_b'): lines[2] = (T_LB, MT['title_b'].replace('&', 'and') + '!')
# ANNOUNCER=fight (the owner, 5 December 2026: a fight-night announcement, not a copy of any real person's voice): a
# deeper voice, slower and lower, a bigger hall, and the fight call at the end
FIGHT = os.environ.get('ANNOUNCER') == 'fight'
if FIGHT: lines[3] = (T_GO - 0.02, "Let's get it on!")
# The voice: Kokoro (Apache 2.0, commercial use permitted), voice VOICE_NAME, at its own speed. It is not there, or VOICE=0: the opening has no speech.
def speak_kokoro(text, td):
    from kokoro_onnx import Kokoro
    import soundfile as sf
    global _kok
    try: _kok
    except NameError: _kok = Kokoro(f'{S}/models/kokoro/kokoro-v1.0.onnx', f'{S}/models/kokoro/voices-v1.0.bin')
    name = os.environ.get('VOICE_NAME') or 'am_onyx'      # one announcer in the whole reel (round_sound.py)
    # The fight voice at its natural speed and pitch: slowed to 0.86 and lowered to 0.90 (5 December 2026) it sounded
    # like a recording played too slowly (the owner, 6 December 2026: "a voice that was played at 0.3x speed").
    a, sr = _kok.create(text, voice=name, speed=1.04, lang='en-us'); sf.write(f'{td}/a.wav', a, sr)
    return sr      # never played slower than it was made (the owner, 20 December 2026)
speak = None
VOICE_DIR = os.environ.get('VOICE_DIR')        # lines made before by another voice service: <dir>/<VOICE_PREFIX>-a.mp3, -vs, -b, -go
def speak_files(text, td):
    tag = {0: 'a', 1: 'vs', 2: 'b', 3: 'go'}[[t for _, t in lines].index(text)]
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', f"{VOICE_DIR}/{os.environ.get('VOICE_PREFIX', 'voice')}-{tag}.mp3", '-ar', '48000', f'{td}/a.wav'], check=True); return 48000
if os.environ.get('VOICE', '1') == '1' and VOICE_DIR: speak = speak_files
elif os.environ.get('VOICE', '1') == '1':
    if os.path.exists(f'{S}/models/kokoro/kokoro-v1.0.onnx'): speak = speak_kokoro
    elif not LOOKED: import ways_out; ways_out.say('announcer', 'an opening without a voice', 'the voice model is not there')
side = None
if LOOKED:      # the levels, the voice and the list of its lines as in fight_open.py: look_mix.py lays the track under both in one way
    import round_sound as RS
    w0 = slice(int((T_VS - 0.01) * SR), int((T_VS + 0.5) * SR)); mix *= RS.gain_to(mix[w0], FO.LV['slam'] + 2); V = np.zeros(N)
    w = FO.words_of({'title_a': title_a, 'title_b': title_b}, ''); other = dict(w['else']) if w['named'] else {}; first, second = [q for _, q in w['say'][1:3]] if w['named'] else ('The first pair!', 'Versus! The second pair!')
    said = FO.speech(mix, V, [(int(t * SR), q) for t, q in ((T_LA, first), (T_IN[B[0]] + 0.22, second), (T_GO - 0.02, 'Game on!'))], other, f'{S}/models', os.environ.get('VOICES')); mix = mix + V; mix = mix * min(1.0, 0.89 / np.abs(mix).max())
    side = {'n': int(round(DUR * FPS)), 'beat': B_, 'track_beat': float(os.environ['BEAT']), 'named': True, 'left_out': [], 'words': {'day': [], 'place': MT.get('venue') or '', 'hour': MT.get('date') or '', 'a': title_a, 'b': title_b}, 'lines': said, 'poster': round(T_GO - 0.45, 3)}
elif speak:
    for t0, text in lines:
        with tempfile.TemporaryDirectory() as td:
            speak(text, td)
            # at the speed that it was spoken, with a short hall behind it
            hall = 'aecho=0.8:0.7:90|180|270:0.35|0.22|0.12' if FIGHT else 'aecho=0.8:0.6:70|140:0.22|0.12'
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', f'{td}/a.wav', '-af', f'aresample=48000,{hall},acompressor=threshold=-18dB:ratio=4:makeup=4',
                                  '-ac', '1', '-f', 'f32le', '-'], capture_output=True, check=True).stdout
            v = np.frombuffer(raw, np.float32).astype(np.float64); v = v / (np.abs(v).max() + 1e-9)
            add(v, t0, 0.95); print(f'voice {t0:.2f} s  {len(v) / SR:.2f} s  "{text}"')
if not LOOKED: mix = np.tanh(mix * 0.9); mix = mix / np.abs(mix).max() * 0.4                 # about -6 dB at the loudest moment: the court's own sound is quiet
mix[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))
wav = out + '.f32'; np.stack([mix, mix], 1).astype(np.float32).tofile(wav)

enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{px(W)}x{px(H)}', '-r', '30000/1001', '-i', '-',
                        '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', wav, '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2', *([] if LOOKED else ['-shortest']), '-movflags', '+faststart', out], stdin=subprocess.PIPE)
n = int(round(DUR * FPS))
for i in range(n): enc.stdin.write(np.ascontiguousarray(frame(i / FPS)).tobytes())
enc.stdin.close(); enc.wait(); os.remove(wav); print('wrote', out, f'{n} frames')
if side: json.dump(side, open(os.path.splitext(out)[0] + '.json', 'w'), indent=1, ensure_ascii=False)
