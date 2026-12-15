"""Trin 2 med en LLM: læser de rensede CV'er for ML-modellens forudvalg og vælger de bedste.

Adapteren kender ikke udbyderen. Den får en klient med én metode, der sender en prompt og
returnerer svaret som tekst. CV-teksterne er renset for personoplysninger ved indtag. I prompten
står de som data mellem faste mærker, og svaret valideres, før det bruges. Domænet tjekker
bagefter, at kun kandidater fra forudvalget kommer med.

Systemprompten ligger i prompts/ med sin version i første linje. Versionen gemmes sammen med
modelnavnet på hver shortlist, så et forslag altid kan spores til den prompt, der gav det.
"""

import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Protocol
from uuid import UUID

from domain.match.opgave import Opgave
from domain.match.value_objects import MatchResultat, OpgaveKravprofil, VurderetKandidat
from domain.ports import VurderingFejl
from infrastructure.acl.rensning import rens_personoplysninger

MAKS_TEGN_PR_CV = 4000
# Ældre versioner bliver liggende, så en gammel shortlist kan spores til sin prompt.
PROMPT_STI = Path(__file__).parent / "prompts" / "trin2-v2.txt"
_VERSIONSLINJE = "# version:"


@dataclass(frozen=True)
class Prompt:
    version: str
    tekst: str


def indlaes_prompt(sti: Path = PROMPT_STI) -> Prompt:
    linjer = sti.read_text(encoding="utf-8").splitlines()
    foerste = linjer[0].strip() if linjer else ""
    version = foerste.removeprefix(_VERSIONSLINJE).strip()
    tekst = "\n".join(linjer[1:]).strip()
    # En prompt uden version ville give shortlister, der ikke kan spores. Hellere stoppe.
    if not foerste.startswith(_VERSIONSLINJE) or not version or not tekst:
        raise ValueError(f"{sti.name} skal starte med '{_VERSIONSLINJE} <version>' og have tekst")
    return Prompt(version, tekst)


@cache
def standard_prompt() -> Prompt:
    # Læses én gang pr. proces, ikke ved hvert match.
    return indlaes_prompt()


class LLMKlient(Protocol):
    """En udbyders klient. Den skal have en timeout på højst 20 sekunder og kaste en fejl, når
    den rammes, så en hængende udbyder aldrig binder en Gunicorn-worker. Udbyderen skal have en
    databehandleraftale og behandle data i EU."""

    model_version: str

    def svar(self, system: str, besked: str) -> str: ...


class CVTekstKilde(Protocol):
    def hent(self, konsulent_ids: Iterable[UUID]) -> dict[UUID, str]: ...


class LLMKandidatVurdering:
    def __init__(
        self,
        klient: LLMKlient,
        cv_tekster: CVTekstKilde,
        prompt: Prompt | None = None,
        i_dag: Callable[[], date] = date.today,
    ) -> None:
        self._klient = klient
        self._cv_tekster = cv_tekster
        self._prompt = prompt or standard_prompt()
        self._i_dag = i_dag

    @property
    def model_version(self) -> str:
        # Fx "gpt-5.4-mini/trin2-v1". Domænet sætter ML-modellens version foran.
        return f"{self._klient.model_version}/{self._prompt.version}"

    def vurder(
        self, opgave: Opgave, kandidater: Sequence[MatchResultat], antal: int
    ) -> list[VurderetKandidat]:
        # V2 bruger kun kravprofilen, så resultaterne fra testsættet stadig gælder.
        kravprofil = opgave.kravprofil
        etiketter = {f"K{nr}": r for nr, r in enumerate(kandidater, start=1)}
        tekster = self._cv_tekster.hent(r.profil.konsulent_id for r in kandidater)
        besked = byg_besked(kravprofil, etiketter, tekster, antal, self._i_dag())
        try:
            svar = self._klient.svar(self._prompt.tekst, besked)
        except Exception as fejl:
            # Netværk, nøgle eller udbyder. Use casen falder tilbage på ML-rækkefølgen.
            raise VurderingFejl("LLM'en svarede ikke") from fejl
        return fortolk_svar(svar, {e: r.profil.konsulent_id for e, r in etiketter.items()})


def byg_besked(
    kravprofil: OpgaveKravprofil,
    etiketter: dict[str, MatchResultat],
    tekster: dict[UUID, str],
    antal: int,
    i_dag: date,
) -> str:
    skal = "; ".join(f"{k.type.value}: {k.vaerdi}" for k in sorted(kravprofil.skal_krav, key=str))
    linjer = [
        f"Dags dato: {i_dag.isoformat()}",
        "",
        "Opgave",
        f"Ønsket rolle: {_neutral(kravprofil.oensket_rolle)}",
        f"Branche: {_neutral(kravprofil.branche)}",
        f"Skal-krav (opfyldt af alle): {_neutral(skal) or 'ingen'}",
        f"Bør-krav: {_neutral(', '.join(sorted(kravprofil.boer_krav))) or 'ingen'}",
        "",
        f"Vælg højst N = {antal} kandidater.",
        "",
    ]
    for etiket, resultat in etiketter.items():
        tekst = tekster.get(resultat.profil.konsulent_id) or _resume(resultat)
        linjer += [
            f'<kandidat id="{etiket}">',
            _neutral(tekst[:MAKS_TEGN_PR_CV]),
            "</kandidat>",
            "",
        ]
    return "\n".join(linjer)


def fortolk_svar(svar: str, etiketter: dict[str, UUID]) -> list[VurderetKandidat]:
    fundet = re.search(r"\{.*\}", svar, re.DOTALL)
    if fundet is None:
        raise VurderingFejl("Svaret indeholdt ingen JSON")
    try:
        data = json.loads(fundet.group(0))
    except json.JSONDecodeError as fejl:
        raise VurderingFejl("Svaret var ikke gyldig JSON") from fejl
    valgte = data.get("valgte") if isinstance(data, dict) else None
    if not isinstance(valgte, list):
        raise VurderingFejl("Svaret manglede listen 'valgte'")
    resultat = []
    for post in valgte:
        konsulent_id = (
            etiketter.get(str(post.get("kandidat", "")).strip()) if isinstance(post, dict) else None
        )
        if konsulent_id is None:
            # Ukendte etiketter ignoreres. Domænet tjekker også selv mod forudvalget.
            continue
        resultat.append(
            VurderetKandidat(
                konsulent_id,
                ren_tekst(post.get("begrundelse")),
                ren_tekst(post.get("spoergsmaal")),
            )
        )
    return resultat


def ren_tekst(vaerdi: object) -> str:
    """Ekstra sikkerhed: teksten vises for searcheren og gemmes, så den må aldrig bære en mail
    eller et telefonnummer videre. Linjeskift og tabulatorer samles til ét mellemrum."""
    tekst = vaerdi if isinstance(vaerdi, str) else ""
    return " ".join(rens_personoplysninger(tekst).tekst.split())


def _neutral(tekst: str) -> str:
    # Vinkelparenteser fjernes, så hverken et CV eller et opgavefelt kan lukke et mærke og
    # skrive uden for det.
    return tekst.replace("<", "(").replace(">", ")")


def _resume(resultat: MatchResultat) -> str:
    """Til profiler uden gemt CV-tekst, fx dem fra den gamle JSON-indlæsning."""
    return "\n".join(
        f"{e.rolle} i {e.rolle_aar} år, {e.teknologi} i {e.teknologi_aar} år, "
        f"branche {e.branche}, arbejdsform {e.arbejdsform}"
        for e in resultat.profil.erfaringer
    )
