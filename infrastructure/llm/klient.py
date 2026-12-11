"""Vælger LLM-klienten til trin 2 ud fra miljøvariablen LLM_UDBYDER.

Uden variablen, eller med værdien "ingen", kører trin 2 ikke, og shortlisten bygges på
ML-rækkefølgen. En ukendt værdi stopper opstarten, så en stavefejl ikke slår trin 2 fra i stilhed.
"""

import os

from infrastructure.llm.kandidat_vurdering import LLMKlient


def klient_fra_miljoe() -> LLMKlient | None:
    udbyder = os.environ.get("LLM_UDBYDER", "").strip().lower()
    if udbyder in ("", "ingen"):
        return None
    raise ValueError(f"Ukendt LLM_UDBYDER: {udbyder}")
