from chemconsensus.consensus import display
from chemconsensus.models.schemas import ConsensusDecision


def test_decision_display_survives_non_unicode_console(monkeypatch, capsys):
    def reject_unicode(*_args, **_kwargs):
        raise UnicodeEncodeError("gbk", "✅", 0, 1, "cannot encode")

    monkeypatch.setattr(display.console, "print", reject_unicode)

    display.display_decision(ConsensusDecision.APPROVE, "source-grounded")

    rendered = capsys.readouterr().out
    assert "Decision: APPROVE" in rendered
    assert "source-grounded" in rendered
