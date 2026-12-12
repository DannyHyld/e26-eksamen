"""Unit-tests af valget af LLM-udbyder til trin 2."""

import pytest

from infrastructure.llm.klient import klient_fra_miljoe
from infrastructure.llm.openai_klient import OpenAIKlient


@pytest.mark.parametrize("vaerdi", ["", "ingen", "  Ingen "])
def test_uden_udbyder_koerer_trin_2_ikke(monkeypatch, vaerdi):
    monkeypatch.setenv("LLM_UDBYDER", vaerdi)

    assert klient_fra_miljoe() is None


def test_ukendt_udbyder_stopper_opstarten(monkeypatch):
    monkeypatch.setenv("LLM_UDBYDER", "stavefejl")

    with pytest.raises(ValueError, match="stavefejl"):
        klient_fra_miljoe()


def test_openai_kraever_noegle_og_model(monkeypatch):
    monkeypatch.setenv("LLM_UDBYDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_MODEL", "en-model")

    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        klient_fra_miljoe()


def test_openai_med_eu_adresse_giver_en_klient(monkeypatch):
    monkeypatch.setenv("LLM_UDBYDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-noegle")
    monkeypatch.setenv("OPENAI_MODEL", "en-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://eu.api.openai.com/v1")

    klient = klient_fra_miljoe()

    assert isinstance(klient, OpenAIKlient) and klient.model_version == "en-model"
