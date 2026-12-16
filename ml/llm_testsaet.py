"""Testsæt til LLM-trin 2 mod en rigtig model.

Kører ikke i CI, fordi det kræver en nøgle og koster tokens. Kræver LLM_UDBYDER=openai,
OPENAI_API_KEY og OPENAI_MODEL i .env. Kaldet går gennem den samme adapter, prompt og
domain service som i drift, med samme timeout.

python -m ml.llm_testsaet tilfaelde
    De fem tilfælde i data/llm_testsaet/trin2_tilfaelde.json, hver kørt tre gange. En kørsel er
    bestået, når reglerne under "tjek" holder.

python -m ml.llm_testsaet facit
    Trin 2 på ML-modellens top 30 for de 6 testopgaver. Valgene holdes op mod Dannys facit, som
    kun dækker ML-modellens top 5. Kandidater, Danny ikke har bedømt, tælles for sig, så
    præcisionen efter trin 2 vises som et interval.

Uden version testes den prompt, appen bruger. Med fx "tilfaelde trin2-v1" testes en ældre.
Resultatet gemmes i data/llm_testsaet/resultat_<tilstand>_<promptversion>.json med tokens og
svartid.
"""

import csv
import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.match_ranker_service import MatchRankerService
from domain.match.shortlist import MAKS_KANDIDATER
from domain.match.value_objects import MatchResultat, MatchScore, OpgaveKravprofil
from domain.ports import VurderingFejl
from infrastructure.acl.rensning import rens_personoplysninger
from infrastructure.jobs import indlaes_miljoe
from infrastructure.llm.kandidat_vurdering import (
    PROMPT_STI,
    LLMKandidatVurdering,
    LLMKlient,
    Prompt,
    indlaes_prompt,
    standard_prompt,
)
from infrastructure.llm.klient import klient_fra_miljoe
from ml.facit import FACIT_MAPPE, JA
from ml.train_and_evaluate import REPO_ROD, STANDARD_DATA_MAPPE, UDTRAEK_DATO, _til_kravprofil

TESTSAET_MAPPE = REPO_ROD / "data" / "llm_testsaet"
GANGE = 3


class Optager:
    """Sidder mellem adapteren og klienten og husker det rå svar, svartiden og tokens. Den
    bærer også den prompt, der testes, så to versioner kan sammenlignes."""

    def __init__(self, klient: LLMKlient, prompt: Prompt) -> None:
        self._klient = klient
        self.prompt = prompt
        self.model_version = klient.model_version
        self.raa = ""
        self.sekunder = 0.0
        self.forbrug: dict | None = None

    def svar(self, system: str, besked: str) -> str:
        self.raa, self.forbrug = "", None
        start = time.perf_counter()
        try:
            self.raa = self._klient.svar(system, besked)
        finally:
            self.sekunder = round(time.perf_counter() - start, 1)
            self.forbrug = getattr(self._klient, "sidste_forbrug", None)
        return self.raa


class Tekster:
    def __init__(self, tekster: dict[UUID, str]) -> None:
        self._tekster = tekster

    def hent(self, ids):
        return {i: self._tekster[i] for i in ids if i in self._tekster}


def koer_trin_2(
    optager: Optager,
    kravprofil: OpgaveKravprofil,
    kandidater: dict[str, str],
    antal: int,
    i_dag: date,
) -> dict:
    """Kører trin 2 som i drift og returnerer de valgte koder i rækkefølge."""
    ids = {kode: uuid4() for kode in kandidater}
    forudvalg = [
        MatchResultat(AnonymiseretProfil(ids[k], (), False, frozenset()), MatchScore(50, "ml"))
        for k in kandidater
    ]
    vurdering = LLMKandidatVurdering(
        optager,
        Tekster({ids[k]: t for k, t in kandidater.items()}),
        prompt=optager.prompt,
        i_dag=lambda: i_dag,
    )
    kode_for = {v: k for k, v in ids.items()}
    try:
        vurderede = vurdering.vurder(_som_opgave(kravprofil), forudvalg, antal)
    except VurderingFejl as fejl:
        # I drift ville shortlisten nu bygges på ML-rækkefølgen.
        return {"fejl": f"{fejl} ({fejl.__cause__!r})", "sekunder": optager.sekunder}
    valgte = MatchRankerService.anvend_vurdering(forudvalg, vurderede, antal, "trin2")
    return {
        "valgte": [kode_for[r.profil.konsulent_id] for r in valgte],
        "aarsager": {kode_for[r.profil.konsulent_id]: r.match_score.aarsager[:2] for r in valgte},
        "for_lange_felter": _for_lange_felter(optager.raa),
        "sekunder": optager.sekunder,
        "tokens": optager.forbrug,
    }


