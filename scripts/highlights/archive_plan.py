"""Safe offload planner from Modal's 1 TiB volume (`kicksmash-matches`) to the owner's 20 TB Google Ultra Drive.

Modal's free volume ceiling is 1 TiB (85% warn threshold in `docs/OPERATING.md`). Each raw 4K match
film is ~44 GB (~20 films fill 1 TiB). Moving completed raw films and old test folders to the owner's
20 TB Google Drive keeps Modal safely under 65% while preserving raw 4K footage forever (~450 matches).

Safety rules enforced in code:
  - NEVER selects active `uploads/` younger than `MIN_UPLOAD_KEEP_DAYS` (7 days, matching `serve.py`).
  - NEVER selects live `reels/` younger than `MIN_REEL_KEEP_DAYS` (30 days). Since 19 December 2026 `serve.py` keeps
    every reel with no end date and the match page plays it, so a reel this plan selects is still live: copy it only.
  - NEVER selects `assets/` or `courts/` (shared models, fonts, tracks, and court calibrations).
  - Emits verify-before-delete `rclone copy` + `rclone check` commands (never destructive `move`).

Pure Python, standard library only.
"""

MODAL_CEILING_BYTES = 1 << 40          # 1 TiB
WARN_FILL_PCT = 85.0
DEFAULT_TARGET_FILL_PCT = 65.0
MIN_UPLOAD_KEEP_DAYS = 7.0
MIN_REEL_KEEP_DAYS = 30.0
PROTECTED_CATEGORIES = ('assets', 'courts')


def is_safe_to_offload(entry):
    """Return `(ok, reason)` indicating whether a Modal volume entry may be archived to Google Drive. Pure."""
    cat = str(entry.get('category') or '').lower()
    age = float(entry.get('age_days') or 0.0)
    size_b = int(entry.get('bytes') or 0)

    if size_b <= 0:
        return False, 'empty'
    if cat in PROTECTED_CATEGORIES:
        return False, 'protected_shared_asset'
    if cat == 'uploads' and age < MIN_UPLOAD_KEEP_DAYS:
        return False, 'active_upload_within_7d'
    if cat == 'reels' and age < MIN_REEL_KEEP_DAYS:
        return False, 'active_reel_within_30d'
    return True, 'eligible'


def build_archive_plan(entries, ceiling_bytes=MODAL_CEILING_BYTES, target_fill_pct=DEFAULT_TARGET_FILL_PCT, remote_root='gdrive:kicksmash-archive'):
    """Select oldest safe Modal folders to archive to 20 TB Google Ultra Drive until Modal sits below `target_fill_pct`. Pure."""
    ceiling = max(1, int(ceiling_bytes))
    target_bytes = int(ceiling * (float(target_fill_pct) / 100.0))

    total_bytes = sum(int(e.get('bytes') or 0) for e in (entries or []))
    by_cat = {}
    eligible = []
    skipped = []

    for e in (entries or []):
        cat = str(e.get('category') or 'other')
        b = int(e.get('bytes') or 0)
        by_cat[cat] = by_cat.get(cat, 0) + b
        ok, why = is_safe_to_offload(e)
        if ok:
            eligible.append(e)
        else:
            skipped.append({'rel_path': e.get('rel_path'), 'category': cat, 'why': why})

    # Prioritize oldest and largest completed folders first.
    eligible.sort(key=lambda e: (-float(e.get('age_days') or 0.0), -int(e.get('bytes') or 0)))

    needed = max(0, total_bytes - target_bytes)
    chosen = []
    freed = 0
    for e in eligible:
        if needed > 0 and freed >= needed:
            break
        b = int(e.get('bytes') or 0)
        rel = str(e.get('rel_path') or '').lstrip('/')
        dst = f'{remote_root.rstrip("/")}/{rel}'
        chosen.append({
            'rel_path': rel,
            'category': e.get('category'),
            'gib': round(b / (1 << 30), 2),
            'age_days': float(e.get('age_days') or 0.0),
            'remote_dest': dst,
            'copy_cmd': f'rclone copy --transfers 4 --checksum "/vol/{rel}" "{dst}"',
            'verify_cmd': f'rclone check --one-way "/vol/{rel}" "{dst}"',
        })
        freed += b
        # When already under target_fill_pct, still list up to 5 oldest archive candidates for proactive backup.
        if needed == 0 and len(chosen) >= 5:
            break

    fill_pct = round((total_bytes / ceiling) * 100.0, 1)
    after_pct = round((max(0, total_bytes - freed) / ceiling) * 100.0, 1)

    return {
        'volume_summary': {
            'total_gib': round(total_bytes / (1 << 30), 2),
            'ceiling_gib': round(ceiling / (1 << 30), 2),
            'fill_pct': fill_pct,
            'over_warn_85pct': fill_pct >= WARN_FILL_PCT,
            'needs_offload': total_bytes > target_bytes,
        },
        'by_category': {k: round(v / (1 << 30), 2) for k, v in sorted(by_cat.items())},
        'offload_gib': round(freed / (1 << 30), 2),
        'projected_after_pct': after_pct,
        'candidates': chosen,
        'protected_skipped': len(skipped),
    }
