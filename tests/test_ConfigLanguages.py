from automaton_commons.gui.ConfigPayloadCore import _ConfigLanguagesJson


def test_LanguageDropdownShowsNamesAndStoresCodes():
    assert _ConfigLanguagesJson() == [["en", "English"]]
