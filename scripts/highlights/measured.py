"""The ffmpeg calls whose pictures a program MEASURES: the court, the film report, the people that the point finder sees, the faces of the portraits.

The tone curve of an HDR film (the filter zscale) gives slightly other pixels with another number of filter threads: up to 8 levels of 255. That was enough for another court, other bodies and
another list of rallies of the same film (31 December 2026: the runner gave the court step 3 threads in one run and 4 in another, because another program worked beside it). On Modal ffmpeg takes
the processors of the host, so another host could do the same. So these calls name one fixed number, whatever the cores of their step.

A call puts ARGS right after "ffmpeg" and runs with env(). The mark in env() is for the runner on a Mac (local_reel.tool_args), which cuts the threads of all other calls to the cores of their
step. The calls that make the pictures of the reel itself (film_clips.py, render.py) do not do this.
And the times of the pictures that are measured (`Clock`). Standard library only: the runner reads this file at each ffmpeg."""
import math, os, re

# NOT a setting for speed, and not one to set by the machine: another number gives another court and other bodies, and an answer that was checked with this one is then no longer the answer.
FILTER_THREADS = 4
ARGS = ['-filter_threads', str(FILTER_THREADS), '-filter_complex_threads', str(FILTER_THREADS)]      # ffmpeg takes the first for -vf and the second for -filter_complex
MARK = 'REEL_MEASURED'


def env():
    """The environment of such a call."""
    return dict(os.environ, **{MARK: '1'})


def fixed(args, env):
    """ARGS when this call of ffmpeg (its arguments, its environment) is a measured one, else []. It needs both: the mark, and ARGS in front. Pure."""
    return ARGS if env.get(MARK) and list(args[:len(ARGS)]) == ARGS else []


class Clock:
    """The time of each picture from the lines of ffmpeg's filter showinfo. Each line also has the time as text, but an older ffmpeg (6.1) writes that with 6 digits: 1234.57 for 1234.566667, so after
    1000 s of a film it is up to 5 ms off, and after 10000 s 50 ms; and a very small one as 5e-05. So the time is counted here from "pts", a whole number, and the time base that the filter says first."""
    BASE, PTS = re.compile(r'config in time_base: *(\d+)/(\d+)'), re.compile(r'\bn: *\d+ +pts: *(-?\d+) ')

    def __init__(self): self.base = None

    def time(self, line):
        """A line of the log -> the time of its picture in seconds, or None: a line without a picture, or a picture without a time."""
        m = self.BASE.search(line)
        if m: self.base = int(m[1]) / int(m[2]) if int(m[2]) else None; return None      # 0/0 is no time base: no picture has a time then, and the reader says so
        m = self.PTS.search(line); return None if not m or self.base is None else as_told(int(m[1]) * self.base)


def as_told(t):
    """A time with the digits that ffmpeg 9 writes: 6 behind the point, more for a time under 1 s. The answers that were checked come from these numbers, so they stay the same to the last digit. Pure."""
    return float(f'{t:.{6 if t == 0 or abs(t) >= 1 else 5 - math.floor(math.log10(abs(t)))}f}')
