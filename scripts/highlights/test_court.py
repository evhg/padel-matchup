"""Tests of court.py: with the exact court of a film (its camera at each time, the floor, the tiles), and without one: everything as before.
Of court_file.cut_off and hidden_depth too. usage: python3 test_court.py"""
import importlib, json, os, tempfile
import ball_3d, court, court_file

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


CAM = {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': [0.0, -10.0, 0.0], 'k1': 0.0, 'size': [1920, 1080]}
BLOCK = lambda a, b, d, n: {'t0': a, 't1': b, 't': (a + b) / 2, 'ypr_delta': d, 'n': 9, 'piece': n}
TILES = [[0, 309, 640, 640], [480, 340, 640, 400], [1149, 309, 771, 640]]
def exact(**k):
    return {'accuracy': 'exact', 'accuracy_px': 1.3, 'camera': CAM, 'usable_s': [100.0, 160.0], 'TILES': TILES,
            'drift': [BLOCK(100.0, 130.0, [0.0, 0.0, 0.0], 0), BLOCK(140.0, 160.0, [0.0, 3.0, 0.0], 1)], **k}
def load(doc):
    """court.py with this court.json. The film's clip c0 is 0 to 30 s of the clips' file and 100 to 130 s of the film, c1 the next 30 s: 130 to 160 s."""
    td = tempfile.mkdtemp(); os.makedirs(td + '/match')
    json.dump(doc, open(td + '/match/court.json', 'w')) if doc else None
    json.dump({'stretches': [[0.0, 30.0], [30.0, 60.0]], 'joins_raw': [900], 'flashes_raw': [], 'fps': 30.0}, open(td + '/match/stretches.json', 'w'))
    json.dump({'clips': [[100.0, 130.0], [130.0, 160.0]]}, open(td + '/film.json', 'w'))
    old = os.environ.get('HL_HOME'); os.environ['HL_HOME'] = td
    try: importlib.reload(court)
    finally: os.environ.pop('HL_HOME') if old is None else os.environ.update(HL_HOME=old)
    return court


box = lambda cam, x, y, h=1.75: (lambda f, t: [f[0] - 20, t[1], f[0] + 20, f[1], 0.9])(cam.project((x, y, 0.0)), cam.project((x, y, h)))
cam = ball_3d.camera_from_court_json({'camera': CAM})[0]

# without an exact court nothing changes: the numbers of the file at each time, no floor, the tiles of the file
for doc in (None, {'NET_FOOT_Y': 600, 'TILES': TILES}, {**exact(), 'accuracy': 'coarse', 'NET_FOOT_Y': 600}, {**exact(camera={**CAM, 'size': [3840, 2160]}), 'NET_FOOT_Y': 600}):
    c = load(doc)
    check(not c.EXACT and c.at(5.0) is c.ALWAYS and c.at(None) is c.ALWAYS and not c.at(5.0).exact, doc)
    check(c.NET_FOOT_Y == (600 if doc else 570) and c.at(5.0).place(box(cam, 5, 12)) is None and c.at(5.0).proven(box(cam, 5, 12)) is None, doc)
    check(c.TILES == ([tuple(t) for t in TILES] if doc else None), c.TILES)

c = load(exact())
check(c.EXACT and c.at(5.0).exact and c.at(None) is c.ALWAYS, 'exact at a time of the film')
check(c.TILES == [(0, 309, 771, 771), (480, 340, 640, 400), (1149, 309, 771, 771)], f'the lowest tiles reach the edge: {c.TILES}')
check(c.to_the_edge([(1280, 440, 640, 640), (0, 440, 640, 640)]) == [(1280, 440, 640, 640), (0, 440, 640, 640)], 'tiles at the edge stay')
check(all(x >= 0 and x + w <= 1920 and y + h <= 1080 for x, y, w, h in c.to_the_edge([(1500, 200, 420, 500), (0, 200, 300, 500)])), 'in the picture')

# the floor place in metres, and who stands on the court
for x, y in ((5.0, 12.0), (1.0, 19.0), (8.0, 5.0)):
    p = c.at(5.0).place(box(cam, x, y)); check(abs(p[0] - x) < 0.01 and abs(p[1] - y) < 0.01, (x, y, p))
# ... proven only inside the lines, with the lower edge of the box up to 5 px under the feet: a person just behind the far glass reads as one just before it
turned = {**CAM, 'C': [5.0, 20.0, 1.75], 'ypr': [180.0, -10.0, 0.0]}      # the same camera at the other back glass
drop = lambda b, px: [*b[:3], b[3] + px, b[4]]
for doc, place in ((exact(), lambda x, y: (x, y)), (exact(camera=turned), lambda x, y: (10.0 - x, 20.0 - y))):
    c = load(doc); k = ball_3d.camera_from_court_json({'camera': doc['camera']})[0]; at = lambda x, y: box(k, *place(x, y))
    for x, y, on in ((5.0, 12.0, True), (0.5, 12.0, True), (-0.5, 12.0, False), (10.5, 5.0, False), (5.0, 18.4, True), (5.0, 20.3, False), (5.0, 22.5, False), (0.7, 18.0, True)):
        check(c.at(5.0).proven(at(x, y)) is on, (x, y))
    check(c.at(5.0).place(drop(at(5.0, 20.3), 5))[1] < 20.0 if place(0, 0) == (0, 0) else c.at(5.0).place(drop(at(5.0, 20.3), 5))[1] > 0.0, 'behind the glass, and the box reads as if inside')
    check(c.at(5.0).proven(drop(at(5.0, 20.3), 5)) is False, 'and still it is not proven')
c = load(exact())
check(c.at(35.0).proven(box(cam, 5, 12)) is None, 'no camera at that time: nobody can say it, and None is not True')

# the camera of the time: after the turn of 3 degrees up, the same feet are at another place
late = ball_3d.camera_from_court_json({'camera': {**CAM, 'ypr': [0.0, -7.0, 0.0]}})[0]
b = box(late, 5.0, 14.0)
check(c.film_time(45.0) == (1, 145.0) and abs(c.at(45.0).place(b)[1] - 14.0) < 0.01 and abs(c.at(5.0).place(b)[1] - 14.0) > 1.0, c.at(45.0).place(b))
check(c.zone(b, t=45.0) == 'far', 'the zone too')
check(c.at(45.0).f['NET_FOOT_Y'] != c.at(5.0).f['NET_FOOT_Y'] and c.at(45.0).zone(b) != c.at(5.0).zone(b), 'a far player behind the net now stood nearer before the turn')
check(c.at(35.0) is c.ALWAYS and not c.at(35.0).exact, 'film time 135 s is between the two parts: no camera, never the last one')

# which edge cuts a box
for b, e in (([100, 500, 200, 1073], 'bottom'), ([0, 500, 200, 1075], 'corner'), ([1700, 500, 1915, 1080], 'corner'), ([100, 5, 200, 1075], 'bottom'), ([100, 5, 200, 900], 'top'), ([0, 0, 200, 900], 'side'), ([5, 500, 200, 900], 'side'), ([1700, 500, 1915, 900], 'side'), ([100, 500, 200, 1070], None), ([9, 0, 1911, 900], 'top'), ([9, 9, 1911, 900], None)):
    check(court_file.cut_off(b) == e, b)

# how deep the hidden floor goes: against the camera's own rays
under, every = court_file.hidden_depth(cam.project)
y0 = cam.intersect_z(960, 1072)[1]
check(0 < under - y0 <= 0.11, (under, y0))
seen = lambda p: p is not None and 8 < p[0] < 1912
corner = max(k / 100 for k in range(1001) if not seen(cam.project((10.0, k / 100, 0.0))))
check(0 < every - corner <= 0.06 and every > under, (every, corner))
high = ball_3d.camera_from_court_json({'camera': {**CAM, 'f': 600.0}})[0]
check(court_file.hidden_depth(high.project)[1] < every, 'a wider lens hides less')
check(court_file.hidden_depth(lambda p: None) == (10.05, 10.05), 'a camera that sees nothing proves nothing')
# the camera's own end is the near one: at the other back glass the same numbers, and at a place between the two none
back = ball_3d.camera_from_court_json({'camera': turned})[0]
check(court_file.near_end(CAM) == 0.0 and court_file.near_end(turned) == 20.0 and court_file.near_end({'C': [5.0, -1.5, 3.0]}) == 0.0 and court_file.near_end({'C': [-1.0, 10.0, 3.0]}) is None and court_file.near_end({'C': [5.0, 2.0, 3.0]}) is None, 'the end')
check(max(abs(p - q) for p, q in zip(court_file.hidden_depth(back.project, end=20.0), (under, every))) < 1e-9, court_file.hidden_depth(back.project, end=20.0))
# a high camera that looks down: the net is above the upper edge
down = ball_3d.camera_from_court_json({'camera': {**CAM, 'f': 950.0, 'C': [5.0, 0.0, 5.0], 'ypr': [0.0, 62.0, 0.0]}})[0]
check(down.project((5.0, 9.5, 0.0))[1] < 0 < 8 < down.project((5.0, 4.0, 0.0))[1] < 1072 and court_file.hidden_depth(down.project)[1] > 9.0 > 1.0 > court_file.hidden_depth(down.project)[0], court_file.hidden_depth(down.project))
print('ok', CHECKS, 'checks')
