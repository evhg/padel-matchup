"""Finish a Kicksmash highlight reel 100% locally on macOS/Linux (zero Modal compute, $0 API).

Owner policy (11 December 2026): stop using Modal until a reel produced locally on Erik's Mac meets all
quality goals; Modal is strictly for production.

Given a local work folder `<work>` containing the cached match assets (`clean4k.mp4`, `proxy.mp4`,
`index.json`, `film.json`, `match/request.json`, `match/clips.json`, `match/stretches.json`,
`match/match-1.json`, `match/score-engine.json`, `match/tracks/c*.json`, `match/ball/c*.npz`,
`match/versus-m1-{wide,tall}.mp4`), this script runs the exact same highlight pipeline steps locally:
  1. `fast_points.py` (with proven score-engine/score-sets set-point survival)
  2. `score_bridge.snap_serves_from_engine` ($0 API — zero serve-reader calls)
  3. `score_bridge.refine_fastreel_points` (v8 one-clip-one-point, warm-up/short-error guard, set-point keep)
  4. `score_bridge.prepare_fastreel_score` (writes `match/score-sets.json` + updates `match/points.json`)
  5. For each layout (`wide`, `tall`):
     - `reel_points.py` (renders changed segments via `render.py` at SCALE 2 from `clean4k.mp4` and joins)
     - optional `cheers.py` ONLY when `--crowd-dir` is explicitly enabled (`crowd=False` by default)
     - `ffmpeg` EBU R128 loudness normalization (`loudnorm=I=-16:TP=-1.5:LRA=11`)
     - `scorebox.py` (live running score box + watermark + wall clock; writes `score-*.png`)
     - optional `music.py` (beat-synced soundtrack when `--music-file` is passed)
     - final 1080p BT.709 H.264 encode (`wide.mp4` / `tall.mp4`), plus `share.mp4` and `sheet-tall.jpg`

Pure stdlib at module import time; heavy tools (`ffmpeg`, `cv2`, `numpy`, `scipy`) are only invoked during execution.
"""
import argparse
import atexit
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import score_bridge

C709 = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
TEMP_PREFIX = 'ks-local-finish-'


def cleanup_stale_tempdirs(base_dir=None, prefix=TEMP_PREFIX, max_age_s=7200, now=None):
    """Remove leftover orphan temp folders from interrupted runs older than `max_age_s` seconds. Pure-testable."""
    root = base_dir or tempfile.gettempdir()
    if not os.path.isdir(root):
        return []
    cur = time.time() if now is None else float(now)
    removed = []
    for name in os.listdir(root):
        if not name.startswith(prefix):
            continue
        path = os.path.join(root, name)
        if not os.path.isdir(path):
            continue
        try:
            age = cur - os.path.getmtime(path)
        except OSError:
            continue
        if age >= float(max_age_s):
            shutil.rmtree(path, ignore_errors=True)
            removed.append(path)
    return removed


class _SignalSafeTempDir:
    """Temporary directory that removes itself on normal exit, exception, atexit, SIGINT, or SIGTERM."""

    def __init__(self, prefix=TEMP_PREFIX):
        self.prefix = prefix
        self.path = None
        self._prev_handlers = {}

    def cleanup(self):
        if self.path and os.path.isdir(self.path):
            shutil.rmtree(self.path, ignore_errors=True)

    def _on_signal(self, signum, _frame):
        self.cleanup()
        raise SystemExit(128 + int(signum))

    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix=self.prefix)
        atexit.register(self.cleanup)
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                self._prev_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, self._on_signal)
            except (ValueError, OSError):
                pass
        return self.path

    def __exit__(self, exc_type, exc, tb):
        for sig, prev in self._prev_handlers.items():
            try:
                signal.signal(sig, prev)
            except (ValueError, OSError):
                pass
        self._prev_handlers.clear()
        try:
            atexit.unregister(self.cleanup)
        except Exception:
            pass
        self.cleanup()
        return False


