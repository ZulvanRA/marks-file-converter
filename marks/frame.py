"""The window with the title bar of Windows, or borderless: then Marks draws its own bar.

A borderless window keeps its sizing frame. So it can still be resized and snapped,
and it keeps its shadow and its rounded corners.
"""
import ctypes
from ctypes import wintypes

user, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
CAPTION, STYLE = 0xC00000, -16
BORDER_COLOR, CAPTION_COLOR, DEFAULT_COLOR = 34, 35, 0xFFFFFFFF
RAIL = {True: 0x131111, False: 0xF5F4F4}         # the colour around the page (BGR), dark and light


class Frame:
    """Everything here may be called from any thread."""

    def __init__(self, window, borderless, dark):
        self.window, self.borderless, self.dark = window, borderless, dark
        self.size = self.mending = None           # the size to go back to; whether that is being done
        self.normal = True
        window.events.before_show += self._begin

    def _begin(self):
        self.form = self.window.native
        view = self.form.webview

        def ready(sender, args):
            if view.CoreWebView2:                 # lets the page say where the window can be dragged
                view.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
        view.CoreWebView2InitializationCompleted += ready
        self.form.SizeChanged += self._resized
        self.form.ResizeEnd += lambda sender, args: self._limit()
        if self.borderless:
            self._apply()

    def _run(self, action):
        from System import Action
        self.form.BeginInvoke(Action(action))

    # ---- what the page asks for

    def set(self, borderless=None, dark=None):
        def change():
            if borderless is not None:
                self.borderless = borderless
            if dark is not None:
                self.dark = dark
            self._apply()
        self._run(change)

    def minimize(self):
        from System.Windows.Forms import FormWindowState
        self._run(lambda: setattr(self.form, "WindowState", FormWindowState.Minimized))

    def maximize(self):
        """Or back to the size before."""
        from System.Windows.Forms import FormWindowState

        def change():
            self._limit()
            self.form.WindowState = FormWindowState.Normal if self.maximized else FormWindowState.Maximized
        self._run(change)

    def close(self):
        self._run(self.form.Close)

    @property
    def maximized(self):
        return bool(user.IsZoomed(self._handle()))

    # ---- on the thread of the window

    def _handle(self):
        return self.form.Handle.ToInt32()

    def _apply(self):
        handle = self._handle()
        style = user.GetWindowLongW(handle, STYLE)
        wanted = style & ~CAPTION if self.borderless else style | CAPTION
        if wanted != style:
            user.SetWindowLongW(handle, STYLE, wanted)
            user.SetWindowPos(handle, 0, 0, 0, 0, 0, 0x37)      # draw the frame again, same place and size
        for part in (BORDER_COLOR, CAPTION_COLOR):
            color = ctypes.c_uint(RAIL[self.dark] if self.borderless and part == CAPTION_COLOR else DEFAULT_COLOR)
            dwm.DwmSetWindowAttribute(handle, part, ctypes.byref(color), 4)
        self._limit()
        self._remember()

    def _limit(self):
        """Without a title bar Windows would maximize over the taskbar."""
        import clr
        from System.Drawing import Rectangle
        from System.Reflection import BindingFlags
        from System.Windows.Forms import Form, Screen
        area = Rectangle.Empty
        if self.borderless:
            screen, edge = Screen.FromHandle(self.form.Handle), self._edge()
            work = screen.WorkingArea
            area = Rectangle(work.X - screen.Bounds.X - edge, work.Y - screen.Bounds.Y - edge, work.Width + 2 * edge, work.Height + 2 * edge)
        clr.GetClrType(Form).GetProperty("MaximizedBounds", BindingFlags.Instance | BindingFlags.NonPublic).SetValue(self.form, area)

    def _edge(self):
        """How wide the invisible sizing frame is."""
        frame = wintypes.RECT()
        user.AdjustWindowRectExForDpi(ctypes.byref(frame), 0x40000, False, 0, user.GetDpiForWindow(self._handle()))
        return frame.right

    def _remember(self):
        if self.normal and not self.mending:
            self.size = (self.form.Width, self.form.Height)

    def _resized(self, sender, args):
        handle = self._handle()
        normal = not user.IsZoomed(handle) and not user.IsIconic(handle)
        if normal and not self.normal and self.borderless and self.size:
            # The form adds the height of a title bar each time it leaves another state.
            self.mending, (width, height) = True, self.size

            def mend():
                user.SetWindowPos(handle, 0, 0, 0, width, height, 0x16)
                self.mending = False
            self._run(mend)
        self.normal = normal
        self._remember()
