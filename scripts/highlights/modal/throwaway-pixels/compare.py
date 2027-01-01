"""THROWAWAY, NOT FOR MAIN. compare.py <folder of the references> <folder of this machine's pictures> <name>: one line for each picture."""
import gzip, os, sys

ref, here, name = sys.argv[1], sys.argv[2], sys.argv[3]


def diff(a, b, width=1):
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
    return 'other %.3f%%, largest step %d, mean step %.4f, over 2 steps: %d of %d' % (100.0 * other / n, worst, total / n, big, n)


def line(what, text): print('PIXELS %s: %-44s %s' % (name, what, text))


def read(f): return open(here + '/' + f, 'rb').read()


def gz(f): return gzip.open(ref + '/' + f).read()


line('decode, 10 bits', diff(gz('ref-decode.yuv.gz'), read('decode.yuv'), 2))
Y = 1920 * 1080
for film, r in (('h', 'ref'), ('h2', 'ref2')):
    a, b = gz(r + '-tone.yuv.gz'), read(film + '-tone.yuv')
    line(film + ' tone curve, Y', diff(a[:Y], b[:Y])); line(film + ' tone curve, U and V', diff(a[Y:], b[Y:]))
    if os.path.exists(ref + '/' + r + '-tone.gbr.gz'): line(film + ' tone curve as G, B, R', diff(gz(r + '-tone.gbr.gz'), read(film + '-tone.gbr')))
    line(film + ' small picture of the finder', diff(gz(r + '-small.bgr.gz'), read(film + '-small.bgr')))
