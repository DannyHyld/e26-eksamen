"""Tests af værnet i tests/conftest.py: ingen test kan kalde en rigtig LLM."""

import os

import pytest

from api.app import create_app
from infrastructure.llm.openai_klient import OpenAIKlient


def test_appen_bygges_uden_trin_2_i_testene():
    app = create_app()

    assert app.extensions["llm_klient"] is None
    assert "OPENAI_API_KEY" not in os.environ


def test_et_kald_til_netvaerket_fejler_i_testene():
    with pytest.raises(RuntimeError, match="netværket"):
        OpenAIKlient("test-noegle", "en-model").svar("system", "besked")
