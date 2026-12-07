"""Settings view: where the user points the launcher at their own machine
— the game's LIVE folder, the launch script, GameGlass and the backup
folder — plus the in-game overlay's hotkeys. Each value is checked as it's
edited, so problems show up here rather than when pressing START.
"""

from __future__ import annotations

import sys
from dataclasses import fields, replace
from pathlib import Path


from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QMessageBox,
    QFileDialog,
    QKeySequenceEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import __version__, channel as channel_mod, datahub, hotkeys, keyclash, portal, settings
from app.account_controller import AccountState, controller as account_controller
from app.overlay_host import OVERLAY_SCALES, auto_overlay_scale
from app.settings import Settings
from app.theme import PALETTE
from app.ui import kit
from app.ui.widgets import AvatarLoader, round_pixmap
from app.ui.widgets import Switch

WINDOWS = sys.platform.startswith("win")


class _PathRow:
    """Label, path field, Browse button and a live validation line."""

    def __init__(self, grid: QGridLayout, row: int, title: str, hint: str, *, folder: bool,
                 file_filter: str = "", placeholder: str = "", on_change=None):
        self.folder = folder
        self.file_filter = file_filter
        grid.addWidget(QLabel(title, objectName="SlotTitle"), row, 0, Qt.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(4)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.edit = QLineEdit(objectName="SearchField")
        self.edit.setPlaceholderText(placeholder)
        self.edit.textChanged.connect(lambda _t: on_change and on_change())
        line.addWidget(self.edit, stretch=1)
        browse = QPushButton("Browse…", objectName="MiniButton")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self._browse)
        line.addWidget(browse)
        box.addLayout(line)
        hint_lbl = QLabel(hint, objectName="InspectorHint")
        hint_lbl.setWordWrap(True)
        box.addWidget(hint_lbl)
        self.status = QLabel("", objectName="InspectorHint")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        grid.addLayout(box, row, 1)

    @property
    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, text: str) -> None:
        self.edit.setText(text)

    def set_status(self, ok: bool | str | None, text: str) -> None:
        """ok=True green check, False red cross, "warn" orange (saves anyway), None neutral."""
        mark = {True: "✓ ", False: "✗ ", "warn": "⚠ ", None: ""}[ok]
        self.status.setObjectName({True: "SettingsOk", False: "SettingsBad", "warn": "SettingsWarn",
                                   None: "InspectorHint"}[ok])
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(mark + text)

    def _browse(self) -> None:
        start = self.value or str(Path.home())
        if self.folder:
            chosen = QFileDialog.getExistingDirectory(self.edit, "Choose folder", start)
        else:
            chosen, _ = QFileDialog.getOpenFileName(self.edit, "Choose file", start, self.file_filter)
        if chosen:
            self.set_value(chosen)


