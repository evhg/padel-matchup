"""How many threads the tests of the reel may use: TEST_THREADS=2 holds every ffmpeg that a test starts, also inside the job's own scripts, and the number
libraries to 2 threads each, and the opening to one picture at a time for each thread. Without it nothing changes: each program takes what it wants.
import test_budget        (before numpy; the tests that start ffmpeg do it)"""
import atexit, os, shutil, sys, tempfile

N = os.environ.get('TEST_THREADS') or ''


def hold(n):
    """An ffmpeg first in the PATH that gives the real one its limits. -> its folder"""
    real = shutil.which('ffmpeg'); d = tempfile.mkdtemp(prefix='test-threads-'); atexit.register(shutil.rmtree, d, True)
    with open(f'{d}/ffmpeg', 'w') as fh:          # -threads before the first input is for the reader, before the last word it is for the writer
        fh.write(f'#!/bin/bash\ncase " $* " in *" -i "*) ;; *) exec "{real}" "$@";; esac\nset -- "$@"; out="${{@: -1}}"; set -- "${{@:1:$#-1}}"\n'
                 f'exec "{real}" -threads {n} -filter_threads {n} -filter_complex_threads {n} "$@" -threads {n} "$out"\n')
    os.chmod(f'{d}/ffmpeg', 0o755); os.environ['PATH'] = d + os.pathsep + os.environ['PATH']; os.environ['OPEN_JOBS'] = str(n)
    for k in ('OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ[k] = str(n)
    return d


if N:
    if not N.isdigit() or not int(N): sys.exit('TEST_THREADS is a number of threads, 1 or more')
    if shutil.which('ffmpeg'): hold(int(N))
