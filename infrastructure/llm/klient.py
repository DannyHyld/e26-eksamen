"""Vælger LLM-klienten til trin 2 ud fra miljøvariablen LLM_UDBYDER.

Uden variablen, eller med værdien "ingen", kører trin 2 ikke, og shortlisten bygges på
ML-rækkefølgen. Med "openai" bruges OPENAI_API_KEY og OPENAI_MODEL, og OPENAI_BASE_URL kan pege på
et EU-projekt. En ukendt værdi eller en manglende nøgle stopper opstarten, så en fejl i
opsætningen ikke slår trin 2 fra i stilhed.

V3 slås til for sig med V3_UDBYDER=openrouter. Den kræver OPENROUTER_API_KEY og må kun bruge en
gratis model (V3_MODEL skal ende på ":free"), så et forsøg aldrig kan give en regning. Uden
V3_MODEL bruges den Nemotron-model, forsøget brugte.
"""

import os
from dataclasses import dataclass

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


GRATIS_NEMOTRON = "nvidia/nemotron-3-ultra-550b-a55b:free"
OPENROUTER_URL = "https://openrouter.ai/api/v1"


@dataclass(frozen=True)
class V3Opsaetning:
    """Klienten og grænserne for V3. Standarden holder et match under Gunicorns grænse på 30
    sekunder. En liveprøve med 30 CV'er kræver højere grænser, se README."""

    klient: LLMKlient
    samlet_frist: float = 25.0
    parallelle: int = 4
    mellemrum: float = 3.0


def v3_fra_miljoe() -> V3Opsaetning | None:
    udbyder = os.environ.get("V3_UDBYDER", "").strip().lower()
    if udbyder in ("", "ingen"):
        return None
    if udbyder != "openrouter":
        raise ValueError(f"Ukendt V3_UDBYDER: {udbyder}")
    noegle = os.environ.get("OPENROUTER_API_KEY", "").strip()
    model = os.environ.get("V3_MODEL", "").strip() or GRATIS_NEMOTRON
    if not noegle:
        raise ValueError("V3_UDBYDER=openrouter kræver OPENROUTER_API_KEY")
    if not model.endswith(":free"):
        raise ValueError("V3 må kun bruge en gratis model. V3_MODEL skal ende på ':free'")
    samlet_frist = _tal("V3_SAMLET_SEKUNDER", 25.0)
    klient = OpenAIKlient(
        noegle,
        model,
        OPENROUTER_URL,
        # Ét kald til den gratis model kan tage over to minutter (liveprøve 15/12: 131 sekunder).
        # Uden egen grænse må et kald derfor vare lige så længe som hele V3-trinnet.
        timeout=_tal("V3_TIMEOUT_SEKUNDER", samlet_frist),
        json_format=False,
        # Ingen udbyder som reserve. Svarer den gratis model ikke, bruges ML-listen.
        ekstra_krop={"provider": {"allow_fallbacks": False}},
    )
    return V3Opsaetning(
        klient=klient,
        samlet_frist=samlet_frist,
        parallelle=int(_tal("V3_PARALLELLE", 4)),
        mellemrum=_tal("V3_MELLEMRUM_SEKUNDER", 3.0, mindst=0.0),
    )


def _tal(navn: str, standard: float, mindst: float = 1.0) -> float:
    tekst = os.environ.get(navn, "").strip()
    if not tekst:
        return standard
    vaerdi = float(tekst)
    if vaerdi < mindst:
        raise ValueError(f"{navn} skal være mindst {mindst:g}")
    return vaerdi
