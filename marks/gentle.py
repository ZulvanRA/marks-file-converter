"""Reading documents must leave the computer usable: few processor cores, and other programs go first."""
import os


def threads():
    """A quarter of the logical processors, from 2 to 4."""
    count = os.cpu_count() or 1
    return min(count, max(2, min(4, count // 4)))


def limit_libraries():
    """The mathematics below the models. Call this before numpy is imported."""
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ.setdefault(name, str(threads()))


def limit_models():
    """Limit every model that is loaded from now on. The PDF and OCR packages load their own
    models, and only some take settings. Call this before they are imported."""
    import cv2
    import onnxruntime
    cv2.setNumThreads(threads())
    if getattr(onnxruntime.InferenceSession, "gentle", False):
        return

    class Session(onnxruntime.InferenceSession):
        gentle = True

        def __init__(self, path_or_bytes, sess_options=None, *args, **kwargs):
            options = sess_options or onnxruntime.SessionOptions()
            if not 0 < options.intra_op_num_threads <= threads():
                options.intra_op_num_threads = threads()
            # Otherwise cores that have nothing to do run in circles until there is work again.
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            super().__init__(path_or_bytes, options, *args, **kwargs)

    onnxruntime.InferenceSession = Session


def step_back():
    """Run this process, and the programs it starts, below the priority of others."""
    import win32process
    win32process.SetPriorityClass(win32process.GetCurrentProcess(), win32process.BELOW_NORMAL_PRIORITY_CLASS)
