"""The in-game overlay: a small always-on-top window that floats over Star
Citizen (borderless windowed mode). It never touches the game process, so
it's anti-cheat safe.

It runs as its own process (`sc-toolkit --overlay`), started by the main
app: on Linux it runs on XWayland (xcb), because Wayland doesn't let a
window keep itself on top of others and doesn't allow global hotkeys,
while X11 windows can do both over the (also XWayland) game. The main
launcher stays native Wayland.

Layout: a slim bar with the tools (icon, one-word caption, its key 1–5
while the overlay has the keyboard), the click-through dot, minimise and
⋯ (opacity, hide, settings), and a status line under it that names
whatever the pointer is on — the overlay has no tooltips (on layer-shell each
is a popup window that flickers). Picking a tool expands its panel
underneath; picking it again collapses back to the bar. Minimised, the
overlay is one line: the current objective, how long you've been on it,
where you are. The opacity fades the background only, never the text.

Placing it (#56): drag the bar (anywhere on it but its buttons) and it
snaps to the screen's edges; ⋯ has quick positions and Reset position. The
bar keeps its place, and a panel opens towards the free side of the screen
(a bar in the lower half opens upwards, in the right half leftwards), so it
never ends up off-screen; positions are kept per screen setup. Opacity,
each tool's size and whether it follows the game are remembered too.
"""

from __future__ import annotations

import html
import json
import sys
import time

import psutil
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QRegion, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import config, ipc
from app.hotkeys import GlobalHotkeys, label as hotkey_label

STATE_FILE = config.USER_CONFIG_DIR / "overlay.json"

# tool id -> (what it is, for the status line; icon in assets/icons; default panel size; caption)
TOOLS = {
    "missions": ("what you're on, objectives, possible blueprints", "missions", QSize(440, 600), "Missions"),
    "session": ("where you are, this session's numbers and blueprints", "session", QSize(400, 600), "Session"),
    "mining": ("where ores spawn, radar signatures", "mining", QSize(480, 640), "Mining"),
    "salvage": ("which claim ship pays the most", "salvage", QSize(480, 620), "Salvage"),
    "maps": ("community one-page guides", "scmaps", QSize(560, 640), "Maps"),
    "craft": ("your tracked build plans: ore to mine, items to craft", "craft", QSize(440, 600), "Craft"),
}
TOOL_ICON = QSize(20, 20)
BAR_MIN_WIDTH = 400
# The vertical panel: one size for every tool (switching tools never moves its edges); the user's
# resize is kept for all of them. Default: PANEL_WIDTH wide, PANEL_HEIGHT_SHARE of the screen tall.
PANEL_WIDTH = 480
PANEL_HEIGHT_SHARE = 0.72
PANEL_MIN_HEIGHT = 300
SNAP = 28                    # px: dragged this close to a screen edge, it snaps to it
EDGE = 0                     # px: the gap to the screen edge when snapped or placed (flush, like the HUD)
LARGE = 0.9                  # Maps' large view: this much of the screen
# The horizontal layout (#74): a "band" along the top of the screen, a header row over the
# open tool's columns, instead of the tall panel that covers the game's own UI.
BAND_HEADER = 32
BAND_HEIGHTS = {"compact": 120, "normal": 152, "tall": 220}   # the whole band, header included
BAND_WIDTH = 1480            # default width, but at most BAND_MAX_SHARE of the screen
BAND_MAX_SHARE = 0.8
BAND_MIN_WIDTH = 760
DROP_GAP = 4                 # px between the band and a list or menu dropped from it

MIN_OPACITY, MAX_OPACITY = 30, 100


def _skip_taskbar(win_id: int) -> None:
    """X11: keep the overlay out of the taskbar and pager (Qt.Tool doesn't
    on X11; on Windows it does). A _NET_WM_STATE request to the WM, sent
    after every show because the WM resets the state on map."""
    import ctypes
    import ctypes.util

    class XClientMessageEvent(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                    ("display", ctypes.c_void_p), ("window", ctypes.c_ulong),
                    ("message_type", ctypes.c_ulong), ("format", ctypes.c_int),
                    ("data", ctypes.c_long * 5)]

    class XEvent(ctypes.Union):
        _fields_ = [("xclient", XClientMessageEvent), ("pad", ctypes.c_long * 24)]

    try:
        x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    except OSError:
        return
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long,
                             ctypes.POINTER(XEvent)]
    x.XFlush.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    dpy = x.XOpenDisplay(None)
    if not dpy:
        return
    CLIENT_MESSAGE, NET_WM_STATE_ADD = 33, 1
    SUBSTRUCTURE_REDIRECT, SUBSTRUCTURE_NOTIFY = 1 << 20, 1 << 19
    ev = XEvent()
    ev.xclient.type = CLIENT_MESSAGE
    ev.xclient.window = win_id
    ev.xclient.message_type = x.XInternAtom(dpy, b"_NET_WM_STATE", False)
    ev.xclient.format = 32
    ev.xclient.data[0] = NET_WM_STATE_ADD
    ev.xclient.data[1] = x.XInternAtom(dpy, b"_NET_WM_STATE_SKIP_TASKBAR", False)
    ev.xclient.data[2] = x.XInternAtom(dpy, b"_NET_WM_STATE_SKIP_PAGER", False)
    ev.xclient.data[3] = 1   # source: application
    x.XSendEvent(dpy, x.XDefaultRootWindow(dpy), False,
                 SUBSTRUCTURE_REDIRECT | SUBSTRUCTURE_NOTIFY, ctypes.byref(ev))
    x.XFlush(dpy)
    x.XCloseDisplay(dpy)


def _set_osd_type(win_id: int) -> None:
    """X11: mark the overlay as an on-screen display. KWin stacks active
    fullscreen windows (the game) above ordinary keep-above windows, but
    OSDs above those. Must be set before the window is mapped. KWin then
    won't move or resize it itself, so the overlay does that on its own
    (see _drag and _ResizeGrip)."""
    import ctypes
    import ctypes.util

    try:
        x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    except OSError:
        return
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    x.XFlush.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    dpy = x.XOpenDisplay(None)
    if not dpy:
        return
    XA_ATOM, PROP_MODE_REPLACE = 4, 0
    # KDE's OSD type, with the standard notification type for other WMs.
    names = (b"_KDE_NET_WM_WINDOW_TYPE_ON_SCREEN_DISPLAY", b"_NET_WM_WINDOW_TYPE_NOTIFICATION")
    atoms = (ctypes.c_ulong * len(names))(*[x.XInternAtom(dpy, n, False) for n in names])
    x.XChangeProperty(dpy, win_id, x.XInternAtom(dpy, b"_NET_WM_WINDOW_TYPE", False), XA_ATOM, 32,
                      PROP_MODE_REPLACE, atoms, len(names))
    x.XFlush(dpy)
    x.XCloseDisplay(dpy)


class _ResizeGrip(QSizeGrip):
    """Resizes the overlay itself: KWin doesn't resize OSD windows, and on
    layer-shell the overlay is a panel inside the surface, not a window."""

    def _overlay(self) -> QWidget:
        w = self.parentWidget()
        while w is not None and not isinstance(w, OverlayWindow):
            w = w.parentWidget()
        return w or self.window()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            win = self._overlay()
            self._start = (event.globalPosition().toPoint(), win.size())
            win._manual = True             # the size moves the bar's home, not the other way round
            event.accept()

    def mouseMoveEvent(self, event):
        start = getattr(self, "_start", None)
        if start is None:
            return
        win = self._overlay()
        delta = event.globalPosition().toPoint() - start[0]
        minimum = win.panel_min() if hasattr(win, "panel_min") else win.minimumSizeHint()
        win.resize(max(minimum.width(), start[1].width() + delta.x()),
                   max(minimum.height(), start[1].height() + delta.y()))
        event.accept()

    def mouseReleaseEvent(self, event):
        self._start = None
        win = self._overlay()
        if getattr(win, "_manual", False):
            win._manual = False
            win._home = win._home_from(win.geometry())
            win._save_home()
            if hasattr(win, "_remember_size"):
                win._remember_size()        # the user's size: the only thing that sets it
        event.accept()

    def paintEvent(self, _event):
        from PySide6.QtGui import QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(_PanelFrame.ACCENT), 1.5))
        for d in (5, 10):
            p.drawLine(QPointF(w - d - 1, h - 1), QPointF(w - 1, h - d - 1))


def _copy_shape_to_input(win_id: int) -> None:
    """X11: Qt's setMask() only shapes what is drawn; make the input shape
    match, so clicks inside the hole go to the window underneath."""
    import ctypes
    import ctypes.util

    try:
        x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        xe = ctypes.CDLL(ctypes.util.find_library("Xext") or "libXext.so.6")
    except OSError:
        return

    class XRectangle(ctypes.Structure):
        _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                    ("width", ctypes.c_ushort), ("height", ctypes.c_ushort)]

    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XFree.argtypes = [ctypes.c_void_p]
    x.XFlush.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xe.XShapeGetRectangles.restype = ctypes.POINTER(XRectangle)
    xe.XShapeGetRectangles.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
                                       ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    xe.XShapeCombineRectangles.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.POINTER(XRectangle), ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int]
    dpy = x.XOpenDisplay(None)
    if not dpy:
        return
    SHAPE_BOUNDING, SHAPE_INPUT, SHAPE_SET = 0, 2, 0
    count, ordering = ctypes.c_int(), ctypes.c_int()
    rects = xe.XShapeGetRectangles(dpy, win_id, SHAPE_BOUNDING, ctypes.byref(count), ctypes.byref(ordering))
    if rects:
        xe.XShapeCombineRectangles(dpy, win_id, SHAPE_INPUT, 0, 0, rects, count.value,
                                   SHAPE_SET, ordering.value)
        x.XFree(rects)
    x.XFlush(dpy)
    x.XCloseDisplay(dpy)


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def reset_saved_position() -> None:
    """Forgets where the overlay was (e.g. off-screen after changing
    monitors); the next start puts it in its default place. For when it
    isn't running (the launcher's Settings); a running one: "reset-position"."""
    state = _load_state()
    for key in ("positions", "pos", "layer_pos", "pos_h", "layer_pos_h"):
        state.pop(key, None)
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, indent=2))
    except OSError:
        pass


class _InputShield(QWidget):
    """A dimmed, full-screen layer under the overlay while it's interactive:
    every click and mouse movement lands here instead of in the game (which
    would otherwise shoot or turn). Click-through mode or hiding the overlay
    removes it."""

    def __init__(self, hint: str, overlay: QWidget):
        super().__init__()
        self.hint = hint
        self.overlay = overlay
        kind = Qt.Window if sys.platform.startswith("linux") else Qt.Tool
        self.setWindowFlags(kind | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Uplink overlay shield")

    def cover(self, screen) -> None:
        self._target = screen.geometry()
        self.setGeometry(self._target)
        self.show()   # before set_hole(): the input shape needs the native window

    def set_hole(self, rect: QRect) -> None:
        """Leaves out the overlay's own area (screen coordinates), so the
        shield never covers it: XWayland routes clicks by its own stacking
        order, which can differ from KWin's."""
        local = QRect(rect.topLeft() - self.geometry().topLeft(), rect.size())
        self.setMask(QRegion(self.rect()).subtracted(QRegion(local)))
        if QApplication.platformName() == "xcb" and self.isVisible():
            QApplication.sync()   # Qt's shape request must reach the X server first
            _copy_shape_to_input(int(self.winId()))

    def moveEvent(self, event):
        # KWin re-places OSD windows (like the overlay itself); stay on the screen.
        super().moveEvent(event)
        target = getattr(self, "_target", None)
        if target is not None and self.pos() != target.topLeft():
            self.move(target.topLeft())

    def showEvent(self, event):
        if QApplication.platformName() == "xcb":
            _set_osd_type(int(self.winId()))
        super().showEvent(event)
        if QApplication.platformName() == "xcb":
            QTimer.singleShot(0, lambda: _skip_taskbar(int(self.winId())))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 70))
        font = p.font()
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255, 150))
        p.drawText(self.rect().adjusted(0, 0, 0, -28), Qt.AlignHCenter | Qt.AlignBottom, self.hint)

    def mousePressEvent(self, event):
        # Swallowed, so it never reaches the game; keep the overlay on top and focused.
        event.accept()
        self.overlay.raise_()
        self.overlay.activateWindow()


