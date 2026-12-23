"""Tests of epidemic_mcp.py with a fake transport: no network, no key of the owner.
- the event stream and the plain JSON answer; the wait that a RETRY_LATER names
- search, the summary of a recording, a refused download (FORBIDDEN) that names no key
- a download once (the file and its record; the second call downloads nothing), an edit whose id changes between polls
- the key from the environment or the file, and never in an error
- tempo, bass share and drops of made-up tracks; an edit at another tempo is refused
- ready(): the catalogue track by name from the folder (no call), else one download; a stretched edit and an unknown name refused
- the edit in the folder is checked like a download: a stretched one is not used, kept as *-refused.* and named in the error
- tempo of the whole piece and of each window: half speed, double speed, a part at another speed fail; an edit cut on
  the beat passes; silence, short sound and an onset curve of under 2048 samples are not measured (a fail)
- a second refused download keeps the first; a key that a server echoes never reaches an error; an empty key in the
  environment falls back to the file; a refused key (HTTP 401) is not tried again with fewer regions
Run: ~/kicksmash/venv/bin/python test_epidemic_mcp.py"""
import json, os, sys, tempfile, unittest
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import epidemic_mcp as E

KEY = 'test-key-not-real-0123456789'
REC = {'id': '07bc4c0e-be75-4433-a1f7-c19fe9f21c0f', 'title': 'The Wolf', 'bpm': 124,
       'audioFile': {'durationInMilliseconds': 372500, 'lqmp3Url': 'https://audiocdn.example/lqmp3/a.mp3', 'waveformUrl': 'https://audiocdn.example/w.json'},
       'credits': [{'role': 'MAIN_ARTIST', 'artist': {'name': 'Heyson'}}, {'role': 'COMPOSER', 'artist': {'name': 'Someone'}}],
       'stems': [{'type': 'BASS'}], 'isExplicit': False, 'vocalType': 'NO_VOCALS',
       'genres': [{'slug': 'electro-house', 'displayName': 'electro house'}], 'moods': [{'slug': 'restless'}], 'moodsAdvanced': [{'slug': 'powerful'}]}
URL = 'https://cdn.example/x.mp3?Signature=abc&response-content-disposition=attachment%3B%20filename%3D%22ES_The%20Wolf%20-%20Heyson.mp3%22'


def sse(msg): return 'event: message\ndata: ' + json.dumps(msg) + '\n\n'


def tool_text(body, error=False):
    r = {'content': [{'type': 'text', 'text': json.dumps(body)}]}
    if error: r['isError'] = True
    return r


class Fake:
    """A server: answers by tool name from a script of answers; records every request."""
    def __init__(self, answers):
        self.answers = {k: list(v) for k, v in answers.items()}; self.seen = []

    def __call__(self, url, headers, body):
        m = json.loads(body); self.seen.append((headers, m))
        if 'id' not in m: return 202, ''
        if m['method'] == 'initialize': return 200, sse({'jsonrpc': '2.0', 'id': m['id'], 'result': {'protocolVersion': '2025-03-26', 'instructions': 'be kind'}})
        if m['method'] == 'tools/list': return 200, json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': {'tools': [{'name': 'SearchRecordings'}]}})
        name = m['params']['name']; a = self.answers[name]; res = a.pop(0) if len(a) > 1 else a[0]
        return 200, sse({'jsonrpc': '2.0', 'id': m['id'], 'result': res})

    def calls(self, name): return [m for _, m in self.seen if m.get('method') == 'tools/call' and m['params']['name'] == name]


def client(answers):
    f = Fake(answers); slept = []
    return E.Client(key=KEY, transport=f, sleep=slept.append), f, slept


