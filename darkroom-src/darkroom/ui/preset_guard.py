"""preset_guard.py - stage-3 fix round: preset-focus carryover guard.

R258 bug (source facts from frozen gui/app.py):
  - preset_list.currentItemChanged -> _preset_item_changed applied any item
    carrying a UserRole index, with NO guard on what caused the change;
  - open_image called preset_list.setCurrentItem(None) but left keyboard
    focus on the list;
  - an ActiveWindow FocusIn after open made the focused, empty-selection
    list select its first enabled item, which applied the first preset
    (e.g. Cinema Teal) to a freshly opened photo and autosaved its sidecar.

Fix, in this module (new code; the .diff beside the tests patches R258):
  1. The currentItemChanged auto-apply connection is removed. A preset is
     applied ONLY from a user-initiated interaction: a mouse release on a
     preset row, or Enter/Space activation with a current preset.
  2. open_image clears the list's keyboard focus, so window activation can
     never land focus (and thus a synthetic selection) on the preset list.

Selection changes caused by open, window activation or programmatic row
changes NEVER apply anything, because nothing listens to selection.
"""
from __future__ import annotations

import warnings

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QListWidget


class PresetActivationGuard(QObject):
    """Event filter: presets apply only from user click or Enter/Space."""

    def __init__(self, preset_list: QListWidget, apply_fn, parent: QObject | None = None):
        super().__init__(parent or preset_list)
        self._list = preset_list
        self._apply = apply_fn
        self._opening = False
        preset_list.installEventFilter(self)
        preset_list.viewport().installEventFilter(self)
        # Cut the R258 auto-apply wiring: no handler may react to selection
        # changes any more.
        for sig in (preset_list.currentItemChanged, preset_list.itemActivated):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # "nothing connected" is fine
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass  # nothing (or nothing relevant) was connected

    # -- open-time helper ---------------------------------------------
    def open_photo(self):
        """Call from open_image: empty the selection, take focus OFF the list.

        After this, an ActiveWindow FocusIn cannot reach the list, so the
        R258 focus-selects-first-item path never runs."""
        self._opening = True
        try:
            self._list.setCurrentItem(None)
            self._list.clearFocus()
        finally:
            self._opening = False

    # -- event handling -------------------------------------------------
    def eventFilter(self, obj: QObject, ev: QEvent) -> bool:  # noqa: N802
        try:
            if self._opening:
                return False
            t = ev.type()
            if obj is self._list.viewport() and t == QEvent.MouseButtonRelease:
                if ev.button() in (Qt.LeftButton, Qt.MiddleButton):
                    item = self._list.itemAt(ev.position().toPoint())
                    self._apply_if_preset(item)
                return False  # let normal selection still happen
            if obj is self._list and t == QEvent.KeyPress:
                if ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                    self._apply_if_preset(self._list.currentItem())
                    return True  # consumed here; never via itemActivated auto path
            return False
        except RuntimeError:
            return False  # underlying C++ object already deleted (teardown)

    def _apply_if_preset(self, item) -> None:
        if item is None:
            return
        idx = item.data(Qt.UserRole)
        if idx is None:
            return  # separator / header row: not a preset
        self._apply(int(idx))
