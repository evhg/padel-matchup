"""The fast reel, with no person: a player's clips in, a reel of the eighth reel's kind out, on the match page.

deploy: modal deploy fastreel.py           (the reel host `serve.py` starts it; see "Start" below)
test:   modal run --detach fastreel.py --request req.json --dry      (goes on when this computer sleeps; writes under the request's "out" folder,
        prints each progress line instead of posting it, and posts nothing to Kicksmash)

Start. `assemble` in serve.py joins a player's upload and tells Kicksmash (POST /api/reel/upload). When Kicksmash's
answer carries "fastReel" (the start request below), `assemble` starts `make` with it. The start request:

  {"upload": "<upload token>",                       the clips are uploads/<token>/video.<ext> (or "video": a path on the store)
   "matches": [{"code": "AB12", "title_a": "Ana & Bo", "title_b": "Cy & Di", "score": "6-3 6-2",
                "players": [{"id": "<player id>", "name": "Ana", "team": 1, "sex": "m"}, ... four]}, ...],
                (team: 1 and 2, 0 and 1, or "a" and "b"; `teams_from_zero` makes them 0 and 1, the engine's count)
   "music": "bounce"?,                                 the track when the player wrote no choices.json
   "place": "<camera place>"?, "court": {court.json}?, "grade": "glass"?,     the court lines: court_of
   "venue": "<its name>"?, "date": "2026-12-19T17:00"?,  the words of the opening: where, and when at the venue (no venue: the date alone)
   "whole": true?,                                     the upload is the whole film (the "Full reel"), not a phone's cut
   "ask_names": true?,                                 stop and ask the players when a name is not sure (see "Names")
   "plan": "points"?,                                  a whole film: the rallies come from the point finder (see "Plan")
   "warm_up": [[0, 280.0], ...]?,                      with "plan": "points": the parts of the film (seconds) with no point of a match; no rally of the reel
                                                       has its serve in one (`warm_up_of`)
   "read_serves": true?,                               ask the paid reader where each clip's serve is (`read_serve`). Off: no paid call, no key, and no clip start moves
   "strict": true?,                                    stop at the first way out that gives the player another reel (see "Ways out")
   "need_names": true?,                                with "strict": stop also when fewer than four names are sure
   "score_count": true?}                               a whole film: the box may show the games of match/score-count.json (honest.counted), also with no typed score;
                                                       "score_dir" can bring that file. The rows have the names of the teams; when the job is not sure which
                                                       team a row is, or no font can draw a name, there is no box, and reel.json says why ("score": "no_box").
                                                       A fast reel knows nobody: no box
   "score_chain": {"form": "plain", "transport": "anthropic" | "runner", "max_dollars": 8}?,   a whole film with "plan": "points": a private module makes that count beside
                                                       the job (score_door.py; README, "The running score from a private module"). Off without the key

  A whole film (27 November 2026): the same reel, with no person. The step "clips" reads the film's sound only (no
  picture is decoded: `film_sound`, film_plan.js "longest": the longest rallies after the warm-up), then decodes each stretch from
  the camera file on its own machine (`film_stretch`, `film_join`: film_clips.py, the work of fullclips.py). The steps
  after it are the fast reel's. The score box, the winner of each point and the numbers go in only when the engine is
  sure (honest.py); when they stay out, reel.json says why ("score": {"shown": false, "why": "<code>"}) and the post of
  the finished reel carries "noScore": "<code>". Every reel, fast and whole, also says what it could not do, as codes
  (missing.py): reel.json and the post of the finished reel carry "missing": ["<code>", ...], and the match page shows
  each code as a row of "What this reel could not do": the thing, the reason and a tip for the next film.

  Plan (24 December 2026). With "plan": "points" the rallies of a whole film come from point_finder.py, which reads the
  picture and the sound, not from the sound alone. It needs the exact court, so the step "clips" waits for that. The reel
  gets the 8 best rallies (POINT_CLIPS) in the order of the film. No exact court, a "strange" film, no sure rally, or an
  error of the finder: the job uses the sound plan as before, and "plan" in its result and in reel.json says why. Without
  the switch nothing changes: the point finder is not accepted for production yet.
  "warm_up" (29 December 2026). The finder's own rule for the warm-up reads the serves, and on some films it sees no warm-up
  where there is one. The request can say it: a rally whose serve is in one of these parts is left out before the best are
  chosen, so the reel still gets its 8. The plan keeps the parts ("warm_up") and the serves left out ("in_warm_up"). A work
  folder that has its clips from a run with another warm-up keeps them (as it keeps clips of another plan), and "plan" says so.
  The ball (29 December 2026). A rally with a high lob is found as two points. The finder looks at the ball in every pause that a lob can have made in a long rally, side by side,
  the one that looks most like a lob first, and in BALL_PAUSES at most (point_finder.py --ball). "plan" in reel.json says how many: "ball": {"limit", "asked", "joined", "over_limit"}. The finder writes its points
  before it looks at the ball, and again after each pause. When its time is over, the job takes the last ones: "ball" is then {"limit", "joined", "stopped": "<why>"}, and "fallbacks" has it too.
  The times (30 December 2026). The finder's start can be the serve before the one that counts, or no serve, and its end can be seconds beside the dead ball. For TIMES_RALLIES rallies, the best of the reel first, the ball
  says both (point_finder.py --times), and the reel takes the rallies by the length that is proved. "plan" has "times": {"limit", "asked", "sure": both ends, "over_limit"}. A stop works as for the ball.

  Ways out (26 December 2026). When a step fails, the job often goes on with something poorer. Each time it does, reel.json
  and the job's answer say it in "fallbacks": [{"step", "used", "why"}], and the last lines of the log print the list ([]:
  nothing failed). With "strict": true the job stops at the first one of STRICT_STEPS: the court, the point finder, the
  portraits, the opening, a part from the 1080p copy ("4K source"); with "need_names": true also when a name is not sure ("players"). The error names the step and the reason. The others are in the list only.

  An upload may hold more than one match of the same four players (24 November 2026: two matches, other pairs). The
  job finds the match of each clip from its near pair. "sex" is optional: with it the man/woman split is evidence.

  The player's choices: uploads/<token>/choices.json (serve.py cleans it), read at the start and again before the
  music, because the player can change the track while the reel is made:
  {"teams": [nameA | null, nameB | null], "crowd": bool, "numbers": bool, "music": "bounce" | "dnb" | "bigscreen" |
   "sunrise" | "none", "at": seconds}. teams: the titles of the upload's own match (the first one), null for the
  first names of the pair. crowd: the cheers; they stay off for now, also with true (CHEERS_TIMING_PROVEN). numbers false: no card of numbers (the fast reel has none yet).
  music: assets/kicksmash-music-<name>.mp3 or .m4a (.mp3 takes precedence; a paid kicksmash-music-bounce.mp3 overrides
  warm-bounce.m4a), "none": the match sound only. No file: the numbers on, and "bounce".

  A player's watch: uploads/<token>/hr.json, {"player": "Ana", "zone": "Asia/Bangkok", "rows": [{"t": "10:24", "bpm": 171}]},
  one value a minute (read from a screenshot of the watch's graph). With the clip times of meta.json ("times": the place
  of each clip in the film and when the film began) it is the heart-rate box of the reel (fast_points.py, meter_of).

Steps, and what Kicksmash hears after each (POST {KICKSMASH_URL}/api/reel/report, Bearer <the request's "report">):
  clips    the joins and the flash-backs of the phone's cut found, a clean 4K file and a 1080p working copy (a whole film:
           its sound read, a first report at 6%, then the stretches decoded from the camera file)
           Then the court lines (court_of): for a whole film the exact court (court_exact, started beside this step), else
           the coarse court of the finder; match/court-source.json says which and why
  players  people in 3 frames a second, who is who (who.py). Not sure: the names stay out of the reel (see "Names")
  follow   the players through each clip (track.py, one machine for each clip); beside it the ball of each clip (ball.py,
           balllink.py, one machine for each clip) and the openings
  replays  the plan (fast_points.py, reel_points.py) and every part drawn (render.py, one machine for each part)
  opening  the openings are there: portrait.py and portrait_search.py once (the best picture of each player in the whole
           film, cut out), then one machine for each match and layout: fight_card.py when the players are known, else
           fight_open.py; opening_shots.py puts three hard hits of the clips before it ("look": false: versus.py)
  music    the parts joined, the crowd (cheers.py), the level, the track (music.py)
  finish   1080p wide.mp4 and tall.mp4, share.mp4 (the public version: the tall layout without the end card, the match
           sound only; share.py), versus.jpg (1200x630), poster.jpg (720 wide, tall) and reel.json (its matches, and
           "share": true when share.mp4 is there; not served), under reels/<new token>/; then
           POST {code, host, token, missing: [codes]} for each match of the upload (missing.py), and "noScore": "<code>"
           for a whole film's reel with no score (honest.py)
  Each progress POST is {code, progress: {pct, minutesLeft, step}}; while the job waits for names ("ask_names") it adds
  "waiting": "names" to progress. A step that fails posts {code, failed: "<the error>"} for each match.

Names. The job never waits for a person (24 December 2026). A name that who.py is not sure of is left out of the reel (no
name is better than a wrong name), and the match page says so (missing.py, "far_names_unsure"). README, "A reel with no
sure names", has the list of what is left out and what stays. With "ask_names": true in the request the job stops at
"players" and waits for the answer, as before that day.
In both cases, when who.py is not sure of a name, it writes names.json and one face picture for each track to
reels/<upload token>/ (the token the app already keeps for this upload; the reel host serves /r/<token>/names.json and
/r/<token>/face-<n>.jpg). A player answers through the reel host, `POST /u/<upload token>/names` with a ticket of that
upload (serve.py), and that starts `resume`, which goes on from the step "players".

names.json: {"v": 1, "state": "names", "upload": "<token>", "players": [{"id", "name"}],
             "tracks": [{"track": 0, "face": "face-0.jpg", "guess": "<player id>", "confidence": 0.55, "ask": true}],
             "answer": {"method": "POST", "path": "/u/<token>/names", "body": {"names": {"<track>": "<player id>"}}}}

Secrets: none. `settings` (from_dict, as serve.py) holds KICKSMASH_URL and REELS_HOST. The posts carry the start
request's "report": a key Kicksmash signs for the codes of this upload alone, for three days (`signReelReport` in
src/lib/domain/matchReel.ts). It can report progress and the finished reel of those matches, and nothing else, so no
operator secret of Kicksmash lives on Modal.

Machines: processors only (no step was faster for a graphics card, measured 24 November 2026). Each function has its
own processors, memory and time limit; see the decorators.
"""
import modal, os, collections, json, re, time, math, subprocess, secrets as pysecrets

HERE = os.path.dirname(os.path.abspath(__file__)); HL = os.path.dirname(HERE)
SETTINGS = {'KICKSMASH_URL': os.environ.get('KICKSMASH_URL', 'https://kicksma.sh'),
            'REELS_HOST': os.environ.get('REELS_HOST', 'https://evhg--kicksmash-reels-web.us-east.modal.run')}
APP = os.environ.get('FASTREEL_APP', 'kicksmash-fastreel')
app = modal.App(APP)
vol = modal.Volume.from_name('kicksmash-matches')
# Always two secrets, so a machine of the job sees the same list as the side that started it (Modal matches them by
# place): the operator's, or an empty one for a dry run.
SECRETS = [modal.Secret.from_dict(SETTINGS)]

# The ffmpeg of every machine of this job: a static build of 9.1, the version of the Mac on which the job was made and its answers were checked. The one of Ubuntu 24.04 (6.1.1) makes other pictures from
# the same film: up to 60 of 255 levels in the colours of an HDR film and up to 250 in the small pictures in which the court and the people are found, without an error. This build is within 1 level of the Mac.
# These three values are the only place that names it: the images, the rehearsal (modal/rehearse.sh) and the check at the start of a job (`pinned_ffmpeg`) read them here. To move to a newer one: change the
# three (the version is the third word of "ffmpeg -version"), run the rehearsal on Ubuntu, and compare a reel with the one before. Take a build of a month's last day: those are kept for about two years.
FFMPEG_VERSION = 'n9.1-70-g8012bd6348-20261231'
FFMPEG_URL = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-12-31-12-43/ffmpeg-n9.1-70-g8012bd6348-linux64-gpl-9.1.tar.xz'
FFMPEG_SHA256 = 'ccf33a202987e869a76ae369baf12e5d98d4f585086f460f8980ce51e51e9943'
# What an image needs for it. The package ffmpeg stays for what comes with it: the settings of fontconfig (serve_reader.py draws letters and names no font file) and system libraries that the packages of
# Python may look for. Its own programs are replaced by links to the pinned ones, so that no path leads to them, whatever name or folder a program asks for.
FFMPEG_APT = ['ffmpeg', 'curl', 'ca-certificates', 'xz-utils']
# One command of sh, which stops at the first thing that is not right: another file than the one with this sum, or programs that say another version, give no image. FFMPEG_CHECK asks each of the four
# paths that lead to a program, by its full name: the PATH shows one of them only. An image with a later layer of apt (`score_image`) runs it once more behind that layer: a package that brought another ffmpeg gives no image.
FFMPEG_CHECK = f'for p in /usr/local/bin/ffmpeg /usr/local/bin/ffprobe /usr/bin/ffmpeg /usr/bin/ffprobe; do test "$("$p" -version | head -n 1 | cut -d " " -f 3)" = "{FFMPEG_VERSION}" || exit 1; done'
FFMPEG_SETUP = (f'set -e; d="$(mktemp -d)"; trap \'rm -rf "$d"\' EXIT; curl -sSfL --retry 5 -o "$d/ffmpeg.tar.xz" "{FFMPEG_URL}"; echo "{FFMPEG_SHA256}  $d/ffmpeg.tar.xz" | sha256sum -c -; '
                f'tar -xJf "$d/ffmpeg.tar.xz" -C "$d" --strip-components=1 {FFMPEG_URL.split("/")[-1][:-len(".tar.xz")]}/bin/ffmpeg {FFMPEG_URL.split("/")[-1][:-len(".tar.xz")]}/bin/ffprobe; '
                'for p in ffmpeg ffprobe; do install -m 755 "$d/bin/$p" /usr/local/bin/$p; ln -sf /usr/local/bin/$p /usr/bin/$p; done; ' + FFMPEG_CHECK)

# The Python (3.12) and the packages of the Mac that makes the reels every day (26 December 2026); each one has a ready wheel for x86-64 Linux. The second line: what they
# bring that computes a picture or a voice. rtmlib asks for both OpenCV packages, and both write the folder cv2: the last one wins. On the Mac that is the contrib one, so `base` lays it once more, last.
PY = ['numpy==2.3.5', 'onnxruntime==1.32.0', 'scikit-learn==1.9.1', 'rtmlib==0.0.16', 'scipy==1.18.1', 'pillow==13.0.0', 'tqdm==4.70.1', 'soundfile==0.14.0', 'rembg==2.0.87', 'kokoro-onnx==0.6.1', 'opencv-python==5.1.0.95', 'opencv-contrib-python==5.1.0.95',
      'scikit-image==0.26.0', 'pymatting==1.1.16', 'numba==0.68.1', 'llvmlite==0.50.0', 'phonemizer==3.6.0', 'espeakng-loader==0.2.4', 'joblib==1.6.0']
