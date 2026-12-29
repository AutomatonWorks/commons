from automaton_commons.tools import AfterBuildDialog


def test_SkipPromptKeySuppressesTheDialog(tmp_path, monkeypatch):
    conf = tmp_path / "Game.conf"
    conf.write_text("[Dev]\ncompile_skip_prompt=1\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr(AfterBuildDialog, "_Ask", lambda *args: asked.append(args) or "exit")
    AfterBuildDialog.OfferAfterBuild("Game", tmp_path / "Game.exe", conf, "1s")
    assert asked == []


def test_DoNotAskAgainSetsTheSkipPromptKey(tmp_path, monkeypatch):
    conf = tmp_path / "Game.conf"
    conf.write_text("[Dev]\ncompile_skip_prompt=0\n", encoding="utf-8")
    monkeypatch.setattr(AfterBuildDialog, "_Ask", lambda *args: "skip")
    AfterBuildDialog.OfferAfterBuild("Game", tmp_path / "Game.exe", conf, "1s")
    assert AfterBuildDialog._Skipped(conf)
