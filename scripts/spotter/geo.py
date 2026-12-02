"""The court in the 4K picture of each film (camera behind the near back glass).

far_crop, near_crop: x, y, w, h of the two detector crops (pose_pass.py); far_y: the foot rows of the far half
(the far back glass at the low end, the net foot at the high end); near_y0: the net foot (near half below it).
zetn and match2: camera at about 2.4 m. match4: a new court, camera at about 1.9 m, so the far half is thinner
(190 px against 265 px) and lower in the picture; the far players' feet stand just over the net tape."""
import os

GEO = {
    'zetn': dict(far_crop=(1024, 330, 1792, 640), near_crop=(0, 760, 3840, 1400), far_y=(640, 905), near_y0=905),
    'match4': dict(far_crop=(960, 760, 1792, 560), near_crop=(0, 760, 3840, 1400), far_y=(1040, 1230), near_y0=1230),
}
GEO['match2'] = GEO['zetn']


def film_name(path):
    """The film of a path like .../<film>/film/video.mov or .../pose-<film>.npz (SPOT_FILM wins)."""
    if os.environ.get('SPOT_FILM'): return os.environ['SPOT_FILM']
    parts = os.path.abspath(os.path.expanduser(path)).split(os.sep)
    for p in reversed(parts):
        for f in GEO:
            if p == f or p.startswith(f'pose-{f}.') or p.startswith(f'win-{f}.'): return f
    return 'zetn'


def get(film): return GEO.get(film, GEO['zetn'])
