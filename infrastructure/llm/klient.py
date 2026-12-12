"""Vælger LLM-klienten til trin 2 ud fra miljøvariablen LLM_UDBYDER.

Uden variablen, eller med værdien "ingen", kører trin 2 ikke, og shortlisten bygges på
ML-rækkefølgen. Med "openai" bruges OPENAI_API_KEY og OPENAI_MODEL, og OPENAI_BASE_URL kan pege på
et EU-projekt. En ukendt værdi eller en manglende nøgle stopper opstarten, så en fejl i
opsætningen ikke slår trin 2 fra i stilhed.
"""

import os

from infrastructure.llm.kandidat_vurdering import LLMKlient
from infrastructure.llm.openai_klient import OpenAIKlient


def klient_fra_miljoe() -> LLMKlient | None:
    udbyder = os.environ.get("LLM_UDBYDER", "").strip().lower()
    if udbyder in ("", "ingen"):
        return None
    if udbyder == "openai":
        noegle = os.environ.get("OPENAI_API_KEY", "").strip()
        model = os.environ.get("OPENAI_MODEL", "").strip()
        if not noegle or not model:
            raise ValueError("LLM_UDBYDER=openai kræver OPENAI_API_KEY og OPENAI_MODEL")
        base_url = os.environ.get("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"
        return OpenAIKlient(noegle, model, base_url)
    raise ValueError(f"Ukendt LLM_UDBYDER: {udbyder}")
