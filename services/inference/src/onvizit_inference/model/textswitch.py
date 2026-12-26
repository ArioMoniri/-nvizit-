"""Whether the doctor's note asks the model (``model.note.model_text``), sim review r31 F3.

On the pod's model the guards replaced every model sentence of the note (3 of 3 live visits), and each note
still cost 12–20 s of model time. The note lane asks this switch before its model call:

* ``on``: always the model (the guards and the judge decide what stays);
* ``off``: never: the signed template text at once (outcome ``forced``, no model wait);
* ``auto``: the model while it keeps sentences. After :data:`AUTO_SEEN` model notes in a row on this process
  kept under :data:`AUTO_MIN_KEEP` of their model sentences, the next :data:`AUTO_PAUSE` notes are template
  only; then the model is tried again (one note), and the count starts over.

Counts only: no sentence, no fact and no session is kept here.
"""

from __future__ import annotations

from collections import deque

MODES = ("on", "off", "auto")
AUTO_SEEN = 3
AUTO_MIN_KEEP = 0.5
AUTO_PAUSE = 20


class TextSwitch:
    def __init__(self, mode: str = "on") -> None:
        self.mode = mode if mode in MODES else "on"
        self._recent: deque[float] = deque(maxlen=AUTO_SEEN)
        self._paused = 0

    def set_mode(self, mode: str) -> None:
        if mode in MODES and mode != self.mode:
            self.mode = mode
            self._recent.clear()
            self._paused = 0

    def use_model(self) -> bool:
        """Ask the model for this note? In ``auto`` a paused note counts down the pause."""
        if self.mode == "off":
            return False
        if self.mode == "on":
            return True
        if self._paused > 0:
            self._paused -= 1
            return False
        return True

    def record(self, kept: int, total: int) -> None:
        """A model note's result: ``kept`` of its ``total`` model sentences survived the guards."""
        if self.mode != "auto" or total <= 0:
            return
        self._recent.append(kept / total)
        if len(self._recent) == AUTO_SEEN and all(share < AUTO_MIN_KEEP for share in self._recent):
            self._paused = AUTO_PAUSE
            self._recent.clear()

    def state(self) -> dict[str, object]:
        return {"mode": self.mode, "paused": self._paused, "seen": len(self._recent)}