def load_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def write_json_atomic(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=1)
        fh.write('\n')
    os.replace(tmp, path)


def encode_args(tall):
    """FFmpeg 1080p BT.709 video encode arguments matching production fastreel.py with explicit VUI tags. Pure."""
    size = '1080:1920' if tall else '1920:1080'
    vf = f'scale={size}:flags=lanczos:out_color_matrix=bt709,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv'
    return [
        '-vf', vf,
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p',
        '-color_range', 'tv', *C709,
        '-x264-params', 'colorprim=bt709:transfer=bt709:colormatrix=bt709',
    ]


def infer_music_params(music_file, bpm=None, drop=None, bars=None, section=None):
    """Resolve soundtrack BPM/DROP/BARS/SECTION defaults by track name, letting explicit overrides win.

    Fixes AH46 music-drop mismatch: `kicksmash-music-bounce.mp3` drops at 4.385 s (100 BPM, 10 bars, loop)
    whereas `Rebellious Way` drops at 65.04 s (125 BPM, 8 bars, 8-bar sections). Pure.
    """
    base = os.path.basename(str(music_file or '')).lower()
    if 'bounce' in base:
        d_bpm, d_drop, d_bars, d_sec = '100', '4.385', '10', '0'
    else:
        d_bpm, d_drop, d_bars, d_sec = '125.0', '65.04', '8', '8'
    return {
        'bpm': str(d_bpm if bpm is None else bpm),
        'drop': str(d_drop if drop is None else drop),
        'bars': str(d_bars if bars is None else bars),
        'section': str(d_sec if section is None else section),
    }


def discover_music_file(work_dir, extra_dirs=None, search_home=True):
    """Auto-discover a local soundtrack mp3/wav when `--music-file` is omitted (fixes AH125 -47 dB stats_card silence). Pure-ish."""
    local_files = [
        os.path.join(work_dir, 'music.mp3'),
        os.path.join(work_dir, '..', 'rebellious-way.mp3'),
        os.path.join(work_dir, '..', '..', 'rebellious-way.mp3'),
        os.path.join(work_dir, '..', 'kicksmash-music-bounce.mp3'),
        os.path.join(work_dir, '..', '..', 'kicksmash-music-bounce.mp3'),
    ]
    for fp in local_files:
        if os.path.isfile(fp):
            return os.path.abspath(fp)
    local_dirs = list(extra_dirs or ()) + [
        os.path.join(work_dir, '..', 'assets', 'music'),
        os.path.join(work_dir, '..', '..', 'assets', 'music'),
    ]
    home_files = [
        os.path.expanduser('~/kicksmash-local/rebellious-way.mp3'),
        os.path.expanduser('~/kicksmash-local/kicksmash-music-bounce.mp3'),
    ] if search_home else []
    home_dirs = [
        os.path.expanduser('~/kicksmash-local/assets/music'),
        os.path.expanduser('~/kicksmash-local/music'),
    ] if search_home else []

    def _scan_dirs(dirs):
        cands = []
        for d in dirs:
            if os.path.isdir(d):
                for fn in sorted(os.listdir(d)):
                    low = fn.lower()
                    if low.endswith(('.mp3', '.wav', '.m4a')):
                        fp = os.path.join(d, fn)
                        if os.path.isfile(fp):
                            pri = 0 if 'rebellious' in low else (1 if 'bounce' in low else 2)
                            cands.append((pri, low, os.path.abspath(fp)))
        if cands:
            cands.sort()
            return cands[0][2]
        return None

    found_local = _scan_dirs(local_dirs)
    if found_local:
        return found_local
    for fp in home_files:
        if os.path.isfile(fp):
            return os.path.abspath(fp)
    return _scan_dirs(home_dirs)