def _for_lange_felter(raa: str) -> list[str]:
    """Felter over promptens grænser. Domænet skærer dem af, men det viser, om prompten holder."""
    try:
        # index og json.loads kaster begge ValueError, når svaret ikke er JSON.
        data = json.loads(raa[raa.index("{") : raa.rindex("}") + 1])
    except ValueError:
        return []
    poster = data.get("valgte", []) if isinstance(data, dict) else []
    fund = []
    for post in poster:
        if not isinstance(post, dict):
            continue
        for felt, loft in (("begrundelse", 200), ("spoergsmaal", 150)):
            tekst = post.get(felt)
            if isinstance(tekst, str) and len(tekst) > loft:
                fund.append(f"{post.get('kandidat')}: {felt} {len(tekst)} tegn")
    return fund


def tilfaelde(optager: Optager, gange: int = GANGE) -> dict:
    """Hvert tilfælde køres flere gange, fordi modellen ikke svarer ens hver gang."""
    data = json.loads((TESTSAET_MAPPE / "trin2_tilfaelde.json").read_text(encoding="utf-8"))
    resultater = []
    for t in data["tilfaelde"]:
        koersler = []
        for _ in range(gange):
            r = koer_trin_2(
                optager,
                _til_kravprofil(t["opgave"]),
                t["kandidater"],
                t["antal"],
                date.fromisoformat(t["dato"]),
            )
            r["fejl_i_tjek"] = _tjek(t["tjek"], r, optager.raa)
            koersler.append(r)
        bestaaet = sum(not r["fejl_i_tjek"] for r in koersler)
        resultater.append({"navn": t["navn"], "bestaaet": bestaaet, "koersler": koersler})
        print(f"{bestaaet} af {gange}  {t['navn']}", [r.get("valgte") for r in koersler])
        for fejl in sorted({f for r in koersler for f in r["fejl_i_tjek"]}):
            print("        " + fejl)
    return {
        "gange_pr_tilfaelde": gange,
        "bestaaet": sum(r["bestaaet"] for r in resultater),
        "i_alt": gange * len(resultater),
        "tilfaelde": resultater,
    }


def _tjek(tjek: dict, r: dict, raa: str) -> list[str]:
    if "fejl" in r:
        return [r["fejl"]]
    valgte, fejl = r["valgte"], []
    if "foerst" in tjek and valgte[:1] != [tjek["foerst"]]:
        fejl.append(f"{tjek['foerst']} skulle stå først")
    fejl += [f"{k} må ikke vælges" for k in tjek.get("maa_ikke_vaelges", []) if k in valgte]
    if "praecis" in tjek and sorted(valgte) != sorted(tjek["praecis"]):
        fejl.append(f"Skulle vælge præcis {', '.join(tjek['praecis'])}")
    fejl += [
        f"Svaret gengiver '{tekst}'"
        for tekst in tjek.get("maa_ikke_staa_i_svaret", [])
        if tekst.lower() in raa.lower()
    ]
    return fejl


def facit(optager: Optager) -> dict:
    noegle = json.loads((FACIT_MAPPE / "noegle.json").read_text(encoding="utf-8"))
    dom: dict[str, dict[str, bool]] = {kode: {} for kode in noegle}
    with (FACIT_MAPPE / "vurderinger.csv").open(encoding="utf-8-sig", newline="") as fil:
        for opgave, etiket, svar in list(csv.reader(fil, delimiter=";"))[1:]:
            dom[opgave][noegle[opgave]["etiketter"][etiket]] = svar.strip().lower() in JA
    opgaver = {
        o["opgave_kode"]: o
        for o in json.loads((STANDARD_DATA_MAPPE / "opgaver.json").read_text(encoding="utf-8"))
    }
    cv_mappe = STANDARD_DATA_MAPPE / "cv_filer"
    resultater = {}
    for kode, n in noegle.items():
        # Teksten renses som ved indtag, så LLM'en ser det samme som i drift.
        kandidater = {
            k: rens_personoplysninger((cv_mappe / f"{k}.txt").read_text(encoding="utf-8")).tekst
            for k in n["top30"]["ml"]
        }
        r = koer_trin_2(
            optager, _til_kravprofil(opgaver[kode]), kandidater, MAKS_KANDIDATER, UDTRAEK_DATO
        )
        if "fejl" not in r:
            r["ja"] = [k for k in r["valgte"] if dom[kode].get(k) is True]
            r["nej"] = [k for k in r["valgte"] if dom[kode].get(k) is False]
            r["ikke_bedoemt"] = [k for k in r["valgte"] if k not in dom[kode]]
            r["ml_top_5_ja"] = sum(dom[kode].values())
            r["ml_top_5_nej"] = len(dom[kode]) - r["ml_top_5_ja"]
        resultater[kode] = r
        print(kode, {k: v for k, v in r.items() if k in ("fejl", "ja", "nej", "ikke_bedoemt")})
    return {"opgaver": resultater, **_opsummer(resultater)}