# the fonts of script_fonts.py for a name or a venue that the house font has no letters for; raqm and fribidi put Thai marks and Arabic in their places
base = modal.Image.from_registry('ubuntu:24.04', add_python='3.12').apt_install(*FFMPEG_APT, 'libgl1', 'libglib2.0-0', 'fonts-noto-core', 'fonts-noto-cjk', 'fonts-thai-tlwg', 'libraqm0', 'libfribidi0').run_commands(FFMPEG_SETUP).pip_install(*PY).pip_install('opencv-contrib-python==5.1.0.95', extra_options='--force-reinstall --no-deps')
image = base.add_local_dir(HL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js'])
# The serve reader (serve_reader.py): a model reads where each clip's serve is, through Roteo first (the Modal secret
# "roteo-secret") and Anthropic when Roteo gives no answer ("anthropic-secret"); only this function holds the keys.
# It starts only when the request says "read_serves": true. A deploy still looks the two secrets up by their names, so they must exist.
reader_image = (modal.Image.from_registry('ubuntu:24.04', add_python='3.12').apt_install(*FFMPEG_APT, 'fonts-dejavu-core').run_commands(FFMPEG_SETUP).pip_install('anthropic==2.14.0')
                .add_local_dir(HL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js']))
# The private score module (score_door.py). Its folder is on the computer that deploys, and the variable names it: then the three functions of the
# module (score_phase1, score_phase2, score_rest) have it at /root/score. No folder: `score_image` is `image`, and a request with "score_chain" hears that there is no module. The image has the same variable, so a machine of it reads these lines as the
# computer that deployed did (Modal matches what a function needs by place). python3, ps and the DejaVu letters: programs of the module look for them in the system.
# The two functions with a model have the secrets of both transports that pay (SCORE_KEY); a call of the module gets the keys of one (score_door.child_env). A deploy looks both secrets up by their names, so they must exist.
_module = os.environ.get('KICKSMASH_SCORE_PAYLOAD') or ''
score_image = image
if _module and os.path.isdir(_module):
    score_image = (base.apt_install('python3', 'procps', 'fonts-dejavu-core').run_commands(FFMPEG_CHECK).pip_install('anthropic==2.14.0').env({'KICKSMASH_SCORE_PAYLOAD': '/root/score'})
                   .add_local_dir(HL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js']).add_local_dir(_module, '/root/score', ignore=['**/__pycache__']))
# A whole film's sound: the Rally Finder's core in Node, the file the phone loads (public/lab/rf-core.js), and the
# engine's python files, which every machine of the job imports this file beside.
sound_image = (modal.Image.from_registry('ubuntu:24.04', add_python='3.12').apt_install(*FFMPEG_APT, 'nodejs').run_commands(FFMPEG_SETUP)
               .add_local_dir(HL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js'])
               .add_local_file(f'{HL}/film_plan.js', '/root/hl/film_plan.js')
               .add_local_file(f'{os.path.dirname(os.path.dirname(HL))}/public/lab/rf-core.js', '/root/hl/rf-core.js'))
# who.py's man/woman split: an open image-text model (CLIP, MIT licence), in the image so a run downloads nothing
who_image = (base.pip_install('torch==2.15.0', index_url='https://download.pytorch.org/whl/cpu').pip_install('transformers==5.27.1', 'tokenizers==0.23.3', 'safetensors==0.8.0', 'huggingface-hub==2.5.0')
             .run_commands("python -c \"from transformers import CLIPModel, CLIPProcessor as P; CLIPModel.from_pretrained('openai/clip-vit-base-patch32'); P.from_pretrained('openai/clip-vit-base-patch32')\"")
             # from here on nothing asks the model hub, as on the Mac (local_reel.model_env). The second command loads the model that way: a build that did not keep it stops here, not in a run
             .env({'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1'})
             .run_commands("python -c \"from transformers import CLIPModel, CLIPProcessor as P; CLIPModel.from_pretrained('openai/clip-vit-base-patch32'); P.from_pretrained('openai/clip-vit-base-patch32')\"")
             .add_local_dir(HL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js']))

ASSETS = '/vol/assets'
GALLERY = '/vol/gallery/faces.json'          # face templates of players (gallery.py); never in the repository
# The player's track (choices.json): assets/kicksmash-music-<name>.mp3 (from epidemic.py, preferred) or .m4a.
# "bounce" defaults to warm-bounce.m4a (36 s, 7.2 s, 100 bpm) unless a paid kicksmash-music-bounce.mp3 is fetched.
TRACKS = {'bounce': ('kicksmash-music-warm-bounce.m4a', {'DROP': '7.2', 'BPM': '100', 'BARS': '10'})}
# The cheers stay off, whatever the request or the player's choices say, until their timing is proven (the owner, 26 December 2026: "only on if you are certain the timing is
# appropriate"). Set this to True when the job can prove, for each rally of a reel, that the cheer falls on the end of that rally: the moment when the point is over is measured in the
# film, and a check of the finished reel compares the cheer with it. Today cheers.py starts from "dead_t" or the last hit of the plan, and nobody checks that.
CHEERS_TIMING_PROVEN = False
CHOICES = {'teams': [None, None], 'crowd': CHEERS_TIMING_PROVEN, 'numbers': True, 'music': 'bounce'}
# The seconds that the whole job may take (`make` waits for all other steps). 44 minutes when Modal is as fast as the Mac, about 105 when it is 2.5 times slower
# (a guess of 26 December 2026). A limit costs nothing: Modal bills the time that is used. `resume` waits for `make`, so it has more.
# The finder may also look at the ball (`film_points`): in BALL_PAUSES pauses at most, for which it gets BALL_WAIT seconds more, and so does the whole job.
BALL_PAUSES = 16      # a stop for a strange film, and no choice between rallies: the finder asks about every pause that is worth it, 12 at most on three films of 39 to 94 minutes (31 December 2026). Of a 4K film never more than 8 (rally_times.BIG_MOST): 6 at most on two of them
BALL_WAIT = 3600      # s: 8 pauses in 3840 x 2160 at 60 pictures a second, one at a time (rally_times.at_once), at 450 s each. One took 240 to 640 on a Mac that did other work too. When it needs longer it takes from TIMES_WAIT: the two are one wait
# Then the ball says when the longest rallies begin and end: TIMES_RALLIES of them at most, TIMES_PROCS at once, and TIMES_WAIT seconds more for it.
TIMES_RALLIES, TIMES_PROCS = 20, 4
TIMES_WAIT = 5400      # s: 20 rallies of a film of 94 minutes in 3840 x 2160, 4 at once, took 3420 on a Mac (30 December 2026). On a slower machine the times that are known by then stay
MAKE_LIMIT = 10800 + BALL_WAIT + TIMES_WAIT
# How long the step "clips" waits for `film_points`, after the exact court. Without the ball it needs 9 minutes for a film of 116 minutes on the Mac, so 23 on a
# machine that is 2.5 times slower. With both waits at their end the steps after the clips still have MAKE_LIMIT - EXACT_WAIT - POINTS_WAIT = 6000 s.
POINTS_WAIT = 2400 + BALL_WAIT + TIMES_WAIT
BALL_STOP = 120      # s before the end of that wait: the finder is stopped at the ball, and its answer with the joins and the times so far still comes in time
FINDER_GRACE = 30    # s that the finder gets to end its reads and to give the lock of the film back, before it is killed
STEPS = ['clips', 'players', 'follow', 'replays', 'opening', 'music', 'finish']
# The share of the work done when a step ends, and the minutes it took on the clips of 24 November 2026 (196 s)
DONE = {'clips': 18, 'players': 35, 'follow': 50, 'replays': 70, 'opening': 78, 'music': 90, 'finish': 100}
TONE = {'arib-std-b67': ("zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                         "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=contrast=1.13:brightness=-0.02:saturation=1.22"),
        'smpte2084': ("zscale=tin=smpte2084:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                      "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")}
C709 = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']


# ---------------------------------------------------------------- helpers (every machine)

def both(out, err):
    """What a program wrote on its two ways out, one after the other. The errors begin on a line of their own: a line of `ways_out.say` before them stays whole. Pure."""
    return out + ('\n' if out and err and not out.endswith('\n') else '') + err


def sh(cmd, env=None, check=True):
    """Run a command; on failure raise with the end of its output (never a secret: no command here holds one)."""
    a = time.time(); r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if check and r.returncode != 0: raise RuntimeError(f"{os.path.basename(cmd[0])} {os.path.basename(cmd[1]) if len(cmd) > 1 else ''} failed: {both(r.stdout, r.stderr)[-1500:]}")
    return round(time.time() - a, 1), both(r.stdout, r.stderr)


def on_cloud():
    """Is this a machine of Modal? By the variable that Modal itself sets in each of its containers, and that its own client asks (modal/config.py, `_is_remote`). Not by a folder: local_reel.py gives this
    file the folders of its own run, so on a Mac each of them is there."""
    return os.environ.get('MODAL_IS_REMOTE') == '1'


def pinned_ffmpeg():
    """On a machine of Modal: an error when ffmpeg or ffprobe is not the pinned one, and else a line in the log. Another version gives other colours and other rallies, and no error of its own. `make` asks it
    for its own image, and each function that runs on another image and starts one of the two asks it first. On a Mac (local_reel.py) the job takes the ffmpeg of the Mac, and nobody asks."""
    if not on_cloud(): return
    for p in ('ffmpeg', 'ffprobe'):
        try: r = subprocess.run([p, '-version'], capture_output=True, text=True); said, code, more = r.stdout.split('\n')[0], r.returncode, r.stderr.strip()
        except OSError as e: said, code, more = '', 'not started', str(e)
        if code != 0 or said.split()[:3] != [p, 'version', FFMPEG_VERSION]: raise RuntimeError(f'{p} of this machine is not {FFMPEG_VERSION} but says "{said[:100]}" (exit code {code}): the image was made without FFMPEG_SETUP' + (f'. {more[-200:]}' if more else ''))
    print(f'ffmpeg and ffprobe {FFMPEG_VERSION}', flush=True)


THREADS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')


def few_threads(n, hl='/root/hl'):
    """The first line of each step: onnxruntime, torch, OpenMP and OpenBLAS take `n` threads, the cores that the step asks for (`cpu`), and not all processors of
    the host. OpenCV takes one, as on the Mac: its own threads would come on top of the others, and a step already works on more pictures at once. Modal bills what is used above what is asked. The way is the one of the Mac (local_site/sitecustomize.py): the environment, which `home` and each program
    get from here, and the same file for this process. local_reel.py has set REEL_THREADS for each step already: then nothing happens. ffmpeg keeps its own number,
    but a call whose pictures are measured names a fixed one (measured.py)."""
    f = f'{hl}/local_site/sitecustomize.py'
    if os.environ.get('REEL_THREADS') or not os.path.exists(f): return
    os.environ.update({k: str(n) for k in ('REEL_THREADS', *THREADS)}, OPEN_JOBS=str(min(6, n)),
                      PYTHONPATH=os.pathsep.join(x for x in (os.path.dirname(f), os.environ.get('PYTHONPATH')) if x))
    import importlib.util; spec = importlib.util.spec_from_file_location('reel_threads', f); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def beside(env, many):
    """The environment of one of `many` programs that run at the same time: OpenMP, OpenBLAS and the others share the threads of the step. onnxruntime and torch do so already,
    by REEL_THREADS and PEOPLE_PROCS (sitecustomize.py). Without a number in `env` (nobody set few_threads) nothing changes. Pure."""
    return dict(env, **{k: str(max(1, int(env[k]) // max(1, many))) for k in THREADS if str(env.get(k, '')).isdigit()})


def home(W):
    """HL_HOME for the engine scripts: models/ and fonts/ from the store's assets, match/ and film.json in this job's work folder. The threads come from `few_threads`."""
    os.makedirs('/work', exist_ok=True); os.makedirs(f'{W}/match', exist_ok=True)
    links = [('models', f'{ASSETS}/models'), ('fonts', f'{ASSETS}/fonts'), ('match', f'{W}/match')]
    if os.path.exists(f'{W}/film.json'):
        links.append(('film.json', f'{W}/film.json'))
    for name, src in links:
        p = f'/work/{name}'
        if os.path.islink(p): os.remove(p)
        os.symlink(src, p)
    return dict(os.environ, HL_HOME='/work', PYTHONDONTWRITEBYTECODE='1', U2NET_HOME=f'{ASSETS}/models/u2net/birefnet-general-lite')


def probe(path):
    """As film_clips.probe: the upright size (a turned film has its sides changed), "turned" and "real"."""
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import film_clips
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate,avg_frame_rate,color_transfer,pix_fmt:stream_side_data=rotation', '-of', 'json', path], capture_output=True, text=True).stdout
    s = json.loads(out)['streams'][0]; n, d = s['r_frame_rate'].split('/'); w, h = s['width'], s['height']
    turn = [x['rotation'] for x in s.get('side_data_list') or [] if 'rotation' in x]
    if turn and round(float(turn[0])) % 180 == 90: w, h = h, w
    return {'w': w, 'h': h, 'rate': s['r_frame_rate'], 'fps': float(n) / float(d), 'real': film_clips.real_rate(s), 'trc': s.get('color_transfer', ''), 'turned': bool(turn), 'pix': s.get('pix_fmt', '')}


def duration(path):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip())


def film_length(path):
    """The seconds of film that have a picture: the sound of a film can be longer. An error when ffprobe cannot say it."""
    d = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=duration:format=duration', '-of', 'json', path], capture_output=True, text=True, check=True).stdout)
    return min(float(x['duration']) for x in (d['streams'][0], d['format']) if x.get('duration'))


# ----- the ways out: what the job used in the place of a step that failed. README, "Ways out"
STRICT_STEPS = ('court', 'point finder', 'portraits', 'opening', '4K source')
SAID = 'WAY OUT '       # how a line of ways_out.py begins


def strict_steps(req):
    """The steps at which "strict" stops. A name that is not sure is the normal case of a new player, so `players` is one of them only with "need_names": true."""
    return STRICT_STEPS + (('players',) if req.get('need_names') is True else ())


def is_strict(req): return req.get('strict') is True


def way_out(step, used, why): return {'step': step, 'used': used, 'why': ' '.join(str(why).split())[-600:]}


def stop_if_strict(req, rows):
    """With "strict": true the first of these ways out (`strict_steps`) stops the job, else nothing happens -> rows. The page gets the last 240 letters of an error (`Report.fail`),
    so the message is shorter than that; the log has the whole reason."""
    for r in rows if is_strict(req) else []:
        if r['step'] in strict_steps(req):
            print('strict:', json.dumps(r), flush=True); raise RuntimeError(f"strict: the step \"{r['step']}\" failed: {r['why'][:120]} (without strict: {r['used'][:60]})")
    return rows


def told(log):
    """The ways out that a program of the engine says in its log (ways_out.say), each one once. A line that nobody can read (cut off, or with other text in it) is a way out of its own,
    `log`, with the begin of the line: a report never stops a reel. Pure."""
    def row(l):
        try: d = json.loads(l[len(SAID):]); x = [d[k] for k in ('step', 'used', 'why')]
        except (ValueError, TypeError, KeyError, RecursionError): x = []
        return way_out(*x) if x and all(isinstance(v, str) for v in x) else way_out('log', 'a line of the log that nobody can read', l[:200])
    rows = [row(l) for l in log.splitlines() if l.startswith(SAID)]
    return [r for n, r in enumerate(rows) if r not in rows[:n]]


def ways_out_text(rows):
    """The last lines of the log. Pure."""
    return '\n'.join([f'ways out: {len(rows)}', *(f"- {r['step']}: {r['used']}. Why: {r['why']}" for r in rows)]) if rows else 'ways out: none, every step did its own work'


def court_ways_out(c):
    """c: match/court-source.json. A court of the request is what was asked for, and a phone's cut has no exact court."""
    c = c or {}; ex = c.get('exact') or {}; no = '; '.join(ex.get('why') or []) if ex.get('status') == 'failed' else ''
    if c.get('source') == 'place': return [way_out('court', 'the court of the place, from another film', '; '.join(x for x in (no, f"{c.get('reason')}: {c.get('detail')}") if x))]
    return [way_out('court', 'a court found in the pictures, not exact', no)] if c.get('source') == 'found' and no else []


def plan_ways_out(used):
    """used: the answer of `plan_used`. Rallies that the request itself names are no way out."""
    if not used or used['used'] in ('points', 'request', 'scored'): return []
    return [way_out('point finder', 'the rallies by the sound of the film alone', used.get('why'))]


def colour_ways_out(W, trc):
    """An HDR film whose colours nobody measured (reel_colour.py), or a clip of it whose own colours were refused: the drawing then has the house tone."""
    if trc not in TONE: return []
    if not os.path.exists(f'{W}/look.json'): return [way_out('colours', 'the house tone for all clips', 'reel_colour.py measured nothing: see the log of the clips')]
    try: rows = json.load(open(f'{W}/look.json'))['clips']
    except (OSError, ValueError, KeyError): return []      # the drawing says it for each part
    return [way_out('colours', 'the house tone for this clip', f"clip {n}: {r.get('why')}") for n, r in enumerate(rows) if r.get('grade') == 'house']


def clips_ways_out(plan, damaged):
    """plan: the plan of the clips; damaged: the clips where the film has holes ("damaged" of the clock). Pure."""
    b, t = plan.get('ball') or {}, plan.get('times') or {}; said = lambda b, what: ([b['stopped']] if b.get('stopped') else []) + ([f"{b['errors']} of {b.get('asked', b['errors'])} {what} could not be read"] if b.get('errors') else [])
    return [way_out('rallies', 'a reel without this rally of the point finder', x) for x in plan.get('bad_clips') or []] + [
        way_out('ball in the pauses', 'the points with the joins that are proved: a rally with a high lob can be in two', x) for x in said(b, 'pauses')] + [
        way_out('times of the rallies', 'the times of the pictures and the sound where the ball said nothing: a rally can begin at a serve that did not count', x) for x in said(t, 'rallies')] + [
        way_out('colour of the ball', 'the colour that another rally shows, where one does: the ball can be seen less often', f"in {n} of {t.get('asked', n)} rallies it could not be read") for n in [t.get('no_colour')] if n] + [
        way_out('film', 'still pictures or silence where the film is broken', f'clip {n}: {json.dumps(x)}') for n, x in damaged.items()]


def choices_ways_out(P, req):
    """The choices of the player that nobody could read (choices_of). A run without an upload has no page where a player chooses."""
    if not os.path.exists(P['choices']): return [way_out('choices', 'the choices of the request, or the default ones', 'no choices.json beside the upload')] if req.get('upload') else []
    try: doc = json.load(open(P['choices'])); why = '' if isinstance(doc, dict) else 'it is no list of choices'
    except (OSError, ValueError) as e: why = type(e).__name__
    return [way_out('choices', 'the choices of the request, or the default ones', f'choices.json cannot be read: {why}')] if why else []


def track_ways_out(music):
    """A track that the store does not have: `track_of` then gives the default one."""
    if music in ('none', 'bounce') or track_of(music)[0] != TRACKS['bounce'][0] or music == TRACKS['bounce'][0][len('kicksmash-music-'):-4]: return []
    return [way_out('music', 'the default track', f'the store has no track "{music}"')]


def look_ways_out(look):
    """look: the answer of `look_of`. The light decides whether the best rally goes last; without its numbers nobody moves it."""
    rows = [r for r in (look or {}).get('best_rally_last') or [] if r.get('how') == 'auto']
    return [way_out('best rally last', 'the order of the film', f"the light of {r['best']} or {r['last_in_time']} could not be measured") for r in rows if r.get('times') is None] + [
        way_out('best rally last', 'the light above an average court', f"court.json: {r['no_far_top']}") for r in rows if r.get('no_far_top')]


def openings_went(done):
    """The ways out of each match's openings, from the answers of opening()."""
    went = {}
    for m, _, *rest, how in done: went.setdefault(str(m), []).extend(rest[2] if len(rest) > 2 else [])
    return went


def went_of(M):
    """match/ways-out.json: the ways out of the steps that a second run skips. Only `run_make` writes it."""
    try: d = json.load(open(f'{M}/ways-out.json'))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}


def paths(req):
    """The work folder, where the reel goes, where the names go, and where the clips are."""
    up = req.get('upload') or ''
    if req.get('dry'):
        root = '/vol/' + req.get('out', f"test/fastreel-{time.strftime('%Y-%m-%d')}").strip('/')
        reels_dir = '/vol/reels' if req.get('publish_private') else f'{root}/reels'
        return {'W': f'{root}/work', 'reels': reels_dir, 'answer': f'{root}/names-answer.json', 'choices': f'{root}/choices.json',
                'video': '/vol/' + req['video'].lstrip('/') if req.get('video') else None, 'up': f'/vol/uploads/{up}' if up else None}
    video = None
    if req.get('video'): video = '/vol/' + req['video'].lstrip('/')
    elif up:
        d = f'/vol/uploads/{up}'; video = next((f'{d}/{n}' for n in sorted(os.listdir(d)) if n.startswith('video.')), None) if os.path.isdir(d) else None
    return {'W': f'/vol/work/fastreel/{up}', 'reels': '/vol/reels', 'answer': f'/vol/uploads/{up}/names-answer.json', 'choices': f'/vol/uploads/{up}/choices.json', 'video': video,
            'up': f'/vol/uploads/{up}' if up else None}


SCORE_FILES = ('score-engine.json', 'score-sets.json', 'option2c-final.json', 'option2c-plan.json')


def drop_count(M):
    """score-sets.json that an earlier run made from a count goes away before anything reads it (one rule for this job and local_finish.py)."""
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import score_bridge
    score_bridge.drop_count(M)


def score_files_aside(M, fast):
    """A fast reel has no score. The score files of an earlier run in this folder wait in match/score-aside/ while the folder makes fast reels, so that nothing
    that looks for them (fast_points.py, reel_points.py, score_bridge.py, this file) finds them; a normal run puts them back. The files are one set: when any of them
    is in match/ again, that set is newer, and the whole set that waits goes away, so the files of two sets are never beside each other. -> the files that moved."""
    aside = f'{M}/score-aside'; there = lambda d: [f for f in SCORE_FILES if os.path.exists(f'{d}/{f}')]; new, old = there(M), there(aside)
    if new:
        for f in old: os.remove(f'{aside}/{f}')
    a, b, moved = (M, aside, new) if fast else (aside, M, [] if new else old)
    if moved: os.makedirs(b, exist_ok=True)
    for f in moved: os.replace(f'{a}/{f}', f'{b}/{f}')
    return moved


def seed_score_dir(req, match_dir):
    """Copy pre-solved Option A score files from `req['score_dir']` into `match_dir` when absent or newer. With "score_count": true also the
    count of the games (score-count.json); a fast reel takes that file alone. A score-sets.json that a run made from a count stays where it is."""
    raw = str((req or {}).get('score_dir') or '').strip()
    if not raw: return []
    src_dir = raw if raw.startswith('/') else '/vol/' + raw.lstrip('/')
    if not os.path.isdir(src_dir): return []
    names = (() if is_fast(req) else SCORE_FILES) + (('score-count.json',) if req.get('score_count') is True else ())
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import score_bridge
    copied = []
    os.makedirs(match_dir, exist_ok=True)
    for fn in names:
        src = os.path.join(src_dir, fn); dst = os.path.join(match_dir, fn)
        if fn == 'score-sets.json' and score_bridge.is_count_file(src): continue
        if os.path.isfile(src) and (not os.path.exists(dst) or os.path.getmtime(src) > os.path.getmtime(dst)):
            with open(src, 'rb') as rf, open(dst + '.tmp', 'wb') as wf: wf.write(rf.read())
            os.replace(dst + '.tmp', dst)
            copied.append(fn)
    return copied


def cached_serve_reads(cache_path, jobs, run_fn):
    """Reuse prior successful `read_serve` results across cached re-renders to avoid paying twice for the same clips."""
    try:
        cache = json.load(open(cache_path)) if cache_path and os.path.isfile(cache_path) else {}
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict):
        cache = {}
    got = {}
    todo = []
    keys = {}
    for job in jobs or []:
        cid, _vid, a, b, last_t = job
        key = f'{cid}:{float(a):.2f}:{float(b):.2f}:{float(last_t):.2f}'
        keys[cid] = key
        hit = cache.get(key)
        if isinstance(hit, dict) and hit.get('result') is not None:
            got[cid] = {'result': hit['result'], 'cost': 0.0, 'sheets': 0, 'provider': 'cache', 'failures': []}
        else:
            todo.append(job)
    cached_n = len(got)
    if todo:
        fresh = dict(run_fn(todo))
        changed = False
        for cid, val in fresh.items():
            got[cid] = val
            if isinstance(val, dict) and val.get('result') is not None and cid in keys:
                cache[keys[cid]] = {'result': val['result']}
                changed = True
        if changed and cache_path:
            with open(cache_path + '.tmp', 'w') as fh:
                json.dump(cache, fh, indent=1)
            os.replace(cache_path + '.tmp', cache_path)
    return got, cached_n


def seed_serve_cache_from_points(points_path, cache_path, windows):
    """Populate `serves-cache.json` from an existing legacy `points.json` before `fast_points.py` rewrites it."""
    if not points_path or not cache_path or not os.path.isfile(points_path):
        return 0
    try:
        cache = json.load(open(cache_path)) if os.path.isfile(cache_path) else {}
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict):
        cache = {}
    try:
        doc = json.load(open(points_path))
    except (OSError, ValueError):
        return 0
    added = 0
    for p in (doc.get('points') if isinstance(doc, dict) else []) or []:
        if not isinstance(p, dict) or p.get('serve_by') != 'reader':
            continue
        cid = p.get('id')
        st, lt = p.get('serve_t'), p.get('last_t')
        if not cid or st is None or lt is None:
            continue
        try:
            idx = int(str(cid)[1:])
        except ValueError:
            continue
        if idx not in (windows or {}):
            continue
        a, b = windows[idx]
        key = f'{cid}:{float(a):.2f}:{float(b):.2f}:{float(lt):.2f}'
        if key not in cache:
            cache[key] = {'result': {'serve_t': round(float(st), 2), 'confidence': 0.9, 'seeded_from': 'points.json'}}
            added += 1
    if added:
        with open(cache_path + '.tmp', 'w') as fh:
            json.dump(cache, fh, indent=1)
        os.replace(cache_path + '.tmp', cache_path)
    return added


def who_cache_valid(match_dir, req, answer_path='', gallery=''):
    """True when `who.py` already wrote all its files for the exact same matches and answer file: `state == 'sure'`, or
    `goes_on` (some names are not sure, and the reel has none of them), the file of known faces is older, and the request
    does not say `ask_names` (that run must ask). A file with the same time as who.json counts as newer: a file system can
    have whole seconds.

    Skipping redundant `who.py` preserves `ident-m*.json` mtimes so cached score-only or music-only re-renders
    skip `follow` (~8 min) and `openings` (~3.5 min). Pure filesystem check."""
    who_p = os.path.join(match_dir, 'who.json')
    req_p = os.path.join(match_dir, 'request.json')
    clips_p = os.path.join(match_dir, 'clips.json')
    if not (os.path.isfile(who_p) and os.path.isfile(req_p) and os.path.isfile(clips_p)):
        return False
    try:
        who = json.load(open(who_p))
        old_req = json.load(open(req_p))
    except (OSError, ValueError):
        return False
    if not isinstance(who, dict) or not (who.get('state') == 'sure' or who.get('goes_on')):
        return False
    if who.get('state') != 'sure' and ((req or {}).get('ask_names') or (gallery and os.path.isfile(gallery) and os.path.getmtime(gallery) >= os.path.getmtime(who_p))):
        return False
    if not isinstance(old_req, dict) or old_req.get('matches') != (req or {}).get('matches'):
        return False
    nm = len((req or {}).get('matches') or [])
    if nm < 1:
        return False
    for i in range(1, nm + 1):
        if not (os.path.isfile(os.path.join(match_dir, f'ident-m{i}.json')) and os.path.isfile(os.path.join(match_dir, f'match-{i}.json'))):
            return False
    if answer_path and os.path.isfile(answer_path) and os.path.getmtime(answer_path) >= os.path.getmtime(who_p):
        return False
    return True


def choices_of(P, req):
    """The player's reel choices (uploads/<token>/choices.json, cleaned by serve.py): the team names, the crowd, the card of
    numbers, the track. No file: request defaults (`crowd`, `numbers`, `music`), else the ones of CHOICES. The player
    can change the file while the reel is made, so it is read at the start and again before the music."""
    c = dict(CHOICES, music=req.get('music') or 'bounce')
    for k in ('crowd', 'numbers'):
        if isinstance(req.get(k), bool): c[k] = req[k]
    try: got = json.load(open(P['choices']))
    except (OSError, ValueError): got = {}
    if isinstance(got, dict):
        if isinstance(got.get('teams'), list) and len(got['teams']) == 2: c['teams'] = [t if isinstance(t, str) and t.strip() else None for t in got['teams']]
        for k in ('crowd', 'numbers'):
            if isinstance(got.get(k), bool): c[k] = got[k]
        if isinstance(got.get('music'), str) and got['music'].replace('-', '').isalnum(): c['music'] = got['music']
    return c


def cheers_ways_out(CH):
    """No cheers before their timing is proven (CHEERS_TIMING_PROVEN): turns the crowd of these choices off, in place. -> the way out, when somebody asked for them"""
    if CHEERS_TIMING_PROVEN or not CH['crowd']: return []
    CH['crowd'] = False; return [way_out('cheers', 'no cheers', 'the timing of the cheers is not proven yet')]


def beat_of(path):
    """Where the beat of a track comes in (the largest rise of the level from one second to the next, between 1 s and
    20 s) and its tempo (the strongest repeat of the rises after it, 0.3 s to 1 s apart). On the first track this gives
    7.2 s and 100 a minute, the values measured by hand."""
    import numpy as np
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-t', '60', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(float) / 32768
    hop = 40; e = 20 * np.log10(np.sqrt(np.add.reduceat(x ** 2, np.arange(0, len(x), hop)) / hop) + 1e-6)    # 5 ms
    s = 200; rise = [(e[i:i + s].mean() - e[i - s:i].mean(), i) for i in range(s, min(len(e) - s, 4000))]
    drop = max(rise)[1] * 0.005 if rise else 0.0
    o = np.maximum(np.diff(e), 0)[int(drop / 0.005):int(drop / 0.005) + 5600]; o = o - o.mean()
    ac = np.correlate(o, o, 'full')[len(o) - 1:]
    # The strongest repeat from 0.5 s to 2.6 s is one, two, four or eight beats (two at 100 a minute on the first track:
    # 1.2 s); the shorter repeats are the off-beats. The tempo is the count of beats that lands nearest 110 a minute.
    lag = max(range(100, 520), key=lambda L: ac[L]) * 0.005
    bpm = min((60 * n / lag for n in (1, 2, 4, 8) if 80 <= 60 * n / lag <= 180), key=lambda b: abs(b - 110), default=100.0)
    return round(drop, 2), round(bpm, 1)


def track_of(name):
    """The file of a track on the store (.mp3 from epidemic.py preferred, including Free-plan trial/ tracks for
    private prototype reels per the owner's 9 December 2026 decision; public share.mp4 uses match sound only)."""
    import sys
    for d in ('/root/hl', HL):
        if os.path.isdir(d):
            if d in sys.path: sys.path.remove(d)
            sys.path.insert(0, d)
            break
    import epidemic
    return epidemic.resolve_track(name, ASSETS, TRACKS['bounce'], beat_of, duration, allow_trial=True)


def put_final_score(match_dir, req):
    """The card with the typed result in match/points.json (score_bridge.put_final_score), for a whole film and for clips. -> what reel.json says about it"""
    import sys; sys.path.insert(0, '/root/hl'); import score_bridge
    pts_path = os.path.join(match_dir, 'points.json'); pts = json.load(open(pts_path)); before = json.dumps(pts)
    said = score_bridge.put_final_score(pts, req, f'{ASSETS}/fonts')
    if json.dumps(pts) != before:
        with open(pts_path + '.tmp', 'w') as fh: json.dump(pts, fh, indent=1)
        os.replace(pts_path + '.tmp', pts_path)
    return said


def apply_whole_film_score(match_dir, req, include_numbers=True):
    """Evaluate honesty-gated running score from `match_dir/score-engine.json` via `score_bridge.py`.

    Atomically updates `points.json` and `score.json`, and atomically writes `score-sets.json` when proven
    (`sets` / `games` / `points` tier) so `finish_layout` -> `scorebox.py` renders the live score box.
    Falls back cleanly to legacy `honest.verdict(..., found)` when `score-engine.json` is absent."""
    import sys
    for d in ('/root/hl', HL):
        if os.path.isdir(d):
            if d not in sys.path:
                sys.path.insert(0, d)
            break
    import score_bridge

    pts_path = os.path.join(match_dir, 'points.json')
    pts = json.load(open(pts_path))
    prep = score_bridge.prepare_fastreel_score(match_dir, req, pts, include_numbers=include_numbers, fonts=f'{ASSETS}/fonts', start=lambda: film_start(match_dir))
    score = prep['score']
    with open(pts_path + '.tmp', 'w') as fh:
        json.dump(pts, fh, indent=1)
    os.replace(pts_path + '.tmp', pts_path)

    sets_path = os.path.join(match_dir, 'score-sets.json')
    if prep['score_doc'] is not None:
        with open(sets_path + '.tmp', 'w') as fh:
            json.dump(prep['score_doc'], fh, indent=1)
        os.replace(sets_path + '.tmp', sets_path)
    elif os.path.exists(os.path.join(match_dir, 'score-engine.json')) and os.path.exists(sets_path):
        os.remove(sets_path)
    else:      # no good count in this run: the box of an earlier one does not stay
        score_bridge.drop_count(match_dir)

    score_path = os.path.join(match_dir, 'score.json')
    with open(score_path + '.tmp', 'w') as fh:
        json.dump(score, fh, indent=1)
    os.replace(score_path + '.tmp', score_path)
    return score


# ---------------------------------------------------------------- step functions

@app.function(image=sound_image, volumes={'/vol': vol}, cpu=2, memory=4096, timeout=1800)
def film_sound(video):
    """A whole film's stretches from its sound: the sound track alone (the demuxer skips the picture, so a 4K film of
    40 GB is not decoded), then film_plan.js "longest": the longest rallies after the warm-up (the owner, 27 November
    2026). Answers the plan: the stretches, and every point the sound found ("rallies"), the most the film can hold
    (honest.py)."""
    few_threads(2)
    pinned_ffmpeg()
    vol.reload(); a = time.time()
    rate = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=sample_rate', '-of', 'csv=p=0', video], capture_output=True, text=True).stdout.strip().split(',')[0]      # an older ffprobe writes a comma behind it when the stream has side data
    if not rate.isdigit(): raise RuntimeError('the film has no sound: its stretches come from the sound')
    sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', video, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', rate, '-f', 'f32le', '/tmp/sound.raw'])
    read = round(time.time() - a, 1)
    t, log = sh(['node', '/root/hl/film_plan.js', '/tmp/sound.raw', rate, '/tmp/plan.json', 'longest'])      # the full reel's own plan
    plan = json.load(open('/tmp/plan.json')); plan.update(read_s=read, plan_s=t); print(log.strip(), flush=True)
    return plan


def finder_run(cmd, env, out, until=None, most=None):
    """point_finder.py --ball --times, which writes its answer `out` before it looks at the ball, after each pause and each rally and at the end -> (its seconds, what it said, its answer). It is stopped at the ball only: when the time `until`
    (time.time()) is there, or `most` seconds after its first answer. Stopped, or broken, there: its last answer, with the joins and the times so far, and with "ball_stopped" or "times_stopped", or both: why. Without an answer of this run it raises, as `sh`."""
    import tempfile
    def stamp():
        try: s = os.stat(out)
        except FileNotFoundError: return None
        return s.st_ino, s.st_mtime_ns, s.st_size
    def stop():      # the finder ends its reads on SIGTERM and gives the lock of the film back
        p.terminate()
        try: p.wait(FINDER_GRACE)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
    a, old, first, why = time.time(), stamp(), None, ''      # old: an answer of an earlier run is none
    with tempfile.TemporaryFile() as log:
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
        try:
            while not why:
                try: p.wait(1); break
                except subprocess.TimeoutExpired: now = time.time()
                if first is None and stamp() != old: first = now
                if first and until and now >= until: why = 'the time of the step was over'
                elif first and most and now - first >= most: why = f'no end after {most:.0f} s'
        finally: p.returncode is None and stop()
        log.seek(0); said = log.read().decode(errors='replace')
    new = stamp(); found = json.load(open(out)) if new and new != old else None
    if p.returncode and not found: raise RuntimeError(f'python point_finder.py failed: {said[-1500:]}')
    if found is None: raise RuntimeError(f'python point_finder.py wrote no answer: {said[-1500:]}')
    for k in ('ball', 'times'):
        if not (found.get(k) or {'done': True})['done']: found[f'{k}_stopped'] = why or f'the finder ended with {p.returncode}: {said.strip()[-200:]}'
    return round(time.time() - a, 1), said, found


def ball_counts(found):
    """What the finder did about the ball, for the plan and reel.json: how many pauses it was asked about, how many are joined, how many were over the limit, and how many reads failed (when any did). A pause where no flying ball shows its colour (ball_joins.NO_COLOUR) is a normal no, and no error. Stopped: the joins so far. Pure."""
    b = found.get('ball')
    if not b: return None
    if found.get('ball_stopped'): return {'limit': b.get('limit'), 'joined': sum(q['joined'] is True for q in b.get('asked') or []), 'stopped': found['ball_stopped']}
    err = sum((q.get('why') or '').startswith('the ball could not be read:') for q in b['asked'])
    return {'limit': b.get('limit'), 'asked': len(b['asked']), 'joined': sum(q['joined'] is True for q in b['asked']), 'over_limit': len(b['over_limit']), **({'errors': err} if err else {})}


def times_counts(found):
    """What the ball said about the ends of the rallies: how many were asked, in how many both ends are sure, how many were over the limit, and how many reads failed (when any did), also those for the colour of the ball ("no_colour"). That a film does not show that colour is no error. Stopped: those so far. Pure."""
    b = found.get('times')
    if not b: return None
    A = b.get('asked') or []; err = sum(q['start'].startswith('the ball could not be read:') for q in A)
    return {'limit': b.get('limit'), 'asked': len(A), 'sure': sum(q['start_sure'] and q['end_sure'] for q in A), **({'stopped': found['times_stopped']} if found.get('times_stopped') else {'over_limit': len(b['over_limit'])}), **({'errors': err} if err else {}), **({'no_colour': b['no_colour']} if b.get('no_colour') else {})}


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=12288, timeout=POINTS_WAIT + 600)
def film_points(video, court, M, until=None):
    """Every point of a whole film (point_finder.py) with the exact court: what it writes, its seconds, and the length of the film ("film_s"). What the pictures show is kept in
    match/point-looks.json, so a second run does not read the film again. COURT_FF_WRAP: the lock for a 4K read on the Mac, as for the court.
    It looks at the ball in BALL_PAUSES pauses, and at both ends of TIMES_RALLIES rallies (POINT_TIMES_PROCS at once). until: when the job stops to wait (time.time()); POINT_BALL_LIMIT: the most seconds for the ball, where nobody waits with a clock (the Mac).
    `finder_run` then takes the points with the joins and the times so far. The 12 GB: one pause of a 4K film at a time, up to 4.7, or TIMES_PROCS of a smaller one at once, up to 1.2 each, whose processes give it back; and then TIMES_PROCS rallies at once, each with 1 and an ffmpeg of up to 0.8."""
    few_threads(4)
    vol.reload(); write_json(court, '/tmp/points-court.json'); n = os.environ.get('POINT_THREADS') or '4'
    t, log, found = finder_run(['python', '/root/hl/point_finder.py', video, '/tmp/points-court.json', f'{M}/point-finder.json', '--detector', f'{ASSETS}/models/yolox_s.onnx',
                 '--threads', n, '--procs', os.environ.get('POINT_PROCS') or '1', '--read-threads', os.environ.get('POINT_READ_THREADS') or n, '--looked', f'{M}/point-looks.json', '--wrap', os.environ.get('COURT_FF_WRAP', ''), '--ball', '--ball-limit', str(BALL_PAUSES),
                 '--times', '--times-limit', str(TIMES_RALLIES), '--times-procs', os.environ.get('POINT_TIMES_PROCS') or str(TIMES_PROCS)],
                {'OPENBLAS_NUM_THREADS': n, 'OMP_NUM_THREADS': n, 'VECLIB_MAXIMUM_THREADS': n, **os.environ},      # as court_exact: numpy counts the processors of the host, not ours
                f'{M}/point-finder.json', until, float(os.environ.get('POINT_BALL_LIMIT') or 0))
    print(log.strip()[-2000:], flush=True); vol.commit()
    return dict(found, seconds=t, film_s=film_length(video))


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=12288, timeout=1800, max_containers=16)
def film_stretch(job):
    """One stretch of a whole film, decoded from the camera file: a 4K piece, a 1080p piece, its sound (film_clips.py)."""
    few_threads(8)
    import sys; sys.path.insert(0, '/root/hl'); import film_clips
    vol.reload(); r = film_clips.clean_stretch(*job); vol.commit()
    return r


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=4096, timeout=1200)
def film_join(W, stretches, info, parts):
    """The pieces of a whole film into what the step "clips" writes (film_clips.py, as join_clean)."""
    few_threads(4)
    import sys; sys.path.insert(0, '/root/hl'); import film_clips
    vol.reload(); r = film_clips.join(W, stretches, info, parts); vol.commit()
    return r


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=4096, timeout=900)
def cuts(video):
    """The joins and the flash-backs of the phone's cut (fast_reel.py's detector, with FLASH_LEAD)."""
    few_threads(8)
    import sys; sys.path.insert(0, '/root/hl'); import fast_reel
    vol.reload(); os.makedirs('/tmp/cuts', exist_ok=True)
    a = time.time(); fps, n, joins, flashes = fast_reel.joins_and_flashes(video, '/tmp/cuts')
    return {'fps': fps, 'frames': n, 'joins': joins, 'flashes': flashes, 'seconds': round(time.time() - a, 1)}


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=12288, timeout=1800, max_containers=12)
def clean_part(job):
    """Frames [a, b) of the clips with the flash-backs out, the HDR curve turned into normal video, as a 4K piece and a
    1080p piece at half the frame rate. Every machine decodes from the start, so the frame numbers are those of the
    detector (a seek into an HEVC film after a join does not give the same pictures)."""
    few_threads(8)
    import sys; sys.path.insert(0, '/root/hl'); import film_clips
    video, a, b, drop, info, out4k, outp = job
    vol.reload()
    keep = f'between(n,{a},{b - 1})' + ''.join(f'*not(between(n,{x},{y - 1}))' for x, y in drop if x < b and y > a)
    look, split, to = film_clips.clean_graph(info, 3840)
    # The working copy takes every second picture of the piece, and each piece keeps an even number of pictures
    # (`make`), so the 4K file and the working copy keep one clock. The fps filter drifted 0.12 s in 180 s over ten pieces.
    from fractions import Fraction
    r = Fraction(info['rate']); halve = r > 40; r2 = r / 2 if halve else r
    half = (f"select='not(mod(n,2))'," if halve else '') + f'setpts=N/({r2.numerator}/{r2.denominator})/TB'
    graph = f"[0:v]select='{keep}',setpts=N/({info['rate']})/TB,{look},{split};[b]scale=1920:-2:flags=lanczos{to},{half}[p]"
    t, _ = sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '0', '-to', f"{(b / info['fps']) + 3:.3f}", '-i', video, '-filter_complex', graph,
               '-map', '[a]', '-r', info['rate'], '-c:v', 'libx264', '-preset', 'fast', '-crf', '16', '-g', '60', '-pix_fmt', 'yuv420p', *C709, '-an', '/tmp/p4k.mp4',
               '-map', '[p]', '-r', f'{r2.numerator}/{r2.denominator}', '-c:v', 'libx264', '-preset', 'fast', '-crf', '17', '-g', '30', '-pix_fmt', 'yuv420p', *C709, '-an', '/tmp/pp.mp4'])
    sh(['cp', '/tmp/p4k.mp4', out4k]); sh(['cp', '/tmp/pp.mp4', outp]); vol.commit()
    return t


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=4096, timeout=1200)
def join_clean(W, video, parts, drop_s, info):
    """The pieces into clean4k.mp4 and proxy.mp4 with the sound (the flash-backs out of it too), and 3 frames a second."""
    few_threads(4)
    vol.reload()
    sel = '+'.join(f'between(t,{x:.4f},{y:.4f})' for x, y in drop_s)
    af = (f"aselect='not({sel})',asetpts=N/SR/TB," if sel else '') + 'aresample=48000'
    t1, _ = sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', video, '-vn', '-af', af, '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '/tmp/a.m4a'])
    for kind, name in (('4k', 'clean4k.mp4'), ('p', 'proxy.mp4')):
        with open(f'/tmp/{kind}.txt', 'w') as f:
            for p in parts: f.write(f"file '{p[kind]}'\n")
        sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', f'/tmp/{kind}.txt', '-i', '/tmp/a.m4a', '-map', '0:v', '-map', '1:a', '-c', 'copy', '-shortest',
            '-movflags', '+faststart', f'/tmp/{name}'])
        sh(['cp', f'/tmp/{name}', f'{W}/{name}'])
    # the two files keep one clock, and the working copy has 30 pictures a second (track.py counts on it): checked, not assumed
    d4, dp, fp = duration('/tmp/clean4k.mp4'), duration('/tmp/proxy.mp4'), probe('/tmp/proxy.mp4')['fps']
    if abs(d4 - dp) > 0.1 or not 29 < fp < 31: raise RuntimeError(f'clean file {d4:.2f} s, working copy {dp:.2f} s at {fp:.2f} a second')
    json.dump({'clean4k.mp4': {'start': 0.0}}, open(f'{W}/index.json', 'w'))     # render.py's HIRES: the 4K file and its start
    kf = f'{W}/match/kf'; os.makedirs(kf, exist_ok=True)
    # About 3 a second: every 10th picture of the working copy, so the time of each is exact (the fps filter's pictures
    # were 0.17 to 0.25 s from their listed time, and a portrait taken from the 4K file at that time missed its player)
    pf = probe('/tmp/proxy.mp4')['fps']
    sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', '/tmp/proxy.mp4', '-vf', "select='not(mod(n,10))'", '-fps_mode', 'passthrough', '-q:v', '2', f'{kf}/%06d.jpg'])
    n = len([x for x in os.listdir(kf) if x.endswith('.jpg')])
    open(f'{W}/match/kf_times.txt', 'w').write(''.join(f'{i * 10 / pf:.3f}\n' for i in range(n)))
    vol.commit()
    return {'frames3': n, 'seconds': round(duration(f'{W}/proxy.mp4'), 2)}