class _Dot(QWidget):
    """The click-through state: filled green while the overlay takes clicks,
    hollow while they go through to the game."""

    def __init__(self, parent: QWidget, size: QSize = QSize(30, 30)):
        super().__init__(parent)
        self.on = True
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedSize(size)

    def set_on(self, on: bool) -> None:
        self.on = on
        self.update()

    def paintEvent(self, _e):
        from app.theme import PALETTE

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.width() / 2 - 5, self.height() / 2 - 5, 10, 10)
        if self.on:
            halo = QColor(PALETTE["success"])
            halo.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(r.adjusted(-3, -3, 3, 3))
            p.setBrush(QColor(PALETTE["success"]))
            p.drawEllipse(r)
        else:
            from PySide6.QtGui import QPen

            p.setPen(QPen(QColor(PALETTE["text_muted"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(r.adjusted(1, 1, -1, -1))


class _InlineMenu(QFrame):
    """The ⋯ menu, as a child of the overlay (a QMenu would be a popup
    window: those flicker on the layer-shell surface)."""

    def __init__(self, overlay: "OverlayWindow"):
        super().__init__(overlay, objectName="OverlayMenu")
        self.overlay = overlay
        self.setFixedWidth(270)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(2)
        row = QHBoxLayout()
        row.setContentsMargins(9, 2, 4, 2)
        row.addWidget(QLabel("Background opacity", objectName="OverlayMenuText"), stretch=1)
        minus = QPushButton("−", objectName="OverlayStep")
        minus.clicked.connect(lambda: overlay.set_opacity(overlay._opacity - 10))
        row.addWidget(minus)
        self.value = QLabel("", objectName="OverlayMenuValue")
        self.value.setFixedWidth(40)
        self.value.setAlignment(Qt.AlignCenter)
        row.addWidget(self.value)
        plus = QPushButton("+", objectName="OverlayStep")
        plus.clicked.connect(lambda: overlay.set_opacity(overlay._opacity + 10))
        row.addWidget(plus)
        v.addLayout(row)
        self.ct = self._item(v, "Click-through", hotkey_label("toggle-clickthrough"), overlay.toggle_click_through)
        self.mini = self._item(v, "Minimise to one line", "", lambda: overlay.set_minimized(True))
        self.layout_item = self._item(v, "Switch to horizontal layout", "", overlay.toggle_layout)
        # The band's height: three presets, so its columns stay predictable (no free height drag).
        self.heights = QWidget()
        row = QHBoxLayout(self.heights)
        row.setContentsMargins(9, 2, 4, 2)
        row.setSpacing(3)
        row.addWidget(QLabel("Band height", objectName="OverlayMenuText"), stretch=1)
        self.height_btns = {}
        for preset, glyph in (("compact", "S"), ("normal", "M"), ("tall", "L")):
            btn = QPushButton(glyph, objectName="OverlayStep")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, h=preset: overlay.set_band_height(h))
            overlay._hint(btn, f"<b>{preset.capitalize()}</b> band · {BAND_HEIGHTS[preset]} px")
            row.addWidget(btn)
            self.height_btns[preset] = btn
        v.addWidget(self.heights)
        sep = QFrame(objectName="OverlayMenuSep")
        sep.setFixedHeight(1)
        v.addWidget(sep)
        # Quick positions: the bar to a corner or the middle of a side; the band along the top or bottom.
        self.positions = {
            "vertical": self._positions(v, (("tl", "↖", "top left"), ("tr", "↗", "top right"),
                                            ("ml", "◂", "left, middle"), ("mr", "▸", "right, middle"),
                                            ("bl", "↙", "bottom left"), ("br", "↘", "bottom right"))),
            "horizontal": self._positions(v, (("tc", "↑", "top centre"), ("bc", "↓", "bottom centre"))),
        }
        self._item(v, "Reset position", "", overlay.reset_position)
        sep = QFrame(objectName="OverlayMenuSep")
        sep.setFixedHeight(1)
        v.addWidget(sep)
        self._item(v, "Hide overlay", hotkey_label("toggle-overlay"), overlay.hide_overlay)
        self._item(v, "Overlay settings in Uplink", "", lambda: ipc.send(ipc.MAIN, "settings"))

    def _positions(self, v, places) -> QWidget:
        box = QWidget()
        pos = QHBoxLayout(box)
        pos.setContentsMargins(9, 2, 4, 2)
        pos.setSpacing(3)
        pos.addWidget(QLabel("Move to", objectName="OverlayMenuText"), stretch=1)
        overlay = self.overlay
        for where, glyph, name in places:
            btn = QPushButton(glyph, objectName="OverlayStep")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, w=where: (overlay._show_menu(False), overlay.move_to(w)))
            overlay._hint(btn, f"<b>Move</b> the overlay to the screen's {name}")
            pos.addWidget(btn)
        v.addWidget(box)
        return box

    def _item(self, v, text: str, key: str, slot) -> QPushButton:
        btn = QPushButton(objectName="OverlayMenuItem")
        btn.setCursor(Qt.PointingHandCursor)
        row = QHBoxLayout(btn)
        row.setContentsMargins(9, 0, 6, 0)
        t = btn.text_label = QLabel(text, objectName="OverlayMenuText")
        t.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.addWidget(t, stretch=1)
        if key:
            k = QLabel(key, objectName="OverlayMenuKey")
            k.setAttribute(Qt.WA_TransparentForMouseEvents)
            row.addWidget(k)
        btn.setFixedHeight(32)

        def run():
            self.overlay._show_menu(False)
            slot()
        btn.clicked.connect(run)
        v.addWidget(btn)
        return btn

    def sync(self) -> None:
        ov = self.overlay
        self.set_opacity(ov._opacity)
        self.mini.setVisible(not ov.horizontal)
        self.layout_item.text_label.setText("Switch to vertical layout" if ov.horizontal else "Switch to horizontal layout")
        self.heights.setVisible(ov.horizontal)
        for preset, btn in self.height_btns.items():
            btn.setChecked(preset == ov.band_height)
        for mode, box in self.positions.items():
            box.setVisible(mode == ov.layout_mode)

    def set_opacity(self, value: int) -> None:
        self.value.setText(f"{value}%")


class _MinimisedBar(QFrame):
    """The minimised overlay: the tracked mission's current objective, how
    long ago you accepted it, and where you are (from the live log)."""

    expand = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, objectName="OverlayMini")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 2, 4)
        row.setSpacing(8)
        grip = QLabel("⠿", objectName="OverlayGrip")
        row.addWidget(grip, alignment=Qt.AlignTop)
        icon = QLabel()
        icon.setPixmap(QIcon(str(config.ICONS_DIR / "missions.png")).pixmap(TOOL_ICON))
        row.addWidget(icon, alignment=Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        # The objective wraps: the bar keeps its width and grows downwards.
        self.objective = QLabel("", objectName="OverlayMiniObjective")
        self.objective.setWordWrap(True)
        text.addWidget(self.objective)
        meta = QHBoxLayout()
        meta.setSpacing(8)
        self.timer = QLabel("", objectName="OverlayMiniTimer")
        meta.addWidget(self.timer)
        self.place = QLabel("", objectName="OverlayMiniPlace")
        self.place.setWordWrap(True)
        meta.addWidget(self.place, stretch=1)
        text.addLayout(meta)
        row.addLayout(text, stretch=1)
        expand = QPushButton("⤢", objectName="OverlayIcon")
        expand.setCursor(Qt.PointingHandCursor)
        expand.setFixedSize(30, 30)
        expand.clicked.connect(self.expand.emit)
        row.addWidget(expand, alignment=Qt.AlignTop)
        self._clock = QTimer(self, interval=20_000, timeout=self.refresh)
        self._feed = None

    def start(self) -> None:
        from app.ui import overlay_live

        if self._feed is None:
            self._feed = overlay_live.feed()
            self._feed.changed.connect(self.refresh)
        self._feed.want()
        self._clock.start()
        self.refresh()

    def stop(self) -> None:
        self._clock.stop()

    def refresh(self) -> None:
        if self._feed is None or not self.isVisible() and not self.parent():
            return
        from app.stats import pretty
        from app.ui import overlay_live

        tr = self._feed.tracker
        active = tr.active_missions()
        moved = [m for m in active if m.objective_changed is not None]
        tracked = max(moved, key=lambda m: m.objective_changed) if moved else (active[0] if active else None)
        state = self._feed.state
        if tracked is not None:
            current = tracked.current_objective
            text = current.text if current is not None else overlay_live._mission_title(tracked, None)
            self.objective.setText("▶  " + text)
            self.timer.setText(overlay_live._ago(tracked.accepted))
        elif state == "disabled":
            self.objective.setText("The live log is off (LIVE LOG in Uplink)")
            self.timer.setText("")
        elif state in ("off", "waiting") and not tr.session:
            self.objective.setText("Waiting for Star Citizen…")
            self.timer.setText("")
        else:
            self.objective.setText("No active mission")
            self.timer.setText("")
        self.place.setText(pretty(tr.location) if tr.location else "")
        self.timer.setVisible(bool(self.timer.text()))
        win = self.window()
        if hasattr(win, "minimized") and win.minimized:
            QTimer.singleShot(0, win._fit_bar)


class _BandTab(QPushButton):
    """A tool in the band's header row: icon, caption and its key, side by side."""

    def __init__(self, icon: str | None, caption: str, key: str, parent=None):
        super().__init__(parent, objectName="BandTab")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(BAND_HEADER - 8)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(6)
        parts = []
        if icon:
            ic = QLabel()
            ic.setPixmap(QIcon(str(config.ICONS_DIR / f"{icon}.png")).pixmap(QSize(16, 16)))
            parts.append(ic)
        cap = self.caption = QLabel(caption.upper(), objectName="BandTabCaption")
        k = QLabel(key, objectName="BandTabKey")
        parts += [cap, k]
        for w in parts:
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            row.addWidget(w)
        self.setMinimumWidth(row.sizeHint().width())   # a button doesn't size to its layout
        self.toggled.connect(self._on)

    def _on(self, on: bool) -> None:
        # `#BandTab:checked #BandTabCaption` isn't re-evaluated when the tab changes; a property is.
        self.caption.setProperty("on", on)
        self.caption.style().unpolish(self.caption)
        self.caption.style().polish(self.caption)


class _GlyphButton(QPushButton):
    """A header button with a drawn icon: "minimise" (a line with an arrow up
    to it: down to one line), "layout" (a small picture of the layout it
    switches TO, with a turn arrow: a wide band from the panel, a tall panel
    from the band)."""

    def __init__(self, kind: str, overlay: "OverlayWindow", size: QSize):
        super().__init__(objectName="OverlayIcon")
        self.kind, self.overlay = kind, overlay
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size)

    def paintEvent(self, event):
        super().paintEvent(event)            # the hover background from the stylesheet
        from PySide6.QtGui import QPainterPath, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor("#ffffff" if self.underMouse() else "#cfd8de")
        pen = QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "minimise":
            p.drawLine(QPointF(cx - 7, cy - 5), QPointF(cx + 7, cy - 5))
            p.drawLine(QPointF(cx, cy - 1), QPointF(cx, cy + 6))
            p.drawPolyline([QPointF(cx - 4, cy + 2), QPointF(cx, cy - 2), QPointF(cx + 4, cy + 2)])
            return
        # layout: the target layout's outline (its header row drawn in), then a turn arrow ↷
        if self.overlay.horizontal:
            box = QRectF(cx - 9, cy - 4, 9, 13)          # back to the tall panel
        else:
            box = QRectF(cx - 10, cy + 1, 16, 7)         # to the wide band along the top
        p.drawRect(box)
        p.drawLine(QPointF(box.left(), box.top() + 3), QPointF(box.right(), box.top() + 3))
        turn = QRectF(cx + 1, cy - 10, 9, 8)
        arc = QPainterPath()
        arc.arcMoveTo(turn, 180)
        arc.arcTo(turn, 180, -180)
        p.setPen(QPen(QColor(_PanelFrame.ACCENT), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(arc)
        tip = QPointF(turn.right(), turn.center().y() + 2)
        p.drawPolyline([QPointF(tip.x() - 3, tip.y() - 3), tip, QPointF(tip.x() + 3, tip.y() - 3)])


class _PanelFrame(QFrame):
    """The vertical panel's frame (design V3 "Visor Card"): a plate with two cut
    corners (top left, bottom right), a thin glowing cyan rim like the band's,
    and a faint line under the header."""

    CUT = 22
    ACCENT = "#5fd4e6"

    def __init__(self):
        super().__init__(objectName="OverlayFrame")
        self.fill_alpha = 0.94
        self.header: QWidget | None = None
        self.rail: QWidget | None = None

    def set_fill_alpha(self, alpha: float) -> None:
        self.fill_alpha = alpha
        self.update()

    def paintEvent(self, _event):
        from PySide6.QtGui import QLinearGradient, QPainterPath, QPen, QPolygonF

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, c = self.width() - 0.5, self.height() - 0.5, self.CUT
        pts = [QPointF(c, 0.5), QPointF(w, 0.5), QPointF(w, h - c), QPointF(w - c, h),
               QPointF(0.5, h), QPointF(0.5, c)]
        path = QPainterPath()
        path.addPolygon(QPolygonF(pts))
        path.closeSubpath()
        top, bottom = QColor(8, 14, 20), QColor(10, 18, 26)
        top.setAlphaF(self.fill_alpha)
        bottom.setAlphaF(self.fill_alpha * 0.92)
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0, top)
        grad.setColorAt(1, bottom)
        p.fillPath(path, grad)
        accent = QColor(self.ACCENT)
        through = bool(self.property("clickThrough"))   # a little dimmer, never dashed
        glow = QColor(accent)
        glow.setAlphaF(0.10 if through else 0.16)
        p.strokePath(path, QPen(glow, 5, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
        edge = QColor(accent)
        edge.setAlphaF(0.5 if through else 0.7)
        p.strokePath(path, QPen(edge, 1, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
        p.setPen(QPen(accent, 2.5))
        p.drawLine(pts[5], pts[0])
        p.drawLine(pts[2], pts[3])
        sep = QColor(accent)
        sep.setAlphaF(0.22)
        p.setPen(QPen(sep, 1))
        if self.header is not None and self.header.isVisible():
            top_left = self.header.mapTo(self, QPoint(0, 0))
            y = top_left.y() + self.header.height() + 3.5
            p.drawLine(QPointF(top_left.x(), y), QPointF(top_left.x() + self.header.width(), y))
        body = self.findChild(QWidget, "OverlayBody")
        if self.rail is not None and self.rail.isVisible() and body is not None and body.isVisible():
            # Between the panel and the tools' column.
            x = (self.rail.x() if self.rail.x() > body.x() else self.rail.geometry().right() + 1) + 0.5
            p.drawLine(QPointF(x, 10), QPointF(x, h - 10))


def hud_style(widget: QWidget, on: bool, up: bool = False) -> None:
    """Gives a popup (a drop, the ⋯ menu, a combo's list) the band's visor look
    while the overlay is the band: QSS keys on the `hud` and `up` properties."""
    if widget.property("hud") == on and widget.property("up") == up:
        return
    widget.setProperty("hud", on)
    widget.setProperty("up", up)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    for child in widget.findChildren(QWidget):
        child.style().unpolish(child)
        child.style().polish(child)


class _BandFrame(QFrame):
    """The band's frame, drawn like a visor rim: flush with the screen edge it
    hangs from, wider there, its sides angled in towards the free edge, with a
    thin glowing outline (#74, frame A "Visor Lip"). Mirrored when the band is
    at the bottom; a plain rectangle for Maps' large view."""

    SLANT = 0.22                 # the sides' run per pixel of height (34 px on the normal band)
    ACCENT = "#5fd4e6"

    def __init__(self, parent: QWidget):
        super().__init__(parent, objectName="BandFrame")
        self.mode = "top"            # "top" (hangs from the top edge), "bottom" or "rect"
        self.fill_alpha = 0.94
        self.header_h = BAND_HEADER
        self.header_top = 0          # the bottom band's header sits below the fold tab
        self.fold_tab = _FoldTab(self)

    def slant(self) -> int:
        return 0 if self.mode == "rect" else round(self.height() * self.SLANT)

    def set_mode(self, mode: str) -> None:
        if mode != self.mode:
            self.mode = mode
            self.update()
        self._place_tab()

    def set_fill_alpha(self, alpha: float) -> None:
        self.fill_alpha = alpha
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_tab()

    def _place_tab(self) -> None:
        w, h = _FoldTab.SIZE
        y = 0 if self.mode == "bottom" else self.height() - h
        self.fold_tab.flip = self.mode == "bottom"
        self.fold_tab.setGeometry((self.width() - w) // 2, y, w, h)
        self.fold_tab.raise_()

    def outline(self) -> list[QPointF]:
        """The open outline (no line along the screen edge), top-mode coordinates."""
        w, h, s = self.width(), self.height(), self.slant()
        if self.mode == "rect":
            return [QPointF(0.5, 0.5), QPointF(0.5, h - 0.5), QPointF(w - 0.5, h - 0.5),
                    QPointF(w - 0.5, 0.5), QPointF(0.5, 0.5)]
        return [QPointF(0.5, 0), QPointF(s + 0.5, h - 0.5), QPointF(w - s - 0.5, h - 0.5), QPointF(w - 0.5, 0)]

    def paintEvent(self, _event):
        from PySide6.QtGui import QPainterPath, QPen, QPolygonF, QTransform

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        flip = QTransform(1, 0, 0, -1, 0, h) if self.mode == "bottom" else QTransform()
        p.setTransform(flip)
        pts = self.outline()
        body = QPainterPath()
        body.addPolygon(QPolygonF(pts))
        body.closeSubpath()
        top, bottom = QColor(8, 14, 20), QColor(10, 18, 26)
        top.setAlphaF(self.fill_alpha)
        bottom.setAlphaF(self.fill_alpha * 0.92)
        from PySide6.QtGui import QLinearGradient
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0, top)
        grad.setColorAt(1, bottom)
        p.fillPath(body, grad)

        accent = QColor(self.ACCENT)
        through = bool(self.property("clickThrough"))   # a little dimmer, never dashed
        line = QPainterPath()
        line.addPolygon(QPolygonF(pts))
        glow = QColor(accent)
        glow.setAlphaF(0.10 if through else 0.18)
        p.strokePath(line, QPen(glow, 5, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
        edge = QColor(accent)
        edge.setAlphaF(0.5 if through else 0.8)
        pen = QPen(edge, 1, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin)
        p.strokePath(line, pen)

        if self.mode != "rect":
            # the header's separator, end marks at the screen edge and near the free edge
            sep = QColor(accent)
            sep.setAlphaF(0.22)
            p.setPen(QPen(sep, 1))
            y = self.header_top + self.header_h + 0.5
            if self.mode == "bottom":
                y = h - y
            if h > self.header_h + 4:
                inset = self.slant() * y / h + 8
                p.drawLine(QPointF(inset, y), QPointF(w - inset, y))
            p.setPen(QPen(accent, 2))
            p.drawLine(QPointF(10, 0), QPointF(10, 6))
            p.drawLine(QPointF(w - 10, 0), QPointF(w - 10, 6))
            if h > 60:
                tick = QColor(accent)
                tick.setAlphaF(0.6)
                p.setPen(QPen(tick, 1))
                s = self.slant()
                p.drawLine(QPointF(s + 6, h - 12.5), QPointF(s + 18, h - 12.5))
                p.drawLine(QPointF(w - s - 18, h - 12.5), QPointF(w - s - 6, h - 12.5))


class _FoldTab(QWidget):
    """The small tab in the middle of the band's free edge: click to fold the
    band to its header row (▲ and Esc do the same); folded, it stays in the
    same place, below the header row, and unfolds it."""

    SIZE = (100, 9)

    def __init__(self, frame: _BandFrame):
        super().__init__(frame)
        self.frame = frame
        self.flip = False
        self.folded = False          # the chevron points the way the band will go
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _event):
        from PySide6.QtGui import QPen, QPolygonF, QTransform

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if self.flip:
            p.setTransform(QTransform(1, 0, 0, -1, 0, h))
        accent = QColor(_BandFrame.ACCENT)
        shape = QPolygonF([QPointF(0, h), QPointF(10, 0.5), QPointF(w - 10, 0.5), QPointF(w, h)])
        p.setBrush(QColor(8, 14, 20, 240))
        edge = QColor(accent)
        edge.setAlphaF(0.75)
        p.setPen(QPen(edge, 1))
        p.drawPolygon(shape)
        p.setPen(QPen(accent, 1.4))
        tip, base = (h - 2.5, 2.5) if self.folded else (2.5, h - 2.5)
        p.drawPolyline(QPolygonF([QPointF(w / 2 - 7, base), QPointF(w / 2, tip), QPointF(w / 2 + 7, base)]))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            overlay = self.frame.parent()
            overlay.set_folded(not overlay.band_folded)
        event.accept()


class _EdgeGrip(QWidget):
    """The band's left or right edge: drag it to change the band's width (its
    height comes from the presets in ⋯)."""

    WIDTH = 6

    def __init__(self, side: str, overlay: "OverlayWindow"):
        super().__init__(overlay)
        self.side, self.overlay = side, overlay
        self.setCursor(Qt.SizeHorCursor)
        self._start = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.overlay.close_drop()
            self._start = (event.globalPosition().toPoint().x(), self.overlay.width(), self.overlay._home)
            event.accept()

    def mouseMoveEvent(self, event):
        if self._start is None:
            return
        x0, w0, home = self._start
        dx = event.globalPosition().toPoint().x() - x0
        self.overlay.resize_band(w0 + 2 * (dx if self.side == "r" else -dx))   # it stays centred
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._start is not None:
            self._start = None
            self.overlay.band_resized()
        event.accept()


class OverlayWindow(QWidget):
    """The overlay panel. Its own window (X11 / Windows), or, with `host`, a
    panel inside a full-screen layer-shell surface (KDE Wayland; see
    app.ui.layer_overlay), which then does the showing, hiding and input."""

    def __init__(self, parent=None, host=None):
        super().__init__(host or parent)
        self._host = host
        self.setWindowTitle("Uplink overlay")
        self.setWindowIcon(QIcon(str(config.APP_ICON)))
        if host is None:
            # Not Qt.Tool on X11: that makes a "utility" window, which KWin hides
            # whenever its app isn't active, i.e. as soon as the game has focus.
            # The taskbar entry is dropped by _skip_taskbar() instead.
            kind = Qt.Window if sys.platform.startswith("linux") else Qt.Tool
            self.setWindowFlags(kind | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setAttribute(Qt.WA_TranslucentBackground)
            # Showing it must not take focus from the game; click it to type.
            self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._opacity_effect = None
        self.state = _load_state()
        self.tool: str | None = None
        self.click_through = False
        self._anchor: QPoint | None = None   # where the window belongs (see moveEvent)
        self._home: QPoint | None = None     # where the bar sits; the window is placed from it (_place)
        self._bar_size = QSize(BAR_MIN_WIDTH, 84)   # the collapsed bar (set by _fit_bar)
        self._large: QSize | None = None     # Maps' large view: the size to go back to
        self._manual = False                 # resizing by the grip (see _ResizeGrip)
        self._placing = False
        self._shield: _InputShield | None = None
        self._bar_width = 440   # the collapsed bar's width (set by _collapse)
        self._bar_need = BAR_MIN_WIDTH   # the least width its buttons need
        self._resizing = False
        self._panels: dict[str, QWidget] = {}
        self.layout_mode = "horizontal" if self.state.get("layout") == "horizontal" else "vertical"
        self.band_height = self.state.get("band_height") if self.state.get("band_height") in BAND_HEIGHTS else "normal"
        self.band_folded = bool(self.state.get("band_folded"))
        self._band_panels: dict[str, QWidget] = {}
        self._room = 0                       # band: extra height for a list or menu dropped from it
        self._drop_close = None              # band: closes whatever is dropped now
        self._drop = None                    # band: (widget, anchor, sticky) shown by show_drop
        self._drop_watch = _DropWatch(self)
        self._summary_timer = QTimer(self, interval=5000, timeout=self._update_status)
        self._save_timer = QTimer(self, singleShot=True, interval=400, timeout=self._save_state)
        self._build_ui()
        self._build_band()
        self.minimized = False
        # A brief notice in the header when any mission ends (a crewmate's too, or one the band
        # isn't showing).
        self._notice_text, self._notice_until = "", 0.0
        self._notice_timer = QTimer(self, singleShot=True, timeout=self._update_status)
        from app.ui import overlay_live
        overlay_live.feed().mission_ended.connect(self._on_mission_ended)
        self._apply_opacity(self.state.get("opacity", 92))
        for i, tool in enumerate(TOOLS, 1):
            QShortcut(QKeySequence(str(i)), self, activated=lambda t=tool: self.select_tool(t, force=True),
                      context=Qt.WindowShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._escape, context=Qt.WindowShortcut)
        QShortcut(QKeySequence("L"), self, activated=lambda: self.tool == "maps" and self.toggle_large(),
                  context=Qt.WindowShortcut)
        if self.horizontal:
            self._enter_band()
        else:
            self._enter_vertical()

    @property
    def horizontal(self) -> bool:
        return self.layout_mode == "horizontal"

    @property
    def _pos_key(self) -> str:
        # Screen coordinates for the X11 window, surface (screen-local) ones on layer-shell;
        # each layout has its own.
        return ("layer_pos" if self._host is not None else "pos") + ("_h" if self.horizontal else "")

    def _apply_opacity(self, value: int) -> None:
        """Fades the panel's background only: text and icons stay readable
        over any scene (#51)."""
        self._opacity = value
        alpha = max(0.0, min(1.0, value / 100))
        self.frame.set_fill_alpha(alpha * 0.97)
        if hasattr(self, "band"):
            self.band.set_fill_alpha(alpha * 0.97)
        if hasattr(self, "menu"):
            self.menu.set_opacity(value)

    def keep_inside(self) -> None:
        """Layer-shell: the surface changed size (another screen): place it again."""
        if self._host is not None and self._host.width() > 0:
            self._home = self._saved_home() or self._home
            if self.horizontal:
                self._fit_band()            # its width is a share of the surface, now known
            else:
                self._place()

    # -- where it sits ------------------------------------------------------------------
    def _area(self, point: QPoint | None = None) -> QRect:
        """The screen it's on (X11, screen coordinates), or the layer-shell surface."""
        if self._host is not None:
            # Until the compositor has mapped and sized the full-screen surface it has Qt's default
            # size (640×480): the screen is what it will cover.
            screen = self._host.screen() or QApplication.primaryScreen()
            if not self._host.isVisible() or self._host.width() <= 0:
                return QRect(QPoint(0, 0), screen.geometry().size())
            return QRect(0, 0, self._host.width(), self._host.height())
        if point is None:
            point = (self._home or self.pos()) + QPoint(self._bar_size.width() // 2, 12)
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        return screen.geometry()

    def _setup_key(self) -> str:
        """Positions are kept per screen setup (adding or moving a monitor starts afresh)."""
        if self._host is not None:
            area = self._area()
            key = f"layer {area.width()}x{area.height()}"
        else:
            rects = sorted((s.geometry() for s in QApplication.screens()), key=lambda g: (g.x(), g.y()))
            key = " ".join(f"{g.x()},{g.y()},{g.width()}x{g.height()}" for g in rects)
        return key + ("|h" if self.horizontal else "")

    def _band_home(self) -> QPoint:
        """The band is always centred: at the top (the default) or the bottom of the screen."""
        area = self._area()
        x = area.x() + (area.width() - self._bar_size.width()) // 2
        if self.state.get("band_edge") == "bottom":
            return QPoint(x, area.bottom() + 1 - self.band_h)
        return QPoint(x, area.top())       # flush with the screen edge, like the game's own HUD

    def _saved_home(self) -> QPoint | None:
        if self.horizontal:
            return self._band_home()
        pos = (self.state.get("positions") or {}).get(self._setup_key()) or self.state.get(self._pos_key)
        home = QPoint(*pos) if pos else None
        return home if home is not None and self._reachable(home) else None

    def _reachable(self, home: QPoint) -> bool:
        grab = home + QPoint(self._bar_size.width() // 2, 12)
        if self._host is not None:
            return self._area().contains(grab)
        return any(s.geometry().contains(grab) for s in QApplication.screens())

    def _save_home(self) -> None:
        if self._home is None:
            return
        if self.horizontal:
            area = self._area()
            self.state["band_edge"] = "bottom" if self._home.y() + self.band_h // 2 > area.center().y() else "top"
            self._home = self._band_home()
            self._save_timer.start()
            return
        pos = [self._home.x(), self._home.y()]
        self.state.setdefault("positions", {})[self._setup_key()] = pos
        self.state[self._pos_key] = pos
        self._save_timer.start()

    def _default_home(self, area: QRect) -> QPoint:
        if self.horizontal:     # the band: top centre
            return QPoint(area.x() + (area.width() - self._bar_size.width()) // 2, area.top())
        return QPoint(area.right() + 1 - self._bar_size.width() - EDGE, area.top() + EDGE)

    def _place(self) -> None:
        """Moves the window where it belongs for its size: the bar stays at
        its home and the panel opens towards the screen's free side; the
        large view is centred. Never (partly) off-screen."""
        if self._placing or self._manual:
            return
        if not self.horizontal:
            self._apply_rail_side()
        area = self._area(self._home + QPoint(self._bar_size.width() // 2, 12) if self._home else None)
        if self.horizontal and self._large is None:
            self._home = self._band_home()
            area = self._area()
        if self._home is None or not self._reachable(self._home):
            area = self._area(QApplication.primaryScreen().geometry().center()) if self._host is None else area
            self._home = self._default_home(area)
        size = self.size()
        if self._large is not None:
            x = area.x() + (area.width() - size.width()) // 2
            y = area.y() + (area.height() - size.height()) // 2
        else:
            home, bar = self._home, self._bar_size
            x, y = home.x(), home.y()
            if home.x() + bar.width() / 2 > area.center().x():
                x = home.x() + bar.width() - size.width()
            # The panel opens down from the bar (its top stays put); near the bottom the clamp
            # below lifts it just enough to stay on screen.
            if self.horizontal and home.y() > area.center().y():   # the band at the bottom grows upwards
                y = home.y() + bar.height() - size.height()
        x = max(area.left(), min(x, area.right() + 1 - size.width()))
        y = max(area.top(), min(y, area.bottom() + 1 - size.height()))
        target = QPoint(x, y)
        self._anchor = target
        if self.pos() != target:
            self._placing = True
            self.move(target)
            self._placing = False

    _rail_side = "right"

    def _apply_rail_side(self) -> None:
        """The tools' column goes on the screen-edge side: right, or left when the overlay's home is
        on the left half of the screen (the panel then slides out to the right)."""
        side = "right"
        if self._home is not None:
            area = self._area(self._home + QPoint(self._bar_size.width() // 2, 12))
            if self._home.x() + self._bar_size.width() / 2 <= area.center().x():
                side = "left"
        if side == self._rail_side:
            return
        self._rail_side = side
        self.frame.layout().setDirection(QBoxLayout.LeftToRight if side == "right" else QBoxLayout.RightToLeft)
        # The panel's top-left corner is cut only when the panel (not the column) is on the left.
        self.header.layout().setContentsMargins(_PanelFrame.CUT - 8 if side == "right" else 0, 0, 0, 0)
        for btn in self.tool_group.buttons():
            btn.setProperty("rail", side)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._sync_buttons()
        self.frame.update()

    def _home_from(self, rect: QRect) -> QPoint:
        """The bar's home for a window at `rect` (after dragging or resizing it)."""
        area, bar = self._area(rect.center()), self._bar_size
        x = rect.x() if rect.center().x() <= area.center().x() else rect.right() + 1 - bar.width()
        return QPoint(x, rect.y())      # the panel's top: collapsing or minimising keeps the top edge

    def _snap(self, p: QPoint) -> QPoint:
        """A dragged position, snapped to the screen's edges and kept on it."""
        w, h = self.width(), self.height()
        area = self._area(p + QPoint(w // 2, 12))
        x, y = p.x(), p.y()
        if abs(x - area.left()) < SNAP:
            x = area.left() + EDGE
        elif abs(area.right() + 1 - (x + w)) < SNAP:
            x = area.right() + 1 - w - EDGE
        if abs(y - area.top()) < SNAP:
            y = area.top() + EDGE
        elif abs(area.bottom() + 1 - (y + h)) < SNAP:
            y = area.bottom() + 1 - h - EDGE
        x = max(area.left(), min(x, area.right() + 1 - w))
        y = max(area.top(), min(y, area.bottom() + 1 - h))
        return QPoint(x, y)

    def move_to(self, where: str) -> None:
        """Quick positions: tl, tr (top), ml, mr (middle of a side), bl, br; the band also tc, bc."""
        self.close_drop()
        area, bar = self._area(), self._bar_size
        xs = {"l": area.left() + EDGE, "r": area.right() + 1 - bar.width() - EDGE,
              "c": area.x() + (area.width() - bar.width()) // 2}
        ys = {"t": area.top() + EDGE, "m": area.center().y() - bar.height() // 2,
              "b": area.bottom() + 1 - bar.height() - EDGE}
        self._home = QPoint(xs[where[1]], ys[where[0]])
        if self.horizontal:
            self.state["band_edge"] = "bottom" if where[0] == "b" else "top"
        self._place()
        self._save_home()

    def reset_position(self) -> None:
        self.close_drop()
        if self.horizontal:
            self.state["band_edge"] = "top"
            self._place()
            self._save_home()
            return
        self._home = None
        area = self._area() if self._host is not None else QApplication.primaryScreen().geometry()
        self._home = self._default_home(area)
        self._place()
        self._save_home()

    # -- per tool ------------------------------------------------------------------------
    def follows(self, tool: str) -> bool:
        """Whether a data panel follows the game (#54); on unless turned off."""
        return bool((self.state.get("follow") or {}).get(tool, True))

    def set_follows(self, tool: str, on: bool) -> None:
        self.state.setdefault("follow", {})[tool] = on
        self._save_timer.start()

    def toggle_large(self) -> None:
        """Maps: most of the screen, centred (L or ⤢); again or Esc: back."""
        if self.tool != "maps" or self.minimized:
            return
        if self.horizontal:              # the band has a drawer instead of a large view
            if self.band_folded:
                self.set_folded(False)
            panel = self._band_panels.get("maps")
            if panel is not None and hasattr(panel, "toggle_drawer"):
                panel.toggle_drawer()
            return
        if self._large is None:
            self._large = self.size()
            area = self._area()
            self._resizing = True
            self.resize(int(area.width() * LARGE), int(area.height() * LARGE))
            self._resizing = False
        else:
            self._exit_large()
        self._place()

    def _exit_large(self) -> None:
        if self._large is not None:
            size, self._large = self._large, None
            self._resizing = True
            self.resize(size)
            self._resizing = False
            if self.horizontal:
                self._fit_band()

    def fit_aspect(self, tool: str, viewer: QWidget, ratio: float) -> None:
        """A guide opened (Maps). The panel keeps its size (one size for every tool): a wide guide
        scrolls along, and L shows it large."""

    def is_shown(self) -> bool:
        return (self._host if self._host is not None else self).isVisible()

    def hide_overlay(self) -> None:
        if self._host is not None:
            self._host.hide()
        else:
            self.hide()

    # -- layout -------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        # The window never sizes itself to its content's minimum: the user's size rules.
        outer.setSizeConstraint(QLayout.SetNoConstraint)
        self.frame = _PanelFrame()
        outer.addWidget(self.frame)
        # The visor card: the open tool on one side, the tools as a column of tabs on the other (the
        # screen-edge side: right, or left when the overlay sits on the left half; see _apply_rail_side).
        # Collapsed, only the column is left: the panel slides into it.
        row = QHBoxLayout(self.frame)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.body = QWidget(objectName="OverlayBody")
        v = QVBoxLayout(self.body)
        v.setContentsMargins(8, 2, 8, 12)
        v.setSpacing(6)
        self.rail = QFrame(objectName="OverlayRail")
        rail = QVBoxLayout(self.rail)
        rail.setContentsMargins(0, 12, 0, _PanelFrame.CUT)       # clear of the cut corners
        rail.setSpacing(0)
        row.addWidget(self.body, stretch=1)
        row.addWidget(self.rail)
        self.frame.rail = self.rail

        # The panel's top row: grip and the status line.
        self.header = QFrame(objectName="OverlayHeader")
        head = QHBoxLayout(self.header)
        head.setContentsMargins(_PanelFrame.CUT - 8, 0, 0, 0)    # clear of the cut corner
        head.setSpacing(2)
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(False)
        for i, (tool, (what, icon, _size, caption)) in enumerate(TOOLS.items(), 1):
            btn = _BandTab(None, caption, str(i))
            btn.setFixedHeight(34)
            btn.setProperty("rail", "right")
            btn.clicked.connect(lambda _c=False, t=tool: self.select_tool(t))
            self.tool_group.addButton(btn)
            btn.setProperty("tool", tool)
            self._hint(btn, f"<b>{caption}</b> · {what} · <kbd>{i}</kbd> · again: slide it in")
            rail.addWidget(btn)
        rail.addStretch(1)
        grip = QLabel("⠿", objectName="OverlayGrip")
        self._hint(grip, "<b>Drag</b> to move the overlay · near an edge it snaps flush to it")
        head.addWidget(grip)
        # The status line: the click-through state, or what the pointer is on.
        self.status = QLabel("", objectName="OverlayStatus")
        self.status.setTextFormat(Qt.RichText)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        head.addWidget(self.status, stretch=1)
        # The column's foot: click-through, minimise, layout, slide in/out, more.
        controls = QVBoxLayout()
        controls.setContentsMargins(0, 8, 0, 0)
        controls.setSpacing(4)
        self.ct_btn = QPushButton(objectName="OverlayIcon")
        self.ct_btn.setCursor(Qt.PointingHandCursor)
        self.ct_btn.clicked.connect(self.toggle_click_through)
        self.ct_dot = _Dot(self.ct_btn)
        self.ct_btn.setFixedSize(30, 30)
        self._hint(self.ct_btn, lambda: (
            "<b>Click-through</b> " + ("on: clicks go to the game" if self.click_through
                                       else "off: the overlay takes clicks")
            + f" · <kbd>{hotkey_label('toggle-clickthrough')}</kbd>"))
        mini = _GlyphButton("minimise", self, QSize(30, 30))
        mini.clicked.connect(lambda: self.set_minimized(True))
        self._hint(mini, "<b>Minimise</b> to one line: objective, time on it, location")
        self.slide_btn = QPushButton("", objectName="OverlayIcon")
        self.slide_btn.setCursor(Qt.PointingHandCursor)
        self.slide_btn.setFixedSize(30, 30)
        self.slide_btn.clicked.connect(self._slide)
        self._hint(self.slide_btn, lambda: "<b>Slide the panel in</b>: only the tools stay" if self.tool
                   else "<b>Slide the panel out</b>: the last tool")
        self.menu_btn = QPushButton("⋯", objectName="OverlayIcon")
        self.menu_btn.setCursor(Qt.PointingHandCursor)
        self.menu_btn.setCheckable(True)
        self.menu_btn.setFixedSize(30, 30)
        self.menu_btn.toggled.connect(self._show_menu)
        self._hint(self.menu_btn, "<b>More</b>: background opacity, hide, settings")
        for w in (self.ct_btn, mini, self._layout_button(QSize(30, 30)), self.slide_btn, self.menu_btn):
            controls.addWidget(w, alignment=Qt.AlignHCenter)
        rail.addLayout(controls)
        v.addWidget(self.header)
        self.frame.header = self.header
        self._update_status()

        # The next op you're signed up for (from the launcher), in both the bar and one-line mode.
        from app.ui.overlay_events import EventReminder

        self.reminder = EventReminder(self._hint, self.frame)
        self.reminder.resized.connect(self._reminder_changed)
        v.addWidget(self.reminder)

        # Minimised: one line.
        self.mini_bar = _MinimisedBar(self)
        self.mini_bar.expand.connect(lambda: self.set_minimized(False))
        self.mini_bar.hide()
        v.addWidget(self.mini_bar)

        # ⋯ menu: drawn inside the overlay (a QMenu would be its own popup window).
        self.menu = _InlineMenu(self)
        self.menu.hide()

        self.stack = QStackedWidget()
        v.addWidget(self.stack, stretch=1)
        self.size_grip = _ResizeGrip(self)
        grip_row = QHBoxLayout()
        grip_row.addStretch(1)
        grip_row.addWidget(self.size_grip)
        v.addLayout(grip_row)
        # Takes the slack when the panel is closed (e.g. the window grew for the ⋯ menu).
        v.addStretch(0)

    def _layout_button(self, size: QSize) -> QPushButton:
        btn = _GlyphButton("layout", self, size)
        btn.clicked.connect(self.toggle_layout)
        self._hint(btn, lambda: "<b>Switch layout</b> → vertical: the tall side panel" if self.horizontal
                   else "<b>Switch layout</b> → horizontal: a wide band along the top of the screen")
        return btn

    def _build_band(self) -> None:
        """The horizontal layout: a header row (tools, hints, fold, layout,
        click-through, ⋯) over the open tool's body. Placed by hand, not by a
        layout: the window can be taller than the band while a list or the ⋯
        menu is dropped from it (see drop_room)."""
        self.band = _BandFrame(self)
        v = QVBoxLayout(self.band)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.band_header = QFrame(objectName="BandHeader")
        self.band_header.setFixedHeight(BAND_HEADER)
        head = QHBoxLayout(self.band_header)
        head.setContentsMargins(22, 0, 22, 0)
        head.setSpacing(2)
        grip = QLabel("⠿", objectName="OverlayGrip")
        self._hint(grip, "<b>Drag</b> to move the band · drag its left or right edge to resize it")
        head.addWidget(grip)
        self.band_tabs = QButtonGroup(self)
        self.band_tabs.setExclusive(False)
        for i, (tool, (what, icon, _size, caption)) in enumerate(TOOLS.items(), 1):
            btn = _BandTab(icon, caption, str(i))
            btn.setProperty("tool", tool)
            btn.clicked.connect(lambda _c=False, t=tool: self.select_tool(t))
            self.band_tabs.addButton(btn)
            self._hint(btn, f"<b>{caption}</b> · {what} · <kbd>{i}</kbd> · again: fold")
            head.addWidget(btn)
        head.addSpacing(10)
        self.band_hint = QLabel("", objectName="BandHint")
        self.band_hint.setTextFormat(Qt.RichText)
        self.band_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        head.addWidget(self.band_hint, stretch=1)
        icon = QSize(30, BAND_HEADER - 6)
        self.fold_btn = QPushButton("▲", objectName="OverlayIcon")
        self.fold_btn.setCursor(Qt.PointingHandCursor)
        self.fold_btn.setFixedSize(icon)
        self.fold_btn.clicked.connect(lambda: self.set_folded(not self.band_folded))
        self._hint(self.fold_btn, lambda: "<b>Unfold</b> the band" if self.band_folded
                   else "<b>Fold</b> to this row · <kbd>Esc</kbd>")
        head.addWidget(self.fold_btn)
        self.band_layout_btn = self._layout_button(icon)
        head.addWidget(self.band_layout_btn)
        ct = QPushButton(objectName="OverlayIcon")
        ct.setCursor(Qt.PointingHandCursor)
        ct.setFixedSize(icon)
        ct.clicked.connect(self.toggle_click_through)
        self.band_ct_dot = _Dot(ct, icon)
        self._hint(ct, lambda: (
            "<b>Click-through</b> " + ("on: clicks go to the game" if self.click_through
                                       else "off: the band takes clicks")
            + f" · <kbd>{hotkey_label('toggle-clickthrough')}</kbd>"))
        head.addWidget(ct)
        self.band_menu_btn = QPushButton("⋯", objectName="OverlayIcon")
        self.band_menu_btn.setCursor(Qt.PointingHandCursor)
        self.band_menu_btn.setCheckable(True)
        self.band_menu_btn.setFixedSize(icon)
        self.band_menu_btn.toggled.connect(self._show_menu)
        self._hint(self.band_menu_btn, "<b>More</b>: band height, layout, position, opacity, hide")
        head.addWidget(self.band_menu_btn)
        v.addWidget(self.band_header)
        self.band_stack = QStackedWidget(objectName="BandStack")
        v.addWidget(self.band_stack, stretch=1)
        v.addStretch(0)              # folded: the header stays put, the fold tab below it
        self.band_grips = (_EdgeGrip("l", self), _EdgeGrip("r", self))
        self.band.hide()
        for g in self.band_grips:
            g.hide()

    # -- the band (horizontal layout) -----------------------------------------------------
    @property
    def band_h(self) -> int:
        """The band's own height: the header row only when folded."""
        return BAND_HEADER + _FoldTab.SIZE[1] + 2 if self.band_folded else BAND_HEIGHTS[self.band_height]

    def _band_width(self) -> int:
        area = self._area()
        default = min(BAND_WIDTH, int(area.width() * BAND_MAX_SHARE))
        width = self.state.get("band_width") or default
        return max(min(BAND_MIN_WIDTH, area.width()), min(int(width), area.width() - 2 * EDGE))

    def _drop_up(self) -> bool:
        """A band in the screen's lower half drops lists and menus upwards."""
        return self._home is not None and self._home.y() > self._area().center().y()

    def toggle_layout(self) -> None:
        self.set_layout("vertical" if self.horizontal else "horizontal")

    def set_layout(self, mode: str) -> None:
        """Vertical (the tall panel) or horizontal (the band). The open tool stays open."""
        if mode == self.layout_mode or mode not in ("vertical", "horizontal"):
            return
        self._show_menu(False)
        self.close_drop()
        self._exit_large()
        if self.horizontal:
            tool = None if self.band_folded else self.tool
        else:
            tool = self.tool
        self.layout_mode = mode
        self.state["layout"] = mode
        self._save_timer.start()
        if self.horizontal:
            self._enter_band(tool)
        else:
            self._enter_vertical(tool)

    def _enter_vertical(self, tool: str | None = None) -> None:
        self.tool = None             # first: showing the frame resizes, which must not record a size
        self.band.hide()
        for g in self.band_grips:
            g.hide()
        self.frame.show()
        self._bar_size = QSize(self._bar_width, self._bar_size.height())
        self._home = self._saved_home()
        if tool:
            self.select_tool(tool)
        else:
            self._collapse()
        if self.state.get("minimized"):      # minimised stays minimised; expanding brings back `tool`
            self.set_minimized(True)
        self._update_status()
        self._place()

    def _enter_band(self, tool: str | None = None) -> None:
        if self.minimized:           # the band has its own way down: folding (state["minimized"] stays)
            self.minimized = False
            self.mini_bar.stop()
            self.mini_bar.hide()
            self.header.show()
            self.status.show()
        self.frame.hide()
        self.band.show()
        for g in self.band_grips:
            g.show()
            g.raise_()
        saved = self.state.get("band_tool")
        self.tool = tool or (saved if saved in TOOLS else next(iter(TOOLS)))
        if tool:
            self.band_folded = False
        self._show_band_tool(self.tool)
        self.band_stack.setVisible(not self.band_folded)
        self._bar_size = QSize(self._band_width(), self.band_h)
        self._home = self._saved_home()
        self._update_status()
        self._fit_band()

    def _make_band(self, tool: str) -> QWidget:
        from app.ui import overlay_band

        return overlay_band.make(tool)

    def _show_band_tool(self, tool: str) -> None:
        if tool not in self._band_panels:
            panel = self._make_band(tool)
            self._band_panels[tool] = panel
            self.band_stack.addWidget(panel)
        self.band_stack.setCurrentWidget(self._band_panels[tool])
        self.state["band_tool"] = tool
        self._save_timer.start()
        self._sync_buttons()
        if not self.band_folded:
            self._activate_band()

    def _activate_band(self) -> None:
        panel = self._band_panels.get(self.tool)
        activate = getattr(panel, "activate", None)
        if activate:
            activate()

    def set_folded(self, on: bool) -> None:
        """Folded: only the header row is left."""
        if not self.horizontal:
            return
        self._show_menu(False)
        self.close_drop()
        self.band_folded = on
        self.state["band_folded"] = on
        self._save_timer.start()
        self.band_stack.setVisible(not on)
        self.fold_btn.setText("▼" if on else "▲")
        self._fit_band()
        if not on:
            self._activate_band()
        self._update_status()

    def set_band_height(self, preset: str) -> None:
        if preset not in BAND_HEIGHTS:
            return
        self.band_height = preset
        self.state["band_height"] = preset
        self._save_timer.start()
        self.menu.sync()
        if self.horizontal:
            self._fit_band()
            if self.menu.isVisible():
                self._show_menu(True)       # the band moved under it: place it again

    def _fit_band(self) -> None:
        """The band's size, plus any room dropped from it; then where it belongs."""
        if not self.horizontal or self._large is not None:
            return
        width = self._band_width() if self._room == 0 or self.width() < BAND_MIN_WIDTH else self.width()
        self._bar_size = QSize(width, self.band_h)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self._resizing = True
        self.resize(width, self.band_h + self._room)
        self._resizing = False
        self._layout_band()
        if self._home is None or not self._reachable(self._home):
            self._home = None
        self._place()

    def _layout_band(self) -> None:
        if self._large is not None:      # Maps' large view: the band fills the window
            self.band.set_mode("rect")
            self.band_stack.setContentsMargins(1, 0, 1, 1)
            self.band.setGeometry(self.rect())
            for g in self.band_grips:
                g.setGeometry(0, 0, 0, 0)
            return
        top = self._room if self._room and self._drop_up() else 0
        self.band.set_mode("bottom" if self.state.get("band_edge") == "bottom" else "top")
        self.band.setGeometry(0, top, self.width(), self.band_h)
        slant = self.band.slant()
        # Inside the angled sides; the bottom band's header sits at the narrow edge.
        self.band_stack.setContentsMargins(slant + 4, 0, slant + 4, 4)
        bottom = self.band.mode == "bottom"
        edge = slant + 8 if bottom else 22
        self.band_header.layout().setContentsMargins(edge, 0, edge, 0)
        tab = _FoldTab.SIZE[1] if bottom else 0     # the fold tab is at the free edge: above the bottom band
        self.band.layout().setContentsMargins(0, tab, 0, 0)
        self.band.header_top = tab
        self.band.fold_tab.folded = self.band_folded
        self.band.fold_tab.update()
        left, right = self.band_grips
        left.setGeometry(0, top, _EdgeGrip.WIDTH, self.band_h)
        right.setGeometry(self.width() - _EdgeGrip.WIDTH, top, _EdgeGrip.WIDTH, self.band_h)

    def resize_band(self, width: int) -> None:
        """Dragging an edge: both edges move, so the band stays centred."""
        area = self._area()
        width = max(min(BAND_MIN_WIDTH, area.width()), min(width, area.width() - 2 * EDGE))
        self.state["band_width"] = width
        self._bar_size = QSize(width, self.band_h)
        self._resizing = True
        self.resize(width, self.band_h + self._room)
        self._resizing = False
        self._layout_band()
        self._place()

    def band_resized(self) -> None:
        self._save_timer.start()

    def drop_room(self, need: int) -> QRect:
        """Room for something dropped from the band (a list, the ⋯ menu,
        details): below it, or above it when the band sits in the screen's
        lower half. The band itself never grows: the window does, by a
        transparent area, until release_room(). Returns the room, in window
        coordinates."""
        if not self.horizontal:
            return QRect()
        limit = max(0, self._area().height() - self.band_h - 2 * EDGE - DROP_GAP)
        want = min(max(0, need), limit) + DROP_GAP
        if want > self._room:
            self._room = want
            self._fit_band()
        return self._room_rect()

    def _room_rect(self) -> QRect:
        if not self._room:
            return QRect()
        if self._drop_up():
            return QRect(0, 0, self.width(), self._room - DROP_GAP)
        return QRect(0, self.band_h + DROP_GAP, self.width(), self._room - DROP_GAP)

    def release_room(self) -> None:
        if self._room:
            self._room = 0
            self._fit_band()

    def claim_drop(self, close) -> None:
        """One thing dropped from the band at a time: `close` closes this one,
        and whatever was open before closes now."""
        if self._drop_close is not None and self._drop_close != close:
            previous, self._drop_close = self._drop_close, None
            previous()
        self._drop_close = close

    def drop_closed(self, close) -> None:
        """A drop closed itself (a pick, Esc, a click elsewhere)."""
        if self._drop_close == close:
            self._drop_close = None
        if self._drop_close is None:
            self.release_room()

    def show_drop(self, drop: QWidget, height: int, anchor: QWidget | None = None, width: int | None = None,
                  sticky: bool = False) -> None:
        """Opens `drop` below the band (above it when the band is at the
        bottom), under `anchor`'s left edge or centred. A click anywhere else
        closes it, unless `sticky` (Maps' drawer: it stays out while you pick
        another guide); Esc and folding always do."""
        import time

        last = getattr(self, "_drop_closed_at", (None, 0.0))
        if anchor is not None and last[0] is anchor and time.monotonic() - last[1] < 0.35:
            return          # the click that closed it was on its own button: that's a toggle
        if drop.parent() is not self:
            drop.setParent(self)
        self.claim_drop(lambda d=drop: self._hide_drop(d))
        room = self.drop_room(height)
        w = min(width or drop.sizeHint().width(), self.width() - 8)
        x = (anchor.mapTo(self, QPoint(0, 0)).x() - 4) if anchor is not None else (self.width() - w) // 2
        x = max(4, min(x, self.width() - w - 4))
        h = min(height, room.height())
        y = room.bottom() + 1 - h if self._drop_up() else room.top()
        drop.setGeometry(x, y, w, h)
        hud_style(drop, True, self._drop_up())
        drop.show()
        drop.raise_()
        self._drop = (drop, anchor, sticky)
        QApplication.instance().installEventFilter(self._drop_watch)

    def has_sticky_drop(self) -> bool:
        return bool(self._drop and self._drop[2] and self._drop[0].isVisible())

    def _hide_drop(self, drop: QWidget) -> None:
        import time

        drop.hide()
        current = getattr(self, "_drop", None)
        if current and current[0] is drop:
            self._drop_closed_at = (current[1], time.monotonic())
            self._drop = None
            QApplication.instance().removeEventFilter(self._drop_watch)

    def _drop_click(self, obj) -> None:
        """A click while a drop is open: outside it (and its lists), it closes."""
        current = getattr(self, "_drop", None)
        if not current or current[2] or not isinstance(obj, QWidget):
            return
        drop = current[0]
        if obj is drop or drop.isAncestorOf(obj) or obj.objectName() == "InlineComboList" or (
                obj.parentWidget() is not None and obj.parentWidget().objectName() == "InlineComboList"):
            return
        QTimer.singleShot(0, self.close_drop)

    def close_drop(self) -> None:
        """Closes whatever is dropped from the band (a list, the ⋯ menu)."""
        if self._drop_close is not None:
            close, self._drop_close = self._drop_close, None
            close()
        self.release_room()

    # -- tools ------------------------------------------------------------------------
    def select_tool(self, tool: str, force: bool = False) -> None:
        """Opens a tool's panel; picking the open one again collapses to the
        bar (unless `force`: keys 1–5 always open). In the band: picking
        the open one folds it."""
        if self.horizontal:
            self._show_menu(False)
            self.close_drop()
            self._exit_large()
            if tool == self.tool and not self.band_folded:
                if not force:
                    self.set_folded(True)
                return
            self.tool = tool
            self._show_band_tool(tool)
            if self.band_folded:
                self.set_folded(False)
            return
        if self.minimized:
            self.set_minimized(False)
        self._show_menu(False)
        if tool == self.tool:
            if not force:
                self._collapse()
            return
        self._exit_large()
        self._resizing = True
        self.tool = tool
        if tool not in self._panels:
            panel = self._make_panel(tool)
            self._panels[tool] = panel
            self.stack.addWidget(panel)
        self.stack.setCurrentWidget(self._panels[tool])
        self.body.setVisible(True)
        self.stack.setVisible(True)
        self.size_grip.setVisible(True)
        self.state["last_tool"] = tool
        # The user's size, the same for every tool (the grip never goes below panel_min).
        self.setMinimumSize(self.panel_min())
        self.setMaximumSize(16777215, 16777215)
        self.resize(self._panel_size())
        self._resizing = False
        self._sync_buttons()
        activate = getattr(self._panels[tool], "activate", None)
        if activate:
            activate()

    def reload_game_data(self) -> None:
        """The launcher has read a new game version: panels built on game
        data load it again (now, if showing; else when next opened)."""
        for tool, attr in (("mining", "data"), ("salvage", "game")):
            for panels, shown in ((self._panels, not self.horizontal and self.stack.isVisible()),
                                  (self._band_panels, self.horizontal and not self.band_folded)):
                panel = panels.get(tool)
                if panel is not None and hasattr(panel, attr):
                    setattr(panel, attr, None)
                    if self.tool == tool and shown:
                        panel.activate()

    def panel_min(self) -> QSize:
        """The least size of the vertical panel: its header's tabs and buttons."""
        m = self.body.layout().contentsMargins()
        width = self.header.minimumSizeHint().width() + m.left() + m.right() + self.rail.sizeHint().width() + 2
        return QSize(max(BAR_MIN_WIDTH, width), PANEL_MIN_HEIGHT)

    def _panel_size(self) -> QSize:
        """The vertical panel's size, the same for every tool: the user's (set only by
        dragging the grip), or the default. Nothing else changes it."""
        area = self._area()
        saved = self.state.get("panel_size")
        if saved:
            w, h = int(saved[0]), int(saved[1])
        else:
            w, h = PANEL_WIDTH, int(area.height() * PANEL_HEIGHT_SHARE)
        least = self.panel_min()
        return QSize(max(least.width(), min(w, area.width())), max(least.height(), min(h, area.height())))

    def fit_height(self, tool: str, content_height: int) -> None:
        """Panels report their content's height after each render. The panel keeps
        its size (one for every tool, set by the user), so nothing to do."""

    def _make_panel(self, tool: str) -> QWidget:
        from app.ui import overlay_craft, overlay_live, overlay_panels

        return {
            "missions": overlay_live.MissionsPanel,
            "session": overlay_live.SessionPanel,
            "maps": overlay_panels.MapsPanel,
            "mining": overlay_panels.MiningPanel,
            "salvage": overlay_panels.SalvagePanel,
            "craft": overlay_craft.CraftPanel,
        }[tool]()

    def reload_craft(self) -> None:
        """The launcher synced build plan changes in."""
        for panels in (self._panels, self._band_panels):
            panel = panels.get("craft")
            if panel is not None:
                panel.reload()

    def collapse(self) -> None:
        self._collapse()

    def _collapse(self) -> None:
        if self.horizontal:
            self.set_folded(True)
            return
        self._exit_large()
        self.tool = None
        self.stack.setVisible(False)
        self.size_grip.setVisible(False)
        self.body.setVisible(self.minimized)     # slid into the column; minimised keeps its line
        self._sync_buttons()
        self._fit_bar()

    def _slide(self) -> None:
        """The column's slide button: the panel in (only the tools stay), or out with the last tool."""
        if self.tool is not None:
            self._collapse()
        else:
            last = self.state.get("last_tool")
            self.select_tool(last if last in TOOLS else next(iter(TOOLS)))

    def _fit_bar(self) -> None:
        """Collapsed (or minimised) size: as wide as the bar needs, as tall
        as its content."""
        if self.horizontal:
            self._fit_band()
            return
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        # A child shown while the overlay is hidden (the event reminder) doesn't reach the outer
        # layout's cached hint for the frame: the bar would keep its old height, squashing everything.
        self.frame.layout().invalidate()
        self.frame.updateGeometry()
        self.layout().activate()
        self.adjustSize()
        hint = self.sizeHint()
        if self.minimized:
            # Same width as the bar; the text wraps and the height follows it.
            width = max(self._bar_width, BAR_MIN_WIDTH)
            m = self.body.layout().contentsMargins()
            inner = width - m.left() - m.right() - 2
            bar = self.mini_bar.heightForWidth(inner) if self.mini_bar.hasHeightForWidth() else -1
            height = max(bar, self.mini_bar.sizeHint().height()) + m.top() + m.bottom() + 2
            if not self.reminder.isHidden():     # (isVisible() is False while the overlay is hidden)
                r = self.reminder.heightForWidth(inner) if self.reminder.hasHeightForWidth() else -1
                height += max(r, self.reminder.sizeHint().height()) + self.body.layout().spacing()
            hint.setHeight(height)
        else:
            # Slid in: only the tools' column. Its home is still the open panel's (the bar size is the
            # panel's width), so the column stays on the screen-edge side when the panel slides out.
            self._bar_need = self.panel_min().width()
            self._bar_width = self._panel_size().width()
            width = self.rail.sizeHint().width() + 2
            hint.setHeight(self.rail.sizeHint().height() + 2)
            self._bar_size = QSize(self._bar_width, hint.height())
        self.setFixedSize(width, hint.height())
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.resize(width, hint.height())
        if self.isVisible():
            self._place()          # narrower or wider: the column keeps its side of the screen

    def _reminder_changed(self) -> None:
        """The reminder appeared, went or unfolded: a collapsed overlay fits it (an open panel
        keeps its size and gives the reminder the room)."""
        if self.tool is None or self.minimized:
            QTimer.singleShot(0, self._fit_bar)

    def set_minimized(self, on: bool) -> None:
        """One line (#53): the current objective, time on it, location.
        The band folds instead."""
        if self.horizontal:
            self.set_folded(on)
            return
        if on == self.minimized:
            return
        self._show_menu(False)
        if on:
            self._exit_large()
        self.minimized = on
        self.header.setVisible(not on)
        self.status.setVisible(not on)
        self.rail.setVisible(not on)
        self.body.setVisible(True)
        self.mini_bar.setVisible(on)
        if on:
            self.mini_bar.start()
            self.stack.setVisible(False)
            self.size_grip.setVisible(False)
            self._fit_bar()
        else:
            self.mini_bar.stop()
            tool, self.tool = self.tool, None
            if tool:
                self.select_tool(tool)
            else:
                self._collapse()
        self.state["minimized"] = on
        self._save_timer.start()

    def _escape(self) -> None:
        if self.horizontal:
            if self._drop_close is not None:
                self.close_drop()
            elif self.menu.isVisible():
                self._show_menu(False)
            elif self._large is not None:
                self.toggle_large()
            elif not self.band_folded:
                self.set_folded(True)
            return
        if self.menu.isVisible():
            self._show_menu(False)
        elif self._large is not None:
            self.toggle_large()
        elif self.tool:
            self._collapse()

    # -- the status line and the ⋯ menu --------------------------------------------------
    def _hint(self, widget: QWidget, text) -> None:
        """What the status line says while the pointer is on `widget`."""
        widget.setProperty("hint", text if isinstance(text, str) else "")
        widget._hint_fn = text if callable(text) else None
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Enter and (obj.property("hint") or getattr(obj, "_hint_fn", None)):
            fn = getattr(obj, "_hint_fn", None)
            (self.band_hint if self.horizontal else self.status).setText(fn() if fn else obj.property("hint"))
        elif event.type() == QEvent.Leave and (obj.property("hint") or getattr(obj, "_hint_fn", None)):
            self._update_status()
        return super().eventFilter(obj, event)

    NOTICE_SECONDS = 8

    def _on_mission_ended(self, m) -> None:
        from app.theme import PALETTE
        from app.ui import overlay_live

        f = overlay_live.feed()
        title = html.escape(overlay_live._mission_title(m, f.contract(m)))
        if m.outcome == "Complete":
            head, colour = "✓ MISSION COMPLETE", PALETTE["success"]
            rep = f" · <b>+{m.rep:,} rep</b>" if m.rep else ""
        elif m.outcome in ("Fail", "Failed"):
            head, colour, rep = "✕ MISSION FAILED", PALETTE["danger"], ""
        else:
            head, colour, rep = f"MISSION {overlay_live.OUTCOMES.get(m.outcome, m.outcome).upper()}", \
                PALETTE["text_muted"], ""
        self._notice_text = f"<span style='color:{colour}'><b>{head}</b></span> · {title}{rep}"
        self._notice_until = time.monotonic() + self.NOTICE_SECONDS
        self._notice_timer.start(self.NOTICE_SECONDS * 1000 + 50)
        self._update_status()

    def _update_status(self) -> None:
        key = hotkey_label("toggle-clickthrough")
        if self.click_through:
            self.status.setText(f"Click-through <b>on</b> · clicks go to the game · <kbd>{key}</kbd> "
                                "to use the overlay")
        else:
            self.status.setText(f"Click-through <b>off</b> · the overlay takes clicks · <kbd>{key}</kbd>")
        self.ct_dot.set_on(not self.click_through)
        if hasattr(self, "band_hint"):
            self.band_ct_dot.set_on(not self.click_through)
            text = ""
            if self.horizontal and self.band_folded:
                panel = self._band_panels.get(self.tool)
                try:
                    text = panel.summary() if panel is not None and hasattr(panel, "summary") else ""
                except Exception:          # a summary must never break the header
                    text = ""
            self.band_hint.setText(text)
            if self.horizontal and self.band_folded and self.isVisible():
                self._summary_timer.start()
            else:
                self._summary_timer.stop()
        if getattr(self, "_notice_until", 0) > time.monotonic():
            (self.band_hint if self.horizontal and hasattr(self, "band_hint") else self.status).setText(
                self._notice_text)

    def _show_menu(self, on: bool) -> None:
        if not hasattr(self, "menu"):
            return
        if self.horizontal and hasattr(self, "band"):
            self._show_band_menu(on)
            return
        if on:
            if self.tool is None and not self.minimized:
                # Slid in, the column has no room for it: the panel slides out first.
                self._slide()
            hud_style(self.menu, True)
            self.menu.sync()
            self.menu.adjustSize()
            if self.minimized:
                pos = self.menu_btn.mapTo(self, self.menu_btn.rect().bottomRight())
                x, y = max(4, pos.x() - self.menu.width()), pos.y() + 4
            else:
                # Beside the column, its foot level with the ⋯ button.
                btn = self.menu_btn.mapTo(self, QPoint(0, self.menu_btn.height()))
                rail = self.rail.mapTo(self, QPoint(0, 0))
                x = rail.x() - self.menu.width() - 4 if self._rail_side == "right" else rail.x() + self.rail.width() + 4
                x = max(4, min(x, self.width() - self.menu.width() - 4))
                y = max(4, btn.y() - self.menu.height())
            self.menu.move(x, y)
            self.menu.show()
            self.menu.raise_()
            # Minimised: the window grows so the menu fits inside it. An open panel keeps the user's size.
            need = self.menu.geometry().bottom() + 8
            if self.tool is None and self.height() < need:
                self._menu_grew = self.height()
                self.setMinimumHeight(need)
                self.resize(self.width(), need)
        else:
            self.menu.hide()
            grew = getattr(self, "_menu_grew", None)
            if grew is not None:
                self._menu_grew = None
                if self.tool is None:
                    self._fit_bar()
        if self.menu_btn.isChecked() != on:
            self.menu_btn.blockSignals(True)
            self.menu_btn.setChecked(on)
            self.menu_btn.blockSignals(False)

    def _show_band_menu(self, on: bool) -> None:
        """The ⋯ menu drops from the band like a list does (see drop_room)."""
        if on:
            self.claim_drop(self._close_band_menu)
            self.menu.sync()
            self.menu.adjustSize()
            room = self.drop_room(self.menu.height())
            right = self.band_menu_btn.mapTo(self, self.band_menu_btn.rect().topRight()).x()
            x = max(4, min(right - self.menu.width() + 1, self.width() - self.menu.width() - 4))
            y = room.bottom() + 1 - self.menu.height() if self._drop_up() else room.top()
            self.menu.move(x, y)
            hud_style(self.menu, True, self._drop_up())
            self.menu.show()
            self.menu.raise_()
        else:
            self.menu.hide()
            self.drop_closed(self._close_band_menu)
        if self.band_menu_btn.isChecked() != on:
            self.band_menu_btn.blockSignals(True)
            self.band_menu_btn.setChecked(on)
            self.band_menu_btn.blockSignals(False)

    def _close_band_menu(self) -> None:
        self._show_menu(False)

    def _sync_buttons(self) -> None:
        for btn in self.tool_group.buttons():
            btn.setChecked(btn.property("tool") == self.tool)
        if hasattr(self, "slide_btn"):
            towards_edge = "⇥" if self._rail_side == "right" else "⇤"
            away = "⇤" if self._rail_side == "right" else "⇥"
            self.slide_btn.setText(towards_edge if self.tool else away)
        if hasattr(self, "band_tabs"):
            for btn in self.band_tabs.buttons():
                btn.setChecked(btn.property("tool") == self.tool)

    # -- visibility / click-through ------------------------------------------------------
    def toggle(self) -> None:
        if self.is_shown():
            self.hide_overlay()
        else:
            self.show_overlay()

    def show_overlay(self) -> None:
        """Shows it with the mouse and keyboard (the game lets go of the
        pointer once it loses focus); in click-through mode it's shown
        without taking focus, so the game keeps it."""
        # The screen setup may have changed while hidden: its own position, or back on screen.
        self._home = self._saved_home() or (self._home if self._home and self._reachable(self._home) else None)
        if self._host is not None:
            self.show()
            self._host.present(passive=self.click_through)
            self._place()
            return
        self.show()
        self.raise_()
        self._place()
        self._update_shield()
        if not self.click_through:
            self.activateWindow()
            # Once mapped: an activation request for an unmapped window can get lost.
            QTimer.singleShot(150, lambda: self.isVisible() and not self.click_through
                              and self.activateWindow())

    def showEvent(self, event):
        if QApplication.platformName() == "xcb":
            # Before the native window is mapped (and again whenever changing
            # the click-through flag re-created it).
            _set_osd_type(int(self.winId()))
        super().showEvent(event)
        if QApplication.platformName() == "xcb":
            QTimer.singleShot(0, lambda: _skip_taskbar(int(self.winId())))

    def _update_shield(self) -> None:
        """Shield under the overlay while it takes the mouse; none in click-through.
        (X11 only: the layer-shell surface is its own shield.)"""
        if self._host is None and self.isVisible() and not self.click_through:
            if self._shield is None:
                self._shield = _InputShield(
                    f"Uplink overlay has the mouse  ·  {hotkey_label('toggle-clickthrough')} "
                    f"gives it back to the game  ·  {hotkey_label('toggle-overlay')} hides the overlay", self)
            self._shield.cover(self.screen())
            self._shield.set_hole(self.frameGeometry())
            self.raise_()   # the overlay stays above its shield
        elif self._shield is not None:
            self._shield.hide()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self._shield is not None:
            self._shield.hide()

    def _polish_click_through(self) -> None:
        for frame in (self.frame, self.band):
            frame.setProperty("clickThrough", self.click_through)
            frame.style().unpolish(frame)
            frame.style().polish(frame)
        self.band.update()
        self.frame.update()

    def toggle_click_through(self) -> None:
        if self._host is not None:
            self.click_through = not self.click_through
            self._polish_click_through()
            self._update_status()
            self.show_overlay()        # click-through shows it too, like on X11
            return
        self.click_through = not self.click_through
        visible = self.isVisible()
        # Changing window flags re-creates the native window; show it again.
        self.setWindowFlag(Qt.WindowTransparentForInput, self.click_through)
        self._polish_click_through()
        self._update_status()
        if visible or self.click_through:
            self.show_overlay()
        if self.tool is None or self.horizontal:
            self._fit_bar()

    # -- persistence ------------------------------------------------------------------------
    def set_opacity(self, value: int) -> None:
        self._on_opacity(max(MIN_OPACITY, min(MAX_OPACITY, value)))

    def _on_opacity(self, value: int) -> None:
        self._apply_opacity(value)
        self.state["opacity"] = value
        self._save_timer.start()

    def _remember_size(self) -> None:
        if self.tool and self._large is None and not self.horizontal:   # the band keeps band_width
            self.state["panel_size"] = [self.width(), self.height()]   # one size for every tool
            self.state.pop("sizes", None)                               # (was per tool)
            self._save_timer.start()

    def moveEvent(self, event):
        # KWin places an OSD itself (bottom centre) when it's mapped and
        # whenever its size changes; any move the overlay didn't make is undone.
        super().moveEvent(event)
        if self._anchor is not None and self.pos() != self._anchor and not self._placing:
            self.move(self._anchor)
            return
        self._sync_hole()

    def _sync_hole(self) -> None:
        if self._shield is not None and self._shield.isVisible():
            self._shield.set_hole(self.frameGeometry())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.horizontal:
            self._layout_band()
        if self.isVisible():
            self._place()            # the bar keeps its place; the panel opens towards the free side
        self._sync_hole()

    def _save_state(self) -> None:
        try:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            STATE_FILE.write_text(json.dumps(self.state, indent=2))
        except OSError:
            pass

    # -- dragging -------------------------------------------------------------------------------
    # Moved by the app itself, not the window manager: KWin doesn't move OSDs.
    def _drag_zone(self, pos: QPoint) -> bool:
        """The bar, the status line and the minimised line move the overlay
        (their buttons still click)."""
        if self.horizontal:
            return self.band_header.geometry().translated(self.band.pos()).contains(pos)
        return any(w.isVisible() and QRect(w.mapTo(self, QPoint(0, 0)), w.size()).contains(pos)
                   for w in (self.header, self.mini_bar, self.rail))

    def mousePressEvent(self, event):
        if self.horizontal and not self.band.geometry().contains(event.position().toPoint()):
            # The transparent room under (or over) the band, outside what's dropped: closes it.
            self._show_menu(False)
            self.close_drop()
            event.accept()
            return
        if event.button() == Qt.LeftButton and self._large is None and self._drag_zone(event.position().toPoint()):
            if self.horizontal:
                self._show_menu(False)
                self.close_drop()
            self._drag = event.globalPosition().toPoint() - self.pos()
            if self._host is not None:   # surface coordinates (Wayland has no global ones)
                self._drag = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if getattr(self, "_drag", None) is not None:
            if self._host is not None:
                p = self.mapToParent(event.position().toPoint()) - self._drag
            else:
                p = event.globalPosition().toPoint() - self._drag
            if self.horizontal:          # the band stays centred: it only moves up and down
                area = self._area()
                p = QPoint(self.x(), max(area.top(), min(p.y(), area.bottom() + 1 - self.height())))
                self._anchor = p
            else:
                self._anchor = self._snap(p)
            self._placing = True
            self.move(self._anchor)
            self._placing = False
            self._home = self._home_from(QRect(self._anchor, self.size()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if getattr(self, "_drag", None) is not None:
            self._drag = None
            if self.horizontal:          # let go: to the top or the bottom, whichever is nearer
                self._home = QPoint(self.x(), self.y())
            self._save_home()
            if self.horizontal:
                self._place()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _DropWatch(QObject):
    """While something is dropped from the band: tells it about clicks."""

    def __init__(self, overlay: "OverlayWindow"):
        super().__init__(overlay)
        self.overlay = overlay

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress:
            self.overlay._drop_click(obj)
        return False


class _NoToolTips(QObject):
    """Swallows every tooltip in the overlay process. Over the game they're
    in the way, and on the layer-shell surface each one is a popup window
    that opens and closes (the user saw it as constant flicker)."""

    def eventFilter(self, obj, event):
        return event.type() == QEvent.ToolTip


def _live_feed():
    from app.ui import overlay_live

    return overlay_live.feed()


def run(parent_pid: int | None, layer_shell: bool = False) -> int:
    """Entry point of the overlay process (`sc-toolkit --overlay`)."""
    from app.theme import build_stylesheet

    app = QApplication(sys.argv)
    app.setApplicationName(config.DISPLAY_NAME + " overlay")
    from app import __version__, settings
    print(f"overlay: Uplink {__version__} on {sys.platform} ({QApplication.platformName()}), "
          f"settings {settings.SETTINGS_FILE} (game folder: {settings.current().live_dir or 'not set'})",
          file=sys.stderr, flush=True)
    app.setQuitOnLastWindowClosed(False)   # hidden overlay keeps running for the hotkeys
    app.setStyleSheet(build_stylesheet())
    no_tooltips = _NoToolTips(app)
    app.installEventFilter(no_tooltips)
    host = None
    if layer_shell:
        from app.ui.layer_overlay import LayerHost

        host = LayerHost(f"Uplink overlay has the mouse  ·  {hotkey_label('toggle-clickthrough')} "
                         f"gives it back to the game  ·  {hotkey_label('toggle-overlay')} hides the overlay")
        print("overlay: layer-shell surface (KDE Wayland)", file=sys.stderr, flush=True)
    overlay = OverlayWindow(host=host)

    server = ipc.CommandServer(ipc.OVERLAY)
    if not server.listen():
        return 0   # another overlay process already runs
    actions = {
        "toggle": overlay.toggle,
        "toggle-overlay": overlay.toggle,
        "show": overlay.show_overlay,
        "hide": overlay.hide_overlay,
        "toggle-clickthrough": overlay.toggle_click_through,
        "reset-position": overlay.reset_position,
        "live-log-on": lambda: _live_feed().set_enabled(True),
        "live-log-off": lambda: _live_feed().set_enabled(False),
        "feed-on": lambda: _live_feed().set_feed_enabled(True),
        "feed-off": lambda: _live_feed().set_feed_enabled(False),
        "game-data-updated": lambda: (overlay.reload_game_data(), _live_feed().reload_lookups()),
        "owned-updated": lambda: _live_feed().reload_owned(),
        "craftplans-updated": overlay.reload_craft,
        "quit": app.quit,
    }
    server.command.connect(lambda cmd: actions.get(cmd, lambda: None)())

    hotkeys = GlobalHotkeys()
    hotkeys.pressed.connect(lambda action: actions.get(action, lambda: None)())
    if not hotkeys.start():
        print(f"overlay: global hotkeys unavailable: {hotkeys.error}", file=sys.stderr)

    if parent_pid:
        # Quit together with the launcher, even if it crashed.
        watchdog = QTimer(interval=2000)
        watchdog.timeout.connect(lambda: psutil.pid_exists(parent_pid) or app.quit())
        watchdog.start()

    code = app.exec()
    hotkeys.stop()
    return code
