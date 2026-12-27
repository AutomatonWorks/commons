import queue
import threading

from automaton_commons.gui.keyhints.KeyHints import KeyHints
from automaton_commons.screen.capture.LibScreen import _GameWinTitle
from automaton_commons.screen.input.LastInputDevice import LastInputDevice
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.hotkeys.QoLKey import QoLKey
from yorha import Hotkey, WinActive
from yorha.vision.PixelReadMemo import PixelReadMemo


# Keys pass through to the game, so a stale binding never blocks walking.
# AHK bound them under their own HotIf(game active); the port has no HotIf, so they are plain "~key"
# hotkeys and _press checks the game is active instead.
# A press runs on the "screen-key-press" worker, not on the hotkey dispatcher: a grid scroll waits for the list to
# settle, and the dispatcher also runs reload, fold, hide and the menu hotkeys. One press waits behind the one
# running; any more are dropped, so held or mashed keys never pile up.
# Every action moves the mouse instantly (speed 0): the player is waiting on the key, not watching the cursor.
class ScreenKeys:
    sets: list = []
    active: dict = {}
    # refresh runs on its timer thread, a press can disable from the press worker
    _lock = threading.RLock()
    _presses: queue.Queue = queue.Queue(maxsize=1)
    _worker: threading.Thread | None = None

    @classmethod
    def Register(cls, sets) -> None:
        cls.sets.extend(sets)

    @classmethod
    def Refresh(cls) -> None:
        if (not QoLKey.IsEnabled()) or (not cls._IsGameActive()):
            cls.Disable()
            return
        wanted = {}
        hints = []
        # Pixel checks read live: one pixel's capture costs a few ms, a whole-client snapshot ~50 ms at 3440x1440,
        # and a set's first failing pixel skips the rest. Sets sharing a pixel read it once per refresh.
        with PixelReadMemo.Scope():
            cls._Collect(wanted, hints)
        # Every hint names a keyboard key, so a controller player gets none; the keys stay bound for a switch back.
        if (len(hints) > 0) and (not LastInputDevice.IsController()):
            KeyHints.Show(hints)
        else:
            KeyHints.Hide()
        with cls._lock:
            for key in list(cls.active):
                if key not in wanted:
                    cls._Unbind(key)
            for key, entry in wanted.items():
                if (key not in cls.active) or (cls.active[key] is not entry["set"]):
                    cls._Bind(key, entry["set"], entry["action"])

    @classmethod
    def _Collect(cls, wanted: dict, hints: list) -> None:
        for screenSet in cls.sets:
            if screenSet.IsOnScreen():
                for key, action in screenSet.Keys().items():
                    wanted[key] = {"set": screenSet, "action": action}
                hints.extend(screenSet.Hints())

    @classmethod
    def Disable(cls) -> None:
        KeyHints.Hide()
        with cls._lock:
            for key in list(cls.active):
                cls._Unbind(key)

    @classmethod
    def _Bind(cls, key: str, screenSet, action) -> None:
        cls._StartWorker()
        Hotkey("~" + key, lambda *_: cls._QueuePress(screenSet, action, key), "On")
        cls.active[key] = screenSet
        Logger.Log(f"Screen key {key} on ({screenSet.name})", LogLevel.VERYVERBOSE)

    @classmethod
    def _Unbind(cls, key: str) -> None:
        Hotkey("~" + key, None, "Off")
        Logger.Log(f"Screen key {key} off ({cls.active[key].name})", LogLevel.VERYVERBOSE)
        del cls.active[key]

    @classmethod
    def _StartWorker(cls) -> None:
        if (cls._worker is None) or (not cls._worker.is_alive()):
            cls._worker = threading.Thread(target=cls._Work, name="screen-key-press", daemon=True)
            cls._worker.start()

    @classmethod
    def _QueuePress(cls, screenSet, action, key: str) -> None:
        try:
            cls._presses.put_nowait((screenSet, action, key))
        except queue.Full:
            Logger.Log(f"Screen key {key} dropped: the previous press is still running", LogLevel.VERYVERBOSE)

    @classmethod
    def _Work(cls) -> None:
        while True:
            screenSet, action, key = cls._presses.get()
            try:
                cls._Press(screenSet, action, key)
            except Exception as e:
                Logger.Log(f"Screen key {key} ({screenSet.name}) failed: {e}", LogLevel.ERROR)

    # The timer can lag behind a closed menu, and a click on the open world is an attack.
    @classmethod
    def _Press(cls, screenSet, action, key: str) -> None:
        if (not QoLKey.IsEnabled()) or (not cls._IsGameActive()) or (not screenSet.IsOnScreen()):
            cls.Disable()
            return
        KeyHints.Press(key)
        action()

    @staticmethod
    def _IsGameActive():
        winTitle = _GameWinTitle()
        return bool(winTitle and WinActive(winTitle))
