"""Cards that are not in gfx.py, so that a new card does not make every part of a reel older than its drawing code.

stats_grid: the numbers of a match, six to a card. rows: [(big value, what it counts, who, team 0 | 1 | None)].
Only a number that the score engine counted, or that a device measured, belongs on it (README: "A number on the
screen is a measured number")."""
import cv2, numpy as np
from PIL import ImageFont
import gfx
from gfx import W, H, TW, TH, LIME, WHITE, font, tracked, tracked_w

SOFT = (120, 160, 255)     # the second pair on a dark ground (gfx.BLUE is for a filled tag)


def _tile(d, cx, y, row, big, mid, small, maxw):
    val, lab, who, team = (list(row) + [None, None])[:4]
    f = gfx._fit(str(val), big, 2, maxw); w = tracked_w(str(val), f, 2); tracked(d, (cx - w / 2, y), str(val), f, LIME, 2)
    f2 = gfx._fit(lab.upper(), mid, 3, maxw, 'SemiBold'); w2 = tracked_w(lab.upper(), f2, 3); tracked(d, (cx - w2 / 2, y + big * 1.12), lab.upper(), f2, WHITE, 3)
    if who:
        f3 = gfx._fit(who.upper(), small, 4, maxw); w3 = tracked_w(who.upper(), f3, 4)
        tracked(d, (cx - w3 / 2, y + big * 1.12 + mid * 1.55), who.upper(), f3, LIME if team == 0 else SOFT if team == 1 else (200, 205, 212), 4)