class Protocol(unittest.TestCase):
    def test_stream_and_plain(self):
        self.assertEqual(E.parse_stream(sse({'id': 1}) + sse({'id': 2})), [{'id': 1}, {'id': 2}])
        self.assertEqual(E.parse_stream('{"id": 3}'), [{'id': 3}])
        self.assertEqual(E.parse_stream(''), [])

    def test_retry_seconds(self):
        self.assertEqual(E.retry_seconds('{"extensions": {"code": "RETRY_LATER", "retryAfterSeconds": 12}}'), 12.0)
        self.assertEqual(E.retry_seconds('retry after 1500 ms'), 1.5)
        self.assertEqual(E.retry_seconds('no number'), 10.0)
        self.assertEqual(E.retry_seconds('"retryAfterSeconds": 9999'), E.RETRY_MAX_S)

    def test_headers_and_handshake(self):
        c, f, _ = client({'SearchRecordings': [tool_text({'data': {'recordings': {'nodes': [{'recording': REC}], 'pageInfo': {'hasNextPage': False}}}})]})
        rs = c.search('edm', bpm=(118, 130), seconds=(150, 400))
        h, first = f.seen[0]
        self.assertEqual(first['method'], 'initialize'); self.assertEqual(f.seen[1][1]['method'], 'notifications/initialized')
        self.assertEqual(h['Authorization'], f'Bearer {KEY}'); self.assertIn('text/event-stream', h['Accept'])
        args = f.calls('SearchRecordings')[0]['params']['arguments']
        self.assertEqual(args['query'], {'term': 'edm'})
        self.assertEqual(args['filter'], {'bpm': {'min': 118, 'max': 130}, 'durationMS': {'min': 150000, 'max': 400000}, 'vocalTypes': {'any': ['NO_VOCALS']}})
        s = E.summary(rs[0])
        self.assertEqual((s['title'], s['artists'], s['bpm'], s['seconds'], s['vocals']), ('The Wolf', ['Heyson'], 124, 372.5, 'NO_VOCALS'))
        self.assertEqual(s['genres'], ['electro-house']); self.assertEqual(s['moods'], ['restless', 'powerful']); self.assertEqual(s['preview'], REC['audioFile']['lqmp3Url'])
        self.assertEqual(c.notes, [{'instructions': 'be kind'}])

    def test_retry_later_is_waited_out(self):
        later = tool_text({'errors': [{'message': 'busy', 'extensions': {'code': 'RETRY_LATER', 'retryAfterSeconds': 7}}], 'data': None}, error=True)
        c, f, slept = client({'DownloadRecording': [later, {'structuredContent': {'data': {'recordingDownload': {'url': URL}}}}]})
        url, _ = c.download_link(REC['id'], 'MP3')
        self.assertEqual(url, URL); self.assertEqual(slept, [7.0]); self.assertEqual(len(f.calls('DownloadRecording')), 2)

    def test_forbidden_names_no_key(self):
        no = tool_text({'errors': [{'message': "You don't have permission to download this asset", 'extensions': {'code': 'FORBIDDEN'}}], 'data': None})
        c, f, slept = client({'DownloadRecording': [no]})
        with self.assertRaises(E.Error) as cm: c.download_link(REC['id'])
        self.assertIn('FORBIDDEN', str(cm.exception)); self.assertNotIn(KEY, str(cm.exception)); self.assertEqual(slept, [])

    def test_http_401_names_no_key(self):
        c = E.Client(key=KEY, transport=lambda u, h, b: (401, 'unauthorized'))
        with self.assertRaises(E.Error) as cm: c.tools()
        self.assertNotIn(KEY, str(cm.exception))


