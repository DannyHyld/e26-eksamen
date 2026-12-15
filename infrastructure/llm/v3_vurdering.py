"""Trin 2 med V3: sprogmodellen vurderer ét renset CV ad gangen mod hele opgaven, og pointmodellen
i v3_point.py beregner scoren. Modellen ser hverken ML-scoren, ML-placeringen eller facit. Hver
profil får en etiket (K1, K2 ...) i en fast blandet rækkefølge, som også afgør pointlighed.

En V3-rangering er kun komplet, når alle profiler i forudvalget er vurderet. Mangler bare én, fordi
modellen ikke svarede, svaret ikke kunne bruges, eller tidsgrænsen blev nået, kastes VurderingFejl
med årsagen. Så bygger use casen listen på ML-rækkefølgen, og searcheren ser årsagen. En halv
V3-liste ville ellers ligne en komplet rangering.

Forsøget kaldte modellen gennem OMP med Dannys eget login. Det findes ikke på en server, så her
kaldes OpenRouter direkte med en nøgle fra miljøet (se klient.py).
"""

import json
import random
import re
import threading
import time
import urllib.error
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from datetime import date
from functools import cache
from pathlib import Path
from uuid import UUID

from domain.match.opgave import Opgave
from domain.match.value_objects import MatchResultat, SkalKravType, VurderetKandidat
from domain.ports import VurderingFejl
from infrastructure.llm.kandidat_vurdering import (
    CVTekstKilde,
    LLMKlient,
    Prompt,
    indlaes_prompt,
    ren_tekst,
)
from infrastructure.llm.v3_point import UgyldigtSvar, V3Resultat, beregn, fortolk

MAKS_TEGN_PR_CV = 30_000
# Ét genforsøg pr. profil. Flere ville kunne bruge hele tidsgrænsen på én profil.
MAKS_FORSOEG = 2
MAKS_VENTETID_429 = 5.0
PROMPT_STI = Path(__file__).parent / "prompts" / "trin2-v3.txt"
# Samme frø som forsøget, så rækkefølgen ved pointlighed kan genskabes.
BLANDINGSFROE = 42
POINTLIGHED = "Samme V3-score som en kandidat uden for listen. Den faste blanding afgjorde valget."
_IKKE_RENSET = re.compile(r"@|\b\d{6}-?\d{4}\b")
_PRAECISERING = (
    "\n\nDit forrige svar kunne ikke bruges: {fejl}. Returnér kun ét JSON-objekt i det beskrevne"
    " format. Hvert citat skal kopieres ordret fra cv."
)


@cache
def v3_prompt() -> Prompt:
    return indlaes_prompt(PROMPT_STI)


def byg_opgave(opgave: Opgave) -> dict:
    """Opgaven i samme form som i forsøget: rolle, branche, titel, kundens tekst og kravene med ID.
    Kravene sorteres, så samme opgave altid giver samme ID'er. Et bør-krav, der også er et teknisk
    skal-krav, udelades, så det ikke vurderes to gange."""
    krav = opgave.kravprofil
    skal, set_foer = [], set()
    for k in sorted(krav.skal_krav, key=lambda k: (k.type.value, k.vaerdi.casefold())):
        noegle = (k.type.value, k.vaerdi.strip().casefold())
        if noegle not in set_foer:
            set_foer.add(noegle)
            skal.append({"type": k.type.value, "vaerdi": k.vaerdi.strip()})
    boer = []
    for vaerdi in sorted(krav.boer_krav, key=str.casefold):
        noegle = (SkalKravType.TEKNOLOGI.value, vaerdi.strip().casefold())
        if vaerdi.strip() and noegle not in set_foer:
            set_foer.add(noegle)
            boer.append({"type": "teknologi", "vaerdi": vaerdi.strip()})
    return {
        "rolle": krav.oensket_rolle,
        "branche": krav.branche,
        "titel": opgave.titel,
        "tekst": opgave.beskrivelse,
        "skal": [{"id": f"S{i}", **k} for i, k in enumerate(skal, start=1)],
        "boer": [{"id": f"B{i}", **k} for i, k in enumerate(boer, start=1)],
    }


