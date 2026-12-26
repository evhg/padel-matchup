"""Read by each Python step of local_reel.py and of the job on Modal (fastreel.few_threads): both put this folder on PYTHONPATH. It keeps a step inside its cores:
OpenCV on one thread (0: on a Mac it then also says 1), an onnxruntime or torch model on REEL_THREADS threads, a thread pool of a script with REEL_THREADS workers at most. A script that names
ffmpeg by its whole path gets the runner's ffmpeg instead (REEL_BIN, on the Mac only): that one knows the threads and the lock of the film. In the process of a Modal step
itself few_threads loads this file under another name: the pools of Modal's own code are then left alone."""
import concurrent.futures as cf, importlib.abc, importlib.util, os, subprocess, sys
N = int(os.environ.get('REEL_THREADS') or 0); BIN = os.environ.get('REEL_BIN')
if N and any(os.path.basename(x) == 'run_det.py' for x in sys.orig_argv): N = max(1, N // max(1, int(os.environ.get('PEOPLE_PROCS') or 4)))      # several of these run beside each other (fastreel.players)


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
    """Each model on N threads and on the processor. The class stays the class of the library: only the start of a session is another one."""
    real = ort.InferenceSession; first = real.__init__
    def begin(self, path_or_bytes, sess_options=None, providers=None, provider_options=None, **k):      # the names of onnxruntime: rtmlib calls it with them
        so = sess_options or ort.SessionOptions(); so.intra_op_num_threads = min(so.intra_op_num_threads or N, N); so.inter_op_num_threads = 1
        asked = [p if isinstance(p, (tuple, list)) else (p, (provider_options or [])[i:i + 1]) for i, p in enumerate(providers or [])]
        own = next((o for p, o in asked if p == 'CPUExecutionProvider' and o), None); own = own[0] if isinstance(own, list) else own
        first(self, path_or_bytes, so, providers=['CPUExecutionProvider'], **({'provider_options': [own]} if own else {}), **k)
    real.__init__ = begin


def few_torch(torch): torch.set_num_threads(min(torch.get_num_threads(), N)); torch.set_num_interop_threads(1)


if N:
    sys.meta_path[:0] = [After('onnxruntime', few_threads), After('cv2', lambda m: m.setNumThreads(0)), After('torch', few_torch)]
if N and __name__ == 'sitecustomize':
    pool = cf.ThreadPoolExecutor.__init__
    def few(self, max_workers=None, *a, **k): pool(self, min(max_workers or N, N), *a, **k)
    cf.ThreadPoolExecutor.__init__ = few
if N and BIN:
    start = subprocess.Popen.__init__
    def ours(self, args, *a, **k):
        if isinstance(args, (list, tuple)):
            args = [os.path.join(BIN, os.path.basename(str(x))) if str(x).startswith('/') and os.path.basename(str(x)) in ('ffmpeg', 'ffprobe') and os.path.dirname(str(x)) != BIN else x for x in args]
        start(self, args, *a, **k)
    subprocess.Popen.__init__ = ours
