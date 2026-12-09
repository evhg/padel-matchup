"""Tests of stamp.py (the wall clock of a reel). usage: python3 test_stamp.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stamp

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


# the film of 3 December 2026 began at 09:32:56 at the court (UTC+7); the clock shows the court's time
s = stamp.film_start('2026-12-03T09:32:56+07:00')
check(stamp.hms(s) == '09:32:56', stamp.hms(s))
check(stamp.hms(stamp.film_start('2026-12-03T09:32:56+0700')) == '09:32:56', 'the form an iPhone writes')
check(stamp.film_start('no time') is None and stamp.film_start(None) is None, 'no time, no clock')
check(stamp.hms(stamp.film_start('2026-12-03T02:32:56Z')) == '02:32:56', 'a UTC stamp shows as written')
# clip 2 of that reel: 43.544 s in the clean file is 783.14 s in the film; its serve at 46.5 is 786.096 s -> 09:46:02
STR = [[0.0, 20.521], [20.521, 43.544], [43.544, 79.78]]; FILM = [[345.02, 365.541], [756.27, 779.293], [783.14, 819.376]]
check(abs(stamp.film_time(2, 46.5, STR, FILM) - 786.096) < 1e-6, stamp.film_time(2, 46.5, STR, FILM))
check(stamp.film_time(3, 90.0, STR, FILM) is None, 'a clip with no place in the film')
off = stamp.clock_offsets([(57.0, 2, 45.0), (99.0, 3, 80.0)], STR, FILM, s)
check(len(off) == 1 and stamp.hms(off[0][0] + off[0][1]) == '09:46:00', off)       # 784.596 s after 09:32:56
check(stamp.hms(60.0 + off[0][1]) == '09:46:03', 'three seconds later in the reel, three seconds later on the clock')
check(stamp.clock_offsets([(57.0, 2, 45.0)], STR, FILM, None) == [], 'no start of the film: no clock')
# the score box changes 0.35 s after the dead moment; "early" moves it for a clip with a second short point
check(abs(stamp.change_time(100.0, 3.0, 27.5) - 124.85) < 1e-6, stamp.change_time(100.0, 3.0, 27.5))
check(abs(stamp.change_time(100.0, 3.0, 34.5, 25.8) - 106.05) < 1e-6, 'the score changed 25.8 s before the end of the clip')
check(stamp.change_time(100.0, 3.0, 5.0, 30.0) == 100.5, 'never before the clip is half a second old')
# inverse mapping (film time -> clip time) and film-time score-row lookup for whole-film reels
check(abs(stamp.clip_time(2, 786.096, STR, FILM) - 46.5) < 1e-6, 'clip_time inverts film_time')
check(stamp.clip_time(2, 900.0, STR, FILM) is None, 'film time outside clip returns None')
film_rows = [{'serve_t': 349.1, 'won': 0}, {'serve_t': 786.2, 'won': 1}]
row_f, space_f, mt_f = stamp.match_score_row(film_rows, 46.5, clip_idx=2, stretches=STR, film=FILM)
check(row_f is film_rows[1] and space_f == 'film' and abs(mt_f - 786.096) < 1e-6, (row_f, space_f, mt_f))
# legacy clip-time score rows still match via clip fallback
clip_rows = [{'serve_t': 46.4, 'won': 0}]
row_c, space_c, _ = stamp.match_score_row(clip_rows, 46.5, clip_idx=2, stretches=STR, film=FILM)
check(row_c is clip_rows[0] and space_c == 'clip', (row_c, space_c))
row_none, space_none, _ = stamp.match_score_row(film_rows, 25.0, clip_idx=1, stretches=STR, film=FILM)
check(row_none is None and space_none is None, 'unmatched point returns None')
print('ok', CHECKS, 'checks')
