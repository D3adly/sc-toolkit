"""The telemetry passphrase popup: Use telemetry is on, but no passphrase is set yet (or the game
refused the one we have). It says what the feed is used for and that it stays on this PC
(CIG's developer terms), and takes the in-game passphrase or makes a random one."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout

from app import telemetry
from app.theme import PALETTE
from app.ui import kit

WHERE_IN_GAME = "Options → Comms, FOIP, VR & Head Tracking → Game Telemetry Passphrase"
SAFETY_URL = "https://sc-toolbox.com/safety#telemetry"

USE_TEXT = (
    "<b>What Uplink uses it for:</b> while you play, the launcher and the overlay show your FPS, ping, "
    "server performance, aUEC balance, CrimeStat, where you are and your tracked mission, and My Stats "
    "keeps your aUEC per session.")
STAYS_TEXT = (
    "<b>It stays on this PC.</b> Nothing from the game's telemetry is sent to sc-toolbox.com, also with "
    "Sync online on: sync sends only what Game.log records (missions and blueprints, once the log "
    "confirms them). Uplink only reads the feed; it never sends game actions.")
INDEPENDENT_TEXT = (
    "Uplink is an independent fan project, not endorsed or supported by Roberts Space Industries or "
    f"Cloud Imperium. <a href='{SAFETY_URL}' style='color:{PALETTE['info']}'>What it reads and sends</a>.")


class PassphraseDialog(QDialog):
    """`passphrase()` after exec() == Accepted."""

    def __init__(self, parent=None, current: str = "", rejected: bool = False):
        super().__init__(parent)
        self.setObjectName("LoDialog")
        self.setWindowTitle("Telemetry passphrase")
        self.setFixedWidth(540)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 20)
        v.setSpacing(12)
        v.addWidget(kit.label("Telemetry passphrase", "PageTitle"))
        if rejected:
            v.addWidget(kit.label(
                "The game refused the passphrase. It changes when you press Regenerate in game: copy "
                "the new one and paste it here.", "WarningText", wrap=True))
        v.addWidget(kit.label(
            "Star Citizen only gives its telemetry to apps that know your passphrase. Uplink keeps it on "
            "this PC and writes it into the game's user.cfg, so from the next game start both use the same "
            "one.", "BodyText", wrap=True))
        v.addWidget(kit.label(
            f"Already have one in game? <b>{WHERE_IN_GAME}</b>: click it to copy, then paste it here. "
            "Or keep the random one below.", "MutedText", wrap=True, rich=True))

        row = QHBoxLayout()
        row.setSpacing(8)
        self.field = QLineEdit(current or telemetry.generate_passphrase(), objectName="PassField")
        self.field.setMaxLength(telemetry.PASSPHRASE_MAX)
        self.field.textChanged.connect(self._check)
        row.addWidget(self.field, stretch=1)
        row.addWidget(kit.button("New random", "secondary",
                                 lambda: self.field.setText(telemetry.generate_passphrase()),
                                 tip="Make a new random passphrase"))
        v.addLayout(row)
        self.problem = kit.label("", "WarningText", wrap=True)
        self.problem.hide()
        v.addWidget(self.problem)

        for text in (USE_TEXT, STAYS_TEXT):
            v.addWidget(kit.label(text, "BodyText", wrap=True, rich=True))
        independent = kit.label(INDEPENDENT_TEXT, "MutedText", wrap=True, rich=True)
        independent.setOpenExternalLinks(True)
        v.addWidget(independent)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(kit.button("Cancel", "secondary", self.reject))
        self.ok = kit.button("Use this passphrase", "primary", self.accept)
        self.ok.setDefault(True)
        buttons.addWidget(self.ok)
        v.addLayout(buttons)
        self.field.setFocus()
        self.field.selectAll()
        self._check()

    def passphrase(self) -> str:
        return self.field.text().strip()

    def _check(self) -> None:
        text = self.passphrase()
        ok = telemetry.valid_passphrase(text)
        self.problem.setText("" if ok or not text else
                             "Up to 128 letters, digits and symbols (plain ASCII), no space or dash at either end.")
        self.problem.setVisible(bool(self.problem.text()))
        self.ok.setEnabled(ok)
