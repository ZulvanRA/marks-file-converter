"""Start Marks. `python -m marks --serve PORT` runs it without a window, for development."""
import ctypes
import multiprocessing
import os
import sys
import time
from pathlib import Path


def data_folder():
    return Path(os.environ.get("MARKS_DATA") or Path(os.environ["APPDATA"]) / "Marks")


class Native:
    """The window and the file dialogs of Windows."""
    window = frame = None
    folder = str(Path.home() / "Downloads")     # where the last file was saved

    def choose_folder(self, start):
        import webview
        found = self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        return found[0] if found else None

    def save_file(self, name, kind):
        import webview
        label = {"html": "Web page (*.html)", "pdf": "PDF document (*.pdf)"}.get(kind) or f"{kind.upper()} picture (*.{kind})"
        found = self.window.create_file_dialog(webview.FileDialog.SAVE, directory=self.folder, save_filename=name, file_types=(label,))
        if not found:
            return None
        path = found if isinstance(found, str) else found[0]
        self.folder = str(Path(path).parent)
        return path if path.lower().endswith("." + kind) else f"{path}.{kind}"


def already_open():
    """True if Marks runs already; then its window comes to the front."""
    kernel, user = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.windll.user32
    already_open.mutex = kernel.CreateMutexW(None, False, "Local\\MarksApp")
    if ctypes.get_last_error() != 183:          # ERROR_ALREADY_EXISTS
        return False
    window = user.FindWindowW(None, "Marks")
    if window:
        user.ShowWindow(window, 9)              # restore
        user.SetForegroundWindow(window)
    return True


def main():
    multiprocessing.freeze_support()
    for name in ("stdout", "stderr"):           # a windowed program has no console
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    from .server import Service, serve
    if "--serve" in sys.argv:
        service = Service(data_folder(), token=os.environ.get("MARKS_TOKEN"))
        print(serve(service, int(sys.argv[sys.argv.index("--serve") + 1])), flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            service.close()
        return
    if already_open():
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Marks.App")
    import webview
    from .frame import Frame
    native = Native()
    service = Service(data_folder(), native)
    dark = service.settings.values["theme"] == "dark" or service.settings.values["theme"] == "system" and prefers_dark()
    webview.settings["ALLOW_DOWNLOADS"] = False
    borderless = service.settings.values["window"] != "windowed"
    # The page needs to know this before it can ask, or it would start in the wrong colour.
    address = f"{serve(service)}&dark={int(dark)}&borderless={int(borderless)}&sidebar={int(bool(service.settings.values['sidebar']))}"
    window = webview.create_window("Marks", address, width=1280, height=820, min_size=(860, 560),
                                   background_color="#111214" if dark else "#ffffff", text_select=True)
    native.window, native.frame = window, Frame(window, borderless, dark)

    def closing():
        if service.unsaved and not window.create_confirmation_dialog(
                "Close without saving?", "You have changes that are not saved yet. If you close Marks, they are lost."):
            return False
        if service.conversions.busy():
            return window.create_confirmation_dialog(
                "Close Marks?", "Some files are still being converted. If you close Marks, they are not added.")
    window.events.closing += closing
    webview.start(icon=str(Path(__file__).parent / "marks.ico"))
    service.close()


def prefers_dark():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


if __name__ == "__main__":
    main()
