"""The round title and the wipe on a part of the reel, inside the one encode that render.py makes of it: more inputs and filters, no picture more or less.

    ins, filters, last = overlays(look, W, H, K, folder, first, last)

look: the "look" of the part (look_plan.lay): "n" its pictures, "title" {"head", "sub", "final"}, "wipe_in" and "wipe_out" ("round" or "final").
The title (round_title.py) lies over the moving film from the first picture of the clip, where look_place.py found room. A wipe is one still picture, wider than the reel, that moves from
left to right: its first half over the last pictures of one part, its second half over the first pictures of the next one. On the cut it covers everything.
"""
import os, sys
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx, look_place, look_plan                       # noqa: E402

HALF = int(round(look_plan.WIPE / 2 * look_plan.FPS))      # pictures of a wipe on each side of its cut
TITLE_Y = look_place.WANTED                                # a title without a place of its own (look_place.py gives each clip one)


def wipe_size(OW, OH): lean = 160; return int(OW * 1.36) + lean, OH, lean


def wipe_picture(path, colour, OW, OH, K):
    """A field in the colour of the round between two tapes of a net, at the size of the drawing (K)."""
    w, h, lean = wipe_size(OW, OH); im = np.zeros((int(round(h * K)), int(round(w * K)), 4), np.uint8); bg = gfx.BLUE if colour == 'final' else gfx.LIME; dark = tuple(int(v * 0.8) for v in bg); q = 16

    def band(a, b, c): cv2.fillPoly(im, [np.round(np.array([(a + lean, 0), (b + lean, 0), (b, h), (a, h)], float) * K * q).astype(np.int32)], (*c[::-1], 255), cv2.LINE_AA, 4)
    x1 = w - lean; band(0, x1, gfx.INK)
    for x in (8, x1 - 8 - 36): band(x, x + 36, gfx.WHITE)
    band(52, x1 - 52, bg); step = (x1 - 104) / 6
    for i in range(6): band(52 + (i + 0.30) * step, 52 + (i + 0.62) * step, dark)
    import fight_open as FO                                 # the ball of the opening, in the middle: it is in the middle of the picture on the cut
    b = FO.ball_sprite(int(0.20 * min(OW, OH) * K)).a[..., [2, 1, 0, 3]]; y, x = (im.shape[0] - b.shape[0]) // 2, (im.shape[1] - b.shape[1]) // 2; p = im[y:y + b.shape[0], x:x + b.shape[1]]; a = b[..., 3:4]
    p[..., :3] = np.clip(p[..., :3] * (1 - a) + b[..., :3] * 255, 0, 255).astype(np.uint8); cv2.imwrite(path, im); return path


def wipe_x(part, OW, w, K, n):
    """The place of the wipe (px of the drawing) on picture `n` of a part, as an expression of ffmpeg. part: 'in', or 'out' with the pictures of the part."""
    rel = 'n' if part == 'in' else f'(n-{n})'; return f'{-w * K:.1f}+{(OW + w) * K:.1f}*(({rel}+0.5)/{2 * HALF}+0.5)'


def overlays(look, OW, OH, K, folder, first, last):
    """first: the number of the first new input; last: the stream to draw on. -> (inputs, filters, the last stream)"""
    ins, g, k = [], [], first; n = look.get('n')
    if n:       # a part has the pictures of its plan: the end of a film that comes one short is held for that one picture
        g.append(f'[{last}]tpad=stop_mode=clone:stop=4,trim=end_frame={n}[ln]'); last = 'ln'
    t = look.get('title')
    if t:
        import round_title as RT
        d = os.path.join(folder, 'title'); m = RT.write_pngs(t['head'], t.get('sub') or None, d, final=t['final'], z=t.get('z', 1.0), dx=t.get('dx', 0), room=OW); ins += ['-framerate', '30000/1001', '-start_number', '0', '-i', f'{d}/%03d.png']
        g.append(f"[{last}][{k}:v]overlay={int((OW - RT.BAND_W) / 2 * K)}:{int(t.get('y', TITLE_Y[OH > OW]) * K)}:eof_action=pass:enable='lt(n,{m})'[lt]"); last = 'lt'; k += 1
    w, _, _ = wipe_size(OW, OH)
    for part in ('in', 'out'):
        c = look.get('wipe_' + part)
        if not c or (part == 'out' and not n): continue
        ins += ['-i', wipe_picture(f'{folder}/wipe-{part}.png', c, OW, OH, K)]; on = f'lt(n,{HALF})' if part == 'in' else f'gte(n,{n - HALF})'
        g.append(f"[{last}][{k}:v]overlay=x='{wipe_x(part, OW, w, K, n)}':y=0:enable='{on}'[lw{part}]"); last = f'lw{part}'; k += 1
    return ins, g, last