class V3KandidatVurdering:
    def __init__(
        self,
        klient: LLMKlient,
        cv_tekster: CVTekstKilde,
        *,
        samlet_frist: float = 25.0,
        parallelle: int = 4,
        mellemrum: float = 3.0,
        prompt: Prompt | None = None,
        i_dag: Callable[[], date] = date.today,
        ur: Callable[[], float] = time.monotonic,
        sov: Callable[[float], None] = time.sleep,
    ) -> None:
        self._klient = klient
        self._cv_tekster = cv_tekster
        self._samlet_frist = samlet_frist
        self._parallelle = parallelle
        self._mellemrum = mellemrum
        self._prompt = prompt or v3_prompt()
        self._i_dag = i_dag
        self._ur = ur
        self._sov = sov
        self._laas = threading.Lock()
        self._naeste_start = 0.0

    @property
    def model_version(self) -> str:
        return f"{self._klient.model_version}/{self._prompt.version}"

    def vurder(
        self, opgave: Opgave, kandidater: Sequence[MatchResultat], antal: int
    ) -> list[VurderetKandidat]:
        frist = self._ur() + self._samlet_frist
        self._naeste_start = 0.0
        beskeder = self._beskeder(opgave, kandidater)
        resultater = self._vurder_alle(beskeder, frist)
        # Sorteringen er stabil, så kandidater med samme score beholder den blandede rækkefølge.
        raekker = sorted(zip(beskeder, resultater, strict=True), key=lambda r: -r[1].score)
        egnede = [(kid, r) for (kid, _), r in raekker if not r.afklar_skal]
        graense = egnede[antal][1].score if len(egnede) > antal else None
        return [
            VurderetKandidat(
                konsulent_id=kid,
                begrundelse=ren_tekst(r.begrundelse),
                spoergsmaal=ren_tekst(r.sporgsmaal),
                score=r.score,
                bemaerkning=POINTLIGHED if r.score == graense else "",
            )
            for kid, r in egnede[:antal]
        ]

    def _beskeder(
        self, opgave: Opgave, kandidater: Sequence[MatchResultat]
    ) -> list[tuple[UUID, dict]]:
        ids = sorted((r.profil.konsulent_id for r in kandidater), key=str)
        tekster = self._cv_tekster.hent(ids)
        # Tilfældigheden bruges kun til blinding og ikke til sikkerhed (Bandit B311 springes over).
        random.Random(BLANDINGSFROE).shuffle(ids)
        opgavedata = byg_opgave(opgave)
        dato = self._i_dag().isoformat()
        beskeder, problemer = [], []
        for nr, kid in enumerate(ids, start=1):
            cv = tekster.get(kid) or ""
            if not cv.strip():
                problemer.append(f"K{nr} mangler CV-tekst")
            elif len(cv) > MAKS_TEGN_PR_CV:
                problemer.append(f"K{nr} har et CV på {len(cv)} tegn, grænsen er {MAKS_TEGN_PR_CV}")
            elif _IKKE_RENSET.search(cv):
                problemer.append(f"K{nr} ser ikke renset ud")
            beskeder.append(
                (kid, {"kandidat": f"K{nr}", "opgave": opgavedata, "dato": dato, "cv": cv})
            )
        if problemer:
            # Afkortes et CV, kan citaterne ikke kontrolleres mod resten. Hellere ML-listen.
            raise VurderingFejl("; ".join(problemer))
        return beskeder

    def _vurder_alle(self, beskeder: list[tuple[UUID, dict]], frist: float) -> list[V3Resultat]:
        stop = threading.Event()
        pulje = ThreadPoolExecutor(max_workers=self._parallelle)
        try:
            fremtider = [pulje.submit(self._vurder_en, b, frist, stop) for _, b in beskeder]
            faerdige, mangler = wait(
                fremtider, timeout=max(0.0, frist - self._ur()), return_when=FIRST_EXCEPTION
            )
            for f in fremtider:
                if f in faerdige and f.exception() is not None:
                    raise VurderingFejl(str(f.exception())) from f.exception()
            if mangler:
                raise VurderingFejl(
                    f"Tidsgrænsen på {self._samlet_frist:g} sekunder blev nået, før alle "
                    f"{len(beskeder)} CV'er var vurderet ({len(mangler)} mangler)"
                )
            return [f.result() for f in fremtider]
        finally:
            # Svar, der kommer efter tidsgrænsen, bruges aldrig. Ventende kald startes ikke.
            stop.set()
            pulje.shutdown(wait=False, cancel_futures=True)

    def _vurder_en(self, besked: dict, frist: float, stop: threading.Event) -> V3Resultat:
        tekst = json.dumps(besked, ensure_ascii=False)
        tillaeg, sidste_fejl = "", ""
        for _ in range(MAKS_FORSOEG):
            if stop.is_set():
                raise VurderingFejl("Afbrudt")
            self._vent_paa_tur(frist)
            try:
                raa = self._klient.svar(self._prompt.tekst, tekst + tillaeg)
            except urllib.error.HTTPError as fejl:
                if fejl.code in (401, 402, 403):
                    # Nøgle, kvote eller adgang. Et nyt forsøg hjælper ikke, så alle stopper.
                    stop.set()
                    raise VurderingFejl(f"Ingen adgang til modellen (HTTP {fejl.code})") from fejl
                if fejl.code != 429 and fejl.code < 500:
                    raise VurderingFejl(f"Udbyderen svarede HTTP {fejl.code}") from fejl
                sidste_fejl = f"HTTP {fejl.code}"
                self._vent_efter(fejl, frist)
                continue
            except Exception as fejl:  # noqa: BLE001
                # Timeout, netværk eller et svar uden indhold. Prøv én gang til.
                sidste_fejl = f"ingen brugbar forbindelse ({type(fejl).__name__})"
                continue
            try:
                data, _ = fortolk(raa, besked["cv"])
                return beregn(besked, data)
            except UgyldigtSvar as fejl:
                sidste_fejl = str(fejl)
                tillaeg = _PRAECISERING.format(fejl=fejl)
        raise VurderingFejl(f"{besked['kandidat']}: {sidste_fejl} efter {MAKS_FORSOEG} forsøg")

    def _vent_paa_tur(self, frist: float) -> None:
        """Holder afstand mellem kaldene, fordi gratismodeller har en grænse pr. minut."""
        with self._laas:
            start = max(self._ur(), self._naeste_start)
            if start >= frist:
                raise VurderingFejl("Tidsgrænsen blev nået, før alle kald kunne startes")
            self._naeste_start = start + self._mellemrum
        self._sov(max(0.0, start - self._ur()))

    def _vent_efter(self, fejl: urllib.error.HTTPError, frist: float) -> None:
        try:
            sekunder = float(fejl.headers.get("Retry-After", 1)) if fejl.headers else 1.0
        except ValueError:
            sekunder = 1.0
        self._sov(max(0.0, min(sekunder, MAKS_VENTETID_429, frist - self._ur())))
