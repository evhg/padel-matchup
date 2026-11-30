"""The sound events of a time span of set 3 (film seconds): onsets with their band levels and decay, and a spectrogram.
usage: pe_sound.py <t0> <t1> [out.png]
Sound file: PE_HOME/pe/snd/set3_apac.wav, the film's spatial (APAC) track from 3600 s, cut with
scripts/highlights/apac_cut.py and decoded on a Mac with `afconvert -f WAVE -d LEI24@48000` (4 channels; channel 0 is used).
The film's AAC track is a fallback only (PE_SND=aac, pe/snd/set3.wav, mono 16-bit): ffmpeg decodes it with
"channel element duplicate" errors and the decode lost 0.52 s near film time 4220, so its times after that are early.
An event: a 5 ms frame `thr` dB (default 8) over the median of the 0.4 s around it, a local peak, 60 ms from the next one.
Bands (dB of the event's 20 ms against the 0.4 s median of the same band): L < 400 Hz, M 400-1500, H 1500-5000, X > 5000.
decay: ms until the broadband level is 15 dB under the peak (cap 500).
A knock (RECIPE.md rule 10): over >= 9 dB and decay <= 300 ms, at a moment with no swing in the crops.
Local only: the wav files never go to the repository."""
import os, sys
import numpy as np
from scipy.io import wavfile
from scipy.ndimage import median_filter
from scipy.signal import butter, sosfilt, spectrogram

PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))
T0 = 3600.0; SR = 48000; HOP = 240           # 5 ms
BANDS = {'L': (40, 400), 'M': (400, 1500), 'H': (1500, 5000), 'X': (5000, 16000)}
_x = None


def audio():
    global _x
    if _x is None:
        if os.environ.get('PE_SND', 'apac') == 'apac':    # the spatial track, 24-bit, 4 channels: channel 0
            sr, x = wavfile.read(os.path.join(PE_HOME, 'pe', 'snd', 'set3_apac.wav'))
            _x = x[:, 0].astype(np.float32) / 2 ** 31; del x
        else:
            sr, x = wavfile.read(os.path.join(PE_HOME, 'pe', 'snd', 'set3.wav'))
            _x = x.astype(np.float32) / 32768.0
    return _x


def level(y):
    return 10 * np.log10(np.add.reduceat(y ** 2, np.arange(0, len(y) - HOP + 1, HOP)) / HOP + 1e-12)


def events(t0, t1, thr=8.0):
    x = audio(); a = int((t0 - T0) * SR); b = int((t1 - T0) * SR)
    seg = x[max(a, 0):b]
    e = level(seg); c = e - median_filter(e, 81)
    bl = {k: level(sosfilt(butter(4, [lo, hi], 'bandpass', fs=SR, output='sos'), seg)) for k, (lo, hi) in BANDS.items()}
    bm = {k: median_filter(v, 81) for k, v in bl.items()}
    cand = [i for i in range(1, len(e) - 1) if c[i] >= thr and e[i] >= e[i - 1] and e[i] >= e[i + 1]]
    keep = []
    for i in sorted(cand, key=lambda i: -c[i]):
        if all(abs(i - j) >= 12 for j in keep): keep.append(i)
    out = []
    for i in sorted(keep):
        d = next((k for k in range(i, min(i + 100, len(e))) if e[k] < e[i] - 15), i + 100) - i
        ev = {'t': round(t0 + i * HOP / SR, 3), 'over': round(float(c[i]), 1), 'db': round(float(e[i]), 1), 'decay_ms': d * 5}
        for k in BANDS:
            ev[k] = round(float(max(bl[k][i:i + 4]) - bm[k][i]), 1)
        out.append(ev)
    return out


def picture(t0, t1, out):
    import cv2
    x = audio(); seg = x[int((t0 - T0) * SR):int((t1 - T0) * SR)]
    f, t, S = spectrogram(seg, SR, nperseg=1024, noverlap=1024 - 240)
    keep = f <= 12000; S = 10 * np.log10(S[keep] + 1e-12)
    S = np.clip((S - (S.max() - 70)) / 70, 0, 1)[::-1]
    im = cv2.applyColorMap((S * 255).astype(np.uint8), cv2.COLORMAP_MAGMA)
    im = cv2.resize(im, (1500, 400), interpolation=cv2.INTER_NEAREST)
    for k in range(int(np.ceil(t0 * 10)), int(t1 * 10) + 1):
        xx = int((k / 10 - t0) / (t1 - t0) * 1500)
        cv2.line(im, (xx, 390 if k % 5 else 370), (xx, 400), (255, 255, 255), 1)
        if k % 5 == 0: cv2.putText(im, f'{k / 10:.1f}', (xx + 2, 365), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    cv2.imwrite(out, im)


def knocks(t0, t1):
    """The events of [t0, t1] that pass the knock test of RECIPE.md rule 10 (a racket hit can pass it too: check the crops)."""
    return [e for e in events(t0, t1, thr=5) if e['over'] >= 9 and e['decay_ms'] <= 300]


if __name__ == '__main__':
    t0, t1 = float(sys.argv[1]), float(sys.argv[2])
    for ev in events(t0, t1): print(ev)
    print('knocks:', [e['t'] for e in knocks(t0, t1)])
    if len(sys.argv) > 3: picture(t0, t1, sys.argv[3])