class _HotkeyRow:
    """Label, a field that records a key combination, Default button and a
    validation line."""

    def __init__(self, grid: QGridLayout, row: int, title: str, default: str, on_change):
        self.default = default
        grid.addWidget(QLabel(title, objectName="SlotTitle"), row, 0, Qt.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(4)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.edit = QKeySequenceEdit()
        self.edit.setMaximumSequenceLength(1)
        self.edit.setClearButtonEnabled(True)
        self.edit.setFixedWidth(220)
        inner = self.edit.findChild(QLineEdit)
        if inner is not None:
            inner.setObjectName("SearchField")
            inner.setPlaceholderText("Click, then press the keys")
        self.edit.keySequenceChanged.connect(lambda _s: on_change())
        line.addWidget(self.edit)
        reset = QPushButton("Default", objectName="MiniButton")
        reset.setToolTip(f"Back to {default}")
        reset.setCursor(Qt.PointingHandCursor)
        reset.clicked.connect(lambda: self.set_value(default))
        line.addWidget(reset)
        line.addStretch(1)
        box.addLayout(line)
        self.status = QLabel("", objectName="InspectorHint")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        grid.addLayout(box, row, 1)

    @property
    def value(self) -> str:
        return self.edit.keySequence().toString(QKeySequence.PortableText)

    def set_value(self, text: str) -> None:
        self.edit.setKeySequence(QKeySequence.fromString(text, QKeySequence.PortableText))

    set_status = _PathRow.set_status


_AvatarLoader = AvatarLoader
_round_pixmap = round_pixmap

class SettingsView(kit.ToolPage):
    saved = Signal()
    _clashes_loaded = Signal()
    open_overlay_requested = Signal()
    sync_toggled = Signal(bool)
    logs_owner_changed = Signal()

    def set_sync(self, on: bool) -> None:
        """Mirrors the launch screen's switch."""
        self.sync_switch.blockSignals(True)
        self.sync_switch.setChecked(on)
        self.sync_switch.blockSignals(False)

    def __init__(self, parent=None):
        super().__init__("settings", "Settings", "Where your game is, the overlay's keys, your online account "
                         "and updates", filters=False, parent=parent)
        self.result.hide()
        body = QWidget()
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        detect = kit.button("Auto-detect", tip="Look for Star Citizen and GameGlass in their usual install locations")
        detect.clicked.connect(self._autodetect)
        self.add_action(detect)
        self.save_btn = kit.button("Save", "primary", self._save)
        self.add_action(self.save_btn)
        self.back_btn = QWidget()          # (no Back any more: the rail)

        self.intro = self.notice

        # Scrolls when the window is too short for every section.
        scroll = QScrollArea(objectName="InspectorScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget(objectName="Inspector")
        sections = QVBoxLayout(content)
        sections.setContentsMargins(0, 0, 0, 0)
        sections.setSpacing(10)
        scroll.setWidget(content)

        panel = kit.panel()
        grid = QGridLayout(panel)
        grid.setContentsMargins(20, 18, 20, 18)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(16)
        grid.setColumnMinimumWidth(0, 190)
        grid.setColumnStretch(1, 1)

        launch_hint = (
            "RSI Launcher.exe, usually in Roberts Space Industries\\RSI Launcher."
            if WINDOWS else
            "The script that starts the RSI Launcher — for a LUG Helper install that's "
            "sc-launch.sh in your Wine prefix. The launcher waits for it to exit, then backs up "
            "your keybinds."
        )
        self.live = _PathRow(
            grid, 0, "Star Citizen LIVE folder",
            "The LIVE folder inside StarCitizen (it contains Data.p4k). Other channels (PTU, EPTU, "
            "TECH-PREVIEW, HOTFIX) next to it are picked up automatically; Auto-detect also finds ones "
            "installed somewhere else.",
            folder=True, on_change=self._validate,
        )
        self.launch = _PathRow(
            grid, 1, "Launch script", launch_hint, folder=False,
            file_filter="RSI Launcher (*.exe)" if WINDOWS else "Scripts and programs (*.sh *.AppImage *);;All files (*)",
            on_change=self._validate,
        )
        self.gameglass = _PathRow(
            grid, 2, "GameGlass (optional)",
            "GameGlass.exe" if WINDOWS else "The GameGlass AppImage. Leave empty if you don't use it (the GameGlass button is then disabled).",
            folder=False,
            file_filter="GameGlass (*.exe)" if WINDOWS else "AppImage (*.AppImage);;All files (*)",
            on_change=self._validate,
        )
        self.backups = _PathRow(
            grid, 3, "Backup folder (optional)",
            "Where keybind backups and saved binding profiles are kept. Leave empty for the default.",
            folder=True, placeholder=str(settings.DEFAULT_BACKUP_DIR), on_change=self._validate,
        )
        self.rsi_log = _PathRow(
            grid, 4, "RSI Launcher log (optional)",
            "The RSI Launcher's logs\\log.log (in %APPDATA%\\rsilauncher on Windows, in the Wine prefix's "
            "user folder on Linux). Uplink watches it to notice game updates: while one runs, the "
            "tools keep the previous version's data; when it's done, they switch to the new one."
            if WINDOWS else
            "The RSI Launcher's logs/log.log, in the Wine prefix: drive_c/users/<you>/AppData/Roaming/"
            "rsilauncher. Uplink watches it to notice game updates: while one runs, the tools keep the "
            "previous version's data; when it's done, they switch to the new one.",
            folder=False, file_filter="Log (*.log);;All files (*)", on_change=self._validate,
        )
        sections.addWidget(panel)

        overlay_panel = kit.panel()
        ogrid = QGridLayout(overlay_panel)
        ogrid.setContentsMargins(20, 18, 20, 18)
        ogrid.setHorizontalSpacing(18)
        ogrid.setVerticalSpacing(12)
        ogrid.setColumnMinimumWidth(0, 190)
        ogrid.setColumnStretch(1, 1)
        ogrid.addWidget(QLabel("IN-GAME OVERLAY", objectName="SectionLabel"), 0, 0, 1, 2)
        about = QLabel(
            "Missions, session status, Maps, Mining and Salvage in a small window on top of the game "
            "(run Star Citizen in Borderless mode). It never touches the game itself. Switch it on "
            "with IN-GAME OVERLAY in the launcher's left panel.",
            objectName="InspectorText",
        )
        about.setWordWrap(True)
        ogrid.addWidget(about, 1, 0, 1, 2)
        open_btn = QPushButton("Open the overlay", objectName="MiniButton")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.setToolTip("Switches the overlay on if it's off, and shows it")
        open_btn.clicked.connect(self.open_overlay_requested.emit)
        reset_btn = QPushButton("Reset its position", objectName="MiniButton")
        reset_btn.setCursor(Qt.PointingHandCursor)
        reset_btn.setToolTip("Puts the overlay back in the top right corner of your main screen "
                             "(e.g. when it's off-screen after changing monitors)")
        reset_btn.clicked.connect(self._reset_overlay_position)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(open_btn)
        buttons.addWidget(reset_btn)
        buttons.addStretch(1)
        ogrid.addLayout(buttons, 2, 0, 1, 2)
        note = QLabel(
            "Hotkeys: they work while Star Citizen has focus, as long as the overlay is switched on. "
            "Click a field and press the new key: an "
            "F-key, Insert, Home, End, Page Up/Down, Pause or Scroll Lock on its own, or a letter "
            "or digit with Ctrl, Alt or Meta. Modifier keys still reach the game when pressed, so "
            "a single key the game doesn't use (like F7) works best.",
            objectName="InspectorHint",
        )
        note.setWordWrap(True)
        ogrid.addWidget(note, 3, 0, 1, 2)
        defaults = {f.name: f.default for f in fields(Settings)}
        self.hotkey_rows: dict[str, _HotkeyRow] = {}
        for i, (action, (field, title)) in enumerate(hotkeys.ACTIONS.items()):
            self.hotkey_rows[field] = _HotkeyRow(ogrid, 4 + i, title, defaults[field], self._validate)
        row = 4 + len(hotkeys.ACTIONS)
        ogrid.addWidget(QLabel("Overlay size", objectName="SlotTitle"), row, 0, Qt.AlignTop)
        scale_box = QVBoxLayout()
        scale_box.setSpacing(4)
        self.overlay_scale = kit.Dropdown(marks=False)
        self.overlay_scale.addItem("", "")          # Automatic: its text says what that is (activate)
        for value in OVERLAY_SCALES:
            self.overlay_scale.addItem(f"{value} %", str(value))
        self.overlay_scale.setMinimumContentsLength(28)
        scale_box.addWidget(self.overlay_scale, alignment=Qt.AlignLeft)
        scale_hint = QLabel("Text and controls of the overlay, apart from the launcher's own size. "
                            "Automatic picks by your screen (larger on 1440p and 4K).", objectName="InspectorHint")
        scale_hint.setWordWrap(True)
        scale_box.addWidget(scale_hint)
        ogrid.addLayout(scale_box, row, 1)
        sections.addWidget(overlay_panel)

        self._scroll = scroll
        self._account_panel = self._build_account_panel()
        sections.addWidget(self._account_panel)

        updates_panel = kit.panel()
        ugrid = QGridLayout(updates_panel)
        ugrid.setContentsMargins(20, 18, 20, 18)
        ugrid.setHorizontalSpacing(18)
        ugrid.setVerticalSpacing(12)
        ugrid.setColumnMinimumWidth(0, 190)
        ugrid.setColumnStretch(2, 1)
        ugrid.addWidget(QLabel("UPDATES", objectName="SectionLabel"), 0, 0, 1, 3)
        self.update_check = Switch()
        self.update_prereleases = Switch()
        for row, (title, switch, hint) in enumerate((
            ("Check for updates", self.update_check,
             "Once a day, Uplink asks GitHub whether there's a new version. When there is, an "
             "Update button shows next to the version at the top; nothing is installed until you click it."),
            ("Include beta versions", self.update_prereleases,
             "Also offer test versions (pre-releases), which get new features first but may have bugs."),
        ), start=1):
            ugrid.addWidget(QLabel(title, objectName="InspectorText"), row, 0)
            ugrid.addWidget(switch, row, 1, Qt.AlignVCenter)
            label = QLabel(hint, objectName="InspectorHint")
            label.setWordWrap(True)
            ugrid.addWidget(label, row, 2)
        sections.addWidget(updates_panel)

        data_panel = kit.panel()
        dv = QVBoxLayout(data_panel)
        dv.setContentsMargins(20, 18, 20, 18)
        dv.setSpacing(8)
        dv.addWidget(QLabel("GAME & WEB DATA", objectName="SectionLabel"))
        data_note = QLabel(
            "Uplink reads the game files once per game version and keeps what the tools need; "
            "it downloads the ship list weekly and the salvage spreadsheet and UEX prices at most "
            "once a day. All of this happens by itself. If something looks wrong or failed, "
            "Refresh data reads the game files again now and downloads whatever is due.",
            objectName="InspectorHint",
        )
        data_note.setWordWrap(True)
        dv.addWidget(data_note)
        data_row = QHBoxLayout()
        self.refresh_data_btn = QPushButton("Refresh data", objectName="MiniButton")
        self.refresh_data_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_data_btn.clicked.connect(self._refresh_data)
        data_row.addWidget(self.refresh_data_btn)
        self.data_result = QLabel("", objectName="InspectorNote")
        self.data_result.setWordWrap(True)
        data_row.addWidget(self.data_result, stretch=1)
        dv.addLayout(data_row)
        sections.addWidget(data_panel)
        hub = datahub.hub()
        hub.status.connect(self._on_data_status)
        hub.refreshed.connect(self._on_data_refreshed)
        sections.addStretch(1)
        # A short list of the sections on the left; a click scrolls to one.
        row = QHBoxLayout()
        row.setSpacing(12)
        nav = kit.panel()
        nav.setFixedWidth(150)
        nv = QVBoxLayout(nav)
        nv.setContentsMargins(6, 8, 6, 8)
        nv.setSpacing(2)
        for title, target in (("Game", panel), ("Overlay", overlay_panel), ("Online account", self._account_panel),
                              ("Updates", updates_panel), ("Game data", data_panel)):
            btn = QPushButton(title, objectName="NavItem")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, t=target: scroll.verticalScrollBar().setValue(t.y()))
            nv.addWidget(btn)
        nv.addStretch(1)
        row.addWidget(nav, alignment=Qt.AlignTop)
        row.addWidget(scroll, stretch=1)
        outer.addLayout(row, stretch=1)

        about = QLabel(
            f"Uplink v{__version__} by sc-toolbox.com · GPL-3.0 · "
            f"<a style='color:{PALETTE['info']}' href='https://github.com/D3adly/sc-toolkit'>"
            "github.com/D3adly/sc-toolkit</a> · "
            f"<a style='color:{PALETTE['info']}' href='https://sc-toolbox.com/safety'>Is it safe?</a>",
            objectName="MutedText",
        )
        about.setOpenExternalLinks(True)
        outer.addWidget(about, alignment=Qt.AlignRight)
        self.set_content(body)

    # -- online account ---------------------------------------------------------
    AVATAR = 44

    def _build_account_panel(self) -> QFrame:
        panel = kit.panel()
        grid = QGridLayout(panel)
        grid.setContentsMargins(20, 18, 20, 18)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        grid.setColumnMinimumWidth(0, 190)
        grid.setColumnStretch(1, 1)
        grid.addWidget(QLabel("ONLINE ACCOUNT", objectName="SectionLabel"), 0, 0, 1, 2)

        grid.addWidget(QLabel("Account", objectName="SlotTitle"), 1, 0, Qt.AlignTop)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.avatar = QLabel(objectName="AccountAvatar")
        self.avatar.setFixedSize(self.AVATAR, self.AVATAR)
        self.avatar.setAlignment(Qt.AlignCenter)
        row.addWidget(self.avatar)
        who = QVBoxLayout()
        who.setSpacing(2)
        self.account_name = QLabel("", objectName="InspectorText")
        self.account_detail = QLabel("", objectName="InspectorHint")
        self.account_detail.setWordWrap(True)
        who.addWidget(self.account_name)
        who.addWidget(self.account_detail)
        row.addLayout(who, stretch=1)
        self.sign_in_btn = QPushButton("Sign in with Discord", objectName="StartButtonSmall")
        self.sign_in_btn.setCursor(Qt.PointingHandCursor)
        self.sign_in_btn.clicked.connect(lambda: account_controller().sign_in())
        self.cancel_btn = QPushButton("Cancel", objectName="MiniButton")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(lambda: account_controller().cancel_sign_in())
        self.sign_out_btn = QPushButton("Sign out", objectName="MiniButton")
        self.sign_out_btn.setCursor(Qt.PointingHandCursor)
        self.sign_out_btn.clicked.connect(lambda: account_controller().sign_out())
        for btn in (self.sign_in_btn, self.cancel_btn, self.sign_out_btn):
            row.addWidget(btn, alignment=Qt.AlignVCenter)
        grid.addLayout(row, 1, 1)

        self.sync_title = QLabel("Sync online", objectName="SlotTitle")
        grid.addWidget(self.sync_title, 2, 0, Qt.AlignTop)
        sync_row = QHBoxLayout()
        sync_row.setSpacing(12)
        self.sync_switch = Switch()
        self.sync_switch.setChecked(settings.current().sync_enabled)
        self.sync_switch.toggled.connect(self.sync_toggled.emit)
        sync_row.addWidget(self.sync_switch, alignment=Qt.AlignTop)
        self.sync_note = QLabel(
            "Keeps sc-toolbox.com up to date: each game session's stats and the blueprints you receive "
            "(LIVE and HOTFIX, read from your game logs; never the log lines themselves), and My Ships "
            "both ways. Online keeps everything, also when this PC has less after a reinstall. Turns "
            "on the live log, which it needs.", objectName="InspectorHint")
        self.sync_note.setWordWrap(True)
        sync_row.addWidget(self.sync_note, stretch=1)
        grid.addLayout(sync_row, 2, 1)
        # This PC's game logs belong to the account that first synced them (app.sync).
        self.logs_owner_row = QHBoxLayout()
        self.logs_owner_note = QLabel("", objectName="InspectorHint")
        self.logs_owner_note.setWordWrap(True)
        self.logs_owner_row.addWidget(self.logs_owner_note, stretch=1)
        self.logs_owner_btn = kit.button("Send my game stats to this account instead",
                                         slot=self._take_logs)
        self.logs_owner_row.addWidget(self.logs_owner_btn, alignment=Qt.AlignTop)
        self.logs_owner_box = QWidget()
        self.logs_owner_box.setLayout(self.logs_owner_row)
        grid.addWidget(self.logs_owner_box, 3, 1)
        self.sync_widgets = (self.sync_title, self.sync_switch, self.sync_note)

        note = QLabel(
            "Optional. Signing in links the launcher to your sc-toolbox.com account (Sync online: your "
            "stats, ships and blueprints). You sign in with Discord in your browser; the launcher never sees a "
            "password, and keeps the sign-in in your system's password store. Everything else works "
            "without an account.",
            objectName="InspectorHint",
        )
        note.setWordWrap(True)
        grid.addWidget(note, 4, 0, 1, 2)

        self._avatar_url: str | None = None
        self._avatar_loader = _AvatarLoader(self)
        self._avatar_loader.loaded.connect(self._on_avatar_loaded)
        account_controller().changed.connect(self._show_account)
        return panel

    def show_account_panel(self) -> None:
        """Scrolls the online account section into view (title bar account button)."""
        QTimer.singleShot(0, lambda: self._scroll.ensureWidgetVisible(self._account_panel, 0, 40))

    def _show_account(self, state: AccountState) -> None:
        profile = state.profile
        signed_in = state.status == "signed_in"
        if state.status == "off":
            name, detail = "Not available", f"SCT_PORTAL_URL: {portal.check_service_url(portal.service_url())}"
        elif state.status == "signing_in":
            name, detail = "Signing in…", state.message
        elif signed_in and profile:
            name = profile.display_name
            bits = [f"RSI: {profile.rsi_handle}" if profile.rsi_handle else "RSI account not verified"]
            if state.offline:
                bits.append("service offline right now")
            detail = " · ".join(bits) + (f"\n{state.message}" if state.message else "")
        else:
            name, detail = "Not signed in", state.message
        self.account_name.setText(name)
        self.account_detail.setText(detail)
        self.sign_in_btn.setVisible(state.status == "signed_out")
        self.cancel_btn.setVisible(state.status == "signing_in")
        self.sign_out_btn.setVisible(signed_in)
        for w in self.sync_widgets:
            w.setVisible(signed_in)
        self._show_logs_owner(state)

        avatar_url = profile.avatar_url if signed_in and profile else None
        if avatar_url != self._avatar_url:
            self._avatar_url = avatar_url
            self._set_initial(name if signed_in else "")
            if avatar_url:
                self._avatar_loader.fetch(avatar_url)
        elif not avatar_url:
            self._set_initial(name if signed_in else "")

    def _show_logs_owner(self, state: AccountState) -> None:
        """Another account owns this PC's game logs: say so, and offer to hand them over."""
        from app import sync

        owner = sync.logs_owner()
        me = state.profile.account_id if state.status == "signed_in" and state.profile else ""
        other = bool(me and owner.get("account") and owner["account"] != me)
        self.logs_owner_box.setVisible(other)
        if other:
            self.logs_owner_note.setText(
                f"This PC's game stats and blueprints sync to <b>{owner.get('name') or 'another account'}</b>, the "
                "account that synced them first, so they never mix with another player's. This account "
                "syncs its own My Ships.")

    def _take_logs(self) -> None:
        from app import sync

        state = account_controller().state
        if state.status != "signed_in" or not state.profile:
            return
        owner = sync.logs_owner()
        answer = QMessageBox.question(
            self, "Send game stats to this account",
            f"From now on, this PC's game stats and blueprints sync to {state.profile.display_name} "
            f"instead of {owner.get('name') or 'the other account'}. What's already online stays where it is.\n\n"
            "Only do this if both accounts are you (for example a new account).",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            return
        sync.set_logs_owner(state.profile.account_id, state.profile.display_name)
        self._show_logs_owner(state)
        self.logs_owner_changed.emit()

    def _set_initial(self, name: str) -> None:
        self.avatar.setPixmap(QPixmap())
        self.avatar.setText((name[:1] or "?").upper())
        self.avatar.setStyleSheet(
            f"background:{PALETTE['accent_soft']};color:{PALETTE['accent']};border-radius:{self.AVATAR // 2}px;"
            "font-weight:800;font-size:18px;"
        )

    def _on_avatar_loaded(self, url: str, data: bytes) -> None:
        if url != self._avatar_url:
            return
        pixmap = _round_pixmap(data, self.AVATAR)
        if pixmap is not None:
            self.avatar.setText("")
            self.avatar.setStyleSheet("background:transparent;")
            self.avatar.setPixmap(pixmap)

    # -- lifecycle ------------------------------------------------------------
    def activate(self, first_run: bool = False) -> None:  # noqa: D401 (ToolPage.activate takes no argument)
        s = settings.current()
        for row, value in ((self.live, s.live_dir), (self.launch, s.launch_path),
                           (self.gameglass, s.gameglass_path), (self.backups, s.backup_dir),
                           (self.rsi_log, s.rsi_log_path)):
            row.set_value(value)
        for field, row in self.hotkey_rows.items():
            row.set_value(getattr(s, field))
        self._load_clashes()
        self.update_check.setChecked(s.update_check)
        self.update_prereleases.setChecked(s.update_prereleases)
        self.overlay_scale.setItemText(0, f"Automatic ({auto_overlay_scale()} % on this screen)")
        self.overlay_scale.setCurrentIndex(max(0, self.overlay_scale.findData(s.overlay_scale)))
        if first_run:
            self.intro.show_text("Welcome! Point Uplink at your Star Citizen install to get started. "
                                 "Try <b>Auto-detect</b> first: it checks the usual install locations.", "info")
        else:
            self.intro.hide()
        self._validate()

    def deactivate(self) -> None:
        pass

    # -- actions ------------------------------------------------------------------
    def _autodetect(self) -> None:
        found = settings.autodetect()
        if found.channel_dirs:
            self._channel_dirs = found.channel_dirs
        for row, value in ((self.live, found.live_dir), (self.launch, found.launch_path),
                           (self.gameglass, found.gameglass_path)):
            if value and not row.value:
                row.set_value(value)
        # The log is found from the game / launch script paths, also when they
        # were filled in by hand.
        log = settings.find_rsi_log(self.live.value, self.launch.value)
        if log and not self.rsi_log.value:
            self.rsi_log.set_value(log)
        if not (found.live_dir or found.launch_path or found.gameglass_path):
            self.intro.setVisible(True)
            self.intro.setText("Nothing found in the usual places — use Browse to pick the folders.")

    def _refresh_data(self) -> None:
        root = settings.current().game_root
        channel = channel_mod.pick_default_channel(root)
        self._refreshing = True
        self.refresh_data_btn.setEnabled(False)
        self.data_result.setText("Refreshing…")
        datahub.hub().refresh_all(channel_mod.resolve_channel_paths(root, channel).channel_root if channel else None)

    def _on_data_status(self, text: str) -> None:
        if getattr(self, "_refreshing", False) and text:
            self.data_result.setText(text)

    def _on_data_refreshed(self, summary: str) -> None:
        self._refreshing = False
        self.refresh_data_btn.setEnabled(True)
        self.data_result.setText(summary)

    def _load_clashes(self) -> None:
        """The game's keyboard binds, for the hotkeys' clash warning (reads Data.p4k once per patch,
        and the player's actionmaps.xml each time Settings opens)."""
        import threading

        if not hasattr(self, "_clash_hooked"):
            self._clash_hooked = True
            self._clashes_loaded.connect(self._validate)
        keyclash.forget()
        threading.Thread(target=lambda: (keyclash.load(), self._clashes_loaded.emit()), daemon=True,
                         name="keyclash").start()

    def _validate(self) -> None:
        live_err = settings.validate_live_dir(self.live.value)
        if live_err:
            self.live.set_status(False, live_err)
        else:
            here = Path(self.live.value).parent
            parts = []
            for name, folder in self._channels().items():
                parts.append(name if Path(folder).parent == here else f"{name} (in {Path(folder).parent})")
            self.live.set_status(True, "Channels found: " + ", ".join(parts))

        launch_err = settings.validate_file(self.launch.value)
        self.launch.set_status(False if launch_err else True,
                               launch_err or "Found — START will use it")

        if not self.gameglass.value:
            self.gameglass.set_status(None, "Not set — GameGlass button disabled")
        else:
            err = settings.validate_file(self.gameglass.value)
            self.gameglass.set_status(False if err else True, err or "Found")

        if not self.rsi_log.value:
            # Empty = auto-detect at runtime (app.patchwatch): say what that finds.
            found = settings.find_rsi_log(self.live.value, self.launch.value)
            self.rsi_log.edit.setPlaceholderText(found)
            self.rsi_log.set_status(True if found else None,
                                    "Found automatically (leave empty to keep detecting it)" if found else
                                    "Not found: game updates are noticed when Uplink or the game starts")
        else:
            err = settings.validate_file(self.rsi_log.value)
            self.rsi_log.set_status(False if err else True, err or "Found: game updates are noticed as they happen")

        if not self.backups.value:
            self.backups.set_status(None, f"Using the default: {settings.DEFAULT_BACKUP_DIR}")
        else:
            p = Path(self.backups.value)
            if p.is_dir():
                self.backups.set_status(True, "Folder exists")
            elif p.exists():
                self.backups.set_status(False, "That's a file, not a folder")
            else:
                self.backups.set_status(None, "Will be created on first backup")

        hotkeys_ok = True
        seen: dict[str, str] = {}
        for field, row in self.hotkey_rows.items():
            try:
                combo = hotkeys.format_combo(*hotkeys.parse(row.value))
            except ValueError as exc:
                row.set_status(False, str(exc))
                hotkeys_ok = False
                continue
            if combo in seen:
                row.set_status(False, "Already used for the other hotkey")
                hotkeys_ok = False
            elif clash := keyclash.clashes(combo):
                more = f" and {len(clash) - 2} more" if len(clash) > 2 else ""
                row.set_status("warn", f"Star Citizen also uses {combo} for: {', '.join(clash[:2])}{more}. "
                                       "While Uplink runs, the game won't get this key: pick another one, or rebind it in the game.")
            else:
                row.set_status(True, "OK" if keyclash.loaded() is not None else "OK (checking the game's keys…)")
            seen[combo] = field

        # The game folder is the one thing nothing works without.
        self.save_btn.setEnabled(live_err is None and hotkeys_ok and not (
            Path(self.backups.value).is_file() if self.backups.value else False))

    def _reset_overlay_position(self) -> None:
        from app import ipc
        from app.ui import overlay

        if not ipc.send(ipc.OVERLAY, "reset-position"):
            overlay.reset_saved_position()

    def _channels(self) -> dict[str, str]:
        """Every channel: the ones next to the LIVE folder, plus ones found elsewhere."""
        probe = replace(settings.current(), live_dir=self.live.value,
                        channel_dirs=getattr(self, "_channel_dirs", None) or settings.current().channel_dirs)
        return probe.channels()

    def _save(self) -> None:
        import json

        settings.apply(replace(
            settings.current(),
            live_dir=self.live.value,
            channel_dirs=json.dumps(self._channels()) if self.live.value else "",
            launch_path=self.launch.value,
            gameglass_path=self.gameglass.value,
            backup_dir=self.backups.value,
            rsi_log_path=self.rsi_log.value,
            update_check=self.update_check.isChecked(),
            update_prereleases=self.update_prereleases.isChecked(),
            overlay_scale=self.overlay_scale.currentData() or "",
            **{field: hotkeys.format_combo(*hotkeys.parse(row.value))
               for field, row in self.hotkey_rows.items()},
        ))
        self.saved.emit()