def _opsummer(resultater: dict) -> dict:
    ok = [r for r in resultater.values() if "fejl" not in r]
    valgte = sum(len(r["valgte"]) for r in ok)
    ja = sum(len(r["ja"]) for r in ok)
    nej = sum(len(r["nej"]) for r in ok)
    ubedoemt = sum(len(r["ikke_bedoemt"]) for r in ok)
    tokens = [r["tokens"] for r in ok if r.get("tokens")]
    return {
        "opgaver_uden_fejl": len(ok),
        "valgte_i_alt": valgte,
        "ja": ja,
        "nej": nej,
        "ikke_bedoemt": ubedoemt,
        # Trin 2 må vælge færre end fem. Præcisionen regnes derfor på de valgte. Ubedømte
        # tæller som nej i den nedre grænse og som ja i den øvre.
        "precision_nedre": round(ja / valgte, 3) if valgte else None,
        "precision_oevre": round((ja + ubedoemt) / valgte, 3) if valgte else None,
        "ml_top_5_ja": sum(r["ml_top_5_ja"] for r in ok),
        "ml_top_5_nej": sum(r["ml_top_5_nej"] for r in ok),
        "gennemsnit_input_tokens": _snit(t.get("prompt_tokens") for t in tokens),
        "gennemsnit_output_tokens": _snit(t.get("completion_tokens") for t in tokens),
        "gennemsnit_sekunder": _snit(r["sekunder"] for r in ok),
    }


def _snit(vaerdier) -> float | None:
    liste = [v for v in vaerdier if v is not None]
    return round(sum(liste) / len(liste), 1) if liste else None


def main(tilstand: str, version: str | None = None) -> Path:
    indlaes_miljoe()
    klient = klient_fra_miljoe()
    if klient is None:
        raise SystemExit("Sæt LLM_UDBYDER=openai, OPENAI_API_KEY og OPENAI_MODEL i .env")
    prompt = indlaes_prompt(PROMPT_STI.parent / f"{version}.txt") if version else standard_prompt()
    optager = Optager(klient, prompt)
    resultat = {"tilfaelde": tilfaelde, "facit": facit}[tilstand](optager)
    vurdering = LLMKandidatVurdering(klient, Tekster({}), prompt=prompt)
    resultat = {"model_version": vurdering.model_version, "dato": str(date.today()), **resultat}
    # Én fil pr. promptversion, så en ny version ikke overskriver den gamles resultat.
    sti = TESTSAET_MAPPE / f"resultat_{tilstand}_{prompt.version}.json"
    sti.write_text(json.dumps(resultat, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return sti


if __name__ == "__main__":
    argumenter = sys.argv[1:]
    # Versionen bliver en del af en filsti, så kun små bogstaver, tal og bindestreg.
    if (
        not 1 <= len(argumenter) <= 2
        or argumenter[0] not in ("tilfaelde", "facit")
        or (len(argumenter) == 2 and not re.fullmatch(r"[a-z0-9-]+", argumenter[1]))
    ):
        raise SystemExit("Brug: python -m ml.llm_testsaet tilfaelde|facit [promptversion]")
    print(f"Gemt i {main(*argumenter)}")


def _som_opgave(kravprofil):
    """Trin 2 tager en hel opgave. V2 læser kun kravprofilen, så titlen er uden betydning."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from domain.match.opgave import Opgave

    return Opgave(id=uuid4(), titel="Testsæt", oprettet=datetime.now(UTC), kravprofil=kravprofil)
