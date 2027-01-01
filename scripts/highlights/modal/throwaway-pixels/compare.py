"""THROWAWAY, NOT FOR MAIN. compare.py <folder of the references> <folder of this machine's pictures>: one line for each picture."""
import gzip, sys

ref, here = sys.argv[1], sys.argv[2]


def diff(a, b, width):
    """a, b: bytes of the same length; width: bytes for a sample (1, or 2 little endian) -> the line."""
    if len(a) != len(b): return 'other size: %d and %d bytes' % (len(a), len(b))
    if width == 2:
        a = memoryview(a).cast('H'); b = memoryview(b).cast('H')
    n = len(a); worst = 0; total = 0; other = 0; big = 0
    for x, y in zip(a, b):
        d = x - y if x > y else y - x
        if d:
            other += 1; total += d
            if d > worst: worst = d
            if d > 2: big += 1
    return 'samples %d, other %d (%.3f%%), largest step %d, mean step %.4f, over 2 steps: %d' % (n, other, 100.0 * other / n, worst, total / n, big)


for name, file, mine, width in (('decode, 10 bits', 'ref-decode.yuv.gz', 'decode.yuv', 2), ('tone curve, 8 bits', 'ref-tone.yuv.gz', 'tone.yuv', 1),
                                ('small picture of the finder, 8 bits', 'ref-small.bgr.gz', 'small.bgr', 1)):
    print('PIXELS %-38s %s' % (name, diff(gzip.open(ref + '/' + file).read(), open(here + '/' + mine, 'rb').read(), width)))
base = open(here + '/small.bgr', 'rb').read()
for t in (1, 0):
    print('PIXELS %-38s %s' % ('small picture, %d threads against 4' % t, diff(base, open(here + '/small-t%d.bgr' % t, 'rb').read(), 1)))