class Files(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()

    def fetch(self, url, out):
        self.fetched.append(url)
        with open(out, 'wb') as fh: fh.write(b'x' * 5000)
        return out

    def test_get_once_with_record(self):
        self.fetched = []
        c, f, _ = client({'DownloadRecording': [{'structuredContent': {'data': {'recordingDownload': {'url': URL}}}}]})
        facts = E.summary(REC)
        out, rec = E.get(c, facts, 'The Wolf', self.d, 'MP3', fetch=self.fetch)
        self.assertTrue(out.endswith('kicksmash-music-the-wolf.mp3'))
        disk = E._rjson(out[:-4] + '.json')
        for k, v in (('track_id', REC['id']), ('title', 'The Wolf'), ('artists', ['Heyson']), ('bpm', 124), ('licence_source', "Epidemic Sound, owner's account"),
                     ('es_file', 'ES_The Wolf - Heyson.mp3'), ('may_publish', True)):
            self.assertEqual(disk[k], v, k)
        self.assertIn('fetched', disk); self.assertNotIn(KEY, json.dumps(disk))
        out2, _ = E.get(c, facts, 'The Wolf', self.d, 'MP3', fetch=self.fetch)
        self.assertEqual(out2, out); self.assertEqual(len(self.fetched), 1); self.assertEqual(len(f.calls('DownloadRecording')), 1)

    def test_edit_job_and_a_changed_edit_id(self):
        self.fetched = []
        regions = [{'startMs': 62000, 'endMs': 154900}, {'startMs': 201352, 'endMs': 343136}]
        e_old = {'id': 'old', 'durationMs': 241937, 'fullMixPreviewUrl': 'https://p/old.mp3', 'audioRegions': regions}
        e_new = dict(e_old, id='new')
        poll = lambda st, eds: {'structuredContent': {'data': {'recordingEditJob': {'id': 'job1', 'status': st, 'edits': eds}}}}
        link = 'https://cdn.example/e?response-content-disposition=attachment%3B%20filename%3D%22ES_The%20Wolf%20(Version%20new)%20-%20fullmix_high_quality.mp3%22'
        c, f, slept = client({'EditRecording': [{'structuredContent': {'data': {'recordingEdit': {'id': 'job1', 'status': 'PENDING'}}}}],
                              'PollEditRecordingJob': [poll('IN_PROGRESS', []), poll('COMPLETED', [e_old]), poll('COMPLETED', [e_new])],
                              'DownloadRecordingEdit': [{'structuredContent': {'data': {'recordingEditDownload': {'url': link}}}}]})
        jid, eds = c.edit_job(REC['id'], 240, 'MP3', force=False, regions=[{'startMs': 62031, 'endMs': 154930, 'offsetMsInEdit': 0}], poll_s=1)
        self.assertEqual((jid, [e['id'] for e in eds]), ('job1', ['old'])); self.assertEqual(slept, [1])
        inp = f.calls('EditRecording')[0]['params']['arguments']['input']
        self.assertEqual((inp['targetDurationMs'], inp['forceDuration'], inp['downloadAudioFormat']), (240000, False, 'MP3'))
        out, rec = E.get_edit(c, E.summary(REC), jid, eds[0], 'the-wolf-edit-240', self.d, 240, fetch=self.fetch)
        self.assertEqual(f.calls('DownloadRecordingEdit')[0]['params']['arguments'], {'jobId': 'job1', 'editId': 'new'})
        self.assertTrue(out.endswith('.mp3')); self.assertEqual((rec['edit_of'], rec['edit_id'], rec['seconds'], rec['edit_seconds_asked']), (REC['id'], 'new', 241.94, 240))
        self.assertEqual(rec['audio_regions'], regions)
        with self.assertRaises(E.Error): c.edit_job(REC['id'], 301)

    def test_key_from_env_or_file(self):
        p = os.path.join(self.d, 'k.env')
        with open(p, 'w') as fh: fh.write(f'# a comment\nexport {E.KEY_ENV}="{KEY}"\n')
        self.assertEqual(E.read_key({}, p), KEY); self.assertEqual(E.read_key({E.KEY_ENV: 'other'}, p), 'other')
        self.assertIsNone(E.read_key({}, os.path.join(self.d, 'none.env')))
        self.assertEqual(E.read_key({E.KEY_ENV: '   '}, p), KEY)                     # an empty key in the environment: the file
        with self.assertRaises(E.Error) as cm: E.Client(key='', transport=None)
        self.assertNotIn(KEY, str(cm.exception))

    def test_es_name(self):
        self.assertEqual(E.es_name(URL), 'ES_The Wolf - Heyson.mp3'); self.assertIsNone(E.es_name('https://x/y.mp3'))


class Ready(unittest.TestCase):
    """ready(): a catalogue track by its short name as an edit of a length, from the folder or with one download."""
    WOLF = '07bc4c0e-be75-4433-a1f7-c19fe9f21c0f'

    def setUp(self): self.d = tempfile.mkdtemp(); self.fetched = []

    def fetch(self, url, out):
        self.fetched.append(url)
        with open(out, 'wb') as fh: fh.write(b'x' * 5000)
        return out

    def measure(self, bpm_preview, bpm_file=None):
        def m(path):
            return (bpm_file if bpm_file is not None and 'preview-' not in os.path.basename(path) else bpm_preview), 0.05
        return m

    def job(self, dur_ms=241937):
        poll = {'structuredContent': {'data': {'recordingEditJob': {'id': 'job1', 'status': 'COMPLETED', 'edits': [
            {'id': 'e1', 'durationMs': dur_ms, 'fullMixPreviewUrl': 'https://p/e1.mp3', 'audioRegions': [{'startMs': 62000, 'endMs': 154900}]}]}}}}
        link = 'https://cdn.example/e?response-content-disposition=attachment%3B%20filename%3D%22ES_The%20Wolf%20(Version%20e1)%20-%20fullmix_high_quality.mp3%22'
        return client({'EditRecording': [{'structuredContent': {'data': {'recordingEdit': {'id': 'job1', 'status': 'PENDING'}}}}],
                       'PollEditRecordingJob': [poll], 'DownloadRecordingEdit': [{'structuredContent': {'data': {'recordingEditDownload': {'url': link}}}}]})

    def test_catalogue_has_the_four_tracks_and_no_link(self):
        cat = E.catalogue()
        self.assertEqual(sorted(cat), ['keep-going', 'mostly-cloudy', 'the-throne', 'the-wolf'])
        for n, t in cat.items():
            for k in ('track_id', 'title', 'artist', 'genres', 'bpm', 'measured_bpm', 'vocals', 'seconds', 'main_drop_s', 'bass120_pct',
                      'source', 'date', 'preview', 'edit_regions'):
                self.assertIn(k, t, (n, k))
            self.assertEqual(t['vocals'], 'NO_VOCALS'); self.assertEqual(t['preview'], f'preview-{n}.m4a')
            self.assertEqual(t['edit_regions'][0]['offsetMsInEdit'], 0)
        with open(E.CATALOGUE) as fh: self.assertNotIn('http', fh.read())

    def test_cache_hit_makes_no_call(self):
        with open(os.path.join(self.d, 'kicksmash-music-the-wolf-edit-240.mp3'), 'wb') as fh: fh.write(b'x' * 5000)
        E._wjson(os.path.join(self.d, 'kicksmash-music-the-wolf-edit-240.json'),
                 {'file': 'kicksmash-music-the-wolf-edit-240.mp3', 'edit_of': self.WOLF, 'seconds': 241.94, 'measured_bpm': 124.008, 'first_beat_s': 0.056})
        c, f, _ = self.job()
        out, rec = E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(124.0), fetch=self.fetch)
        self.assertTrue(out.endswith('kicksmash-music-the-wolf-edit-240.mp3')); self.assertEqual(rec['first_beat_s'], 0.056)
        self.assertEqual(f.seen, []); self.assertEqual(self.fetched, [])
        out2, _ = E.ready('the-wolf', 237, self.d, client=c, measure=self.measure(124.0), fetch=self.fetch)   # within 5 s
        self.assertEqual(out2, out); self.assertEqual(f.seen, [])

    def test_cache_miss_makes_one_download(self):
        c, f, _ = self.job()
        out, rec = E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(124.0), fetch=self.fetch)
        self.assertEqual(len(f.calls('EditRecording')), 1); self.assertEqual(len(f.calls('DownloadRecordingEdit')), 1)
        self.assertEqual(self.fetched, ['https://p/e1.mp3', self.fetched[1]]); self.assertTrue(self.fetched[1].startswith('https://cdn.example/'))
        inp = f.calls('EditRecording')[0]['params']['arguments']['input']
        self.assertFalse(inp['forceDuration']); self.assertEqual(inp['requiredRegionsAtOffsets'][0]['offsetMsInEdit'], 0)
        self.assertTrue(out.endswith('kicksmash-music-the-wolf-edit-240.mp3'))
        disk = E._rjson(out[:-4] + '.json')
        for k, v in (('name', 'the-wolf'), ('edit_of', self.WOLF), ('measured_bpm', 124.0), ('same_tempo', True), ('first_beat_s', 0.05),
                     ('licence_source', "Epidemic Sound, owner's account"), ('artists', ['Heyson'])):
            self.assertEqual(disk[k], v, k)
        self.assertNotIn(KEY, json.dumps(disk))
        n = len(f.seen)
        E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(124.0), fetch=self.fetch)      # now a hit
        self.assertEqual(len(f.seen), n); self.assertEqual(len(self.fetched), 2)

    def test_stretched_edit_is_refused(self):
        c, f, _ = self.job()          # the preview of the only edit measures 125.0 BPM: the track is 124.006
        with self.assertRaises(E.Error) as cm: E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(125.0), fetch=self.fetch)
        self.assertIn('nothing was downloaded', str(cm.exception)); self.assertEqual(f.calls('DownloadRecordingEdit'), [])
        self.assertEqual(os.listdir(self.d), [])
        c, f, _ = self.job()          # the preview passes, the downloaded file is stretched: kept aside, refused, not used again
        with self.assertRaises(E.Error): E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(124.0, bpm_file=125.0), fetch=self.fetch)
        self.assertEqual(sorted(os.listdir(self.d)), ['kicksmash-music-the-wolf-edit-240-refused.json', 'kicksmash-music-the-wolf-edit-240-refused.mp3'])
        self.assertIsNone(E.cached_edit(E.entry('the-wolf'), 240, self.d))

    def test_cache_hit_is_checked(self):
        # an edit in the folder (an older record without a measured tempo, or with one) that is stretched: not used
        for extra in ({}, {'measured_bpm': 124.008}):
            d = tempfile.mkdtemp()
            with open(os.path.join(d, 'kicksmash-music-the-wolf-edit-240.mp3'), 'wb') as fh: fh.write(b'x' * 5000)
            E._wjson(os.path.join(d, 'kicksmash-music-the-wolf-edit-240.json'),
                     dict({'file': 'kicksmash-music-the-wolf-edit-240.mp3', 'edit_of': self.WOLF, 'seconds': 241.94}, **extra))
            c, f, _ = self.job()
            with self.assertRaises(E.Error) as cm: E.ready('the-wolf', 240, d, client=c, measure=self.measure(127.0), fetch=self.fetch)
            self.assertIn('kicksmash-music-the-wolf-edit-240.mp3', str(cm.exception)); self.assertIn('refused', str(cm.exception))
            self.assertEqual(sorted(os.listdir(d)), ['kicksmash-music-the-wolf-edit-240-refused.json', 'kicksmash-music-the-wolf-edit-240-refused.mp3'])
            self.assertIn('tempo check', E._rjson(os.path.join(d, 'kicksmash-music-the-wolf-edit-240-refused.json'))['refused'])
            self.assertEqual(f.seen, []); self.assertIsNone(E.cached_edit(E.entry('the-wolf'), 240, d))

    def test_cache_hit_real_audio_at_half_speed(self):
        # the real check (check_file, ffmpeg) on a file in the folder: the track at its speed passes, at half speed fails
        for bpm, ok in ((124.006, True), (62.003, False)):
            d = tempfile.mkdtemp(); f = os.path.join(d, 'kicksmash-music-the-wolf-edit-60.wav'); wav(f, clicks(bpm, 60))
            E._wjson(f[:-4] + '.json', {'file': os.path.basename(f), 'edit_of': self.WOLF, 'seconds': 60.0})
            if ok:
                out, rec = E.ready('the-wolf', 60, d, client=None); self.assertAlmostEqual(rec['measured_bpm'], 124.006, delta=0.05)
            else:
                with self.assertRaises(E.Error) as cm: E.ready('the-wolf', 60, d, client=None)
                self.assertIn('half speed', str(cm.exception)); self.assertTrue(os.path.exists(f[:-4] + '-refused.wav'))

    def test_second_refused_download_keeps_the_first(self):
        n = [0]
        def fetch(url, out):
            n[0] += 1
            with open(out, 'wb') as fh: fh.write(f'run{n[0]}'.encode() * 1000)
            return out
        for _ in range(2):
            c, f, _ = self.job()
            with self.assertRaises(E.Error): E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(124.0, bpm_file=126.0), fetch=fetch)
        files = sorted(os.listdir(self.d)); self.assertEqual(len([x for x in files if x.endswith('.mp3')]), 2, files)
        with open(os.path.join(self.d, 'kicksmash-music-the-wolf-edit-240-refused.mp3'), 'rb') as fh: self.assertTrue(fh.read().startswith(b'run2'))

    def test_refused_key_is_not_tried_again(self):
        c = E.Client(key=KEY, transport=lambda u, h, b: (401, f'bad header {h["Authorization"]}'))
        with self.assertRaises(E.AuthError) as cm: E.ready('the-wolf', 240, self.d, client=c, measure=self.measure(124.0), fetch=self.fetch)
        self.assertNotIn(KEY, str(cm.exception)); self.assertEqual(self.fetched, [])

    def test_unknown_name(self):
        c, f, _ = self.job()
        with self.assertRaises(E.Error) as cm: E.ready('bounce', 240, self.d, client=c, fetch=self.fetch)
        self.assertIn("unknown music name 'bounce'", str(cm.exception)); self.assertIn('the-wolf', str(cm.exception))
        self.assertEqual(f.seen, [])