@app.function(image=who_image, volumes={'/vol': vol}, cpu=16, memory=16384, timeout=1800)
def players(W, req, answer):
    """People in each frame (run_det.py, cands.py, feat2.py, feat.py), then who is who (who.py)."""
    few_threads(16)
    pinned_ffmpeg()
    vol.reload(); env = home(W); M = f'{W}/match'; H = '/root/hl'; times = {}
    if not os.path.exists(f'{M}/feat-dino.npz'):
        # the detector uses 4 threads (det.py): four of them on four quarters of the frames, and all of them together the cores of the step; then one list in frame order. PEOPLE_PROCS: how many (local_reel.py)
        a = time.time(); many = max(1, int(os.environ.get('PEOPLE_PROCS') or 4)); frames = sorted(x for x in os.listdir(f'{M}/kf') if x.endswith('.jpg')); procs = []
        for q in range(many):
            d = f'/tmp/kf{q}'; os.makedirs(d, exist_ok=True)
            for x in frames[q::many]: os.symlink(f'{M}/kf/{x}', f'{d}/{x}') if not os.path.exists(f'{d}/{x}') else None
            procs.append(subprocess.Popen(['python', '-u', f'{H}/run_det.py', d, f'/tmp/dets{q}.jsonl'], env=beside(env, many), stdout=subprocess.DEVNULL, stderr=open(f'/tmp/det{q}.log', 'w')))
        for q, pr in enumerate(procs):
            if pr.wait() != 0: raise RuntimeError('run_det.py failed: ' + open(f'/tmp/det{q}.log').read()[-800:])
        rows = [l for q in range(many) for l in open(f'/tmp/dets{q}.jsonl') if l.strip()]
        open(f'{M}/dets.jsonl', 'w').write(''.join(sorted(rows, key=lambda l: json.loads(l)['f'])))
        times['people'] = round(time.time() - a)
        for name, cmd in (('on_court', ['cands.py', f'{M}/dets.jsonl', f'{M}/keep.json']),
                          ('pose_colours', ['feat2.py', f'{M}/kf', f'{M}/dets.jsonl', f'{M}/feat2.npz', f'{M}/keep.json']),
                          ('look', ['feat.py', f'{M}/kf', f'{M}/dets.jsonl', f'{M}/feat-dino.npz', f'{M}/keep.json'])):
            times[name], _ = sh(['python', '-u', f'{H}/{cmd[0]}', *cmd[1:]], env=env)
        vol.commit()
    json.dump(req, open(f'{M}/request.json', 'w'))
    times['who'], log = sh(['python', '-u', f'{H}/who.py', f'{M}/request.json', answer], env=dict(env, GALLERY=GALLERY, CLEAN=f'{W}/clean4k.mp4'))
    vol.commit()
    return {'who': json.load(open(f'{M}/who.json')), 'times': times, 'log': '\n'.join(l for l in log.splitlines() if not l.startswith('[ WARN'))[-2500:]}


@app.function(image=reader_image, volumes={'/vol': vol}, secrets=[modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')], cpu=4, memory=4096, timeout=1800, max_containers=4)
def read_serve(job):
    """One clip's serve, read from the 4K film (serve_reader.py; clean4k.mp4, 3840x2160 at 60 fps). Four clips at a
    time: Roteo allows 60 Claude calls a minute for each account (its developer, 30 November 2026), and its rate curve
    of that day passed 24 of 24 calls at 4 at a time (20 of 24 at 8); the SDK waits as retry-after says
    (serve_reader.ROTEO_RETRIES). A reel's clips are 12 at
    most, a clip's reader 14 sheets at most: about $0.10 a clip through Roteo, as Roteo bills it (x-roteo-cost-usd)."""
    import sys; sys.path.insert(0, '/root/hl'); import serve_reader; pinned_ffmpeg()
    pid, video, a, b, last_t = job
    r = serve_reader.read_clip(video, a, b, last_t)
    return pid, r


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=8192, timeout=1800, max_containers=16)
def follow(job):
    """One clip through track.py, with the ident files of its match."""
    few_threads(4)
    W, n, a, b, m = job
    vol.reload(); env = home(W); M = f'{W}/match'; out = f'{M}/tracks/c{n}.json'
    os.makedirs(f'{M}/tracks', exist_ok=True)
    t, log = sh(['python', '-u', '/root/hl/track.py', f'{W}/proxy.mp4', f'{M}/ident-m{m}', f'{a + 0.05:.2f}', f'{b - 0.05:.2f}', '/tmp/t.json'], env=env)
    sh(['cp', '/tmp/t.json', out]); vol.commit()
    return n, t, log.strip().splitlines()[-1] if log.strip() else ''


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=8192, timeout=1800, max_containers=16)
def ball(job):
    """One clip through ball.py and balllink.py: the flights of the ball, so the plan can see where play starts.
    A phone hears players who wait as hits; the ball does not fly while they wait (fast_points.py, after_idle)."""
    few_threads(4)
    W, n, a, b = job
    vol.reload(); M = f'{W}/match'; os.makedirs(f'{M}/ball', exist_ok=True)
    t, _ = sh(['python', '-u', '/root/hl/ball.py', f'{W}/proxy.mp4', f'{a:.3f}', f'{b:.3f}', '/tmp/b.npz'])
    sh(['python', '-u', '/root/hl/balllink.py', '/tmp/b.npz', '/tmp/bl.npz'])
    sh(['cp', '/tmp/bl.npz', f'{M}/ball/c{n}.npz']); vol.commit()
    return n, t