def stats_grid(bg_bgr, title, rows, foot=''):
    im, d = gfx._over(gfx.darken(bg_bgr))
    gfx.centred(d, 70, title.upper(), font(64, 'ExtraBold'), WHITE, 6); d.rectangle((W / 2 - 60, 158, W / 2 + 60, 164), fill=LIME)
    cols = 3; colw = W / (cols + 0.3); x0 = (W - colw * cols) / 2
    for i, row in enumerate(rows[:6]): _tile(d, x0 + colw * (i % cols + 0.5), 215 + 375 * (i // cols), row, 150, 36, 34, colw - 50)
    if foot: gfx.centred(d, 985, foot.upper(), font(38, 'ExtraBold'), LIME, 10)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


def stats_grid_tall(bg_bgr, title, rows, foot=''):
    im, d = gfx._over(gfx._tall_bg(bg_bgr))
    gfx._c(d, 200, title.upper(), gfx._fit(title.upper(), 68, 6, TW - 120), WHITE, 6); d.rectangle((TW / 2 - 60, 296, TW / 2 + 60, 302), fill=LIME)
    for i, row in enumerate(rows[:6]): _tile(d, TW * (0.27 if i % 2 == 0 else 0.73), 400 + 440 * (i // 2), row, 150, 34, 32, TW / 2 - 50)
    if foot: gfx._c(d, 1760, foot.upper(), font(40, 'ExtraBold'), LIME, 10)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


def stats_card_schedule(n_rows, lead=0.45, stagger=0.55, slide=0.42, hold_after=2.0, fade_out=0.25):
    """Pure animation timing for the end-of-reel player stats card (tiles slide in one by one, then pause). Pure."""
    n = max(1, min(6, int(n_rows)))
    tiles = []
    for i in range(n):
        t0 = round(float(lead) + i * float(stagger), 3)
        t1 = round(t0 + float(slide), 3)
        tiles.append((t0, t1))
    last_land = tiles[-1][1]
    dur = round(last_land + float(hold_after) + float(fade_out), 3)
    return {'dur': dur, 'lead': float(lead), 'slide': float(slide), 'hold_after': float(hold_after), 'fade_out': float(fade_out), 'tiles': tiles}


def _house(weight): return f'{gfx.S}/fonts/BarlowCondensed-{weight}.ttf'


def _centred_any(d, y, s, size, spacing, maxw, fill, weight='ExtraBold'):
    """gfx.centred of s fitted to maxw (gfx._fitw), the same pixels when Barlow Condensed has every letter of s; else
    in the first font of script_fonts.FALLBACKS that has them (Thai, Cyrillic, Chinese, Arabic names), as one string
    when the script needs shaping. ValueError when no font here has them: never the box of a missing glyph."""
    import script_fonts as SF
    if SF.has_glyphs(_house(weight), s): return gfx.centred(d, y, s, gfx._fitw(s, size, spacing, maxw, weight), fill, spacing)
    p, i = SF.pick(s, _house(weight)); sh = SF.shaped(s); sp = 0 if sh else spacing
    def mk(z): return ImageFont.truetype(p, z, index=i) if gfx.K == 1 else SF.ScaledFont(p, i, z, gfx.K)
    def wid(f): return f.getlength(s) if sh else tracked_w(s, f, sp)
    f = mk(size)
    while size > 30 and wid(f) > maxw: size -= 4; f = mk(size)
    if sh: s = SF.ltr(s); d.text(((W - wid(f)) / 2, y), s, font=f, fill=fill); return wid(f)
    return gfx.centred(d, y, s, f, fill, sp)


def end_card_result(bg_bgr, result, score, line1, line2, shot_title=None, shot_sub=None, site='kicksma.sh'):
    """The house end card with the result of the match on top: result ("Maddy & Craig beat Erik & Jamie") and score
    ("6-4  6-2  6-2", the winner's games first) over the darkened court, then the house lines in a tighter layout.
    Only a result that the score of the match proves belongs here. Without a result and a score it is gfx.end_card
    itself (the same pixels), so a reel without a known result keeps the house card. Wide only (design 1920x1080).
    Every word stays inside the 5 % safe area: a long line is fitted to W - 240. A name in a script that Barlow
    Condensed cannot draw is drawn in a font that can (_centred_any), or it is a ValueError."""
    result = result.strip() if isinstance(result, str) else result; score = score.strip() if isinstance(score, str) else score
    if not result and not score:
        return gfx.end_card(bg_bgr, line1, line2, None, shot_title, shot_sub, site)
    im, d = gfx._over(gfx.darken(bg_bgr, 22, 0.24)); m = W - 240
    if result: _centred_any(d, 78, result.upper(), 66, 4, m, WHITE)
    if score: _centred_any(d, 160, score.upper(), 150, 10, m, LIME)
    d.rectangle((W / 2 - 60, 352, W / 2 + 60, 358), fill=LIME)
    gfx.centred(d, 392, 'KICKSMASH', font(118, 'ExtraBold'), LIME, 8)
    _centred_any(d, 540, line1.upper(), 58, 5, m, WHITE)
    _centred_any(d, 615, line2.upper(), 44, 5, m, LIME, 'SemiBold')
    subs = [shot_sub] if isinstance(shot_sub, str) else list(shot_sub or [])
    if shot_title: _centred_any(d, 712, shot_title.upper(), 46, 4, m, WHITE)
    import script_fonts as SF
    if all(SF.has_glyphs(_house('SemiBold'), t.upper()) for t in subs):
        fs = min((gfx._fitw(t.upper(), 36, 3, m, 'SemiBold') for t in subs), key=lambda f: f.size) if subs else None
        for i, t in enumerate(subs): gfx.centred(d, 780 + 46 * i, t.upper(), fs, (200, 205, 212), 3)
    else:
        for i, t in enumerate(subs): _centred_any(d, 780 + 46 * i, t.upper(), 36, 3, m, (200, 205, 212), 'SemiBold')
    gfx.centred(d, 910, site.upper(), font(44, 'ExtraBold'), LIME, 10)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


def _glass_tile(row, tw, th, big, mid, small):
    """One RGBA stat pill card (design size tw x th) with a team-coloured accent bar, ready to slide in."""
    val, lab, who, team = (list(row) + [None, None])[:4]
    accent = LIME if team == 0 else SOFT if team == 1 else (210, 215, 224)
    im, d = gfx._sheet('RGBA', (tw, th), (0, 0, 0, 0))
    d.rounded_rectangle((0, 0, tw - 1, th - 1), 22, fill=(20, 22, 26, 218), outline=(255, 255, 255, 36), width=2)
    d.rounded_rectangle((28, 0, tw - 29, 8), 4, fill=accent + (255,))
    cx = tw / 2
    maxw = tw - 48
    y0 = 42
    f = gfx._fit(str(val), big, 2, maxw)
    w = tracked_w(str(val), f, 2)
    tracked(d, (cx - w / 2, y0), str(val), f, LIME + (255,) if team != 1 else (235, 244, 255, 255), 2)
    f2 = gfx._fit(str(lab).upper(), mid, 3, maxw, 'SemiBold')
    w2 = tracked_w(str(lab).upper(), f2, 3)
    tracked(d, (cx - w2 / 2, y0 + big * 1.08), str(lab).upper(), f2, WHITE + (255,), 3)
    if who:
        f3 = gfx._fit(str(who).upper(), small, 4, maxw)
        w3 = tracked_w(str(who).upper(), f3, 4)
        tracked(d, (cx - w3 / 2, y0 + big * 1.08 + mid * 1.5), str(who).upper(), f3, accent + (255,), 4)
    return gfx.rgba_to_bgra(im)


def stats_card_layers(bg_bgr, title, rows, tall=False, foot=''):
    """Build `(base_bgr, tiles)` for animated one-by-one slide-in rendering at `SCALE=K`."""
    rows = list(rows or [])[:6]
    if tall:
        im, d = gfx._over(gfx._tall_bg(bg_bgr))
        gfx._c(d, 190, title.upper(), gfx._fit(title.upper(), 72, 6, TW - 120), WHITE, 6)
        d.rectangle((TW / 2 - 70, 290, TW / 2 + 70, 298), fill=LIME)
        if foot:
            gfx._c(d, 1785, foot.upper(), font(34, 'SemiBold'), (190, 198, 210), 6)
        base = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
        tw, th = 474, 340
        gx, gy = 36, 48
        n_rows_grid = (len(rows) + 1) // 2
        total_h = n_rows_grid * th + max(0, n_rows_grid - 1) * gy
        y_start = max(360, int((1730 - 360 - total_h) / 2 + 360))
        tiles = []
        for i, row in enumerate(rows):
            col = i % 2
            r_idx = i // 2
            if i == len(rows) - 1 and len(rows) % 2 == 1:
                x = (TW - tw) / 2
                dx, dy = 0, 120
            else:
                x = (TW - (2 * tw + gx)) / 2 + col * (tw + gx)
                dx, dy = (-180 if col == 0 else 180), 0
            y = y_start + r_idx * (th + gy)
            tiles.append({'bgra': _glass_tile(row, tw, th, 122, 34, 30), 'x': x, 'y': y, 'dx': dx, 'dy': dy})
        return base, tiles

    im, d = gfx._over(gfx.darken(bg_bgr))
    gfx.centred(d, 64, title.upper(), font(66, 'ExtraBold'), WHITE, 6)
    d.rectangle((W / 2 - 70, 152, W / 2 + 70, 160), fill=LIME)
    if foot:
        gfx.centred(d, 998, foot.upper(), font(32, 'SemiBold'), (190, 198, 210), 6)
    base = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    cols = min(3, max(1, len(rows)))
    tw, th = 540, 326
    gx, gy = 44, 44
    n_rows_grid = (len(rows) + cols - 1) // cols
    total_h = n_rows_grid * th + max(0, n_rows_grid - 1) * gy
    y_start = max(210, int((960 - 210 - total_h) / 2 + 210))
    tiles = []
    for i, row in enumerate(rows):
        r_idx = i // cols
        row_items = min(cols, len(rows) - r_idx * cols)
        row_w = row_items * tw + max(0, row_items - 1) * gx
        col = i % cols
        x = (W - row_w) / 2 + col * (tw + gx)
        y = y_start + r_idx * (th + gy)
        tiles.append({'bgra': _glass_tile(row, tw, th, 126, 34, 30), 'x': x, 'y': y, 'dx': 0, 'dy': 110})
    return base, tiles
