"""Your aUEC per play session, from the game's telemetry feed (app.telemetry): the balance when
the feed first said it, the last balance, and what came in and went out. For My Stats only.

Kept on this PC only, in the app's data folder (money.json). CIG's developer terms for the feed
say telemetry stays on the player's device, so nothing here is ever sent online: app.sync and
app.stats_digest don't read this file.

    record(channel, session, when, balance, delta)   # each balance change (GUI thread)
    sessions() -> {"LIVE/Game…": Entry}              # every session with money data
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime

from app import config

FILE = config.DATA_DIR / "money.json"
SAVE_EVERY_SECONDS = 20          # at most this often while the balance moves; always on flush()


@dataclass
class Entry:
    channel: str
    session: str                 # Game.log session id (app.gamelog), as My Stats knows it
    first: str = ""              # ISO times of the first and last balance seen
    last: str = ""
    start: int = 0               # aUEC then
    end: int = 0
    money_in: int = 0            # the sum of every rise
    money_out: int = 0           # the sum of every fall

    @property
    def change(self) -> int:
        return self.end - self.start


def key(channel: str, session: str) -> str:
    return f"{(channel or '').upper()}/{session}"


class Ledger:
    def __init__(self, path=FILE):
        self.path = path
        self._entries: dict[str, Entry] | None = None
        self._dirty = False
        self._saved_at: datetime | None = None

    def sessions(self) -> dict[str, Entry]:
        if self._entries is None:
            self._entries = {}
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
            for k, v in (raw.get("sessions") or {}).items() if isinstance(raw, dict) else []:
                try:
                    self._entries[k] = Entry(**v)
                except TypeError:
                    continue
        return self._entries

    def get(self, channel: str, session: str) -> Entry | None:
        return self.sessions().get(key(channel, session))

    def record(self, channel: str, session: str, when: datetime | None, balance: int | None,
               delta: int | None) -> None:
        if not session or balance is None:
            return
        entries = self.sessions()
        stamp = when.isoformat() if when else ""
        e = entries.get(key(channel, session))
        if e is None:
            e = entries[key(channel, session)] = Entry(channel.upper(), session, stamp, stamp, balance, balance)
        else:
            if delta is None:            # a reconnect: count the change since the last balance seen
                delta = balance - e.end
            if delta > 0:
                e.money_in += delta
            elif delta < 0:
                e.money_out -= delta
            e.end, e.last = balance, stamp or e.last
        self._dirty = True
        now = datetime.now()
        if self._saved_at is None or (now - self._saved_at).total_seconds() >= SAVE_EVERY_SECONDS:
            self.flush()

    def flush(self) -> None:
        if not self._dirty or self._entries is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"sessions": {k: asdict(e) for k, e in self._entries.items()}},
                                      indent=1), encoding="utf-8")
            tmp.replace(self.path)
            self._dirty = False
            self._saved_at = datetime.now()
        except OSError as exc:
            print(f"money: saving {self.path} failed: {exc}")


_ledger: Ledger | None = None


def ledger() -> Ledger:
    global _ledger
    if _ledger is None:
        _ledger = Ledger()
    return _ledger