def build_layout_env(work_dir, tall, scale=2, endcard=None, clock_start='', tall_view=None, tall_fill=None, replay_trail=False):
    """Environment dict for reel_points.py / render.py / scorebox.py on a local machine. Pure."""
    match_dir = os.path.join(work_dir, 'match')
    env = dict(os.environ)
    env.update({
        'HL_HOME': work_dir,
        'HIRES': work_dir,
        'SCALE': str(int(scale)),
        'VERSUS': os.path.join(match_dir, 'versus-m1'),
        'COUNTER': '0',
        'CHEER_AT': 'slowmo',
        'MISSING': 'skip',
        'MARK': '1',
        'CLOCK_START': str(clock_start or ''),
        'FILM': os.path.join(work_dir, 'film.json'),
        'STRETCHES': os.path.join(match_dir, 'stretches.json'),
        'LOOK': '0',        # this script lays its own music: a match/look.json of the job is not used at all (its titles and cuts belong to the sound of look_mix.py)
    })
    if endcard:
        env['ENDCARD'] = endcard
    if replay_trail:
        env['REPLAY_TRAIL'] = '1'
    else:
        env.pop('REPLAY_TRAIL', None)
    if tall:
        env['TALL'] = '1'
        env['TALL_FOLLOW'] = '1'
        env['TALL_PLAN'] = 'ball'       # the check before the drawing (reel_qa.preflight_reel) plans and judges with tallfollow.window
        if tall_view is not None:
            env['TALL_VIEW'] = str(int(tall_view))
        if tall_fill:
            env['TALL_FILL'] = str(tall_fill)
    else:
        env.pop('TALL', None)
        env.pop('TALL_FOLLOW', None)
        env.pop('TALL_PLAN', None)
        env.pop('TALL_VIEW', None)
        env.pop('TALL_FILL', None)
    return env


def parse_layouts(raw):
    """Parse comma-separated layout names ('wide', 'tall') preserving order. Pure."""
    out = []
    for part in str(raw or 'wide,tall').split(','):
        k = part.strip().lower()
        if k in ('wide', 'tall') and k not in out:
            out.append(k)
    if not out:
        raise ValueError(f'no valid layouts in {raw!r}; expected wide and/or tall')
    return out


def _run(cmd, env=None):
    t0 = time.time()
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'command failed ({r.returncode}): {" ".join(cmd)}\n{(r.stdout + r.stderr)[-1200:]}')
    return round(time.time() - t0, 1), r.stdout + r.stderr


def _duration(path):
    r = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
        capture_output=True, text=True, check=True,
    )
    return round(float(r.stdout.strip().splitlines()[0]), 2)


def _sheet(video, out, step=3.0):
    import cv2
    import numpy as np
    w, h = (480, 270) if 'wide' in os.path.basename(video) else (270, 480)
    cols = 8 if w > h else 12
    raw = subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', video, '-vf', f'fps=1/{step},scale={w}:{h}', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'],
        capture_output=True, check=True,
    ).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).copy()
    for i, f in enumerate(fr):
        cv2.putText(f, f'{i * step + step / 2:.1f}s', (4, h - 8), 0, 0.55, (255, 255, 255), 2)
    tiles = list(fr)
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
    cv2.imwrite(out, grid, [cv2.IMWRITE_JPEG_QUALITY, 82])


def _clean_old_score_pngs(layout_work):
    if not os.path.isdir(layout_work):
        return
    for name in os.listdir(layout_work):
        if name.startswith('score-') and name.endswith('.png'):
            os.remove(os.path.join(layout_work, name))


DEFAULT_FFMPEG_FULL_BINS = (
    '/opt/homebrew/opt/ffmpeg-full/bin',
    '/usr/local/opt/ffmpeg-full/bin',
)


