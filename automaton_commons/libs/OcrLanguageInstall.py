"""Windows OCR without the language the automatons read: offers to install its OCR capability."""

from __future__ import annotations

import subprocess

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

CREATE_NO_WINDOW = 0x08000000


class OcrLanguageMissing(OSError):
    def __init__(self, language: str) -> None:
        super().__init__(f"Windows OCR has no {language} language installed (Settings > Time & language > Language)")
        self.language = language


class OcrLanguageInstall:
    # Asks first, then installs; retry runs the engine load again so OCR works without restarting the app.
    @classmethod
    def Offer(cls, missing: OcrLanguageMissing, retry) -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.i18n.Locale import Locale
        from automaton_commons.remote.RemoteRuns import RemoteRuns

        Logger.Log(str(missing), LogLevel.ERROR)
        # nobody is there to answer during a remote run, and a dialog would take the game's focus
        if RemoteRuns.IsRemoteRun():
            return
        language = missing.language
        title = Locale.Get("ocr.language_missing.title")
        message = Locale.Get("ocr.language_missing.message").replace("{language}", language)
        if not GuiBridge.Confirm(message, title):
            Logger.Log("OCR language install declined", LogLevel.INFO)
            return
        error = cls._Install(language)
        if error != "":
            GuiBridge.Alert(Locale.Get("ocr.language_install_failed.message").replace("{error}", error), title)
            return
        try:
            retry()
        except OcrLanguageMissing:
            GuiBridge.Alert(Locale.Get("ocr.language_installed_restart.message"), title)
            return
        Logger.Log(f"OCR language {language} installed and loaded", LogLevel.INFO)

    # Needs administrator rights, which the app already runs with. Returns the error text, "" on success.
    @staticmethod
    def _Install(language: str) -> str:
        capability = f"Language.OCR~~~{language}~0.0.1.0"
        Logger.Log(f"Installing the Windows capability {capability}", LogLevel.INFO)
        command = f"Add-WindowsCapability -Online -Name '{capability}' -ErrorAction Stop | Out-Null"
        try:
            done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                                  capture_output=True, text=True, creationflags=CREATE_NO_WINDOW, check=False)
        except OSError as e:
            return str(e)
        if done.returncode != 0:
            error = done.stderr.strip() or f"exit code {done.returncode}"
            Logger.Log(f"OCR language install failed: {error}", LogLevel.ERROR)
            return error
        return ""
