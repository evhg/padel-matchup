"""The ffmpeg calls whose pictures a program MEASURES: the court, the film report, the people that the point finder sees, the faces of the portraits.

The tone curve of an HDR film (the filter zscale) gives slightly other pixels with another number of filter threads: up to 8 levels of 255. That was enough for another court, other bodies and
another list of rallies of the same film (31 December 2026: the runner gave the court step 3 threads in one run and 4 in another, because another program worked beside it). On Modal ffmpeg takes
the processors of the host, so another host could do the same. So these calls name one fixed number, whatever the cores of their step.

A call puts ARGS right after "ffmpeg" and runs with env(). The mark in env() is for the runner on a Mac (local_reel.tool_args), which cuts the threads of all other calls to the cores of their
step. The calls that make the pictures of the reel itself (film_clips.py, render.py) do not do this. Standard library only: the runner reads this file at each ffmpeg."""
import os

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