def clicks(bpm, seconds, sr=22050, t0=0.1, bass=None):
    """A made-up track: a kick (55 Hz, 120 ms) on each beat and a clap (noise burst) on beats 2 and 4; bass(i) -> the
    kick's level at beat i."""
    x = np.zeros(int(seconds * sr), np.float32); per = 60 / bpm; rng = np.random.default_rng(1)
    k = np.sin(2 * np.pi * 55 * np.arange(int(0.12 * sr)) / sr) * np.exp(-np.arange(int(0.12 * sr)) / (0.04 * sr))
    cl = rng.standard_normal(int(0.03 * sr)) * np.exp(-np.arange(int(0.03 * sr)) / (0.008 * sr)) * 0.3
    i = 0
    while t0 + i * per < seconds - 0.2:
        a = int((t0 + i * per) * sr); g = 1.0 if bass is None else bass(i)
        x[a:a + len(k)] += g * k + 0.02 * k
        if i % 2 == 1: x[a:a + len(cl)] += cl
        i += 1
    return x


def wav(path, x, sr=22050):
    import wave
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1) * 32000).astype('<i2').tobytes())


class Stretch(unittest.TestCase):
    """keeps_tempo and tempo: a piece at another speed, in whole or in part, never passes."""
    SR = 22050; WANT = 124.0

    def keeps(self, x): return E.keeps_tempo(x, self.SR, self.WANT)

    def test_the_track_and_a_cut_on_the_beat_pass(self):
        x = clicks(124.0, 120); self.assertTrue(self.keeps(x)['pass'], self.keeps(x).get('reason'))
        y = np.concatenate([x[:int(50 * 60 / 124.0 * self.SR)], x[int(120 * 60 / 124.0 * self.SR):]])
        r = self.keeps(y); self.assertTrue(r['pass'], r.get('reason'))

    def test_half_and_double_speed_fail(self):
        for bpm in (62.0, 248.0):
            x = clicks(bpm, 120); r = self.keeps(x); self.assertFalse(r['pass'], (bpm, r)); self.assertEqual(E.tempo(x, self.SR), (None, None))
            self.assertFalse(E.same_tempo(E.tempo(x, self.SR)[0], self.WANT))

    def test_a_part_at_another_speed_fails(self):
        for other in (132.0, 125.0, 62.0):
            x = np.concatenate([clicks(124.0, 140), clicks(other, 60)]); r = self.keeps(x)
            self.assertFalse(r['pass'], (other, r)); self.assertIn('no one tempo', r['reason'])
            self.assertEqual(E.tempo(x, self.SR), (None, None))

    def test_not_measured(self):
        for x in (np.zeros(self.SR * 30, np.float32), clicks(124.0, 5), np.zeros(500, np.float32)):
            r = self.keeps(x); self.assertFalse(r['pass']); self.assertIn('not measured', r['reason'])
            self.assertEqual(E.tempo(x, self.SR), (None, None))
        with self.assertRaises(ValueError): E.onsets(np.zeros(500, np.float32), self.SR)
        r = E.check_file(os.path.join(tempfile.mkdtemp(), 'none.mp3'), 124.0); self.assertFalse(r['pass']); self.assertIn('not measured', r['reason'])
        self.assertFalse(E.same_tempo(True, 1.0))

    def test_echoed_key_never_in_an_error(self):
        for st in (401, 500):
            c = E.Client(key=KEY, transport=lambda u, h, b, st=st: (st, f'echo {h["Authorization"]}'))
            with self.assertRaises(E.Error) as cm: c.tools()
            self.assertNotIn(KEY, str(cm.exception))


