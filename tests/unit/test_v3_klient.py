"""Opsætningen af V3 fra miljøet. Kun en gratis model må bruges, og der er ingen reserveudbyder."""

import pytest

from infrastructure.llm.klient import GRATIS_NEMOTRON, OPENROUTER_URL, v3_fra_miljoe
from tests.unit.test_openai_klient import fanget  # noqa: F401 (fixture)


@pytest.mark.parametrize("vaerdi", ["", "ingen"])
def test_uden_v3_udbyder_er_v3_slaaet_fra(monkeypatch, vaerdi):
    monkeypatch.setenv("V3_UDBYDER", vaerdi)

    assert v3_fra_miljoe() is None


def test_v3_kraever_noegle(monkeypatch):
    monkeypatch.setenv("V3_UDBYDER", "openrouter")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        v3_fra_miljoe()


def test_v3_afviser_en_betalt_model(monkeypatch):
    monkeypatch.setenv("V3_UDBYDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-noegle")
    monkeypatch.setenv("V3_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")

    with pytest.raises(ValueError, match=":free"):
        v3_fra_miljoe()


def test_v3_bruger_gratis_nemotron_uden_reserve_og_uden_json_format(monkeypatch, fanget):  # noqa: F811
    monkeypatch.setenv("V3_UDBYDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-noegle")
    monkeypatch.delenv("V3_MODEL", raising=False)
    monkeypatch.setenv("V3_SAMLET_SEKUNDER", "280")

    opsaetning = v3_fra_miljoe()
    opsaetning.klient.svar("system", "besked")

    assert opsaetning.samlet_frist == 280.0
    assert fanget["url"] == f"{OPENROUTER_URL}/chat/completions"
    assert fanget["krop"]["model"] == GRATIS_NEMOTRON
    assert fanget["krop"]["provider"] == {"allow_fallbacks": False}
    assert "response_format" not in fanget["krop"]


def test_for_lav_ventetid_afvises(monkeypatch):
    monkeypatch.setenv("V3_UDBYDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-noegle")
    monkeypatch.setenv("V3_SAMLET_SEKUNDER", "0")

    with pytest.raises(ValueError, match="V3_SAMLET_SEKUNDER"):
        v3_fra_miljoe()


def test_kaldets_ventetid_foelger_den_samlede_frist(monkeypatch):
    monkeypatch.setenv("V3_UDBYDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-noegle")
    monkeypatch.setenv("V3_SAMLET_SEKUNDER", "360")
    monkeypatch.delenv("V3_TIMEOUT_SEKUNDER", raising=False)

    assert v3_fra_miljoe().klient._timeout == 360.0

    monkeypatch.setenv("V3_TIMEOUT_SEKUNDER", "200")
    assert v3_fra_miljoe().klient._timeout == 200.0
