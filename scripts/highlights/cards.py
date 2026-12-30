"""Cards that are not in gfx.py, so that a new card does not make every part of a reel older than its drawing code.

stats_grid: the numbers of a match, six to a card. rows: [(big value, what it counts, who, team 0 | 1 | None)].
Only a number that the score engine counted, or that a device measured, belongs on it (README: "A number on the
screen is a measured number")."""
import cv2, numpy as np
from PIL import ImageFont
import gfx, score_card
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


NAME_LOW = score_card.NAME_LOW
NAME_PAD = 34, 40         # from the left edge of a name plate to its letters, and from the longest name to the first set


def _small(s, size, spacing, maxw, weight='ExtraBold', least=18):
    while size > least and tracked_w(s, font(size, weight), spacing) > maxw: size -= 2
    return font(size, weight)


def _mid(d, cx, y, s, f, fill, spacing=0): tracked(d, (cx - tracked_w(s, f, spacing) / 2, y), s, f, fill, spacing)


def name_lines(lines, size, rh):
    """Where the lines of a name begin in a plate `rh` high (design pixels from its top), or None: their ink does not fit. The capitals stand in the middle."""
    cap = font(size).getbbox('H'); pitch = size * 1.02; at = [round((rh / 2 - (cap[1] + cap[3]) / 2 + (i - (len(lines) - 1) / 2) * pitch) * gfx.K) / gfx.K for i in range(len(lines))]
    ink = [(a + t / gfx.K, a + b / gfx.K) for a, (t, b) in zip(at, (gfx.name_ink(s, size) for s in lines))]
    return at if ink[0][0] >= 5 and ink[-1][1] <= rh - 5 and all(p[1] < q[0] for p, q in zip(ink, ink[1:])) else None


def fit_plates(names, room, rh):
    """The names of the two plates: -> (the lines of each, the size of the letters) (score_card.fit). The words are those of the score box (gfx.fit_names)."""
    names = [gfx.SF.box_name(n, gfx.house(), whole=False) for n in names]
    return score_card.fit([[n] for n in names], [gfx.two_lines(n) for n in names], room, lambda s, size: gfx.name_w(s, size, 2 * (size > NAME_LOW)), lambda lines, size: name_lines(lines, size, rh), gfx.cut_name)


def last_score_plan(names, n, tall):
    """Where the plates of the card stand, for `n` sets (design pixels): the name plates begin at x and are `nw` wide, each set has a cell of `cw`, the two rows of `rh` begin at `y`.
    "rows", "size": the lines of the names (`fit_plates`). The plates are as wide as the names need, and all of it is inside the safe area."""
    PW, side, rh, y, most = (TW, 54, 190, 760, 420) if tall else (W, 96, 170, 440, 510)
    cw = min(most // 3, most // n); nw = min(PW - 2 * side - n * cw, 900); rows, size = fit_plates(names, nw - sum(NAME_PAD), rh)
    need = max(gfx.name_w(s, size, 2 * (size > NAME_LOW)) for lines in rows for s in lines) + sum(NAME_PAD); nw = min(nw, max(int(need) + 1, 540))
    return {'x': (PW - nw - n * cw) // 2, 'nw': nw, 'cw': cw, 'rh': rh, 'y': y, 'gap': 8, 'rows': rows, 'size': size}


def last_score(bg_bgr, names, sets, running, clock=None, tall=False):
    """The card with the score at the last sure point of the film (score_card.last). names: the two teams, as in the score box."""
    return _score_plates(bg_bgr, names, score_card.last(sets, running, clock), tall)


def final_score(bg_bgr, names, sets, decided, open_, tall=False):
    """The card with the typed result of the match (score_card.final), in the look of the other one."""
    return _score_plates(bg_bgr, names, score_card.final(sets, decided, open_), tall)


def _score_plates(bg_bgr, names, say, tall):
    """A row for each team, a column for each set. say: the words (score_card.py). The bars are grey, as in the box of a count."""
    im, d = gfx._over(gfx._tall_bg(bg_bgr, 0.28) if tall else gfx.darken(bg_bgr, 22, 0.28)); PW = TW if tall else W; soft = (200, 205, 212); cols = say['cols']
    q = last_score_plan(names, len(cols), tall); x0, nw, cw, rh, y0, gap, rows, size = (q[k] for k in ('x', 'nw', 'cw', 'rh', 'y', 'gap', 'rows', 'size'))
    top = 330 if tall else 100
    _mid(d, PW / 2, top, say['head'], _small(say['head'], 92, 6, PW - 2 * (54 if tall else 96)), WHITE, 6); d.rectangle((PW / 2 - 60, top + 122, PW / 2 + 60, top + 128), fill=LIME)
    if say['under']: _mid(d, PW / 2, top + 146, say['under'], font(42, 'SemiBold'), soft, 6)
    xc = x0 + nw
    for r in (0, 1):
        y = y0 + r * (rh + gap); d.rectangle((x0, y, xc - 1, y + rh - 1), fill=gfx.INK); d.rectangle((x0, y, x0 + 11, y + rh - 1), fill=gfx.NEUTRAL)
        for s, at in zip(rows[r], name_lines(rows[r], size, rh) or [rh / 2 - size * 0.6 + (i - (len(rows[r]) - 1) / 2) * size for i in range(len(rows[r]))]): gfx.put_name(d, x0 + NAME_PAD[0], y + at, s, size, 2 * (size > NAME_LOW))
        for i, col in enumerate(cols):
            x = xc + i * cw; d.rectangle((x + 2, y, x + cw - 1, y + rh - 1), fill=gfx.INK if col['now'] else (44, 48, 56))
            word, bright = col['cells'][r]; fill = WHITE if bright else (170, 176, 186)
            if not word: d.rectangle((x + cw / 2 - 17, y + rh / 2 - 4, x + cw / 2 + 18, y + rh / 2 + 3), fill=fill); continue      # a dash: this number is not sure
            f = _small(word, 120 if word.isdigit() else 56, 0, cw - 16); b = f.getbbox(word); _mid(d, x + cw / 2, y + rh / 2 - (b[1] + b[3]) / 2, word, f, fill)
    for i, col in enumerate(cols):
        cx = xc + (i + 0.5) * cw; now = col['now']; word = col['label']; f = _small(word, 40, 3, cw - 8, 'ExtraBold' if now else 'SemiBold'); _mid(d, cx, y0 - 60, word, f, LIME if now else soft, 3)
        if now:
            mark = say['mark']; f = font(30); b = f.getbbox(mark); w = tracked_w(mark, f, 2) + 28; y = y0 + 2 * rh + gap + 18; a = min(cx - w / 2, xc + len(cols) * cw - w); d.rounded_rectangle((a, y, a + w - 1, y + 47), 8, fill=LIME); tracked(d, (a + 14, y + 24 - (b[1] + b[3]) / 2), mark, f, gfx.INK, 2)
    if say['foot']: _mid(d, PW / 2, y0 + 2 * rh + gap + (190 if tall else 130), say['foot'], _small(say['foot'], 52, 4, PW - 2 * (54 if tall else 96), 'SemiBold'), WHITE, 4)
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