class Measure(unittest.TestCase):
    def test_tempo_and_phase(self):
        x = clicks(124.0, 120)
        b, t0 = E.tempo(x, 22050)
        self.assertAlmostEqual(b, 124.0, delta=0.02); self.assertLess(abs(t0 - 0.1), 0.02)
        y = clicks(125.0, 120)          # the same track 0.8 % faster: an edit that was stretched
        b2, _ = E.tempo(y, 22050)
        self.assertAlmostEqual(b2, 125.0, delta=0.02)
        self.assertTrue(E.same_tempo(b, 124.01)); self.assertFalse(E.same_tempo(b, b2)); self.assertFalse(E.same_tempo(None, b))

    def test_bass_share(self):
        sr = 22050; t = np.arange(sr * 4) / sr
        self.assertGreater(E.bass_share(np.sin(2 * np.pi * 60 * t), sr), 0.99)
        self.assertAlmostEqual(E.bass_share(np.sin(2 * np.pi * 60 * t) + np.sin(2 * np.pi * 1000 * t), sr), 0.5, delta=0.02)

    def test_drop_after_a_quiet_part_and_its_pickup(self):
        # 32 beats with a weak kick, 16 silent beats with one pickup hit on the last, then the full bass from beat 48
        def bass(i):
            if i < 32: return 0.08
            if i < 48: return 1.0 if i == 47 else 0.0
            return 1.0
        x = clicks(124.0, 70, bass=bass)
        b, t0 = E.tempo(x, 22050); d = E.drops(x, 22050, b, t0)
        self.assertTrue(d); self.assertEqual(d[0][1], 48, d)
        self.assertAlmostEqual(d[0][0], 0.1 + 48 * 60 / 124.0, delta=0.03)


if __name__ == '__main__':
    unittest.main()
