"""Read by each Python step of local_reel.py (it puts this folder on PYTHONPATH), and by nothing else. It keeps a step inside its cores:
OpenCV on one thread (0: on a Mac it then also says 1), an onnxruntime model on REEL_THREADS threads, a thread pool of a script with REEL_THREADS workers at most. A script that names
ffmpeg by its whole path gets the runner's ffmpeg instead: that one knows the threads and the lock of the film."""
import concurrent.futures as cf, importlib.abc, importlib.util, os, subprocess, sys
N = int(os.environ.get('REEL_THREADS') or 0); BIN = os.environ.get('REEL_BIN')
if N and any(os.path.basename(x) == 'run_det.py' for x in sys.orig_argv): N = max(1, N // int(os.environ.get('PEOPLE_PROCS') or 4))      # several of these run beside each other (fastreel.players)


class After(importlib.abc.MetaPathFinder):
    """Runs `then(module)` after the first import of `name`."""
    def __init__(self, name, then): self.name, self.then = name, then

    def find_spec(self, name, path, target=None):
        if name != self.name: return None
        sys.meta_path.remove(self); spec = importlib.util.find_spec(name)
        if spec is None: return None
        run = spec.loader.exec_module
        def load(m): run(m); self.then(sys.modules.get(name, m))
        spec.loader.exec_module = load; return spec


def few_threads(ort):
    real = ort.InferenceSession
    def session(path_or_bytes, sess_options=None, *a, **k):      # the names of onnxruntime: rtmlib calls it with them
        so = sess_options or ort.SessionOptions(); so.intra_op_num_threads = min(so.intra_op_num_threads or N, N); so.inter_op_num_threads = 1
        if not a: k['providers'] = ['CPUExecutionProvider']
        return real(path_or_bytes, so, *a, **k)
    ort.InferenceSession = session


if N and BIN:
    sys.meta_path[:0] = [After('onnxruntime', few_threads), After('cv2', lambda m: m.setNumThreads(0))]
    Pool = cf.ThreadPoolExecutor
    class Few(Pool):
        def __init__(self, max_workers=None, *a, **k): Pool.__init__(self, min(max_workers or N, N), *a, **k)
    cf.ThreadPoolExecutor = Few
    start = subprocess.Popen.__init__
    def ours(self, args, *a, **k):
        if isinstance(args, (list, tuple)):
            args = [os.path.join(BIN, os.path.basename(str(x))) if str(x).startswith('/') and os.path.basename(str(x)) in ('ffmpeg', 'ffprobe') and os.path.dirname(str(x)) != BIN else x for x in args]
        start(self, args, *a, **k)
    subprocess.Popen.__init__ = ours
