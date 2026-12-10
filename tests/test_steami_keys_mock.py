"""key_from_text reads an RSA key (n, e) from text, without eval."""

import sys

import pytest

from tests import radio_rig


@pytest.fixture
def key_from_text(monkeypatch):
    monkeypatch.syspath_prepend(str(radio_rig.ROOT / "lib" / "steami"))
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            monkeypatch.delitem(sys.modules, name)
    from steami.keys import key_from_text

    return key_from_text


@pytest.mark.parametrize(
    "text",
    ("(3233, 17)", "(3233,17)", "[3233, 17]", "3233 17", "  (3233 ,  17) ", "3233,17"),
)
def test_mock_key_from_text_accepted(key_from_text, text):
    assert key_from_text(text) == (3233, 17)


@pytest.mark.parametrize(
    "text", ("(1,2,3)", "__import__('os')", "", "(a, b)", "(1, 2.5)", "(-1, 2)", None)
)
def test_mock_key_from_text_refused(key_from_text, text):
    with pytest.raises(ValueError):
        key_from_text(text)


def test_mock_key_from_text_exported(monkeypatch):
    monkeypatch.syspath_prepend(str(radio_rig.ROOT / "lib" / "steami"))
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            monkeypatch.delitem(sys.modules, name)
    import steami
    from steami.keys import key_from_text

    assert steami.key_from_text is key_from_text
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            del sys.modules[name]
