from __future__ import annotations

from scripts.write_variant_texts import BANNED, _anchors


def test_variant_shortcut_words_are_rejected() -> None:
    assert BANNED.search("the quantity is unknown")
    assert BANNED.search("no record covers the batch")
    assert BANNED.search("authorization is pending")
    assert not BANNED.search("the record covers lot K-22 at 12 mg")


def test_variant_quantity_anchors_include_pressure_and_ppm() -> None:
    assert _anchors("rated to 1500 psi at <0.1 ppm O2") == {
        "1500 psi",
        "0.1 ppm",
    }
