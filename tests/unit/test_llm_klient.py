"""Unit-tests af valget af LLM-udbyder til trin 2."""

import pytest

from infrastructure.llm.klient import klient_fra_miljoe


@pytest.mark.parametrize("vaerdi", ["", "ingen", "  Ingen "])
def test_uden_udbyder_koerer_trin_2_ikke(monkeypatch, vaerdi):
    monkeypatch.setenv("LLM_UDBYDER", vaerdi)

    assert klient_fra_miljoe() is None


def test_ukendt_udbyder_stopper_opstarten(monkeypatch):
    monkeypatch.setenv("LLM_UDBYDER", "stavefejl")

    with pytest.raises(ValueError, match="stavefejl"):
        klient_fra_miljoe()
