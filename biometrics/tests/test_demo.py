"""Regression test for E1-11: the demo must also show a rejected impostor."""

from biometrics.examples import demo


def test_demo_shows_accepted_genuine_and_rejected_impostor(capsys):
    demo.main()
    out = capsys.readouterr().out
    assert "'decision': 'accepted'" in out
    assert "Imposteur" in out
    assert "'decision': 'rejected'" in out