# ---- the look of the automatic reel (look_plan.py): the music decides the beat, the points decide the rounds
def look_on(req):
    """The request's switch "look": false draws the plain reel of before (versus.py, hard cuts, loudnorm, music.py)."""
    return req.get('look', True) is not False


def look_track(M, music, on=True):
    """match/look-music.json: the track of the reel with its beat and its drops, before the opening is drawn, so that its slams are on the beat. With no
    music the cuts keep the beat of the default track. It never stops a reel: without it the reel has the older plain cuts and sound, and so with `on` False. -> why there is no beat, or None"""
    import sys; sys.path.insert(0, '/root/hl')
    f = f'{M}/look-music.json'; why = None
    try:
        if not on: raise LookupError('the request turned the look off')
        import look_music
        name, env = track_of(music if music != 'none' else 'bounce'); old = json.load(open(f)) if os.path.exists(f) else {}; size = os.path.getsize(f'{ASSETS}/{name}')
        if (old.get('file'), old.get('size')) != (name, size) or old.get('choice') != music:
            grid = old if (old.get('file'), old.get('size')) == (name, size) else look_music.grid(f'{ASSETS}/{name}', float(env['BPM']), float(env['DROP']))
            with open(f + '.tmp', 'w') as fh: json.dump(dict(grid, file=name, size=size, choice=music), fh)
            os.replace(f + '.tmp', f)
    except Exception as e:
        print('look: no beat of the music,', str(e)[-300:], flush=True); why = f'{type(e).__name__}: {str(e)[-300:]}' if on else None
        for x in (f, f'{M}/look.json'):
            if os.path.exists(x): os.remove(x)
    vol.commit(); return why


def look_music_of(M, music):
    """The player can change the track while the reel is made, but the cuts and the opening are drawn on the beat of the first one. "none", and the track of the
    plan, are fine; another track is refused until the reel is made again. -> (the choice that is used, what to say or None)"""
    G = json.load(open(f'{M}/look-music.json')) if os.path.exists(f'{M}/look-music.json') else None
    if not G or music == 'none' or track_of(music)[0] == G['file']: return music, None
    return G['choice'], f"the track was changed to {music} after the cuts were made on the beat of {G['file']}: this reel keeps {G['choice']}, and the next run uses {music}"


def look_last(W, how, points, rows):
    """May the best rally go last? how: the request's "best_rally_last": "always", "never", or "auto": only when the light of the two clips is near enough, so that
    a reel does not go from the night back to the afternoon (look_place.JUMP). -> the question for look_plan.order; the answer and its numbers go into `rows`."""
    import look_place
    how = {True: 'always', False: 'never'}.get(how, how); how = how if how in ('always', 'never') else 'auto'
    def may(best, last):
        row = {'best': best.get('id'), 'last_in_time': last.get('id'), 'how': how}; rows.append(row)
        if how == 'auto':
            try: far = json.load(open(f'{W}/match/court.json'))['FAR_TOP_Y']
            except (OSError, ValueError, KeyError) as e: far = 270; row['no_far_top'] = f'no FAR_TOP_Y: {type(e).__name__}'
            p, q = (look_place.light(f'{W}/proxy.mp4', c['serve_t'], float(c.get('dead_t') or c['last_t']), far) for c in (last, best)); row.update(light_last=p, light_best=q, limit=look_place.JUMP, times=look_place.jump(p, q) if p and q else None)
        row['moved'] = how == 'always' or how == 'auto' and row['times'] is not None and row['times'] <= look_place.JUMP; return row['moved']
    return may


def look_of(W):
    """The rounds in points.json (the best sure rally last, when the light allows it), the film that each clip has around its rally, and match/look.json for reel_points.py."""
    import sys; sys.path.insert(0, '/root/hl'); import look_plan
    M = f'{W}/match'; read = lambda f: json.load(open(f'{M}/{f}')) if os.path.exists(f'{M}/{f}') else None; G = read('look-music.json'); rows = []
    if not G:
        if os.path.exists(f'{M}/look.json'): os.remove(f'{M}/look.json')
        return None
    P = read('points.json'); sure = {k: v.get('sure') for k, v in (read('plan-points.json') or {}).items() if isinstance(v, dict)}; C = read('clips.json')['clips']
    for c in P['points']:
        n = str(c.get('id') or '')[1:]
        if n.isdigit() and int(n) < len(C): c['room'] = [C[int(n)]['a'], C[int(n)]['b']]
    P['points'] = look_plan.order(P['points'], sure, look_last(W, request_of(M).get('best_rally_last', 'auto'), P['points'], rows))
    for f, d in (('points.json', P), ('look.json', {'beat': G['beat'], 'grid': G})):
        with open(f'{M}/{f}.tmp', 'w') as fh: json.dump(d, fh, indent=1)
        os.replace(f'{M}/{f}.tmp', f'{M}/{f}')
    return {'rounds': [c['id'] for c in P['points'] if c.get('round')], 'best_rally_last': rows, 'track': G['file'], 'bpm': G['bpm'], 'drops': [G['drop'], G['drop2']], 'beat_clear': G.get('clear')}


def look_finish(W, k, src, music, env, went=None):
    """The sound of one layout (look_mix.py) in place of the level and the music steps, with the track that the cuts were laid on. The ways out go to `went`. -> (seconds, the track, the file)"""
    M = f'{W}/match'; work = f"{M}/{'reel-tall' if k == 'tall' else 'reel'}"; G = json.load(open(f'{work}/look.json')).get('grid') or {}
    name, menv = ('-', {}) if music == 'none' else (G['file'], {'BPM': str(G['bpm']), 'DROP': str(G['drop'])}) if G.get('file') else track_of(music)
    t, log = sh(['python', '/root/hl/look_mix.py', src, work, f'{ASSETS}/{name}' if name != '-' else '-', f'/tmp/{k}-m.mp4'], env=dict(env, VOICES=f'/tmp/voices-{k}', **menv)); print(log[-1500:], flush=True)
    if went is not None: went += mix_ways_out(log, name != '-')
    return t, [name, menv], f'/tmp/{k}-m.mp4'


def mix_ways_out(log, music):
    """What look_mix.py could not do, from its log. music: did it get a track? Pure."""
    rows = [way_out('announcer', 'a round title without its voice', l) for l in log.splitlines() if l.startswith('no announcer for')]
    rows += [way_out('beat of the music', 'the track from its start, not on the beat of the cuts', l) for l in log.splitlines() if l.startswith('LOOK_MIX no grid of the track')]
    how = re.search(r"'music_how': '(no music[^']*)'", log)
    return rows + ([way_out('music', 'a reel without music', how[1])] if music and how else [])


def look_check(W, k, out):
    """The short check of a finished reel (look_checks.py, and what fits of reel_qa.py): each check by its name, with pass, fail or not judged. Only a broken film stops the job.
    "failed" and "not_judged" have the names; "play" has what a pass does not say (look_checks.play_numbers)."""
    import sys; sys.path.insert(0, '/root/hl'); os.environ['HL_HOME'] = '/work'; import look_checks          # in the job itself: the letters of a title need the fonts that home() put there
    M = f'{W}/match'; r = look_checks.check(out, f"{M}/{'reel-tall' if k == 'tall' else 'reel'}", f'/tmp/{k}-m-mix.json', f'{M}/match-1.json')
    if r['broken']: raise RuntimeError(f'the {k} reel is broken: {r["checks"]["broken"]}')
    more = {}; r['checks'].update(look_checks.house(W, k, more)); r['failed'] = look_checks.failed(r['checks']); r['not_judged'] = look_checks.not_judged(r['checks']); r['play'] = more.get('play')
    for n, w in r['checks'].items(): print('CHECK', k, n, w, flush=True)
    print('PLAY', k, json.dumps(r['play']), flush=True)
    return r


def checks_of(parts):
    """What reel.json says about the checks of the finished reel, from the answers of finish_layout: for each layout the verdicts ("checks"), the names that could not be
    judged ("not_judged") and the numbers of the play ("play"). {} when no layout was checked (the plain reel). Pure."""
    C = {k: t['checks'] for k, t, _ in parts if t.get('checks')}
    return {'checks': {k: c['checks'] for k, c in C.items()}, 'not_judged': {k: c.get('not_judged', []) for k, c in C.items()}, 'play': {k: c.get('play') for k, c in C.items()}} if C else {}


def poster_s(M, k, went=None):
    """The moment of the opening with both teams in the picture. went: takes the way out of an opening with the look, which has a list of its moments."""
    try: return str(json.load(open(f'{M}/versus-m1-{k}.json'))['poster'])
    except (OSError, ValueError, KeyError) as e:
        if went is not None: went.append(way_out('poster', 'the picture at 4.6 s of the opening', f'versus-m1-{k}.json has no moment for it: {type(e).__name__}'))
        return '4.6'


def poster(M, W, k, args, out, went=None):
    """A picture of the opening, or of the reel itself when it has no opening."""
    f = f'{M}/versus-m1-{k}.mp4'; f, at = (f, poster_s(M, k, went)) if os.path.exists(f) else (f'{W}/{k}.mp4', '1.0')
    sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-ss', at, '-i', f, '-frames:v', '1', '-vf', args, '-q:v', '3', out])


def opening_is_new(M, m, on):
    """Are both files of an opening there, newer than the match and the track, and drawn on the beat of this track? A plain reel wants the opening without a beat."""
    G = json.load(open(f'{M}/look-music.json')) if os.path.exists(f'{M}/look-music.json') else {}; old = [f'{M}/match-{m}.json'] + [f'{M}/look-music.json'] * bool(G)
    for k in ('wide', 'tall'):
        f = f'{M}/versus-m{m}-{k}.mp4'; s = f[:-4] + '.json'
        if not os.path.exists(f) or any(os.path.getmtime(f) < os.path.getmtime(x) for x in old): return False
        try: beat = json.load(open(s)).get('track_beat') or 0 if os.path.exists(s) else None
        except (OSError, ValueError): beat = -1
        if beat not in ((None,) if not on else (G['beat'],) if G else (None, 0)): return False
    return True


def four_names(mt, out=None):
    """Has every player of this match a real name that can stand on a plate, by the rule of the card (fight_open.py)? "Player 1" under a face is not a name, and a name that who.py
    was not sure of is empty. An answer that cannot be given is no, and goes to `out` as a way out."""
    try:
        import sys; sys.path.insert(0, '/root/hl'); import fight_open; names = mt.get('names') or {}
        return len(names) == 4 and bool(fight_open.pairs_of(mt)) and not any(fight_open.stand_in(x) or not fight_open.can_draw(x) for x in names.values())
    except Exception as e: print(f'opening: the names cannot be judged, so the card: {type(e).__name__}: {str(e)[:200]}', flush=True); out is None or out.append(way_out('opening', 'the card', f'the names cannot be judged: {type(e).__name__}: {str(e)[:200]}')); return False


def faces_file(M):
    """match/portraits.json, read with care: -> (the portraits, '') or ({}, why nobody can use it): it is missing, it is cut off, or it has something else in it. Such a file is never used in part, and it never stops the opening."""
    try: F = json.load(open(f'{M}/portraits.json'))
    except (OSError, ValueError, RecursionError) as e: return {}, f'portraits.json cannot be read: {type(e).__name__}'
    return (F, '') if isinstance(F, dict) and all(isinstance(v, list) and all(isinstance(x, dict) for x in v) for v in F.values()) else ({}, 'portraits.json cannot be read: it has no list of portraits for each player')


def with_players(mt, F, out=None, bad=''):
    """Can the opening show the players: four names, and one or more portraits that are cut out (portrait_search.py)? Four names and no portrait at all is a way out here; too few names are one in `open_with_look`."""
    named, cut = four_names(mt, out), any((F.get(str(i)) or [{}])[0].get('cut') for i in range(4))
    if named and not cut and out is not None: out.append(way_out('opening', 'the card with the names', 'every player has a name, and ' + (bad or 'no portrait is cut out')))
    return named and cut


def names_why(who):
    """Why a name is not sure, from who.json, without the name. Pure."""
    ask = (who or {}).get('ask') or []; sure = {x['track']: x.get('confidence') for x in (who or {}).get('tracks') or []}
    return 'who.py is not sure of ' + ', '.join(f"person {k}" + (f' ({sure[k]:.2f})' if sure.get(k) is not None else '') for k in ask) if ask else 'the request has no real name for each of the four, or not two pairs'


def cut_there(M, rows):
    """Has a player's entry in portraits.json a cut-out, and is its picture whole on the disk? Else fight_card.py would stop at it."""
    try:
        with open(f"{M}/{(rows or [{}])[0]['cut']['file']}", 'rb') as fh: b = fh.read()
        return b[:8] == b'\x89PNG\r\n\x1a\n' and b[-8:-4] == b'IEND'
    except (OSError, KeyError, TypeError, ValueError): return False


def pairs_without_names(M, m, F=None):
    """May the opening of match m show the four players without their names? -> ([[id, id], [id, id]], what proved each player) or (None, why not). By portrait_checks.sure_without_names, on what portrait.py proved in the clips
    (portraits-sure.json: it reads no name and no gallery), on what the search in the film proved (portraits-film.json) and on who stands at the near end in each clip. Without F: before that search, may it still prove them?
    F: portraits.json after it, then each of the four must have a cut-out too. Never three, never a racket. How many matches the film has says the request, not the clips: they can all be of the second one."""
    if m != 1: return None, 'only the first match has portraits'
    import sys; sys.path.insert(0, '/root/hl'); import portrait_checks
    try: proof, clips = (json.load(open(f'{M}/{f}.json')) for f in ('portraits-sure', 'clips')); film = False if F is None else json.load(open(f'{M}/portraits-film.json')) if os.path.exists(f'{M}/portraits-film.json') else None; pairs, why = portrait_checks.sure_without_names(proof, clips['clips'], film, len(request_of(M).get('matches') or [1]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e: return None, f'nobody proved the portraits in the clips: {type(e).__name__}'
    no = [k for p in pairs for k in p if not cut_there(M, F.get(k))] if pairs and F is not None else []
    return (None, f'no portrait is cut out of player {", ".join(no)}') if no else (pairs, why)


NO_FACES, FACES = '. No portraits: ', '. Portraits: '       # between the two reasons of the way out `players` (why no names, and why no portraits or what proved them): opening_says takes them apart


def players_ways_out(M, m, shown=False, why=''):
    """Match m has fewer than four names that are sure, so its opening has no name. shown: it has the four portraits, and `why` says what proved them; else it says why it has none. How many names, and why."""
    import fight_open; names = (json.load(open(f'{M}/match-{m}.json')).get('names') or {}).values(); n = sum(1 for x in names if x and not fight_open.stand_in(x) and fight_open.can_draw(x))
    try: who = json.load(open(f'{M}/who.json'))
    except (OSError, ValueError): who = {}
    return [way_out('players', 'portraits without names' if shown else 'the plain card, without the players', f'match {m}: {n} of 4 names are sure: {names_why(who)}' + (f'{FACES if shown else NO_FACES}{why}' if why else ''))]


def opening_says(M, fast, rows, earlier=False):
    """For reel.json and the answer: does the opening of the first match have names, and does it have portraits? Always both: {"names": {"shown", "why"}, "portraits": {"shown", "why"}}. "shown" is of both layouts; when only one of them has it,
    "wide" and "tall" say which. It is read from the lists that the two layouts have beside them, so it says what is in the reel. rows: the ways out of this opening, for the reasons. earlier: this run drew no opening, the one of
    an earlier run is in the reel: "earlier_run": true says so."""
    if fast: return {k: {'shown': False, 'why': NO_NAMES} for k in ('names', 'portraits')}
    def read(k):
        try: d = json.load(open(f'{M}/versus-m1-{k}.json')); return d if isinstance(d, dict) else {}
        except (OSError, ValueError): return {}
    L = {k: read(k) for k in ('wide', 'tall')}; faces, named = {k: d.get('kind') == 'players' for k, d in L.items()}, {k: d.get('named') is True for k, d in L.items()}
    def says(d, why): return {'shown': all(d.values()), 'why': why, **(d if any(d.values()) and not all(d.values()) else {}), **({'earlier_run': True} if earlier else {})}
    said = [r['why'].partition(FACES if r['used'] == 'portraits without names' else NO_FACES) for r in rows if r['step'] == 'players']; no_name = [x for x, _, _ in said]; how = [b for _, q, b in said if q == FACES and b]; none = [b for _, q, b in said if q == NO_FACES and b]
    old = [f"{r['step']}: {r['why']}" for r in rows if r['step'] == 'opening of an earlier run']; other = [r['why'] for r in rows if r['step'] == 'opening'] + old + ['the opening left no list of what is in it']
    return {'names': says(named, (f'the card has the names of the request; {no_name[0]}' if no_name else [*old, 'the names are sure'][0]) if all(named.values()) else [*no_name, *other][0]),
            'portraits': says(faces, ([*old, 'the names are sure'][0] if all(named.values()) else [*(f'four sure portraits in two sure pairs: {b}' for b in how), *old, 'four sure portraits in two sure pairs'][0]) if all(faces.values()) else [*none, *other][0])}


def open_with_look(W, m, tall, env):
    """The opening of a reel with the look, on the beat of its track: the players one by one (fight_card.py) when their names are known and there is a portrait; a player without
    one has a racket there. When not all four names are sure, and all four portraits and both pairs are (`pairs_without_names`): the same opening without a name. Else the card with the names (fight_open.py).
    A name or a picture that makes one of them stop does not stop the job, the next one is made: players, card, card without names, none.
    -> (seconds, the log, the ways out, which one: "players", "players without names", "card", "card without names", "none")"""
    M = f'{W}/match'; mt = json.load(open(f'{M}/match-{m}.json')); F, bad = faces_file(M); out = f"{M}/versus-m{m}-{'tall' if tall else 'wide'}"
    G = json.load(open(f'{M}/look-music.json')) if os.path.exists(f'{M}/look-music.json') else {}; kf = sorted(os.listdir(f'{M}/kf')) if os.path.isdir(f'{M}/kf') else []; pic = f'{M}/kf/{kf[len(kf) // 3]}' if kf else ''
    env = dict(env, BEAT=str(G.get('beat') or ''), START=film_start(M) or '', PICTURE=pic, VOICES='/tmp/voices', **({'TALL': '1'} if tall else {})); t0 = time.time()
    card = lambda **k: lambda: sh(['python', '/root/hl/fight_open.py', f'{M}/match-{m}.json', '/tmp/v.mp4'], env=dict(env, **k)); ways = [('card', card()), ('card without names', card(NAMES='0'))]; went = []; first = lambda how: []
    if with_players(mt, F, went, bad): ways.insert(0, ('players', lambda: sh(['python', '/root/hl/fight_card.py', f'{M}/match-{m}.json', f'{M}/portraits.json', '/tmp/v.mp4'], env=env)))
    elif not went and not is_fast(request_of(M)):      # a fast reel asks for no names
        pairs, why = (None, bad) if bad else pairs_without_names(M, m, F); first = lambda how: players_ways_out(M, m, how == 'players without names', why if how == 'players without names' or not pairs else 'the opening with them could not be drawn')
        if pairs: ways.insert(0, ('players without names', lambda: sh(['python', '/root/hl/fight_card.py', f'{M}/match-{m}.json', f'{M}/portraits.json', '/tmp/v.mp4'], env=dict(env, NAMES='0', PAIRS='|'.join(' '.join(p) for p in pairs)))))
    for x in (out + '.mp4', out + '.json'):
        if os.path.exists(x): os.remove(x)
    for n, (how, draw) in enumerate(ways):
        for x in ('/tmp/v.mp4', '/tmp/v.json'):
            if os.path.exists(x): os.remove(x)
        try:
            _, log = draw(); sh(['cp', '/tmp/v.mp4', out + '.mp4'])
            if os.path.exists('/tmp/v.json'): sh(['cp', '/tmp/v.json', out + '.json'])
            went += [way_out('announcer', 'a line of the opening without its voice', l) for l in log.splitlines() if l.startswith('no announcer for')]
            return round(time.time() - t0, 1), log, first(how) + went, how
        except Exception as e:
            went.append(way_out('opening', ways[n + 1][0] if n + 1 < len(ways) else 'no opening, in both layouts', f"match {m}, {'tall' if tall else 'wide'}, {how}: {type(e).__name__}: {str(e)[-400:]}"))
            print(f'opening: {how} failed, the job goes on with the next one:', f'{type(e).__name__}: {str(e)[-600:]}', flush=True)
            for x in (out + '.mp4', out + '.json'):          # a copy that broke off is no opening
                if os.path.exists(x): os.remove(x)
    return round(time.time() - t0, 1), '', first('none') + went, 'none'


def openings_as_pairs(M, done):
    """Both layouts have the opening, or none of them: reel_points.py puts it in only when both files are there. done: the answers of opening(). -> which opening each match got."""
    got = {}
    for m, tall, *_, how in done: got.setdefault(m, {})['tall' if tall else 'wide'] = how
    for m, d in got.items():
        if 'none' in d.values():
            for k in d:
                for x in (f'{M}/versus-m{m}-{k}.mp4', f'{M}/versus-m{m}-{k}.json'):
                    if os.path.exists(x): os.remove(x)
    return {str(m): 'no opening: it could not be drawn' if 'none' in d.values() else d for m, d in got.items()}


PORTRAITS_BY = 1680       # the seconds from the start of `openings` in which the portraits must be ready. Its machine has 3600, and each `opening` after them may take 1800 of these


def portraits_of_film(W, env, by):
    """The best picture of each player in the whole film, cut out (portrait_search.py), for the players that portrait.py proved in the clips. A film that the job does not have whole
    gives the cuts of the clips alone. Without four sure names it searches only when the opening can show the players without names (`pairs_without_names`): else no opening shows a face.
    Such a search stops when the film was read and does not prove a player who needs that: then the plain card comes. by: when the portraits must be ready (time.time()), the cut-outs too. It never stops the job: without
    it the opening is the card. Without names it is the normal case of new players that there are no portraits, so the ways out are `players`, and "strict" stops only when the search breaks off. -> (seconds, the lines of its log, the ways out)"""
    M = f'{W}/match'; req = request_of(M); went = []; step = 'portraits'
    if not four_names(json.load(open(f'{M}/match-1.json')), went):
        pairs, no = pairs_without_names(M, 1)
        if went or not pairs: return 0, ['portrait search: not needed, not every player of the first match has a sure name' + (f', and no portraits without names: {no}' if no else '')], went
        env = dict(env, PORTRAIT_NAMES='0', PORTRAIT_PROOF=f'{M}/portraits-sure.json', PORTRAIT_FILM=f'{M}/portraits-film.json'); step = 'players'
    else: env = dict(env, GALLERY=GALLERY)          # sure names: the learned faces of these players help to find them. Without names no gallery is read
    film = paths(req)['video'] if req.get('whole') else ''; film = film if film and os.path.exists(film) else ''
    if req.get('whole') and not film: went.append(way_out(step, 'the portraits of the clips alone', 'the whole film is not there'))
    if film and film_plan(M).get('plan') == 'points' and not os.path.exists(f'{M}/point-looks.json'): went.append(way_out(step, 'the portraits of the clips alone', 'point-looks.json of the point finder is not there'))
    try: t, log = sh(['python', '-u', '/root/hl/portrait_search.py', M, f'{M}/match-1.json', f'{M}/portraits.json', *([film, f'{M}/portraits-faces.json'] if film else [])], env=dict(env, SEARCH_LIMIT=str(max(1, round(by - time.time()))), SEARCH_THREADS=os.environ.get('POINT_READ_THREADS') or '8'))
    except Exception as e:
        if os.path.exists(f'{M}/portraits-film.json'): os.remove(f'{M}/portraits-film.json')          # a search that broke off proves nobody
        print('portraits: the search stopped, the job goes on:', str(e)[-600:], flush=True); return 0, ['portrait search: stopped'], went + [way_out(step, 'the plain card, without the players', 'the search for the portraits ran out of its time') if step == 'players' and 'portrait search: out of time' in str(e)
                                                                                                                                                                  else way_out('portraits', 'the portraits of the clips alone', f'the search stopped: {type(e).__name__}: {str(e)[-400:]}')]
    return t, [l for l in log.splitlines() if l.startswith(('portrait', 'whole film', 'the film read'))], went + told(log)


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=16384, timeout=3600)
def openings(work: str, matches: str, scale: float = 2, grade: str = 'glass'):
    """The portrait of each player (portrait.py and portrait_search.py, once for all openings), then each opening on its own machine.
    work: the work folder; matches: the matches that get an opening, "1,2"; scale: times 1080p (1.5 with CLEAN_WIDTH=2880). Runs beside `follow`. Alone:
    modal run fastreel.py::openings --work /vol/<work folder> --matches 1,2."""
    few_threads(8)
    W = work; by = time.time() + float(os.environ.get('REEL_SEARCH_LIMIT') or PORTRAITS_BY)
    vol.reload(); env = home(W); M = f'{W}/match'
    idents = sorted(f'{M}/{x}' for x in os.listdir(M) if x.startswith('ident-m') and x.endswith('.json') and x[7:-5].isdigit())
    bare = {'PORTRAIT_NAMES': '0', 'PORTRAIT_PROOF': f'{M}/portraits-sure.json'} if look_on(request_of(M)) and not four_names(json.load(open(f'{M}/match-1.json'))) else {}      # no name can be shown: the proof of the portraits stands alone
    for x in ('portraits-sure', 'portraits-film'):          # of an earlier run
        if os.path.exists(f'{M}/{x}.json'): os.remove(f'{M}/{x}.json')
    t, log = sh(['python', '-u', '/root/hl/portrait.py', M, f'{W}/clean4k.mp4', f'{M}/portraits.json', *idents], env=dict(env, **bare, PORTRAIT_FALLBACK=f'{M}/faces-chosen.json', PORTRAIT_FACES=f'{M}/portraits-faces.json')); said = [l for l in log.splitlines() if l.startswith('portrait')]
    went = []
    if look_on(request_of(M)): t2, more, went = portraits_of_film(W, env, by); t += t2; said += more
    vol.commit()
    done = list(opening.map([(W, int(m), tall, scale, grade) for m in matches.split(',') if m for tall in (False, True)])); vol.reload(); which = openings_as_pairs(M, done); vol.commit()
    return {'portraits': t, 'log': said, 'openings': done, 'which': which, 'went': {'portraits': went, **openings_went(done)}}


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=8192, timeout=1800)
def opening_hits(work: str):
    """Three hard hits of the clips before the opening of the reel, when the job is sure of three (opening_shots.py). It needs the tracks and the points, so it runs after `follow`.
    It never stops the job: the opening then starts with its title. Only the opening with the players gets them: the card stays as it is. -> what it did"""
    few_threads(4)
    W = work; vol.reload(); env = home(W); files = [f'{W}/match/versus-m1-{k}.mp4' for k in ('wide', 'tall')]
    if not all(os.path.exists(f) and os.path.exists(f[:-4] + '.json') for f in files): return 'no opening with a list of its beats'
    try:
        if not all(json.load(open(f[:-4] + '.json')).get('kind') == 'players' for f in files): return 'no opening with the players: no shots'
        _, log = sh(['python', '/root/hl/opening_shots.py', W, *files], env=env)
    except Exception as e: print('opening: the shots failed, it starts with its title:', str(e)[-600:], flush=True); return f'no shots: {type(e).__name__}: {str(e)[-200:]}'
    vol.commit(); return [l[6:] for l in log.splitlines() if l.startswith('SHOTS ')]


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=16384, timeout=1800, max_containers=8)
def opening(job):
    """One opening for one match and one layout, with the voice: with the look on the way of open_with_look, else versus.py, in 4K, from the portraits of portrait.py."""
    few_threads(8)
    W, m, tall, scale, grade = job
    vol.reload(); env = home(W); M = f'{W}/match'; out = f"{M}/versus-m{m}-{'tall' if tall else 'wide'}.mp4"

    def faces(env):
        kf4k = f'{M}/kf4k'; os.makedirs(kf4k, exist_ok=True)
        F = json.load(open(f'{M}/portraits.json')); T = [float(x) for x in open(f'{M}/kf_times.txt')] if F else []      # no face, no need for the times of the stills
        for lst in F.values():
            for o in lst[:1]:
                if 'no' in o: continue          # no portrait, and why (portrait_search.py)
                p = f"{kf4k}/{o['f']}"
                if not o.get('hi') and not os.path.exists(p):      # a choice of faces.py: its 4K frame
                    sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-ss', f"{T[int(o['f'][:6]) - 1]:.3f}", '-i', f'{W}/clean4k.mp4', '-frames:v', '1', '-q:v', '2', p])
        env = dict(env, CUTOUT='birefnet-general-lite', KF4K=kf4k, SCALE=str(scale), **({'GRADE': grade} if grade else {}), **({'TALL': '1'} if tall else {}))
        return sh(['python', '/root/hl/versus.py', f'{M}/match-{m}.json', f'{M}/portraits.json', f'{M}/kf', '/tmp/v.mp4'], env=env)
    if look_on(request_of(M)): t, log, went, how = open_with_look(W, m, tall, env)
    else:
        t, log = faces(env); went, how = told(log), 'faces'; sh(['cp', '/tmp/v.mp4', out])
        if os.path.exists(out[:-4] + '.json'): os.remove(out[:-4] + '.json')          # the list of an opening with the look
    vol.commit()
    return m, tall, t, [l for l in log.splitlines() if l.startswith(('portrait', 'voice', 'wrote'))], went, how


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=16384, timeout=1800, max_containers=30)
def render_part(job):
    """One part of the reel (render.py), from the 4K clean file. -> its file, the seconds, and its ways out: each line of reel_colour.py that says why it has the house tone after all, and what render.py says (`told`)"""
    few_threads(8)
    W, seg, tall, scale = job
    vol.reload(); env = home(W); out = seg[:-5] + '.mp4'
    env.update(SCALE=str(scale), HIRES=W, CACHE='/tmp/cache', COUNTER='0', SRMIX='0')      # SRMIX: no upscale model (sr.py) here, it needs torch and its file. A 4K film never asks for it; a 1080p film of 30 pictures a second did, and its replays failed
    if tall: env.update(TALL='1', TALL_FOLLOW='1')
    env.update(final_env(W, scale))
    t, log = sh(['python', '-u', '/root/hl/render.py', f'{W}/proxy.mp4', seg, '/tmp/part.mp4'], env=env)
    sh(['cp', '/tmp/part.mp4', out]); vol.commit()
    return os.path.basename(out), t, *[l for l in log.splitlines() if l.startswith(HOUSE)], *told(log)


