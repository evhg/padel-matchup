"""Whole-film 4K portrait selector (`$0` API): find sharp, upright, close-up 4K faces across the full match film.

Why this exists (Step AH32a):
  `portrait.py` searches ONLY the short action clips (`~2 min` of rally video), where players are often bent over,
  looking down, or far from the camera (giving soft upscaled faces and `0.005` pose scores).
  In an 85-minute 4K match film, every player walks past the near camera upright and looking ahead during
  changeovers and breaks (`120-240 px` wide razor-sharp 4K faces!).

How it works (`$0` API, ~20 s locally on Mac):
  1. `select_portrait_moments(ident)` scans the full-match `ident.json` sightings (pure stdlib) for each player's
     top `per_player` largest, upright, uncropped near-camera moments spaced `>= min_gap_s` apart.
  2. `extract_wholefilm_portraits(...)` reads each candidate 4K frame directly from the original `.MOV`/`.mp4`
     (HDR tone-mapped via `film_clips.TONE` when needed), runs YuNet + SFace + geometry/sharpness/skin checks,
     maps each candidate to the reel's `who.py` track IDs (`0..3`) via SFace cosine similarity (or `id_map`),
     and merges with any existing clip-only `faces.json` so every player gets the highest-scoring sharp 4K portrait.

Pure stdlib at import time; heavy tools (`ffmpeg`, `cv2`, `numpy`) are loaded lazily inside CLI execution.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def select_portrait_moments(
    ident,
    per_player=18,
    min_gap_s=12.0,
    min_h=220.0,
    min_aspect=1.45,
    width=1920.0,
    height=1080.0,
):
    """Select the top `per_player` largest, upright, uncropped near-camera moments per track from whole-film `ident.json`. Pure."""
    by_id = {}
    for s in (ident or {}).get('sightings') or []:
        pid = s.get('id')
        t = s.get('t')
        box = s.get('box')
        if pid is None or int(pid) < 0 or t is None or not box or len(box) < 4:
            continue
        x0, y0, x1, y1 = [float(v) for v in box[:4]]
        bw = x1 - x0
        bh = y1 - y0
        if bw <= 10.0 or bh < float(min_h):
            continue
        if (bh / bw) < float(min_aspect):
            continue
        # Keep head uncropped at top and player well inside left/right frame margins.
        if y0 < 25.0 or x0 < 70.0 or x1 > float(width) - 70.0:
            continue
        # Prefer close-up near-camera height, lightly favoring centered horizontal position.
        cx = 0.5 * (x0 + x1)
        center_bonus = 1.0 - 0.15 * abs(cx - 0.5 * float(width)) / max(1.0, 0.5 * float(width))
        score = bh * center_bonus
        by_id.setdefault(int(pid), []).append((score, float(t), [x0, y0, x1, y1]))

    chosen = {}
    for pid, cands in by_id.items():
        cands.sort(key=lambda x: -x[0])
        picked = []
        for score, t, box in cands:
            if len(picked) >= int(per_player):
                break
            if any(abs(t - prev['t']) < float(min_gap_s) for prev in picked):
                continue
            picked.append({'t': round(t, 2), 'box': [round(v, 1) for v in box], 'h': round(box[3] - box[1], 1), 'rank_score': round(score, 1)})
        picked.sort(key=lambda x: x['t'])
        chosen[str(pid)] = picked
    return chosen


def merge_portrait_faces(clip_faces, film_faces, min_gain=1.0):
    """Merge whole-film 4K portrait candidates into `clip_faces`, keeping the highest-scoring portrait first per player. Pure."""
    out = {}
    all_keys = sorted(set((clip_faces or {}).keys()) | set((film_faces or {}).keys()), key=lambda k: int(k) if str(k).isdigit() else str(k))
    for k in all_keys:
        c_list = list((clip_faces or {}).get(k) or [])
        f_list = list((film_faces or {}).get(k) or [])
        if not c_list:
            out[k] = f_list
            continue
        if not f_list:
            out[k] = c_list
            continue
        best_c = float(c_list[0].get('score') or 0.0)
        best_f = float(f_list[0].get('score') or 0.0)
        if best_f >= best_c * float(min_gain):
            out[k] = f_list + c_list
        else:
            out[k] = c_list + f_list
    return out


def _extract_4k_frame(video, t_s, out_jpg, trc=''):
    import film_clips
    tone = film_clips.TONE.get(trc, 'format=yuv420p')
    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin', '-y',
        '-ss', f'{max(0.0, float(t_s)):.3f}', '-i', video,
        '-frames:v', '1', '-vf', tone, '-q:v', '2', out_jpg,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0 and os.path.isfile(out_jpg)


def _score_4k_face(img, box_1080, det, rec, ref_embs=None):
    import cv2
    import numpy as np
    import portrait as P
    import portrait_checks as pc

    H, W = img.shape[:2]
    sx, sy = W / 1920.0, H / 1080.0
    x0, y0, x1, y1 = box_1080
    # Crop generous upper-body region around the 1080p player box in 4K coordinates.
    cx0 = max(0, int((x0 - 60) * sx))
    cy0 = max(0, int((y0 - 40) * sy))
    cx1 = min(W, int((x1 + 60) * sx))
    cy1 = min(H, int((y0 + 0.55 * (y1 - y0) + 40) * sy))
    crop = img[cy0:cy1, cx0:cx1]
    if crop.size == 0 or crop.shape[0] < 80 or crop.shape[1] < 80:
        return None
    det.setInputSize((crop.shape[1], crop.shape[0]))
    found = det.detect(crop)[1]
    if found is None or len(found) == 0:
        return None
    # Pick largest detected face inside the player's upper-body crop.
    f = max(found, key=lambda r: float(r[2]) * float(r[3])).copy()
    fw, fh = float(f[2]), float(f[3])
    if fw < 75.0 or fh < 75.0:
        return None

    # Translate YuNet row back to full 4K frame coordinates.
    f_full = f.copy()
    for idx in (0, 4, 6, 8, 10, 12):
        f_full[idx] += cx0
    for idx in (1, 5, 7, 9, 11, 13):
        f_full[idx] += cy0

    yaw, roll, pitch = P.geometry(f_full)[:3]
    # Require upright frontal / gentle three-quarter face (no looking down at ball or harsh profile!).
    s_yaw = P.bell(yaw, 0.22, 0.28)
    s_roll = P.bell(roll, 10.0, 14.0)
    s_pitch = P.bell(pitch - 0.54, 0.10, 0.12)
    # Size score favors crisp 120-220 px 4K faces (never upscaled tiny 60 px faces).
    s_size = min(1.0, (fw / 140.0) ** 1.6)
    fx, fy = int(max(0, f_full[0])), int(max(0, f_full[1]))
    fx2, fy2 = int(min(W, f_full[0] + fw)), int(min(H, f_full[1] + fh))
    face_bgr = img[fy:fy2, fx:fx2]
    if face_bgr.size == 0:
        return None
    gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
    sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    s_sharp = min(1.0, sharp / 180.0)
    skin_share = pc.skin_share(face_bgr) if hasattr(pc, 'skin_share') else 0.7
    s_skin = min(1.0, max(0.1, float(skin_share) / 0.45))
    eyes_open = float(abs(f_full[4] - f_full[6]) / max(1.0, fw))

    emb = None
    best_pid = None
    best_sim = 0.0
    try:
        aligned = rec.alignCrop(img, f_full)
        emb = rec.feature(aligned).reshape(-1)
        emb = emb / (float(np.linalg.norm(emb)) + 1e-8)
        if ref_embs:
            for rk, rvec in ref_embs.items():
                sim = float(np.dot(emb, rvec))
                if sim > best_sim:
                    best_sim = sim
                    best_pid = str(rk)
    except Exception:
        pass

    score = s_size * s_sharp * s_yaw * s_roll * s_pitch * s_skin
    return {
        'score': round(float(score), 4),
        'face': [round(float(f_full[0]), 1), round(float(f_full[1]), 1), round(fw, 1), round(fh, 1)],
        'sharp': round(sharp, 1),
        'eyes': round(eyes_open, 3),
        'yaw': round(yaw, 3),
        'pitch': round(pitch, 3),
        'matched_pid': best_pid,
        'sim': round(best_sim, 3),
    }


def _reference_embeddings(clip_faces, faces_dir, det, rec):
    """Build per-player SFace reference embeddings from existing clip-only `faces.json` entries (so whole-film faces map to exact `who.py` IDs)."""
    import cv2
    import numpy as np

    refs = {}
    for k, entries in (clip_faces or {}).items():
        vecs = []
        for o in (entries or [])[:4]:
            hi = o.get('hi') or {}
            fp = os.path.join(faces_dir, hi['file']) if hi.get('file') else None
            if not fp or not os.path.isfile(fp):
                continue
            im = cv2.imread(fp)
            if im is None:
                continue
            x, y, w, h = [float(v) for v in hi['face']]
            x0, y0 = max(0, int(x - w)), max(0, int(y - h))
            x1, y1 = min(im.shape[1], int(x + 2 * w)), min(im.shape[0], int(y + 2 * h))
            cr = im[y0:y1, x0:x1]
            if cr.size == 0:
                continue
            det.setInputSize((cr.shape[1], cr.shape[0]))
            found = det.detect(cr)[1]
            if found is None or len(found) == 0:
                continue
            f = max(found, key=lambda r: float(r[2]) * float(r[3])).copy()
            for idx in (0, 4, 6, 8, 10, 12):
                f[idx] += x0
            for idx in (1, 5, 7, 9, 11, 13):
                f[idx] += y0
            try:
                v = rec.feature(rec.alignCrop(im, f)).reshape(-1)
                v = v / (float(np.linalg.norm(v)) + 1e-8)
                vecs.append(v)
            except Exception:
                pass
        if vecs:
            m = np.mean(vecs, axis=0)
            refs[str(k)] = m / (float(np.linalg.norm(m)) + 1e-8)
    return refs


def main(argv=None):
    ap = argparse.ArgumentParser(description='Extract sharp upright 4K portraits from the full match film ($0 API).')
    ap.add_argument('--film', required=True, help='Path to original 4K film (.MOV/.mp4)')
    ap.add_argument('--ident', required=True, help='Path to whole-film ident.json')
    ap.add_argument('--faces', required=True, help='Path to existing clip faces.json (updated in place or written to --out)')
    ap.add_argument('--out', default=None, help='Output faces.json path (defaults to --faces)')
    ap.add_argument('--per-player', type=int, default=40, help='Candidate close-up moments per player (default: 40)')
    ap.add_argument('--min-sim', type=float, default=0.40, help='Minimum SFace cosine similarity to match clip track id (default: 0.40)')
    args = ap.parse_args(argv)

    import cv2
    import film_clips
    import portrait as P

    out_path = args.out or args.faces
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    clip_faces = json.load(open(args.faces)) if os.path.isfile(args.faces) else {}
    ident = json.load(open(args.ident))
    info = film_clips.probe(args.film)
    moments = select_portrait_moments(ident, per_player=args.per_player)

    det, rec = P.models()
    refs = _reference_embeddings(clip_faces, os.path.dirname(os.path.abspath(args.faces)), det, rec)
    film_faces = {}
    tmp_jpg = os.path.join(out_dir, '_wf_probe.jpg')

    for src_pid, mlist in moments.items():
        for mi, m in enumerate(mlist):
            if not _extract_4k_frame(args.film, m['t'], tmp_jpg, trc=info.get('trc', '')):
                continue
            im = cv2.imread(tmp_jpg)
            if im is None:
                continue
            res = _score_4k_face(im, m['box'], det, rec, ref_embs=refs if refs else None)
            if not res:
                continue
            if refs:
                if not res['matched_pid'] or res['sim'] < float(args.min_sim):
                    continue
                target_pid = res['matched_pid']
            else:
                target_pid = str(src_pid)
            prev = film_faces.get(target_pid)
            if prev is None or res['score'] > prev['score']:
                hi_name = f'hi-wf-{target_pid}.jpg'
                hi_path = os.path.join(out_dir, hi_name)
                os.replace(tmp_jpg, hi_path)
                film_faces[target_pid] = {
                    'f': hi_name,
                    't': m['t'],
                    'face': res['face'],
                    'sharp': res['sharp'],
                    'eyes': res['eyes'],
                    'score': res['score'],
                    'sim': res['sim'],
                    'source': 'whole_film_4k',
                    'hi': {'file': hi_name, 'face': res['face'], 't': m['t']},
                }
    if os.path.isfile(tmp_jpg):
        os.remove(tmp_jpg)

    wrapped = {k: [v] for k, v in film_faces.items()}
    merged = merge_portrait_faces(clip_faces, wrapped, min_gain=1.0)
    with open(out_path, 'w', encoding='utf-8') as fh:
        json.dump(merged, fh, indent=1)
    for k, lst in merged.items():
        top = lst[0] if lst else {}
        fw = (top.get('hi') or {}).get('face', [0, 0, 0, 0])[2]
        print(f"portrait_film p{k}: score={top.get('score')} face_w={fw:.0f}px source={top.get('source', 'clips')} t={top.get('t')}", flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
