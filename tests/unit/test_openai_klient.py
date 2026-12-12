"""Unit-tests af OpenAI-klienten. Netværket erstattes, så intet sendes ud."""

import io
import json

import pytest

import infrastructure.llm.openai_klient as modul
from infrastructure.llm.openai_klient import OpenAIKlient


class FalskSvar(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture
def fanget(monkeypatch):
    kald = {}

    def falsk_urlopen(anmodning, timeout):
        kald["url"] = anmodning.full_url
        kald["headers"] = dict(anmodning.header_items())
        kald["krop"] = json.loads(anmodning.data)
        kald["timeout"] = timeout
        svar = {
            "choices": [{"message": {"content": '{"valgte": []}'}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 80},
        }
        return FalskSvar(json.dumps(svar).encode())

    monkeypatch.setattr(modul.urllib.request, "urlopen", falsk_urlopen)
    return kald


def test_klienten_sender_system_og_besked_som_json_med_timeout(fanget):
    klient = OpenAIKlient("test-noegle", "en-model", "https://eu.api.openai.com/v1/")

    svar = klient.svar("system-tekst", "besked-tekst")

    assert svar == '{"valgte": []}'
    assert fanget["url"] == "https://eu.api.openai.com/v1/chat/completions"
    assert fanget["headers"]["Authorization"] == "Bearer test-noegle"
    assert fanget["timeout"] == 20
    assert fanget["krop"]["model"] == "en-model"
    assert fanget["krop"]["response_format"] == {"type": "json_object"}
    assert [b["role"] for b in fanget["krop"]["messages"]] == ["system", "user"]


def test_klienten_husker_tokens_fra_seneste_kald(fanget):
    klient = OpenAIKlient("test-noegle", "en-model")

    klient.svar("system-tekst", "besked-tekst")

    assert klient.sidste_forbrug == {"prompt_tokens": 1200, "completion_tokens": 80}


def test_adressen_skal_bruge_https():
    with pytest.raises(ValueError, match="https"):
        OpenAIKlient("test-noegle", "en-model", "http://api.example.com/v1")
