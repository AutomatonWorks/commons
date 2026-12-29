import pytest

from automaton_commons.i18n import Locale as LocaleModule
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.diagnostics.Logger import Logger
from automaton_commons.utils.lifecycle import LanguageChange as LanguageChangeModule
from automaton_commons.utils.lifecycle.LanguageChange import SHOW_MENU_ENV, LanguageChange
from automaton_commons.utils.macros.MacroStack import MacroStack


@pytest.fixture
def app(monkeypatch):
    """The language, whether a macro runs, the restarts and the waiting timers."""
    state = {"language": "de", "macro": False, "restarts": 0, "timers": []}
    # set first, so monkeypatch also removes what the code sets
    monkeypatch.setenv(SHOW_MENU_ENV, "")
    monkeypatch.setattr(LanguageChange, "_language", "")
    monkeypatch.setattr(LanguageChange, "_waiting", False)
    monkeypatch.setattr(Locale, "_gameLang", "")
    monkeypatch.setattr(LocaleModule, "OtherLangs", {"de": object})
    monkeypatch.setattr(Logger, "Log", staticmethod(lambda message, level: None))
    monkeypatch.setattr(Locale, "Lang", classmethod(lambda cls: state["language"]))
    monkeypatch.setattr(MacroStack, "Active", classmethod(lambda cls: state["macro"]))
    monkeypatch.setattr(LanguageChangeModule, "SetTimer", lambda fn, period: state["timers"].append(fn))

    def Restart():
        state["restarts"] += 1

    state["save"] = lambda: LanguageChange.Check(Restart)
    state["save"]()
    return state


def test_ASaveThatKeepsTheLanguageDoesNotRestart(app):
    app["save"]()
    assert app["restarts"] == 0
    assert not LanguageChange.TakeShowMenu()


def test_ANewLanguageRestartsIntoTheMenuOnce(app):
    app["language"] = "en"
    app["save"]()
    app["save"]()
    assert app["restarts"] == 1
    assert [LanguageChange.TakeShowMenu(), LanguageChange.TakeShowMenu()] == [True, False]


def test_ARunningMacroFinishesFirst(app):
    app.update(language="en", macro=True)
    app["save"]()
    assert app["restarts"] == 0
    app["macro"] = False
    app["timers"].pop()()
    assert app["restarts"] == 1


def test_ARunningMacroKeepsReadingTheOldLanguage(app):
    app.update(language="en", macro=True)
    assert [Locale.GameLang(), Locale.OcrLanguage()] == ["de", "de-DE"]
    app["save"]()
    assert [Locale.GameLang(), Locale.OcrLanguage()] == ["de", "de-DE"]
    assert Locale.Lang() == "en"


def test_ALanguageChangedBackDuringAMacroDoesNotRestart(app):
    app.update(language="en", macro=True)
    app["save"]()
    app["language"] = "de"
    app["save"]()
    assert len(app["timers"]) == 1
    app["macro"] = False
    app["timers"].pop()()
    assert app["restarts"] == 0
