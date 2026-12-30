"""A second process that does the slow work, so that a heavy or crashing document
never blocks the window and can be stopped at any time."""
import multiprocessing
import os
import signal
import threading

from .library import ASSETS, LibraryError

IDLE_SECONDS = 120                 # then the process, and the memory of the OCR models, is released


class Stopped(Exception):
    pass


def worker(connection):
    """Runs in the second process."""
    from . import gentle
    gentle.step_back()
    gentle.limit_libraries()
    from . import compress, converter, index, scan, targets
    while True:
        try:
            path, target, out = connection.recv()
        except (EOFError, OSError):
            return
        say = lambda text: connection.send(("progress", text))
        try:
            if target == "combine":
                notes = targets.combine(path, out, say, lambda pid: connection.send(("helper", pid)))
                connection.send(("done", notes))
            elif target == "scan":
                connection.send(("done", scan.scan(path, say)))
            elif target == "compress":
                connection.send(("done", compress.compress(path[0], path[1], out, say)))
            elif target == "text":
                connection.send(("done", index.plain_text(path)))
            elif target == "markdown":
                doc = converter.convert(path, ASSETS, say)
                connection.send(("done", (doc.markdown, doc.images, doc.reviews)))
            else:
                notes = targets.make(path, target, out, say, lambda pid: connection.send(("helper", pid)))
                connection.send(("done", notes))
        except converter.ConvertError as e:
            connection.send(("failed", str(e)))
        except MemoryError:
            connection.send(("failed", "There is not enough memory to read this file."))
        except Exception as e:
            if target != "text":                 # a crash that the user should hear about
                raise
            connection.send(("failed", str(e)))


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = self.pipe = self.helper = self.timer = None
        self.closed = False

    def run(self, path, target, out=None, progress=lambda text: None, stopping=lambda: False):
        """The result of the worker. For the target "combine", `path` is a list of
        (path, name), and for "compress" it is (path, level). Raises LibraryError, or Stopped."""
        with self.lock:
            if self.timer:
                self.timer.cancel()
            try:
                return self._run((path if target in ("combine", "compress") else str(path), target, out and str(out)), progress, stopping)
            finally:
                self.timer = threading.Timer(IDLE_SECONDS, self._idle)
                self.timer.daemon = True
                self.timer.start()

    def _run(self, request, progress, stopping):
        if self.closed:
            raise Stopped
        self._start()
        self.pipe.send(request)
        while True:
            if self.closed or stopping():
                self._stop()
                raise Stopped
            try:
                if not self.pipe.poll(0.05):
                    if self.process.is_alive():
                        continue
                    raise EOFError
                kind, data = self.pipe.recv()
            except (EOFError, OSError):
                self._stop()
                raise LibraryError("The converter closed unexpectedly on this file.")
            if kind == "progress":
                progress(data)
            elif kind == "helper":
                self.helper = data
            elif kind == "failed":
                raise LibraryError(data)
            else:
                return data

    def _start(self):
        if self.process and self.process.is_alive():
            return
        context = multiprocessing.get_context("spawn")
        self.pipe, other = context.Pipe()
        self.process = context.Process(target=worker, args=(other,), daemon=True)
        self.process.start()
        other.close()

    def _stop(self):
        if self.process:
            self.process.terminate()
            self.process.join(5)
            self.pipe.close()
        if self.helper:                    # the Word or Excel that Marks started; PowerPoint never tells its process
            try:
                os.kill(self.helper, signal.SIGTERM)
            except OSError:
                pass
        self.process = self.pipe = self.helper = None

    def _idle(self):
        if self.lock.acquire(blocking=False):
            try:
                self._stop()
            finally:
                self.lock.release()

    def close(self):
        """End for good. Work that runs notices it and stops first, so that only one thread ends the process."""
        self.closed = True
        free = self.lock.acquire(timeout=10)
        try:
            self._stop()
        finally:
            if free:
                self.lock.release()
