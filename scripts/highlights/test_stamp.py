"""Tests of stamp.py (the wall clock of a reel). usage: python3 test_stamp.py"""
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
print('ok', CHECKS, 'checks')