def request_of(M):
    try: return json.load(open(f'{M}/request.json'))
    except (OSError, ValueError): return {}


def film_start(M):
    """When the film began, for the clock of the reel (stamp.py): the request's "film_start" (ISO, with its offset), or
    what the camera wrote into the file (an iPhone: com.apple.quicktime.creationdate, the time at the court with its
    offset). '' when neither is there: the reel then has no clock, which is better than a wrong one."""
    req = request_of(M)
    if req.get('film_start'): return str(req['film_start'])
    v = '/vol/' + req['video'].lstrip('/') if req.get('video') else None
    if not v or not os.path.exists(v): return ''
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format_tags=com.apple.quicktime.creationdate', '-of', 'csv=p=0', v], capture_output=True, text=True)
    return r.stdout.strip().split('\n')[0].strip()


def corner_env(W):
    """What the corner of each point needs (scorebox.py): the mark of the reel always (the owner, 6 December 2026: a clip taken
    into TikTok or Instagram still says where it came from); the time of day when the film says when it began."""
    return dict(MISSING='skip', MARK='1', CLOCK_START=film_start(f'{W}/match') or '', FILM=f'{W}/film.json', STRETCHES=f'{W}/match/stretches.json')


def score_sets(W):
    """The set box (5 December 2026) when the job has the sets: the score file, or '-'. A fast reel has no box, also when an old file is still there."""
    return f'{W}/match/score-sets.json' if os.path.exists(f'{W}/match/score-sets.json') and not is_fast(request_of(f'{W}/match')) else '-'


def master4k(W, scale): return scale >= 2 and bool(request_of(f'{W}/match').get('master4k'))


def final_env(W, scale):
    """The parts as they go out: render.py draws the corner and makes the 1080p picture in its one encode, and the finish only
    joins them (25 December 2026: two more encodes of the whole reel took 400 of the 445 s of the finish). With a 4K master
    asked for the parts stay at full size, and the finish encodes as before."""
    return {} if master4k(W, scale) else dict(corner_env(W), FINAL=f'{W}/match/points.json', FINAL_SCORE=score_sets(W))


HOUSE = 'colours: the house tone'      # how a line of reel_colour.py begins when a part does not get the colours of its clip
DRAWN = 'corner drawn'       # the comment in a part that render.py made as it goes out (scorebox.TAG)
GRID = 'setts=pts=round((PTS-STARTPTS)*TB*30000/1001)*1001/30000/TB:dts=round((DTS-STARTPTS)*TB*30000/1001)*1001/30000/TB'      # the times of a copied picture, on whole pictures, the first one at 0


def parts_final(work):
    """Has every part of the join its corner and the size of the reel already?"""
    parts = [l.strip()[6:-1] for l in open(f'{work}/list.txt') if l.strip().startswith("file '")]
    tag = lambda p: subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format_tags=comment', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout
    return bool(parts) and all(DRAWN in tag(p) for p in parts)


def keeps_old(work):
    """Are the parts on the volume all of the older way (at SCALE, no corner)? A job that began before 25 December 2026 has them, or one whose request
    lost its "master4k". A part that is missing is then drawn the same way, and the finish encodes as before: that is less work than all
    parts again on this one machine. One final part among them is enough for the new way: reel_points.py then draws the older ones again."""
    tag = lambda p: subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width:format_tags=comment', '-of', 'csv=p=0', p], capture_output=True, text=True)
    said = [r.stdout for r in (tag(f'{work}/{f}') for f in sorted(os.listdir(work)) if f[:2].isdigit() and f.endswith('.mp4') and '.part.' not in f) if not r.returncode and r.stdout.strip()]
    return bool(said) and not any(DRAWN in x for x in said)


@app.function(image=image, volumes={'/vol': vol}, cpu=8, memory=8192, timeout=1800, max_containers=2)
def finish_layout(job):
    """One layout: the parts joined (reel_points.py), the crowd, the level, the music. The parts come with their corner and at
    1080p (final_env), so no picture is encoded here; older or full-size parts get both here. The tall layout also
    makes share.mp4, the public version (share.py): the pictures of tall.mp4 before the end card, copied and not encoded
    again, over the sound of the join (the match sound only), whatever music and crowd the player chose."""
    few_threads(8)
    W, tall, music, crowd, scale = job
    vol.reload(); env = home(W); M = f'{W}/match'; H = '/root/hl'; k = 'tall' if tall else 'wide'
    work = f"{M}/{'reel-tall' if tall else 'reel'}"; times = {}
    env.update(SCALE=str(scale), HIRES=W, VERSUS=f'{M}/versus-m1', CHEER_AT='slowmo', COUNTER='0', SRMIX='0')      # SRMIX: as in render_part
    if tall: env.update(TALL='1', TALL_FOLLOW='1')
    if not keeps_old(work): env.update(final_env(W, scale))       # a part that has to be drawn here comes out as the others
    # Every part was drawn by this job from the plan beside it; the code in the image can carry a newer time than the
    # part, and reel_points.py would then draw every part again on this one machine.
    now = time.time()
    for f in os.listdir(work):
        if f.endswith('.mp4'): os.utime(f'{work}/{f}', (now, now))
    drawn = lambda: {f: os.stat(f'{work}/{f}').st_mtime_ns for f in os.listdir(work) if f.endswith('.mp4')}; before = drawn()
    times['join'], log = sh(['python', f'{H}/reel_points.py', f'{W}/proxy.mp4', f'{M}/points.json', f'{M}/match-1.json', work, f'/tmp/{k}.mp4'], env=env)
    went = told(log) + [way_out('colours', 'the house tone', l) for l in log.splitlines() if l.startswith(HOUSE)]      # of a part that the join drew again
    if any(r['step'] == '4K source' for r in went): times['soft'] = [f'{os.path.basename(work)}/{f}' for f, at in sorted(drawn().items()) if at != before.get(f)]      # the parts that it drew: a run with "strict" takes them away
    if not film_start(M): went.append(way_out('clock', 'no time of the day in the corner', 'neither the request nor the film says when it began'))
    join = f'/tmp/{k}.mp4'          # the parts with their own sound: the sound of share.mp4
    if crowd: times['crowd'], _ = sh(['python', f'{H}/cheers.py', join, work, f'{M}/points.json', f'{ASSETS}/cheers', f'/tmp/{k}-c.mp4'], env=env)
    else: os.replace(join, f'/tmp/{k}-c.mp4'); join = f'/tmp/{k}-c.mp4'         # the player chose no crowd: the match sound only
    looked = os.path.exists(f'{work}/look.json')          # look_mix.py sets the level and lays the music, both at once
    if looked: sh(['cp', f'/tmp/{k}-c.mp4', f'/tmp/{k}-n.mp4'])
    else: times['level'], _ = sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', f'/tmp/{k}-c.mp4', '-c:v', 'copy', '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-ar', '48000', '-c:a', 'aac', '-b:a', '192k',
                            '-movflags', '+faststart', f'/tmp/{k}-n.mp4'])
    src = f'/tmp/{k}-n.mp4'
    # The corner of each point, before the music. scorebox.py draws it at full size, or copies the pictures when every part has it.
    times['corner'], _ = sh(['python', f'{H}/scorebox.py', src, work, f'{M}/points.json', score_sets(W), f'/tmp/{k}-s.mp4', '16'], env=dict(env, **corner_env(W)))
    src = f'/tmp/{k}-s.mp4'
    if looked: times['mix'], times['track'], src = look_finish(W, k, src, music, env, went)
    elif music != 'none':
        name, menv = track_of(music); times['track'] = [name, menv]
        times['music'], _ = sh(['python', f'{H}/music.py', src, work, f'{M}/points.json', f'{ASSETS}/{name}', f'/tmp/{k}-m.mp4'], env=dict(env, **menv))
        src = f'/tmp/{k}-m.mp4'
    import sys; sys.path.insert(0, H); import film_clips, share
    size = '1080:1920' if tall else '1920:1080'
    enc = ['-vf', f'scale={size}:flags=lanczos{film_clips.TO709}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', *C709]
    keys = []
    if tall:
        if os.path.exists(f'{W}/share.mp4'): os.remove(f'{W}/share.mp4')      # a share.mp4 of an earlier run never passes for this one
        keys = share.key_args(share.body(work)[0])      # the first picture of the end card: a key frame
    # Final parts are the 1080p reel already, and each one starts with a key frame, so the end card does too. A part starts where the sound of the one
    # before it ends, a piece of a picture late; the encode put each picture on the 1001/30000 s grid of the reel, and the copy does so with its times (GRID).
    # The join starts its first picture 0.021 s after the sound: counted from that picture, the reel starts at 0 (it was one whole picture late, 0.033 s).
    how = ['-c:v', 'copy', '-bsf:v', GRID] if parts_final(work) else [*enc, *keys]
    times['1080p'], _ = sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', src, *how, '-c:a', 'copy', '-movflags', '+faststart', f'/tmp/{k}-1080.mp4'])
    out = f'{W}/{k}.mp4'; sh(['cp', f'/tmp/{k}-1080.mp4', out])
    if looked: a = time.time(); times['checks'] = look_check(W, k, out); times['check'] = round(time.time() - a, 1)
    # The 4K master, only when the request asks ("master4k"). The owner, 6 December 2026, after both: the faces are
    # sharp in the 1080p reel, and the 4K file (0.6 to 2.3 GB) adds little. The parts are still drawn at SCALE 2 from
    # the 4K film: that is where the sharp faces of the 1080p reel come from.
    if master4k(W, scale):
        times['4k'], _ = sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', src, '-c', 'copy', '-movflags', '+faststart', f'/tmp/{k}-4k.mp4'])
        sh(['cp', f'/tmp/{k}-4k.mp4', f'{W}/{k}-4k.mp4'])
    elif os.path.exists(f'{W}/{k}-4k.mp4'): os.remove(f'{W}/{k}-4k.mp4')     # a master of an earlier run never passes for this one
    if tall:
        sheet(out, f'{W}/sheet-tall.jpg')
        # The public version. When it fails, tall.mp4 and wide.mp4 still go out; reel.json then says "share": false,
        # and the daily post skips the reel ("no public version").
        a = time.time()
        try:
            how, secs = share.cut(work, join, f'/tmp/{k}-1080.mp4', '/tmp/share.mp4', enc)
            sh(['cp', '/tmp/share.mp4', f'{W}/share.mp4']); times['share'] = [how, secs, round(time.time() - a, 1)]
        except Exception as e:
            times['share'] = f'failed: {str(e)[-300:]}'; print('share.mp4', times['share'], flush=True)
    vol.commit()
    if went: times['ways_out'] = went
    return k, times, round(duration(out), 2)


def sheet(video, out, step=3.0):
    """One frame every 3 s of a finished reel on one sheet, to look at (as the person's sheet of 24 November)."""
    import numpy as np, cv2
    w, h = (480, 270) if 'wide' in os.path.basename(video) else (270, 480); cols = 8 if w > h else 12
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', video, '-vf', f'fps=1/{step},scale={w}:{h}', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).copy()
    for i, f in enumerate(fr): cv2.putText(f, f'{i * step + step / 2:.1f}s', (4, h - 8), 0, 0.55, (255, 255, 255), 2)
    t = list(fr)
    while len(t) % cols: t.append(np.zeros_like(t[0]))
    cv2.imwrite(out, np.vstack([np.hstack(t[i:i + cols]) for i in range(0, len(t), cols)]), [cv2.IMWRITE_JPEG_QUALITY, 82])


# ---------------------------------------------------------------- the job