def _ffmpeg_has_drawtext(ffmpeg_bin):
    try:
        r = subprocess.run([ffmpeg_bin, '-hide_banner', '-filters'], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and (' drawtext ' in r.stdout or ' drawtext\t' in r.stdout)


def ensure_ffmpeg_drawtext(env=None, which_fn=shutil.which, has_drawtext_fn=None, extra_bins=DEFAULT_FFMPEG_FULL_BINS):
    """Ensure `ffmpeg` on PATH supports `drawtext` (required by scorebox.py); auto-prepend Homebrew `ffmpeg-full`
    when the default binary lacks it, or raise RuntimeError immediately before rendering starts. Pure-testable."""
    out_env = dict(os.environ if env is None else env)
    check_fn = has_drawtext_fn or _ffmpeg_has_drawtext
    cur_path = out_env.get('PATH') or ''
    cur_ff = which_fn('ffmpeg', path=cur_path) if cur_path else which_fn('ffmpeg')
    if cur_ff and check_fn(cur_ff):
        return out_env, cur_ff
    for bindir in (extra_bins or ()):
        cand = os.path.join(bindir, 'ffmpeg')
        if os.path.isfile(cand) and os.access(cand, os.X_OK) and check_fn(cand):
            out_env['PATH'] = f'{bindir}{os.pathsep}{cur_path}' if cur_path else bindir
            return out_env, cand
    raise RuntimeError(
        'ffmpeg with the drawtext filter is required by scorebox.py, but the active ffmpeg lacks it '
        f'(found: {cur_ff or "none"}). On macOS, install Homebrew ffmpeg-full (`brew install ffmpeg-full`) '
        'or put its bin directory first on PATH.'
    )


def run_local_finish(
    work_dir,
    layouts=('wide', 'tall'),
    music_file=None,
    bpm=None,
    drop=None,
    bars=None,
    section=None,
    crowd_dir=None,
    endcard=None,
    clock_start=None,
    scale=None,
    include_numbers=None,
    make_share=False,
    tall_view=None,
    tall_fill=None,
    run_ball4k=True,
    run_ball3d=False,
    replay_trail=False,
    run_qa=True,
    strict_qa=False,
):
    """Run Steps 4-5 locally on `work_dir` with zero Modal compute and $0 API spend."""
    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    req_path = os.path.join(match_dir, 'request.json')
    if not os.path.isfile(req_path):
        req_path = os.path.join(work_dir, 'request.json')
    req = load_json(req_path)
    if not req:
        raise RuntimeError(f'missing request.json under {work_dir}')

    if req.get('require_real_names', True):
        bad = score_bridge.has_placeholder_names(req)
        if bad:
            raise RuntimeError(f'refusing to render local reel with placeholder names: {bad}')

    base_env, ffmpeg_bin = ensure_ffmpeg_drawtext()
    os.environ['PATH'] = base_env['PATH']
    print(f'ffmpeg verified with drawtext: {ffmpeg_bin}', flush=True)

    # Ensure match/request.json exists for fast_points.py
    match_req_path = os.path.join(match_dir, 'request.json')
    if not os.path.isfile(match_req_path):
        write_json_atomic(match_req_path, req)

    st_doc = load_json(os.path.join(match_dir, 'stretches.json'), {})
    stretches = st_doc.get('stretches') or []
    film_doc = load_json(os.path.join(work_dir, 'film.json'), {})
    film = film_doc.get('clips') or []
    if scale is None:
        scale = int(st_doc.get('scale', 2))

    if include_numbers is None:
        include_numbers = bool(req.get('numbers', True))

    clock_iso = clock_start if clock_start is not None else str(req.get('film_start') or '')
    proxy = os.path.join(work_dir, 'proxy.mp4')
    if not os.path.isfile(proxy):
        raise RuntimeError(f'missing proxy video: {proxy}')

    if not endcard:
        for cand_ec in (
            os.path.join(work_dir, '..', 'assets', 'endcard', 'feedback.png'),
            os.path.join(work_dir, '..', '..', 'assets', 'endcard', 'feedback.png'),
            os.path.join(HERE, 'assets', 'endcard', 'feedback.png'),
            os.path.expanduser('~/kicksmash-local/assets/endcard/feedback.png'),
        ):
            if os.path.isfile(cand_ec):
                endcard = os.path.abspath(cand_ec)
                break

    if not music_file:
        music_file = discover_music_file(work_dir)
        if music_file:
            print(f'music auto-selected: {music_file}', flush=True)

    # A score file that an earlier run made from a count of the games goes away first, as in run_make of modal/fastreel.py.
    score_bridge.drop_count(match_dir)

    # Step 4a: fast_points.py
    fp_env = dict(base_env, HL_HOME=work_dir, FILM=os.path.join(work_dir, 'film.json'))
    if endcard:
        fp_env['ENDCARD'] = endcard
    t_fp, fp_log = _run(
        [sys.executable, os.path.join(HERE, 'fast_points.py'), proxy, match_req_path, os.path.join(match_dir, 'points.json')],
        env=fp_env,
    )
    print(f'fast_points ({t_fp}s):', fp_log.strip(), flush=True)

    # Step 4b: snap serves ($0 API), v8 refine (preserving set_point), honest score-sets.json refresh
    pts_path = os.path.join(match_dir, 'points.json')
    pts = load_json(pts_path)
    eng_doc = load_json(os.path.join(match_dir, 'score-engine.json'))
    sc_doc = load_json(os.path.join(match_dir, 'score-sets.json'))
    o2c_doc = load_json(os.path.join(match_dir, 'option2c-final.json')) or load_json(os.path.join(match_dir, 'option2c-plan.json'))

    snapped = []
    if eng_doc and stretches and film:
        snapped, _ = score_bridge.snap_serves_from_engine(pts['points'], eng_doc, stretches, film)

    def ball_again(p):
        import fast_points      # it needs numpy: only when a replay is measured again
        return fast_points.ball_replay_after(match_dir, p)

    v8_ref = score_bridge.refine_fastreel_points(
        pts, engine=eng_doc, stretches=stretches, film=film, option2c_doc=o2c_doc, score_doc=sc_doc, req=req, ball=ball_again,
    )
    if not include_numbers:
        pts.pop('card', None)

    # Step 4b+: Ensure native 4K 60 fps full-court ball tracks (`match/ball4k/cN.npz`) exist for selected clips (cached, $0 API).
    ball4k_rep = []
    if run_ball4k:
        import ball_4k
        ball4k_rep = ball_4k.ensure_ball4k_for_points(work_dir, pts, stretches=stretches)

    # Step 4b++: v9 3D physics trajectory solver (`match/ball3d/`) runs BEFORE stats card so true 3D shot speeds feed into stats.
    ball3d_rep = None
    if run_ball3d:
        import ball_3d
        ball3d_rep = ball_3d.ensure_ball3d_for_points(work_dir, pts)

    prep = score_bridge.prepare_fastreel_score(match_dir, req, pts, include_numbers=include_numbers, fonts=os.path.join(work_dir, 'fonts'), start=lambda: clock_iso)
    final_score = score_bridge.put_final_score(pts, req, os.path.join(work_dir, 'fonts'))
    if prep.get('score_doc') is not None:
        write_json_atomic(os.path.join(match_dir, 'score-sets.json'), prep['score_doc'])

    # Step 4c: Trim overgrown post-point walking/celebration tails from 4K ball + tracks, then select v8f winning replays.
    match_json_for_rep = os.path.join(match_dir, 'match-1.json')
    if not os.path.isfile(match_json_for_rep):
        match_json_for_rep = os.path.join(match_dir, 'match.json')
    mt_rep = load_json(match_json_for_rep, {}) or {}
    team_of_rep = {int(k): int(v) for k, v in (mt_rep.get('team') or {}).items()}
    trimmed_tails = score_bridge.trim_dead_tail_from_ball_and_tracks(pts, match_dir, team_of=team_of_rep)
    extended_tails = score_bridge.extend_active_tail_from_ball(pts, match_dir, stretches=stretches)
    title_fixes = score_bridge.normalize_reel_titles(pts)
    v8f_replays = score_bridge.select_v8f_replays(pts, match_dir, team_of_rep) if team_of_rep else {'kept': [], 'dropped': 0}

    write_json_atomic(pts_path, pts)

    if run_qa and strict_qa:
        import reel_qa
        if pts.get('card') and not (music_file and os.path.isfile(music_file)):
            raise RuntimeError(
                'strict_qa refuses to render a stats_card without a soundtrack (causes -47 dB audio drop); '
                'pass --music-file or place rebellious-way.mp3 / kicksmash-music-bounce.mp3 under ~/kicksmash-local/'
            )
        pf_res = reel_qa.preflight_reel(
            work_dir,
            view=tall_view if tall_view is not None else reel_qa.DEFAULT_TALL_VIEW,
            require_v9=bool(replay_trail or run_ball3d),
            layouts=layouts,
        )
        print('PRE_RENDER_PREFLIGHT', reel_qa.verdict_line(pf_res), flush=True)
        for pf_msg in pf_res['failures']:
            print('  PREFLIGHT_FAIL:', pf_msg, flush=True)
        for pf_msg in pf_res['not_judged']:
            print('  PREFLIGHT_NOT_JUDGED:', pf_msg, flush=True)
        if not pf_res['ok']:
            raise RuntimeError(
                f"pre-render preflight failed ({reel_qa.verdict_line(pf_res)} — aborted before FFmpeg render): "
                + '; '.join((pf_res['failures'] + pf_res['not_judged'])[:5])
            )

    if os.path.exists(os.path.join(match_dir, 'look.json')):
        print('look: match/look.json of the job is not used: plain cuts, no round titles, the music of music.py', flush=True)
    report = {
        'look': 'not used',
        'work': work_dir,
        'api_cost_usd': 0.0,
        'modal_compute': False,
        'music_file': music_file,
        'snapped_serves': len(snapped),
        'points_kept': [p['id'] for p in pts.get('points') or [] if isinstance(p, dict) and 'id' in p],
        'left_out': pts.get('left_out') or [],
        'v8_refine': v8_ref,
        'ball4k': ball4k_rep,
        'ball3d': ball3d_rep,
        'trimmed_tails': trimmed_tails,
        'extended_tails': extended_tails,
        'title_fixes': title_fixes,
        'v8f_replays': v8f_replays,
        'score': prep['score'],
        'final_score': final_score,
        'last_score': score_bridge.said_last_score(match_dir, req, prep['score']),
        'card': pts.get('card'),
        'layouts': {},
    }
    print('LOCAL_PLAN', json.dumps(report), flush=True)

    # Step 5: render & finish each requested layout locally
    import share as share_mod
    sets_arg = os.path.join(match_dir, 'score-sets.json') if os.path.isfile(os.path.join(match_dir, 'score-sets.json')) else '-'
    if len(req.get('matches') or []) > 1 and prep.get('score_doc') is None:      # an older score file, and nobody can say which match it is of
        sets_arg = '-'
    mparams = infer_music_params(music_file, bpm=bpm, drop=drop, bars=bars, section=section)

    cleanup_stale_tempdirs()
    with _SignalSafeTempDir(prefix=TEMP_PREFIX) as tmpdir:
        for layout in layouts:
            tall = (layout == 'tall')
            layout_work = os.path.join(match_dir, 'reel-tall' if tall else 'reel')
            os.makedirs(layout_work, exist_ok=True)
            _clean_old_score_pngs(layout_work)
            env = build_layout_env(
                work_dir,
                tall=tall,
                scale=scale,
                endcard=endcard,
                clock_start=clock_iso,
                tall_view=tall_view,
                tall_fill=tall_fill,
                replay_trail=replay_trail,
            )
            steps = {}

            join_mp4 = os.path.join(tmpdir, f'{layout}-join.mp4')
            match_json = os.path.join(match_dir, 'match-1.json')
            if not os.path.isfile(match_json):
                match_json = os.path.join(match_dir, 'match.json')
            steps['join'], _ = _run(
                [sys.executable, os.path.join(HERE, 'reel_points.py'), proxy, pts_path, match_json, layout_work, join_mp4],
                env=env,
            )
            src = join_mp4
            if crowd_dir and bool(req.get('crowd', False)):
                crowd_mp4 = os.path.join(tmpdir, f'{layout}-crowd.mp4')
                steps['crowd'], _ = _run(
                    [sys.executable, os.path.join(HERE, 'cheers.py'), src, layout_work, pts_path, crowd_dir, crowd_mp4],
                    env=env,
                )
                src = crowd_mp4

            norm_mp4 = os.path.join(tmpdir, f'{layout}-norm.mp4')
            steps['level'], _ = _run([
                'ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', src,
                '-c:v', 'copy', '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-ar', '48000', '-c:a', 'aac', '-b:a', '192k',
                '-movflags', '+faststart', norm_mp4,
            ])
            src = norm_mp4

            box_mp4 = os.path.join(tmpdir, f'{layout}-box.mp4')
            steps['corner'], _ = _run(
                [sys.executable, os.path.join(HERE, 'scorebox.py'), src, layout_work, pts_path, sets_arg, box_mp4, '16'],
                env=env,
            )
            src = box_mp4

            music_rep = None
            if music_file and os.path.isfile(music_file):
                mus_mp4 = os.path.join(tmpdir, f'{layout}-music.mp4')
                menv = dict(
                    env,
                    BPM=mparams['bpm'],
                    DROP=mparams['drop'],
                    BARS=mparams['bars'],
                    SECTION=mparams['section'],
                )
                steps['music'], _ = _run(
                    [sys.executable, os.path.join(HERE, 'music.py'), src, layout_work, pts_path, music_file, mus_mp4],
                    env=menv,
                )
                mjson = load_json(mus_mp4[:-4] + '-music.json')
                if isinstance(mjson, dict):
                    music_rep = dict(mjson, params=mparams)
                src = mus_mp4

            enc = encode_args(tall)
            keys = share_mod.key_args(share_mod.body(layout_work)[0]) if tall else []
            out_tmp = os.path.join(tmpdir, f'{layout}-1080.mp4')
            steps['1080p'], _ = _run([
                'ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', src, *enc, *keys, '-c:a', 'copy', '-movflags', '+faststart', out_tmp,
            ])
            out_final = os.path.join(work_dir, f'{layout}.mp4')
            shutil.copy2(out_tmp, out_final)

            layout_rep = {
                'file': out_final,
                'duration_s': _duration(out_final),
                'steps': steps,
                'score_pngs': sorted(f for f in os.listdir(layout_work) if f.startswith('score-') and f.endswith('.png')),
            }
            if music_rep is not None:
                layout_rep['music'] = music_rep
            if tall:
                sheet_out = os.path.join(work_dir, 'sheet-tall.jpg')
                _sheet(out_final, sheet_out)
                layout_rep['sheet'] = sheet_out
                if make_share:
                    share_tmp = os.path.join(tmpdir, 'share.mp4')
                    how, secs = share_mod.cut(layout_work, join_mp4, out_tmp, share_tmp, enc)
                    share_final = os.path.join(work_dir, 'share.mp4')
                    shutil.copy2(share_tmp, share_final)
                    layout_rep['share'] = [how, secs, share_final]
            report['layouts'][layout] = layout_rep

            # Free intermediate mp4s right after each layout finishes to keep peak SSD footprint low.
            for fn in os.listdir(tmpdir):
                try:
                    os.remove(os.path.join(tmpdir, fn))
                except OSError:
                    pass

    if run_qa:
        import reel_qa
        qa_res = reel_qa.evaluate_reel(
            work_dir, report=report, layouts=layouts, require_v9=bool(replay_trail or run_ball3d)
        )
        report['qa'] = {
            'ok': qa_res['ok'],
            'failure_count': qa_res['failure_count'],
            'failures': qa_res['failures'],
            'verdict': qa_res['verdict'],
            'not_judged': qa_res['not_judged'],
            'report_path': os.path.join(work_dir, 'qa-report.json'),
        }
        print('QA_VERDICT', reel_qa.verdict_line(qa_res), flush=True)
        for fail_msg in qa_res['failures']:
            print('  QA_FAIL:', fail_msg, flush=True)
        for fail_msg in qa_res['not_judged']:
            print('  QA_NOT_JUDGED:', fail_msg, flush=True)
        if strict_qa and not qa_res['ok']:
            print('LOCAL_DONE', json.dumps(report, indent=2), flush=True)
            raise RuntimeError(f"v8f QA gate failed ({reel_qa.verdict_line(qa_res)}): " + '; '.join((qa_res['failures'] + qa_res['not_judged'])[:5]))

    print('LOCAL_DONE', json.dumps(report, indent=2), flush=True)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description='Finish a Kicksmash highlight reel 100% locally (no Modal compute, $0 API).')
    ap.add_argument('--work', required=True, help='Path to local work directory containing proxy.mp4, clean4k.mp4, and match/')
    ap.add_argument('--layouts', default='wide,tall', help='Comma-separated layouts to render (default: wide,tall)')
    ap.add_argument('--music-file', default=None, help='Path to local soundtrack mp3 (auto-detects bounce vs Rebellious Way drop/BPM)')
    ap.add_argument('--bpm', default=None, help='Soundtrack BPM override (auto-inferred from filename when omitted)')
    ap.add_argument('--drop', default=None, help='Soundtrack drop timestamp override in seconds (auto-inferred when omitted)')
    ap.add_argument('--bars', default=None, help='Soundtrack bars per phrase override (auto-inferred when omitted)')
    ap.add_argument('--section', default=None, help='Soundtrack section bars override (auto-inferred when omitted)')
    ap.add_argument('--crowd-dir', default=None, help='Optional cheers directory (only used if request.json sets crowd=true)')
    ap.add_argument('--endcard', default=None, help='Optional endcard screenshot path')
    ap.add_argument('--clock-start', default=None, help='Optional ISO clock start override (defaults to request.json film_start)')
    ap.add_argument('--scale', type=int, default=None, help='Render scale override (defaults to stretches.json scale or 2)')
    ap.add_argument('--tall-view', type=int, default=None, help='Tall crop width in 1080p cols (default 920; 608 = full-bleed 9:16 zero borders)')
    ap.add_argument('--tall-fill', default=None, help='Tall band fill mode when VY > 0: blur (default, ambient borderless) or dark')
    ap.add_argument('--make-share', action='store_true', help='Also emit public social share.mp4 (strips music + end card; off by default locally)')
    ap.add_argument('--no-ball4k', action='store_true', help='Skip automatic native 4K 60 fps ball tracking (fallback to legacy ball/)')
    ap.add_argument('--ball3d', action='store_true', help='Run v9 3D physics ball trajectory solver (match/ball3d/)')
    ap.add_argument('--replay-trail', action='store_true', help='Enable v9 3D-verified broadcast comet trail on winning slow-mo replays')
    ap.add_argument('--v9', action='store_true', help='Enable full v9 standard (--ball3d + --replay-trail)')
    ap.add_argument('--no-qa', action='store_true', help='Skip automated reel_qa gate (not allowed for owner-facing candidates)')
    ap.add_argument('--strict-qa', action='store_true', help='Exit non-zero if automated reel_qa gate finds any failure')
    args = ap.parse_args(argv)

    run_local_finish(
        work_dir=args.work,
        layouts=parse_layouts(args.layouts),
        music_file=args.music_file,
        bpm=args.bpm,
        drop=args.drop,
        bars=args.bars,
        section=args.section,
        crowd_dir=args.crowd_dir,
        endcard=args.endcard,
        clock_start=args.clock_start,
        scale=args.scale,
        make_share=args.make_share,
        tall_view=args.tall_view,
        tall_fill=args.tall_fill,
        run_ball4k=not args.no_ball4k,
        run_ball3d=bool(args.ball3d or args.v9),
        replay_trail=bool(args.replay_trail or args.v9),
        run_qa=not args.no_qa,
        strict_qa=args.strict_qa,
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