class Report:
    """Progress for each match of the upload: a POST to Kicksmash, or a line on stdout in a dry run."""

    def __init__(self, req, total_min):
        self.req, self.t0, self.total = req, time.time(), total_min

    def post(self, body, retries=None, delays=(2, 5, 10, 20), sleep_fn=None):
        if self.req.get('dry'):
            print('POST /api/reel/report', json.dumps({k: v for k, v in body.items() if k != 'token'} | ({'token': '<new token>'} if 'token' in body else {})), flush=True); return 'dry'
        import urllib.error, urllib.request
        url = os.environ['KICKSMASH_URL'].rstrip('/') + '/api/reel/report'
        payload = json.dumps(body).encode()
        headers = {'Authorization': f"Bearer {self.req.get('report', '')}", 'Content-Type': 'application/json'}
        what = 'failed' if 'failed' in body else 'progress ' + str(body['progress'].get('step')) if 'progress' in body else 'reel'
        critical = ('token' in body) or ('failed' in body)
        attempts = int(retries) if retries is not None else (5 if 'token' in body else 3 if critical else 1)
        _sleep = sleep_fn or time.sleep
        got = None
        for i in range(max(1, attempts)):
            req = urllib.request.Request(url, data=payload, method='POST', headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    got = r.status
                    break
            except urllib.error.HTTPError as e:
                got = f'failed: HTTP {e.code}'
                if e.code < 500 or i + 1 >= attempts:
                    break
            except Exception as e:
                got = f'failed: {str(e)[:120]}'
                if i + 1 >= attempts:
                    break
            _sleep(delays[min(i, len(delays) - 1)])
        print('POST', body.get('code'), what, '->', got, flush=True)
        return got

    def fail(self, why):
        for m in self.req.get('matches', []): self.post({'code': m['code'], 'failed': why})

    def step(self, step, waiting=None, pct=None):
        pct = pct or DONE[step]; spent = (time.time() - self.t0) / 60
        left = 0 if waiting or pct >= 100 else max(1, round(max(self.total - spent, spent * (100 - pct) / max(pct, 1))))
        for m in self.req['matches']:
            progress = {'pct': pct, 'minutesLeft': left, 'step': step}
            # the page reads names.json and the faces from the reel host while the job waits
            # a dry run has no upload: its names go to reels/test (run_make), so the line says the same
            if waiting: progress.update(waiting=waiting, host=os.environ['REELS_HOST'], upload=self.req.get('upload') or 'test')
            self.post({'code': m['code'], 'progress': progress})
        print(f'STEP {step} {pct}% after {spent:.1f} min', flush=True)


def teams_from_zero(req):
    """The engine counts the two teams 0 and 1. Kicksmash sends 1 and 2 (`fastReelStart`), a person may write "a" and
    "b": each becomes 0 and 1, in place. On 25 November 2026 the first real start sent 1 and 2, team 0 was empty, and
    the opening and the tracker failed. A player with no team keeps the word "no_team": the names of the score box ask for it (score_bridge.teams_of_rows).
    Pure but for the change in place."""
    for m in req.get('matches', []):
        for p in m.get('players', []):
            if p.get('team') is None or not str(p['team']).strip(): p['no_team'] = True
        seen = sorted({str(p.get('team')).lower() for p in m.get('players', [])})
        to = {seen[0]: 0, seen[1]: 1} if len(seen) == 2 else {}
        for p in m.get('players', []): p['team'] = to.get(str(p.get('team')).lower(), p.get('team'))
    return req


@app.function(image=image, volumes={'/vol': vol}, secrets=SECRETS, cpu=1, memory=2048, timeout=MAKE_LIMIT)
def make(req):
    """The whole fast reel (`run_make`). A step that fails tells Kicksmash, for each match of the upload, before the
    error goes on: the page then says the reel did not work, and the note desk looks at why (25 November 2026: the
    first real start failed, and the page waited for a reel that never came). Before any work it looks at the ffmpeg of the image (`pinned_ffmpeg`)."""
    few_threads(1)
    try:
        pinned_ffmpeg()
        return run_make(req)
    except Exception as e:
        Report(req, 0).fail(f'{type(e).__name__}: {str(e)[-240:]}')
        raise


POINT_CLIPS, POINT_SECONDS = 8, 200.0      # the reel's rallies from the point finder: as many as refine_fastreel_points keeps, and no longer
RALLY_MIN = 1.0                            # a shorter rally is no clip: fast_points.py needs room between the serve and the dead ball


def broken_clip(r, film=None):
    """(the clip of the point finder as (start, end, serve, dead ball, sureness), None), or (None, why it cannot be used). film: the seconds of the film,
    when they are known. A clip that hangs over the start or the end of the film is cut there; the last 0.1 s stay out, so no picture is missing. Pure."""
    try: a, b, s, d, sure, score = [float(x) for x in (*r['clip'], r['serve_t'], r['end_t'], r['confidence'], r['score'])]
    except (KeyError, TypeError, ValueError) as e: return None, f'clip {str(r)[:120]}: not the shape of a clip ({type(e).__name__})'
    name = f'clip {a:.2f} to {b:.2f}, serve {s:.2f}, end {d:.2f}'
    if not all(math.isfinite(x) for x in (a, b, s, d, sure, score)): return None, f'{name}: not a number'
    a, b, s, d = [round(x, 2) for x in (max(a, 0.0), b if film is None else min(b, film - 0.1), s, d)]
    if a <= s < d <= b and d - s < RALLY_MIN: return None, f'{name}: a rally of less than {RALLY_MIN:.0f} s'
    return ((a, b, s, d, sure), None) if a <= s < d <= b else (None, f'{name}: not in this order, or not in the film')


def warm_up_of(req):
    """The parts of the film that the request calls a warm-up, as [[from, to], ...] in seconds of the film, or [] when it names none. A value of
    another shape, also null, is an error and not an empty list: a reel must not show a warm-up because one number was wrong. Pure."""
    if not req or 'warm_up' not in req: return []
    W = req['warm_up']
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    if not isinstance(W, list) or not all(isinstance(w, (list, tuple)) and len(w) == 2 and num(w[0]) and num(w[1]) and 0 <= w[0] < w[1] for w in W):
        raise ValueError(f'"warm_up" in the request must be a list of [from, to] in seconds of the film, 0 <= from < to: {str(W)[:120]}')
    return [[float(a), float(b)] for a, b in W]


def found_start(r, points):
    """Where the point finder found the rally `r` of its reel first, before the ball corrected the serve (rally_times.py): "found_s" of its point, or its serve when the ball was not asked.
    The finder copies both times of the point into the rally, so its point is the one with the same two, both rounded as the plan has them. None: there is no such point, or more than one, or its
    "found_s" is no time. Then nobody knows the start, and the rally gets no score box (honest.count_row). Pure."""
    def time_of(x):
        try: x = round(float(x), 2)
        except (TypeError, ValueError, OverflowError): return None
        return x if math.isfinite(x) else None
    both = lambda q: (time_of(q.get('serve_t')), time_of(q.get('end_t')))
    P = [p for p in points if isinstance(p, dict) and both(p) == both(r)]
    if len(P) != 1: return None
    first = P[0].get('found_s') or [r['serve_t']]
    return time_of(first[0]) if isinstance(first, (list, tuple)) else None


def stretches_of_points(found, clips=POINT_CLIPS, seconds=POINT_SECONDS, warm_up=()):
    """The film's plan from the output of point_finder.py: its best rallies (score: length times sureness), at most `clips` and `seconds`, in the
    order of the film. A stretch is the finder's own clip (2 s before the serve to 3 s after the dead ball, never into the point beside it), and it
    never runs over the next stretch. "serves": the serve and the dead ball of each stretch, film seconds. "found": where the finder found each of them first
    (`found_start`; None: nobody knows it, and that rally has no score box): the row of the count of the score stands there (honest.count_row). A clip that cannot be right is left out and
    the others stay: a broken one (`broken_clip`), one longer than `seconds`, and one whose rally is in play at the same time as a better one.
    "bad_clips" says why, when there is one. warm_up (`warm_up_of`): a rally whose serve is in one of these parts of the film is no clip, however good;
    the plan then keeps the parts ("warm_up") and the serves it left out ("in_warm_up"). Pure."""
    kept, bad, good, total, out = [], [], [], 0.0, []
    for r in found.get('reel') or []:
        c, why = broken_clip(r, found.get('film_s'))
        if c and any(a <= float(r['serve_t']) < b for a, b in warm_up): out.append(c[2])      # the serve as the finder wrote it: c has it rounded for the cut
        elif c: good.append(((float(r.get('proved') or 0), float(r['score'])), (*c, found_start(r, found.get('points') or []))))
        else: bad.append(why)
    for _, c in sorted(good, key=lambda x: x[0], reverse=True):
        a, b, s, d, *_ = c
        if len(kept) >= clips: break
        if total + b - a > seconds:
            if b - a > seconds: bad.append(f'clip {a:.2f} to {b:.2f}: longer than {seconds:.0f} s')
            continue
        if any(s < k[3] and k[2] < d for k in kept): bad.append(f'clip {a:.2f} to {b:.2f}: a better clip has a rally at the same time'); continue
        kept.append(c); total += b - a
    kept.sort(key=lambda k: k[2]); S = [[max(k[0], kept[i - 1][3]) if i else k[0], k[1]] for i, k in enumerate(kept)]
    for x, y in zip(S, S[1:]): x[1] = min(x[1], y[0])
    return {'plan': 'points', 'rallies': len(found.get('points') or []), 'stretches': S, 'serves': [[k[2], k[3]] for k in kept], 'found': [k[5] for k in kept], 'sure': [k[4] for k in kept], **({'bad_clips': bad} if bad else {}),
            **({'warm_up': [list(w) for w in warm_up], 'in_warm_up': sorted(out)} if warm_up else {})}


def why_not_exact(rep):
    """The reasons of a report of `court_exact` without an exact court: its own when it ran and refused, else why it did not run."""
    ex = rep.get('exact') or {}
    return ex['why'] if ex.get('status') == 'failed' and ex.get('why') else [f"{rep.get('reason')}: {rep.get('detail')}"]


def points_ways_out(why, M, exact):
    """Why the point finder gave no plan, and which step it was: without an exact court it never began."""
    late = None
    if not os.path.exists(f'{M}/court.json'):
        try: rep = (exact() if exact else None) or {}
        except Exception as e: rep = {'reason': 'failed', 'detail': f'{type(e).__name__}: {e}'}
        if rep.get('status') != 'ok' or (rep.get('court') or {}).get('accuracy') != 'exact': late = '; '.join(why_not_exact(rep))
    return [way_out('court' if late or why == 'no_exact_court' else 'point finder', 'the rallies by the sound of the film alone', late or why)]


def points_plan(video, M, exact, warm_up=()):
    """(the plan of the point finder, None), or (None, why the job uses the sound plan). It never stops the job. warm_up: `warm_up_of`, or a call that gives it: it is asked after the finder, so the job
    waits for the score module only when it needs its answer."""
    try:
        import film_clips
        if os.path.exists(f'{M}/court.json'): court = json.load(open(f'{M}/court.json'))
        else: rep = (exact() if exact else None) or {}; court = rep.get('court') or {} if rep.get('status') == 'ok' else {}      # as court_of
        if court.get('accuracy') != 'exact': return None, 'no_exact_court'
        found = answer_of(film_points.spawn(video, court, M, time.time() + POINTS_WAIT - BALL_STOP), POINTS_WAIT, 'film_points'); vol.reload(); ball, times = ball_counts(found), times_counts(found)
        if ball: print('the ball in the pauses:', json.dumps(ball), flush=True)
        if times: print('the times of the rallies:', json.dumps(times), flush=True)
        if found.get('strange_film'): return None, f"strange_film: {found['strange_film']}"
        plan = stretches_of_points(found, warm_up=warm_up() if callable(warm_up) else warm_up); bad, out = plan.get('bad_clips') or [], plan.get('in_warm_up') or []
        if bad: print('clips of the point finder left out:', bad, flush=True)
        if out: print('rallies of the warm-up left out, their serves:', out, flush=True)
        if not plan['stretches']: return None, f'no_rally_after_warm_up: all {len(out)} usable rallies are in the warm-up of the request' if out else f'no_usable_clip: {len(bad)} left out, the first: {bad[0]}' if bad else 'no_sure_rally'
        film_clips.checked(plan['stretches'])
        return dict(plan, points_s=found.get('seconds'), **({'ball': ball} if ball else {}), **({'times': times} if times else {})), None
    except Exception as e: return None, f'failed: {type(e).__name__}: {str(e)[-300:]}'


def clip_points(plan, stretches, film):
    """match/plan-points.json for fast_points.py: the serve and the dead ball of each clip on the clock of the clean file. Pure."""
    return {f'c{n}': {'serve_t': round(a + s - f, 2), 'dead_t': round(a + d - f, 2), 'sure': c}
            for n, ((s, d), c, (a, _), (f, _)) in enumerate(zip(plan['serves'], plan['sure'], stretches, film))}


# The score module: its two phases with a model, each on a machine of its own beside the job, and what needs no model (phase 3 and the cost). The keys of the two transports that pay are on the first two only.
SCORE_LIMIT = 7200      # s for each of the two phases. The program is stopped SCORE_STOP before: its end, the sweep after it and the last save need that time
SCORE_STOP = 300
SCORE_KEY = [modal.Secret.from_name('anthropic-secret'), modal.Secret.from_name('runner-secret')]


def score_claims():
    """Who counts which film now (score_door.Claim): the one thing here that all machines share and that can look and write in one step. The volume cannot: each machine has its own view of it. Made at the first request with "score_chain"."""
    return modal.Dict.from_name('kicksmash-score-claims', create_if_missing=True)


def score_save():
    """vol.commit(), while the module still writes -> None, or the words of the error when it ended in the one of files that are open. By the documentation of modal.Volume only a reload minds those ("volume busy"), and by its client
    `commit` saves first and may reload after that: so the save is done by then. No run has shown that yet, so who calls this counts these ends apart (score_door.Watch). Any other error is a save that failed."""
    try: vol.commit()
    except RuntimeError as e:
        if not any(x in str(e).lower() for x in ('open files', 'volume busy')): raise
        return str(e)


def score_step(what, video, D, finder=None, cores=2, limit=600, job=None):
    """One call of the module on this machine. What it spends is on the volume while it works (score_door.guarded), so a machine that is stopped or lost does not hide it from the next start."""
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import score_door; pinned_ffmpeg()
    r = score_door.guarded(score_claims(), score_save, vol.reload, what, video, D, job, finder=finder, cores=cores, limit=limit); print(what, json.dumps(r)[:600], flush=True)
    return r


@app.function(image=score_image, volumes={'/vol': vol}, secrets=SCORE_KEY, cpu=8, memory=16384, timeout=SCORE_LIMIT)
def score_phase1(video, D, job=None): return score_step('phase1', video, D, cores=8, limit=SCORE_LIMIT - SCORE_STOP, job=job)


@app.function(image=score_image, volumes={'/vol': vol}, secrets=SCORE_KEY, cpu=8, memory=8192, timeout=SCORE_LIMIT)
def score_phase2(video, D, job=None): return score_step('phase2', video, D, cores=8, limit=SCORE_LIMIT - SCORE_STOP, job=job)


@app.function(image=score_image, volumes={'/vol': vol}, cpu=2, memory=4096, timeout=900)
def score_rest(what, video, D, finder=None): return score_step(what, video, D, finder)


SCORE_WAIT = MAKE_LIMIT - 6000      # s after the start of the job: it waits no longer for the module, and the steps after the wait still have their time (as POINTS_WAIT)


def score_door_of(req, P, M, t0):
    """The score module of this run, or None without "score_chain" in the request: then nothing here happens. The other rules that the module needs are checked before it is called, so nothing is
    paid for a reel that cannot show its count. One job at a time counts a film: the claim is on the film and on the work folder, and a second job makes its reel without a box. A count of an earlier run goes aside (score-count.before.json): a module that fails now must not leave an old score in the reel."""
    if req.get('score_chain') is None: return None
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import score_door
    D = f"{P['W']}/score"; os.makedirs(D, exist_ok=True)
    own = str(req.get('score_dir') or '').strip() or next((f for f in SCORE_FILES if os.path.exists(f'{M}/{f}')), None)
    why = f'the score comes from {own}, so the module was not asked' if own else score_door.refused(req['score_chain']) or next((w for bad, w in (
        (not req.get('whole'), 'only a whole film has a running score'), (is_fast(req), 'a fast reel knows nobody, so it has no score box'), (len(req['matches']) != 1, 'the upload has more than one match, and a count is of one'),
        (req.get('plan') != 'points' or req.get('stretches'), 'the count needs the rallies of the point finder ("plan": "points")')) if bad), None)
    if not own and os.path.exists(f'{M}/score-count.json'): os.replace(f'{M}/score-count.json', f'{M}/score-count.before.json')
    claim = None
    if not why:
        try: claim = score_door.Claim(score_claims(), [os.path.realpath(P['video']), D]); why = claim.take()
        except Exception as e: why = f'nobody can say whether another job counts this film now ({type(e).__name__})'
    if not why: write_json({k: v for k, v in req.items() if k != 'report'}, f'{D}/request.json')      # after the claim: the folder can be at work for another job
    if why: print('the score module is not called:', why, flush=True)
    return score_door.Door({'phase1': score_phase1, 'phase2': score_phase2, 'rest': score_rest}, P['video'], D, t0 + SCORE_WAIT, answer_of, lambda w: warm_up_of({'warm_up': w}), why, bool(own), None if why else claim)


def score_from(door, req, M):
    """After the clips and the players: waits for the module and puts its count where `count_of_film` reads it, as a file of "score_dir". Anything wrong: no count, and `door.why`."""
    box = door.count(f'{M}/point-finder.json')
    if not box: return
    vol.reload(); there = sorted(f for f in os.listdir(box) if f in (*SCORE_FILES, 'score-count.json')) if os.path.isdir(box) else []
    if there != ['score-count.json']: door.why = f'phase3: it must leave score-count.json and no other score file, and it left {there}'; return
    if seed_score_dir(dict(req, score_dir=box, score_count=True), M) != there: door.why = 'phase3: its score file could not be copied'; return
    req['score_count'] = True


def film_plan(M):
    """match/film-plan.json as it is on the volume, or {}."""
    try: return json.load(open(f'{M}/film-plan.json')) or {}
    except (OSError, ValueError): return {}


def points_file(req, W, M, film=None):
    """match/plan-points.json tells fast_points.py that the point finder chose the clips. It is there only when the start request asks for it now and
    the clips are cut from the finder's plan; else it goes away. It is made again from the plan each time, also for clips of an earlier run: a job can
    stop between the clips and this file. The commit is here: the steps after it can run after a restart. film: where each clip sits in the film."""
    pp = f'{M}/plan-points.json'; plan = film_plan(M)
    if req.get('plan') == 'points' and plan.get('plan') == 'points':
        if film is None and os.path.exists(f'{W}/film.json'): film = json.load(open(f'{W}/film.json')).get('clips')
        if film: write_json(clip_points(plan, json.load(open(f'{M}/stretches.json'))['stretches'], film), pp)
    elif os.path.exists(pp): os.remove(pp)      # of an earlier run
    vol.commit()


def cut_list(plan):
    """The stretches of a plan, checked, or an error that says which plan is wrong and how."""
    import film_clips
    if not plan.get('stretches') and plan.get('plan') == 'longest': raise RuntimeError(f"the sound of the film gave no stretch to make a reel of ({plan.get('rallies')} points heard)")
    try: return film_clips.checked(plan.get('stretches') or [])
    except (TypeError, ValueError) as e: raise RuntimeError(f"the plan \"{plan.get('plan')}\" cannot be cut: {e}")


def whole_film(P, W, M, R, req=None, exact=None, door=None):
    """The step "clips" for a whole film: scored stretches when `prefer_scored_clips` + solved score files exist
    (eliminating warm-up and guaranteeing 100% live running score boxes), explicit `req['stretches']`, the point finder's
    rallies ("plan": "points"; `exact` gives the report of court_exact), or `film_sound`. door: the score module of this
    run (score_door.Door), whose first phase can say where the warm-up is."""
    import sys; sys.path.insert(0, '/root/hl'); import film_clips, score_bridge
    a = time.time(); fp = f'{M}/film-plan.json'
    plan = json.load(open(fp)) if os.path.exists(fp) else None
    req = req or {}
    if req.get('stretches'):
        eng_n = len((json.load(open(f'{M}/score-engine.json')).get('points') or [])) if os.path.exists(f'{M}/score-engine.json') else len(req['stretches'])
        plan = {'plan': 'request', 'rallies': max(eng_n, len(req['stretches'])), 'stretches': req['stretches']}
    elif req.get('prefer_scored_clips') and os.path.exists(f'{M}/score-engine.json') and os.path.exists(f'{M}/score-sets.json'):
        eng_d = json.load(open(f'{M}/score-engine.json'))
        sc_d = json.load(open(f'{M}/score-sets.json'))
        st_scored = score_bridge.select_scored_stretches(eng_d, sc_d, max_clips=int(req.get('scored_max_clips') or 6))
        if st_scored:
            plan = {'plan': 'scored', 'rallies': max(len(eng_d.get('points') or []), len(sc_d.get('points') or [])), 'stretches': st_scored}
    asked = req.get('plan') == 'points' and (plan or {}).get('plan') not in ('scored', 'request')
    if door and asked and (plan or {}).get('plan') == 'points': door.warm_up(req)      # the kept plan is compared with it
    warm = warm_up_of(req)
    if asked and (plan or {}).get('plan') == 'points':
        try:
            cut_list(plan)
            if (plan.get('warm_up') or []) != warm: raise RuntimeError(f"it has the warm-up {plan.get('warm_up') or []} and the request says {warm}")
        except RuntimeError as e: print('the kept plan is made again:', e, flush=True); plan = None
    if asked and (plan or {}).get('plan') != 'points':
        R.step('clips', pct=2); plan, why = points_plan(P['video'], M, exact, (lambda: warm_up_of(door.warm_up(req))) if door else warm)
        if not plan: print('point finder not used, the sound plan instead:', why, flush=True); stop_if_strict(req, points_ways_out(why, M, exact)); plan = dict(film_sound.remote(P['video']), points_why=why)
    if not plan or plan.get('plan') not in ('longest', 'request', *([] if is_fast(req) else ['scored']), *(['points'] if asked else [])):
        plan = film_sound.remote(P['video'])      # an older plan was the phone's
    json.dump(plan, open(fp, 'w')); vol.commit()
    S = cut_list(plan)
    print('film:', plan.get('plan'), plan.get('rallies'), 'points,', len(S), 'stretches,', round(sum(b - a_ for a_, b in S)), 's', flush=True)
    R.step('clips', pct=6)
    info = dict(probe(P['video']), half=req.get('clean_half') is True); sound = round(time.time() - a)      # clean_half: film_clips.half_rate
    parts = sorted(film_stretch.map([(P['video'], i, s, e, info, W) for i, (s, e) in enumerate(S)]), key=lambda p: p['i'])
    j = film_join.remote(W, S, info, parts)
    vol.reload(); points_file(req, W, M, j['film']); colour = colour_ways_out(W, info.get('trc'))
    bad = {p['i']: {k: p[k] for k in ('holes', 'silence') if k in p} for p in parts if p.get('holes') or p.get('silence')}; went = clips_ways_out(plan, bad) + colour
    return {'plan': plan.get('plan'), **{k: plan[k] for k in ('points_why', 'points_s', 'ball', 'times', 'sure', 'bad_clips', 'warm_up', 'in_warm_up') if k in plan}, **({'ways_out': went} if went else {}), 'sound': sound, 'read_s': plan.get('read_s'), 'rallies': plan.get('rallies'), 'stretches': len(S), 'parts': [p['seconds'] for p in parts], 'by': dict(collections.Counter(p.get('by', '?') for p in parts)),
            **({'damaged': bad} if bad else {}), 'join': {k: j[k] for k in ('clean4k', 'proxy', 'frames3')}}


# How long the step "court" waits for `court_exact` after the step "clips". The two start together; court_exact needs 8 to
# 12 minutes for a film of 85 to 120 minutes on the Mac, so 30 on a machine that is 2.5 times slower. No answer by then: the coarse court.
# The machine has 10 minutes more than the wait: so it is the job that gives up, with its own reason, and an answer in the last minute still counts.
EXACT_WAIT = 2400


@app.function(image=image, volumes={'/vol': vol}, cpu=4, memory=8192, timeout=EXACT_WAIT + 600)
def court_exact(video):
    """The exact court of a whole film (court_find.find_court_exact): its report. The frames for its rough court are those of the film
    report on the Mac (film_report.exact_frames): with other frames the same tool leaves out other times. It reads the film by seeking,
    one ffmpeg with 4 threads at a time, and no whole 4K picture comes into Python. The clock of its drift track is the film's."""
    few_threads(4)
    import sys, tempfile
    os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')      # before numpy: it counts the processors of the host, not ours
    sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import court_find, film_report
    vol.reload(); a = time.time(); log = lambda m: print(f'court {time.time() - a:4.0f} s {m}', flush=True)
    with tempfile.TemporaryDirectory() as td:      # it holds the whole frames of the steady check too: the drift track takes the same ones
        frames, why = film_report.exact_frames(video, td, keep=td)
        log(f'{len(frames)} frames of the steady range'); f = round(time.time() - a)
        rep = court_find.find_court_exact(video, frames, log=log, kept=td) if frames else {'status': 'not_sure', 'reason': 'no_frames', 'detail': why}
    rep.pop('_whole', None)
    return json.loads(json.dumps(dict(rep, seconds=round(time.time() - a), frames_seconds=f), default=float))


def write_json(doc, path):
    with open(path + '.tmp', 'w') as fh: json.dump(doc, fh)
    os.replace(path + '.tmp', path)


def answer_of(call, wait, name):
    """The answer of a step that was started with spawn. When there is none in `wait` seconds, nobody reads it any more: its machine stops."""
    try: return call.get(timeout=wait)
    except Exception as e:
        try: call.cancel()
        except Exception as c: print(f'{name}: cancel failed:', type(c).__name__, str(c)[-200:], flush=True)
        if str(e): raise
        raise TimeoutError(f'{name}: no answer in {wait} s ({type(e).__name__})') from e      # a time limit has no text of its own


def not_exact_here(court, why):
    """A court that was not measured on this film. An exact one is exact for its own film: here it is coarse, without its drift track (it has the
    times of that film) and without the numbers of its exact fit. Every other court stays as it is."""
    if court.get('accuracy') != 'exact': return court
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import court_file
    own = ('drift', 'pieces', 'cameras', 'camera_4k', 'usable_s', 'no_camera_s', 'err_floor_at', 'accuracy_cm', 'accuracy_at', 'uncertainty',
           'drift_ref_s', 'support', 'hidden_floor')
    return court_file.coarse({k: v for k, v in court.items() if k not in own}, why)


def once(call):
    """`call` with its answer, or its error, kept: the point finder and `court_of` both ask for the exact court."""
    kept = []
    def ask():
        if not kept:
            try: kept.append((call(), None))
            except Exception as e: kept.append((None, e))
        if kept[0][1]: raise kept[0][1]
        return kept[0][0]
    return ask


def court_of(req, M, exact=None):
    """The court lines of this film in match/court.json, and where they came from in match/court-source.json. A player
    puts the phone behind the glass by hand, so the lines belong to the film, not to the club (the owner, 27 November
    2026). In this order:
    - "request": the start request carries a court (a person drew it, README "court lines"). It is never exact (`not_exact_here`);
    - "found", with "accuracy": "exact": the camera measured on the film itself, with its drift track and its stated error.
      exact: a call that gives the report of `court_exact` (a whole film only: a phone's cut has no film time, and the
      drift track is in film time). Its report goes to match/court-exact.json;
    - "found", "coarse": court_find.py is sure of the court in this film's frames (match/kf/, after the step "clips"). "exact" says
      why the exact court is not there. The floor map of a found court also goes to match/court-H.json;
    - "place": the finder is not sure, so the store's courts/<place>.json, never exact; "reason" keeps the finder's reason, and
      missing.py turns it into court_not_found or phone_moved under the reel.
    No court at all stops the job with the finder's reason. A second run keeps what the first one chose."""
    src = f'{M}/court-source.json'
    if os.path.exists(src) and os.path.exists(f'{M}/court.json'): return json.load(open(src))
    if req.get('court'):
        court = not_exact_here(req['court'], 'a court in the request: nobody measured it on this film')
        write_json(court, f'{M}/court.json'); out = {'source': 'request', 'accuracy': court.get('accuracy')}
        write_json(out, src); return out
    no = {'status': 'not_run', 'why': ["not a whole film: a phone's cut has no film time"]}
    if exact is not None:
        a = time.time()
        try: rep = exact()
        except Exception as e: rep = {'status': 'not_sure', 'reason': 'failed', 'detail': f'{type(e).__name__}: {str(e)[-300:]}'}
        write_json(rep, f'{M}/court-exact.json'); court = rep.get('court') or {}; t = {'seconds': rep.get('seconds'), 'waited': round(time.time() - a)}
        if rep.get('status') == 'ok' and court.get('accuracy') == 'exact':
            write_json(court, f'{M}/court.json'); write_json({'H': court['H']}, f'{M}/court-H.json')
            out = {'source': 'found', **{k: court.get(k) for k in ('accuracy', 'accuracy_px', 'usable_s', 'no_camera_s', 'confidence')}, **t}
            write_json(out, src); return out
        no = {'status': 'failed', 'why': why_not_exact(rep), **t}
        stop_if_strict(req, court_ways_out({'source': 'found', 'exact': no}))      # before anything is written: the next run asks for the exact court again
    a = time.time()
    r = subprocess.run(['python', '/root/hl/court_find.py', f'{M}/kf/*.jpg', '--out', f'{M}/court.json', '--report', f'{M}/court-find.json',
                        '--debug', f'{M}/court-find.jpg'], capture_output=True, text=True)
    rep = json.load(open(f'{M}/court-find.json')) if os.path.exists(f'{M}/court-find.json') else {'status': 'not_sure', 'reason': 'failed', 'detail': (r.stdout + r.stderr)[-300:]}
    out = {'seconds': round(time.time() - a), 'confidence': rep.get('confidence'), 'reason': rep.get('reason'), 'detail': rep.get('detail'), 'exact': no}
    place = f"/vol/courts/{req['place']}.json" if req.get('place') else None
    if rep.get('status') == 'ok' and os.path.exists(f'{M}/court.json'):
        out['source'] = 'found'; out['accuracy'] = rep['court'].get('accuracy'); out['confidence'] = rep['court'].get('confidence', out['confidence'])      # what court.json says
        write_json({'H': rep['court']['H']}, f'{M}/court-H.json')
    elif place and os.path.exists(place):
        court = not_exact_here(json.load(open(place)), 'the court of the place: it was measured on another film')
        out['source'] = 'place'; out['accuracy'] = court.get('accuracy'); stop_if_strict(req, court_ways_out(out))      # before the court is written: the next run looks for its own court again
        write_json(court, f'{M}/court.json')
    else:
        raise RuntimeError(f"no court lines for this film: the finder is not sure ({rep.get('reason')}: {rep.get('detail')}), and the store has no courts/<place>.json")
    write_json(out, src)
    return out


def ball_again(M, p):
    """`fast_points.ball_replay_after`: the ball replay of a point, measured in the times that its clip has now."""
    import fast_points
    return fast_points.ball_replay_after(M, p)


def no_slow_parts(M):
    """A replay shows each second in two. When clean4k.mp4 has enough real pictures (`film_clips.real_slow`), nothing changes (byte-same plan). When it has the rate of the reel itself (30 a
    second, also in a container of 60; not `clean_half`), each real picture stands twice (`film_clips.slow_kind`, SLOW_UNDER_60): the replays stay and say so ('how'), the slow reactions go. All slow
    parts go, with a reason in `no_replay`, for a film of another rate, of an unknown one, with `clean_half`, or when SLOW_UNDER_60 is None. render.py goes by the same number
    (`film_clips.real_of`), so "twice" in reel.json is what it draws. -> summary or None."""
    import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import film_clips
    ST = json.load(open(f'{M}/stretches.json')); fps = film_clips.real_of(ST); half = bool(ST.get('half'))      # "real": without the pictures that stand twice in a film of 30 in a container of 60
    kind = film_clips.slow_kind(fps, half=half)
    if kind == 'real': return None
    has = f'{fps:.0f} pictures a second' if isinstance(fps, (int, float)) else 'an unknown number of pictures a second'; need = f'{film_clips.SHOWN / film_clips.SLOW:.0f}'
    pts = json.load(open(f'{M}/points.json'))
    if kind is None:
        why = f"clean_half: clean4k.mp4 has {has}, and a slow part needs {need}" if half else f'the film has {has}, and a slow part needs {need}' + (f', or {film_clips.SHOWN:.0f} to show each one twice' if film_clips.SLOW_UNDER_60 else '')
        gone = [p['id'] for p in pts['points'] if isinstance(p, dict) and p.get('replay') and p.get('id')]
        out = {k: sum(1 for p in pts['points'] if isinstance(p, dict) and p.pop(k, None)) for k in ('replay', 'react')}
        if gone: pts['no_replay'] = {**(pts.get('no_replay') or {}), **{i: why for i in gone}}      # reel.json says it (no_replay_of)
        with open(f'{M}/points.json.tmp', 'w') as fh: json.dump(pts, fh, indent=1)
        os.replace(f'{M}/points.json.tmp', f'{M}/points.json')
        return {'left_out': out, 'why': why}
    react_gone = sum(1 for p in pts['points'] if isinstance(p, dict) and p.pop('react', None)); kept = []
    for p in pts['points']:
        if isinstance(p, dict) and p.get('replay'): p['replay']['how'] = kind; kept.append(p.get('id'))
    with open(f'{M}/points.json.tmp', 'w') as fh: json.dump(pts, fh, indent=1)
    os.replace(f'{M}/points.json.tmp', f'{M}/points.json')
    return {'mode': kind, 'kept': kept, 'left_out': {'replay': 0, 'react': react_gone}, 'why': f'the film has {has}: a replay shows each picture twice'}


def plan_used(req, M):
    """What became of "plan": "points": {"asked", "used", "why" (always, when it is not the point finder's), "ball" and "times" (`ball_counts`, `times_counts`, when it is)}, or None when nobody asked. It reads the
    volume, not the memory of this run: the clips of film-plan.json, and plan-points.json, without which fast_points.py goes by the sound."""
    if req.get('plan') != 'points': return None
    p = film_plan(M); used = p.get('plan')
    if used == 'points' and (p.get('warm_up') or []) != warm_up_of(req): used, why = None, f"clips_kept: this work folder has its clips from an earlier run with the warm-up {p.get('warm_up') or []}, and the request says {warm_up_of(req)}"
    elif used == 'points' and os.path.exists(f'{M}/plan-points.json'): return {'asked': 'points', 'used': 'points', **{k: p[k] for k in ('ball', 'times') if p.get(k)}}
    elif used == 'points': used, why = None, 'no_points_file: the clips are of the point finder, but the sound chose the rallies in them'
    else: why = p.get('points_why') or {None: 'no_film_plan: nothing says how the clips were chosen', **({'request': 'stretches_in_request'} if req.get('stretches') else {}), **({'scored': 'scored_clips_first'} if req.get('prefer_scored_clips') else {})}.get(used, f'clips_kept: this work folder has its clips from an earlier run with the plan "{used}"')
    return {'asked': 'points', 'used': used, 'why': why}


# "reel": "fast" in the request: the reel as soon as it can be there. The step "players" (who.py and what it reads) does not run, so nobody is
# known: the reel has no names, no faces and no score box, as today when no name is sure. reel.json says it: "names": {"shown": false, "why": NO_NAMES}.
NO_NAMES = 'fast_reel'


def is_fast(req): return req.get('reel') == 'fast'


def reads_serves(req):
    """The request's switch "read_serves": only `true` itself calls the paid reader of the serve. Off by default."""
    return req.get('read_serves') is True


def write_new(data, path):
    """A file, only when it would not be the same: track.py runs again when the ident file is newer than its tracks."""
    data = data if isinstance(data, bytes) else json.dumps(data).encode()
    if os.path.exists(path) and open(path, 'rb').read() == data: return
    with open(path + '.tmp', 'wb') as fh: fh.write(data)
    os.replace(path + '.tmp', path)


def nobody_known(req, M):
    """The files of the step "players" when it does not run: request.json, who.json, and for each match the match file, the ident files for track.py, and no portraits.
    They need the request only, so they can be there before the clips. The ident files have no model and no sighting: track.py then follows
    everyone on the court and gives nobody a number ("unlabelled"). Its "sure" says that no other pair is at the near end, not who the pair is."""
    import pickle
    ids, names = [], []
    for m in req['matches']:
        for p in m['players']:
            i = str(p.get('id') or p['name'])
            if i not in ids: ids.append(i); names.append(p['name'])
    for n, m in enumerate(req['matches'], 1):
        # the players of this match only, from 0 (versus.py and reel_points.py read 0 to 3): nobody is known, so no number has to be the same in two matches
        own = sorted((ids.index(str(p.get('id') or p['name'])), int(p['team'])) for p in m['players'])
        pair = [' & '.join(names[k] for k in (ids.index(str(p.get('id') or p['name'])) for p in m['players'] if int(p['team']) == side)) for side in (0, 1)]
        mt = {'venue': req.get('venue') or '', 'date': '', **({'played': req['date']} if req.get('date') else {}), 'score': m.get('score') or '', 'names': {str(i): names[k] for i, (k, _) in enumerate(own)}, 'team': {str(i): t for i, (_, t) in enumerate(own)},
              'pair_a': pair[0], 'pair_b': pair[1], 'title_a': m.get('title_a') or pair[0], 'title_b': m.get('title_b') or pair[1]}
        # as who.match_file(mt, [], []): no name and no team for anybody, and the roster as the match has it. Written here, because who.py needs numpy and cv2 and this step needs neither
        write_new(dict(mt, names={j: '' for j in mt['names']}, team={}, roster={'names': mt['names'], 'team': mt['team']}), f'{M}/match-{n}.json')
        pre = f'{M}/ident-m{n}'; pairs = [[0, 1], [2, 3]]
        write_new({'near': [[0.0] * 9] * 4}, pre + '-colours.json'); write_new(pickle.dumps({'pca': None, 'models': {}, 'pairs': pairs}), pre + '-model.pkl')
        write_new({'pairs': pairs, 'bin': 1.0, 'near_pair': [0], 'sure': [True], 'static_boxes': [], 'far_named': False, 'far_clips': [], 'sightings': []}, pre + '.json')
    write_new({}, f'{M}/portraits.json'); write_new(req, f'{M}/request.json')
    write_new({'state': 'left_out', 'why': NO_NAMES, 'tracks': [], 'ask': []}, f'{M}/who.json')      # never good for `who_cache_valid`: a normal run asks who.py


def nobody_in_clips(req, M):
    """match/clips.json of a fast reel, from the clips' own times: nobody is known in any of them ("people": false for fast_points.py)."""
    n = len({str(p.get('id') or p['name']) for m in req['matches'] for p in m['players']})
    write_new({'clips': [{'a': a, 'b': b, 'match': 1, 'near': [], 'far_named': False, 'names_sure': False, 'no_name': list(range(n)), 'people': False, **({'match_sure': False} if len(req['matches']) > 1 else {})}
                         for a, b in json.load(open(f'{M}/stretches.json'))['stretches']], 'far_named': False}, f'{M}/clips.json')


def openings_to_make(M, matches, clips, look):
    """The matches that need an opening: the first one always (it opens the reel and gives versus.jpg), another one when a clip is of it, and only when its two files
    are not good any more (opening_is_new)."""
    return [m for m in range(1, matches + 1) if (m == 1 or any(c['match'] == m for c in clips)) and not opening_is_new(M, m, look)]


def openings_of(req, W, matches, scale):
    """The openings start; `get` waits for them. A fast reel has no faces, so portrait.py does not run."""
    if not matches: return None
    if not is_fast(req): return openings.spawn(W, ','.join(str(m) for m in matches), scale, req.get('grade', 'glass'))
    calls = [opening.spawn((W, m, tall, scale, req.get('grade', 'glass'))) for m in matches for tall in (False, True)]
    def get():
        done = [c.get() for c in calls]; vol.reload(); which = openings_as_pairs(f'{W}/match', done); vol.commit()
        return {'portraits': 0, 'log': [], 'openings': done, 'which': which, 'went': openings_went(done)}
    import types; return types.SimpleNamespace(get=get)


def plan_env(W):
    """The environment of the plan of the reel (fast_points.py, reel_points.py)."""
    return dict(home(W), CHEERS=f'{ASSETS}/cheers', ENDCARD=f'{ASSETS}/endcard/feedback.png')


def points_of(W, env):
    """match/points.json: the points of the reel from the clips (fast_points.py). -> its ways out"""
    M = f'{W}/match'; _, log = sh(['python', '/root/hl/fast_points.py', f'{W}/proxy.mp4', f'{M}/request.json', f'{M}/points.json'], env=dict(env, FILM=f'{W}/film.json')); return told(log)


def no_replay_of(M):
    """reel.json "no_replay": {clip: why its last shot is not shown again}, in the words of the plan (fast_points.py). A plan of an earlier version does not say it: {}."""
    return json.load(open(f'{M}/points.json')).get('no_replay') or {}


def replays_of(M):
    """reel.json "replays": {clip: {"pictures": "real" or "twice", "on": "player" or "ball", "ends": "dead ball" or "ball lost"}}: whether each picture of the replay is another real one of the
    film or each real one stands twice, whether it is on the named hitter or on the ball, and where one on the ball ends: at the dead ball, or where the ball is seen last."""
    pts = json.load(open(f'{M}/points.json'))
    st = json.load(open(f'{M}/stretches.json')) if os.path.exists(f'{M}/stretches.json') else {}
    fps = st.get('real', st.get('fps'))
    default = 'real' if not st or (isinstance(fps, (int, float)) and fps * 0.5 >= 0.99 * (30000 / 1001)) else 'twice'
    return {
        p['id']: {
            'pictures': p['replay'].get('how') or default,
            'on': 'ball' if p['replay'].get('on') == 'ball' else 'player',
            **({'ends': p['replay']['ends']} if p['replay'].get('ends') else {}),
        }
        for p in pts.get('points') or []
        if isinstance(p, dict) and p.get('id') and p.get('replay')
    }


def refined(pts, W, M, req):
    """The honest rules of the reel on its points, in place (score_bridge.refine_fastreel_points): the titles, the ends, what stays."""
    import sys; sys.path.insert(0, '/root/hl'); import score_bridge
    eng_doc = json.load(open(f'{M}/score-engine.json')) if os.path.exists(f'{M}/score-engine.json') else None
    sc_doc = json.load(open(f'{M}/score-sets.json')) if os.path.exists(f'{M}/score-sets.json') else None
    str_doc = json.load(open(f'{M}/stretches.json')).get('stretches') if os.path.exists(f'{M}/stretches.json') else []
    flm_doc = json.load(open(f'{W}/film.json')).get('clips') if os.path.exists(f'{W}/film.json') else []
    o2c_doc = (json.load(open(f'{M}/option2c-final.json')) if os.path.exists(f'{M}/option2c-final.json')
               else (json.load(open(f'{M}/option2c-plan.json')) if os.path.exists(f'{M}/option2c-plan.json') else None))
    return score_bridge.refine_fastreel_points(pts, engine=eng_doc, stretches=str_doc, film=flm_doc, option2c_doc=o2c_doc, score_doc=sc_doc, req=req, ball=lambda p: ball_again(M, p))


def parts_of(W, scale, env, said=None):
    """The parts of both layouts, from match/points.json (reel_points.py "plan"): the jobs of `render_part`. said: a list that gets the ways out of the plan."""
    M = f'{W}/match'; segs = []; said = [] if said is None else said
    for tall in (False, True):
        e = dict(env, SCALE=str(scale), HIRES=W, VERSUS=f'{M}/versus-m1', COUNTER='0', **({'TALL': '1', 'TALL_FOLLOW': '1'} if tall else {}))
        work = f"{M}/{'reel-tall' if tall else 'reel'}"
        _, log = sh(['python', '/root/hl/reel_points.py', f'{W}/proxy.mp4', f'{M}/points.json', f'{M}/match-1.json', work, '/tmp/x.mp4', 'plan'], env=e)
        names = [l.strip() for l in log.splitlines() if l.startswith('  ') and l.strip().endswith('.json')]
        segs += [(W, f'{work}/{s}', tall, scale) for s in names]; said += [r for r in told(log) if r not in said]
    return segs


def run_make(req):
    """The whole fast reel (`run_steps`). However it ends, nothing of the score module goes on after it: that would cost money for no reel."""
    doors = []
    try: return run_steps(req, doors)
    finally: [d.give_up('the job is over') for d in doors]


def run_steps(req, doors):
    """Each step skips what is already on the store, so `resume` goes on where it stopped. doors: gets the score module of this run, when the request asks for it."""
    warm_up_of(req)      # a wrong "warm_up" stops the job here, before any work and for every kind of reel
    t0 = time.time(); vol.reload(); P = paths(req); W = P['W']; M = f'{W}/match'; os.makedirs(M, exist_ok=True)
    if not P['video'] or not os.path.exists(P['video']): raise RuntimeError('no clips for this request')
    teams_from_zero(req)
    if req.get('require_real_names'):
        import sys; sys.path.insert(0, '/root/hl'); import score_bridge
        bad = score_bridge.has_placeholder_names(req)
        if bad:
            raise RuntimeError(f'refusing to render reel with placeholder names: {bad}')
    fast = is_fast(req)
    drop_count(M); score_files_aside(M, fast); seeded = seed_score_dir(req, M)      # a fast reel has no score, but for a count
    door = score_door_of(req, P, M, t0)      # None without "score_chain" in the request
    if door: doors.append(door)
    json.dump(req, open(f'{W}/request.json', 'w')); vol.commit()
    if door: door.start()      # beside everything below
    whole = bool(req.get('whole'))         # the whole film, not a phone's cut: its stretches come from its sound
    clock = {'seeded_score': seeded} if seeded else {}; R = Report(req, 30 if whole else 25)
    CH = choices_of(P, req); clock['choices_start'] = CH; chosen = choices_ways_out(P, req) + cheers_ways_out(CH)
    for i, t in enumerate(CH['teams']):       # the team names the player chose are for the upload's own match, the first
        if t: req['matches'][0]['title_a' if i == 0 else 'title_b'] = t
    ops = None; no_beat = None; went = went_of(M); drawn_now = []
    def keep(**k): went.update(k); write_json(went, f'{M}/ways-out.json')      # a second run skips these steps, and its reel still says how they went
    if fast: nobody_known(req, M); vol.commit()

    # the exact court of a whole film starts now, beside the step "clips": only `court_of` waits for it
    exact = court_exact.spawn(P['video']) if whole and not req.get('court') and not os.path.exists(f'{M}/court-source.json') else None
    exact_rep = once(lambda: answer_of(exact, EXACT_WAIT, 'court_exact')) if exact else None
    early = fast and whole and not look_on(req)
    if early:      # the plain openings of a fast reel read the match file only: they start now too. With the look they need the track, and a still of the clips behind the names
        import sys; sys.path.insert(0, '/root/hl' if os.path.isdir('/root/hl') else HL); import film_clips
        look_track(M, CH['music'], False); drawn_now = openings_to_make(M, len(req['matches']), [], False); ops = openings_of(req, W, drawn_now, film_clips.clip_scale(film_clips.probe(P['video'])))

    # 1. clips
    a = time.time()
    if whole and not (os.path.exists(f'{W}/clean4k.mp4') and os.path.exists(f'{M}/stretches.json')):
        clock['film'] = whole_film(P, W, M, R, req=req, exact=exact_rep, **({'door': door} if door and door.on else {})); keep(clips=clock['film'].get('ways_out') or [])
    elif whole: points_file(req, W, M)      # the clips are of an earlier run, and "plan" can be another one now
    elif not (os.path.exists(f'{W}/clean4k.mp4') and os.path.exists(f'{M}/stretches.json')):
        info = probe(P['video']); c = cuts.remote(P['video']); fps = c['fps']
        drop = c['flashes']; n = c['frames']; joins = c['joins']
        k = max(4, min(12, math.ceil(n / 1200)))                     # about 20 s of 4K for each machine
        edges = [round(i * n / k) for i in range(k + 1)]
        kept = lambda a_, b_: (b_ - a_) - sum(max(0, min(y, b_) - max(x, a_)) for x, y in drop)
        for i in range(1, k):        # an even number of kept pictures in each piece: the working copy takes every second one
            if kept(edges[i - 1], edges[i]) % 2: edges[i] += 1
        jobs = [(P['video'], edges[i], edges[i + 1], drop, info, f'{W}/parts/v4k-{i:02d}.mp4', f'{W}/parts/vp-{i:02d}.mp4') for i in range(k)]
        os.makedirs(f'{W}/parts', exist_ok=True); vol.commit()
        clock['clean_parts'] = list(clean_part.map(jobs))
        vol.reload()
        drop_s = [(x / fps, y / fps) for x, y in drop]
        j = join_clean.remote(W, P['video'], [{'4k': x[5], 'p': x[6]} for x in jobs], drop_s, info)
        vol.reload()
        gone = lambda f: sum(min(y, f) - x for x, y in drop if x < f)        # frames cut before frame f
        cutsec = [0.0] + [(jn - gone(jn)) / fps for jn in joins] + [j['seconds']]
        json.dump({'stretches': [[round(cutsec[i], 3), round(cutsec[i + 1], 3)] for i in range(len(cutsec) - 1)], 'joins_raw': joins, 'flashes_raw': drop, 'fps': fps, 'real': min(fps, info.get('real') or fps),
                   'scale': 2 if min(info['w'], info['h']) >= 2000 or max(info['w'], info['h']) >= 3000 else 1}, open(f'{M}/stretches.json', 'w'))
        import sys; sys.path.insert(0, '/root/hl'); import film_clips; film_clips.colours(W, info['trc'])      # a whole film: film_clips.join does it
        keep(clips=colour_ways_out(W, info['trc'])); vol.commit(); print('clips:', len(joins) + 1, 'clips,', len(drop), 'flash-backs cut,', j, flush=True)
    clock['clips'] = round(time.time() - a); R.step('clips')
    # the court lines of this film (court_of): exact on the film, or found in its frames, or the store's court of the place
    if door and film_plan(M).get('plan') != 'points': door.give_up(f"the rallies of the reel are not those of the point finder: {film_plan(M).get('points_why') or film_plan(M).get('plan')}")      # first: then nobody waits for it
    if door: door.warm_up(req)      # also when the clips are of an earlier run
    used = plan_used(req, M) if whole else None      # "plan": "points" was asked: which plan it is, and why not the point finder's
    clock['court'] = court_of(req, M, exact_rep); vol.commit(); print('court', clock['court'], flush=True)
    stop_if_strict(req, court_ways_out(clock['court']) + plan_ways_out(used))      # also those of an earlier run in this folder

    # 2. players
    a = time.time(); ans = P['answer'] if os.path.exists(P['answer']) else ''
    if fast:
        nobody_in_clips(req, M); vol.commit(); w = {'who': {'state': 'left_out'}, 'times': {'left_out': NO_NAMES}}
        clock['names_left_out'] = NO_NAMES; print('a fast reel: the step "players" does not run, so the reel has no names, no faces and no score box', flush=True)
    elif who_cache_valid(M, req, ans, GALLERY):
        w = {'who': json.load(open(f'{M}/who.json')), 'times': {'cached': True}, 'log': 'who cached'}
        print('who cached: skipping players/who.py', flush=True)
    else:
        w = players.remote(W, req, ans); print(w['log'], flush=True)
        vol.reload()
    clock['players'] = round(time.time() - a); clock['players_parts'] = w['times']
    if w['who']['state'] != 'sure' and not fast:
        up = req.get('upload') or 'test'; d = f"{P['reels']}/{up}"; os.makedirs(d, exist_ok=True)
        for f in os.listdir(f'{M}/names'): sh(['cp', f'{M}/names/{f}', f'{d}/{f}'])
        vol.commit()
        if req.get('ask_names'):
            R.step('players', waiting='names')
            return {'state': 'names', 'names': f'{d}/names.json', 'clock': clock}
        clock['names_left_out'] = w['who']['ask']; print('names that are not sure stay out of the reel: tracks', w['who']['ask'], flush=True)
        if w['who']['ask']: stop_if_strict(req, [way_out('players', 'an opening without names', names_why(w['who']))])      # with "need_names": now, and not after the openings
    R.step('players')
    ST = json.load(open(f'{M}/stretches.json')); scale = ST.get('scale', 2); C = json.load(open(f'{M}/clips.json'))['clips']
    nm = len(req['matches'])

    # 3. follow, with the openings beside it
    a = time.time()
    if not early: no_beat = look_track(M, CH['music'], look_on(req)); drawn_now = openings_to_make(M, nm, C, look_on(req)); ops = openings_of(req, W, drawn_now, scale)
    jobs = [(W, n, c['a'], c['b'], c['match']) for n, c in enumerate(C)
            if not os.path.exists(f'{M}/tracks/c{n}.json') or os.path.getmtime(f'{M}/tracks/c{n}.json') < os.path.getmtime(f"{M}/ident-m{c['match']}.json")]
    balls = [ball.spawn((W, n, c['a'], c['b'])) for n, c in enumerate(C) if not os.path.exists(f'{M}/ball/c{n}.npz')]
    clock['follow_parts'] = [(n, t) for n, t, _ in follow.map(jobs)] if jobs else []
    clock['ball_parts'] = [h.get() for h in balls]
    vol.reload(); clock['follow'] = round(time.time() - a); R.step('follow')

    # 4. replays: the plan, then every part
    a = time.time(); env = plan_env(W)
    if P.get('up') and os.path.isdir(P['up']): env['UPLOAD_DIR'] = P['up']      # meta.json (clip times), hr.json (a watch)
    win = {n: (c['a'], c['b']) for n, c in enumerate(C)}
    paid = reads_serves(req)
    if paid: seed_serve_cache_from_points(f'{M}/points.json', f'{M}/serves-cache.json', win)
    by_points = points_of(W, env)
    # each clip opens on its serve: a solved score-engine.json knows some of them in film time, for nothing. Only with "read_serves" the paid reader looks for the others in
    # the 4K film (serve_reader.py). Without it nobody is asked, also not the answers of an earlier run, and those clips start where the plan says.
    import sys; sys.path.insert(0, '/root/hl'); import score_bridge
    pts = json.load(open(f'{M}/points.json'))
    snapped = []
    if os.path.exists(f'{M}/score-engine.json') and os.path.exists(f'{M}/stretches.json') and os.path.exists(f'{W}/film.json'):
        snapped, _ = score_bridge.snap_serves_from_engine(
            pts['points'],
            json.load(open(f'{M}/score-engine.json')),
            json.load(open(f'{M}/stretches.json')).get('stretches') or [],
            json.load(open(f'{W}/film.json')).get('clips') or [],
        )
    clock['serves'] = {'snapped': len(snapped), 'reader': 'asked' if paid else 'off'}
    if paid:
        import serve_reader
        snapped_set = set(snapped)
        jobs = [(p['id'], f'{W}/clean4k.mp4', win[int(p['id'][1:])][0], win[int(p['id'][1:])][1], p['last_t'])
                for p in pts['points'] if isinstance(p, dict) and 'id' in p and p['id'] not in snapped_set and int(p['id'][1:]) in win]
        got, cached_n = cached_serve_reads(f'{M}/serves-cache.json', jobs, read_serve.map)
        moved = serve_reader.apply_serves(pts['points'], win, {k: v['result'] for k, v in got.items()})
        clock['serves'].update({'cached': cached_n, 'read': len(got) - cached_n, 'moved': moved, 'cost': round(sum(v['cost'] for v in got.values()), 2), 'sheets': sum(v['sheets'] for v in got.values()),
                                'by': {name: sum(1 for v in got.values() if v.get('provider') == name) for name in ('roteo', 'anthropic', 'cache', None)},
                                'failures': [f | {'clip': k} for k, v in got.items() for f in v.get('failures') or []]})
    clock['v8_refine'] = refined(pts, W, M, req)
    print('v8_refine', clock['v8_refine'], flush=True)
    with open(f'{M}/points.json.tmp', 'w') as fh: json.dump(pts, fh, indent=1)
    os.replace(f'{M}/points.json.tmp', f'{M}/points.json')
    print('serves', clock['serves'], flush=True)
    slow = no_slow_parts(M)
    if slow: clock['no_replays'] = slow; print('no replays:', slow, flush=True)
    if not CH['numbers']:       # the card of numbers (reel_points.py "card"): strip when the player turned numbers off
        pts = json.load(open(f'{M}/points.json')); pts.pop('card', None)
        with open(f'{M}/points.json.tmp', 'w') as fh: json.dump(pts, fh, indent=1)
        os.replace(f'{M}/points.json.tmp', f'{M}/points.json')
    score = None
    if whole:       # a score, a winner of each point and numbers only when the engine is sure (honest.py + score_bridge.py)
        if door: score_from(door, req, M)
        score = apply_whole_film_score(M, req, include_numbers=CH['numbers'])
        if door and not door.own and (door.why or score.get('tier') != 'count'): score['no_box'] = door.why or score.get('no_box') or 'the module made its count, but no rally of the reel has a sure score in it'
        clock['score'] = score; print('score', score, flush=True)
    chain = door.cost() if door else None
    if door: clock['score_chain'] = {'waited': door.waited, 'why': door.why, 'cost': chain}; print('the score module', clock['score_chain'], flush=True)
    final = put_final_score(M, req); print('final score', final, flush=True)
    # What the reel could not do, and why (missing.py): codes only; the match page has the words and a tip for each.
    import sys; sys.path.insert(0, '/root/hl'); import missing
    heart = bool(P.get('up')) and os.path.exists(f"{P['up']}/hr.json")
    # in a fast reel no name is unsure: nobody looked. Its reason goes with the finished reel ("names": NO_NAMES)
    gaps = missing.missing_of(whole, score, json.load(open(f'{M}/points.json')), [] if fast else C, heart, clock.get('court'))
    clock['missing'] = gaps; print('missing', gaps, flush=True)
    if ops is not None:
        op = ops.get(); clock['portraits'] = op['portraits']; clock['openings'] = op.get('which'); print('\n'.join(op['log']), flush=True)
        for o in op['openings']: print('opening', o, flush=True)     # reel_points.py puts the opening in only when its files are there
        vol.reload(); keep(**{'portraits': [], **{str(m): [] for m in drawn_now}, **(op.get('went') or {})})      # the other matches keep what their own run said
    else:
        clock['portraits'] = 0; print('openings cached: skipping portrait/opening render', flush=True)
    for m in range(1, nm + 1):
        if str(m) not in went and (m == 1 or any(c['match'] == m for c in C)): went[str(m)] = [way_out('opening of an earlier run', 'as it is in the folder', 'that run did not write how it was drawn')]
    drawn = [r for k in ('portraits', *(str(m) for m in range(1, nm + 1))) for r in went.get(k) or []]
    if is_strict(req) and any(r['step'] in strict_steps(req) for r in drawn):      # the poorer opening goes away: the next run draws it again
        for m in range(1, nm + 1):
            for x in (f'{M}/versus-m{m}-{k}.{e}' for k in ('wide', 'tall') for e in ('mp4', 'json')):
                if os.path.exists(x): os.remove(x)
        vol.commit(); stop_if_strict(req, drawn)
    # the score and the points of this run are written since the last commit: another machine reads them now, and a reload must not meet files that are not saved
    if look_on(req): vol.commit(); clock['opening_hits'] = opening_hits.remote(W); vol.reload(); print('opening', clock['opening_hits'], flush=True)
    if str(clock.get('opening_hits')).startswith('no shots: '): drawn = drawn + stop_if_strict(req, [way_out('opening', 'the opening without the hits before its title', clock['opening_hits'][10:])])
    clock['opening_wait'] = round(time.time() - a)
    clock['look'] = look_of(W); print('look', clock['look'], flush=True)
    segs = parts_of(W, scale, env, by_points)      # a replay that the plan of the parts leaves out is a way out too
    vol.commit()
    clock['render_parts'] = list(render_part.map(segs))
    vol.reload(); clock['replays'] = round(time.time() - a); R.step('replays'); R.step('opening')
    # every part of the plan is in `segs`, also one that was drawn before; a part of an older plan is not in this reel
    parts = {os.path.relpath(j[1], M): [r if isinstance(r, dict) else way_out('colours', 'the house tone', r) for r in p[2:]] for j, p in zip(segs, clock['render_parts'])}; keep(parts={k: v for k, v in parts.items() if v})
    by_part = [dict(r, why=f"{k}: {r['why']}") for k, v in went['parts'].items() for r in v]
    if is_strict(req):      # a soft part goes away: the next run draws it again
        soft = [k for k, v in went['parts'].items() if any(r['step'] in STRICT_STEPS for r in v)]
        for k in soft: os.path.exists(f'{M}/{k[:-5]}.mp4') and os.remove(f'{M}/{k[:-5]}.mp4')
        if soft: vol.commit()
        stop_if_strict(req, by_part)

    # 5. music: both layouts on two machines
    a = time.time(); vol.reload(); CH = choices_of(P, req); clock['choices_music'] = CH; chosen += choices_ways_out(P, req) + cheers_ways_out(CH)      # the player may have changed the track meanwhile
    CH['music'], said = look_music_of(M, CH['music'])
    if said: clock['music_refused'] = said; print(said, flush=True)
    tracks = [way_out('music', 'the track of the cuts', said)] if said else track_ways_out(CH['music'])
    clock['finish_parts'] = list(finish_layout.map([(W, False, CH['music'], CH['crowd'], scale), (W, True, CH['music'], CH['crowd'], scale)]))
    vol.reload(); clock['music'] = round(time.time() - a); R.step('music')
    soft = [f for _, t, *_ in clock['finish_parts'] for f in t.get('soft') or []] if is_strict(req) else []      # and so does a soft part that the join drew: it would pass for a good one in the next run
    for f in soft: os.path.exists(f'{M}/{f}') and os.remove(f'{M}/{f}')
    if soft: vol.commit()
    by_finish = stop_if_strict(req, [r for _, t, *_ in clock['finish_parts'] for r in t.get('ways_out') or []])
    judged = checks_of(clock['finish_parts']); clock['checks'] = judged.get('checks', {}); print('checks', judged, flush=True)

    # 6. finish: the files under a new token, then the match pages. "finish" goes BEFORE the reel's address: a progress
    # line takes a shown reel off the page (`setReelProgress`), so on 25 November 2026 the job's own last "100%" hid the
    # reel it had just published, and the page said "being made" for good.
    R.step('finish')
    token = pysecrets.token_urlsafe(24); d = f"{P['reels']}/{token}"; os.makedirs(d, exist_ok=True)
    sh(['cp', f'{W}/wide.mp4', f'{d}/wide.mp4']); sh(['cp', f'{W}/tall.mp4', f'{d}/tall.mp4'])
    for f in ('wide-4k.mp4', 'tall-4k.mp4'):        # the 4K masters, when the film was 4K (finish_layout)
        if os.path.exists(f'{W}/{f}'): sh(['cp', f'{W}/{f}', f'{d}/{f}'])
    # share.mp4, the public version for TikTok and @kicksma.sh (finish_layout, share.py): only from this run
    share = os.path.exists(f'{W}/share.mp4')
    if share: sh(['cp', f'{W}/share.mp4', f'{d}/share.mp4'])
    posters = [] if look_on(req) else None      # a plain opening has no list of its moments
    poster(M, W, 'wide', 'scale=1200:-2:flags=lanczos,crop=1200:630', f'{d}/versus.jpg', posters)
    # The tall reel's poster on the match page: the same moment of the opening, both teams on it, so the page shows a
    # picture and not a black box before the reel plays (the owner, 25 November 2026).
    poster(M, W, 'tall', 'scale=720:-2:flags=lanczos', f'{d}/poster.jpg', posters)
    # Which matches the reel is of, for the post to @kicksma.sh (scripts/social/instagram.py): the reel host serves
    # only .mp4, .jpg and names.json, so this file stays on the store.
    # A whole film's reel says whether it has a score, and why not (honest.py); every reel says what it could not do
    # (missing.py), and the match page says it in the fold "What this reel could not do".
    no_names = {'names': {'shown': False, 'why': NO_NAMES}} if fast else {}; says = opening_says(M, fast, went.get('1') or [], ops is None or 1 not in drawn_now) if look_on(req) or fast else {}
    # what the job used in the place of a step that failed, in the order of the steps
    fell = [*chosen, *(went.get('clips') or []), *court_ways_out(clock['court']), *plan_ways_out(used)]
    if door and door.why and not door.own: fell.append(way_out('running score', 'a reel with no score box', f'no running score: {door.why}'))
    if w['who'].get('no_model'): fell.append(way_out('man/woman model', 'the names from the other signs', w['who']['no_model']))
    if no_beat: fell.append(way_out('beat of the music', 'plain cuts and the older sound', no_beat))
    fell += by_points + ([way_out('replays', 'a reel without replays and slow reactions', slow['why'])] if slow and not slow.get('mode') and any(slow['left_out'].values()) else [])
    fell += drawn + look_ways_out(clock['look']) + by_part + tracks + by_finish + (posters or [])
    fell += [way_out('public version', 'no share.mp4', t['share']) for _, t, *_ in clock['finish_parts'] if str(t.get('share')).startswith('failed')]
    fell = [r for n, r in enumerate(fell) if r not in fell[:n]]
    with open(f'{d}/reel.json.tmp', 'w') as fh:
        json.dump({'made': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'upload': req.get('upload'), 'share': share, 'whole': whole,
                   **({'score': {k: score[k] for k in ('shown', 'why', 'found', 'need', 'no_box') if k in score} | ({'tier': score['tier'], 'points_shown': score.get('points_shown', 0)} if score.get('tier') else {}) | ({'chain': chain} if door else {})} if score else {'score': {'shown': False, 'no_box': door.why, 'chain': chain}} if door else {}),
                   'final_score': final, 'last_score': score_bridge.said_last_score(M, req, score), 'missing': gaps, **({'plan': used} if used else {}), 'fallbacks': fell, 'replays': replays_of(M), 'no_replay': no_replay_of(M), **judged, **says,
                   'matches': [{k: m.get(k) for k in ('code', 'title_a', 'title_b', 'score')} for m in req['matches']]}, fh, indent=1)
    os.replace(f'{d}/reel.json.tmp', f'{d}/reel.json')
    vol.commit()
    clock['all'] = round(time.time() - t0)
    no_score = {'noScore': score['why']} if score and not score['shown'] else {}
    published = {m['code']: R.post({'code': m['code'], 'host': os.environ['REELS_HOST'], 'token': token, **no_score, **no_names, 'missing': gaps}) for m in req['matches']}
    if req.get('dry'):
        with open(f'{W}/clock.json.tmp', 'w') as fh: json.dump({'clock': clock, 'reel': d}, fh, indent=1)
        os.replace(f'{W}/clock.json.tmp', f'{W}/clock.json')
        vol.commit()
    print(ways_out_text(fell), flush=True)
    for code, got in published.items():
        if got != 'dry' and not (isinstance(got, int) and got < 300): print(f'THE APP DOES NOT KNOW THIS REEL: match {code}, the post of its address -> {got}', flush=True)
    return {'state': 'ready', 'reel': d if req.get('dry') else f'reels/{token}', 'published': published, 'clock': clock, **({'plan': used} if used else {}), 'fallbacks': fell, **says}


@app.function(image=image, volumes={'/vol': vol}, secrets=SECRETS, cpu=0.25, memory=512, timeout=MAKE_LIMIT + 600)
def resume(upload: str, names: dict):
    """The players answered names.json (serve.py, POST /u/<token>/names, checked there): keep the answer beside the
    upload and go on from "players"; the steps before it are on the store and are not made again."""
    vol.reload()
    ans_path = f'/vol/uploads/{upload}/names-answer.json'
    with open(ans_path + '.tmp', 'w') as fh: json.dump({'names': names, 'at': int(time.time())}, fh)
    os.replace(ans_path + '.tmp', ans_path)
    vol.commit()
    return make.remote(json.load(open(f'/vol/work/fastreel/{upload}/request.json')))


@app.local_entrypoint()
def main(request: str, dry: bool = False):
    req = json.load(open(request))
    if dry: req['dry'] = True
    if not req.get('dry') and not req.get('report'): raise SystemExit('a run that posts needs the request\'s "report" key')
    a = time.time(); res = make.remote(req)
    print(json.dumps(res, indent=1)); print(f'WALL {round(time.time() - a)} s')
    if 'fallbacks' in res: print(ways_out_text(res['fallbacks']))
