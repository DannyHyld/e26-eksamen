"""Dannys facit: en blind pulje af kandidater pr. testopgave og målingen mod den.

Facit kommer fra et menneske, der læser CV'erne, og ikke fra generatorens formel. Det gør
målingen uafhængig af de regler, modellen er trænet på.

Trin 1:  python -m ml.facit lav [ranker ...]
    Uden rankere samles top 5 fra hver ranker (SharePoint-søgningen, nøgleordsscoreren og
    ML-modellen) i én pulje. Rækkefølgen blandes med et fast seed, og ingen kan se, hvilken
    ranker der foreslog hvem. Danny læser de rensede CV'er i data/facit/til_vurdering.md og
    skriver ja eller nej i data/facit/vurderinger.csv (semikolon, så den åbner i dansk Excel).
    Med "lav ml" består puljen kun af ML-modellens top 5. Det er halvt så meget at læse, men så
    kan kun ML-modellen måles, og vurderingen er ikke blind over for, hvem der foreslog hvem.

Trin 2:  python -m ml.facit maal
    Precision@5 for hver ranker og Recall@30 for ML-modellen mod Dannys facit. Gemmes i
    data/facit/maaling.json.
"""

import csv
import json
import random
import re
import sys
from pathlib import Path

from infrastructure.acl.rensning import rens_personoplysninger
from infrastructure.ml.ml_scorer import MLMatchScorer
from infrastructure.ml.noegleords_scorer import NoegleordsScorer
from ml.train_and_evaluate import (
    REPO_ROD,
    SEED,
    STANDARD_DATA_MAPPE,
    _profil_fra_cv,
    _sharepoint_kql_score,
    _til_kravprofil,
)

FACIT_MAPPE = REPO_ROD / "data" / "facit"
PULJE_DYBDE = 5
RANKERE = ("sharepoint", "noegleord", "ml")
JA = {"ja", "j", "x", "1"}
NEJ = {"nej", "n", "0"}


def rangeringer(data_mappe: Path = STANDARD_DATA_MAPPE) -> tuple[dict, dict, dict]:
    """Top 30 fra hver ranker pr. testopgave, opgaverne og de rå CV-tekster."""
    konsulenter = json.loads((data_mappe / "konsulenter.json").read_text(encoding="utf-8"))
    opgaver = json.loads((data_mappe / "opgaver.json").read_text(encoding="utf-8"))
    cv_mappe = data_mappe / "cv_filer"
    tekster, profiler = {}, {}
    for k in konsulenter:
        fil = cv_mappe / f"{k['konsulent_kode']}.txt"
        if k.get("status") == "aktiv" and fil.is_file():
            tekster[k["konsulent_kode"]] = fil.read_text(encoding="utf-8")
            profiler[k["konsulent_kode"]] = _profil_fra_cv(k, tekster[k["konsulent_kode"]])
    ml, noegleord = MLMatchScorer(), NoegleordsScorer()
    test = {o["opgave_kode"]: o for o in opgaver if o.get("split") == "test"}
    resultat = {}
    for kode, opgave in test.items():
        krav = _til_kravprofil(opgave)
        egnede = [k for k, p in profiler.items() if krav.opfyldes_af(p)]
        scorer = {
            "sharepoint": lambda k, o=opgave: _sharepoint_kql_score(
                o["soegestreng_sharepoint"], tekster[k]
            )[1],
            "noegleord": lambda k, krav=krav: noegleord.score(krav, profiler[k]).score,
            "ml": lambda k, krav=krav: ml.score(krav, profiler[k]).score,
        }
        resultat[kode] = {
            navn: sorted(egnede, key=lambda k, s=score: (-s(k), k))[:30]
            for navn, score in scorer.items()
        }
    return resultat, test, tekster


def pulje(
    top: dict[str, list[str]], opgave_kode: str, rankere: tuple[str, ...] = RANKERE
) -> list[str]:
    valgte = sorted({k for navn in rankere for k in top[navn][:PULJE_DYBDE]})
    random.Random(f"{SEED}:{opgave_kode}").shuffle(valgte)
    return valgte


def lav(
    mappe: Path = FACIT_MAPPE,
    data_mappe: Path = STANDARD_DATA_MAPPE,
    rankere: tuple[str, ...] = RANKERE,
) -> int:
    top_alle, opgaver, tekster = rangeringer(data_mappe)
    mappe.mkdir(parents=True, exist_ok=True)
    noegle, linjer, raekker = {}, ["# CV'er til vurdering", ""], []
    for kode, top in top_alle.items():
        opgave = opgaver[kode]
        etiketter = {f"K{nr}": k for nr, k in enumerate(pulje(top, kode, rankere), start=1)}
        noegle[kode] = {"etiketter": etiketter, "top30": top, "rankere": list(rankere)}
        skal = ", ".join(f"{s['type']}: {s['vaerdi']}" for s in opgave["skal_krav"])
        linjer += [
            f"## {kode}: {opgave['titel']}",
            "",
            opgave["opgave_tekst"],
            "",
            f"- Ønsket rolle: {opgave['oensket_rolle']}",
            f"- Branche: {opgave['branche']}",
            f"- Skal-krav: {skal}",
            f"- Bør-krav: {', '.join(opgave['boer_krav'])}",
            "",
        ]
        for etiket, konsulent in etiketter.items():
            renset = rens_personoplysninger(tekster[konsulent]).tekst.strip()
            # CV'ernes egne markdown-overskrifter fjernes, så de ikke blandes med opgavernes.
            renset = re.sub(r"(?m)^#+\s*", "", renset)
            linjer += [f"### {kode} {etiket}", "", renset, "", "---", ""]
            raekker.append([kode, etiket, ""])
    (mappe / "til_vurdering.md").write_text("\n".join(linjer), encoding="utf-8")
    (mappe / "noegle.json").write_text(json.dumps(noegle, indent=2), encoding="utf-8")
    with (mappe / "vurderinger.csv").open("w", encoding="utf-8-sig", newline="") as fil:
        skriver = csv.writer(fil, delimiter=";")
        skriver.writerow(["opgave", "kandidat", "relevant (ja/nej)"])
        skriver.writerows(raekker)
    return len(raekker)


def maal(mappe: Path = FACIT_MAPPE) -> dict:
    noegle = json.loads((mappe / "noegle.json").read_text(encoding="utf-8"))
    relevante: dict[str, set[str]] = {kode: set() for kode in noegle}
    mangler = []
    with (mappe / "vurderinger.csv").open(encoding="utf-8-sig", newline="") as fil:
        for opgave, etiket, svar in list(csv.reader(fil, delimiter=";"))[1:]:
            svar = svar.strip().lower()
            if etiket not in noegle.get(opgave, {}).get("etiketter", {}):
                raise ValueError(f"Ukendt kandidat i vurderingerne: {opgave} {etiket}")
            if svar in JA:
                relevante[opgave].add(noegle[opgave]["etiketter"][etiket])
            elif svar not in NEJ:
                mangler.append(f"{opgave} {etiket}")
    if mangler:
        raise ValueError(f"Mangler ja eller nej ved: {', '.join(mangler)}")

    def gennemsnit(vaerdier: list[float]) -> float:
        return round(sum(vaerdier) / len(vaerdier), 3) if vaerdier else 0.0

    # Kun rankere, hvis top 5 er bedømt i alle opgaver, kan måles. En pulje med kun ML-modellen
    # siger intet om de andre, og Recall@30 kræver bedømte kandidater uden for ML'ens top 5.
    i_puljen = set.intersection(*(set(n.get("rankere", RANKERE)) for n in noegle.values()))
    resultat: dict[str, object] = {
        f"precision_at_5_{navn}": gennemsnit(
            [len(set(n["top30"][navn][:5]) & relevante[k]) / 5 for k, n in noegle.items()]
        )
        for navn in RANKERE
        if navn in i_puljen
    }
    if i_puljen - {"ml"}:
        resultat["recall_at_30_ml"] = gennemsnit(
            [
                len(set(n["top30"]["ml"]) & relevante[k]) / len(relevante[k])
                for k, n in noegle.items()
                if relevante[k]
            ]
        )
    resultat["bedoemte_rankere"] = sorted(i_puljen)
    resultat["antal_opgaver"] = len(noegle)
    resultat["antal_relevante"] = sum(len(r) for r in relevante.values())
    (mappe / "maaling.json").write_text(json.dumps(resultat, indent=2) + "\n", encoding="utf-8")
    return resultat


if __name__ == "__main__":
    if sys.argv[1:2] == ["lav"]:
        valgte = tuple(sys.argv[2:]) or RANKERE
        if not set(valgte) <= set(RANKERE):
            raise SystemExit(f"Ukendt ranker. Vælg blandt: {', '.join(RANKERE)}")
        print(f"Puljen har {lav(rankere=valgte)} kandidater. Udfyld data/facit/vurderinger.csv.")
    elif sys.argv[1:] == ["maal"]:
        print(json.dumps(maal(), indent=2))
    else:
        print("Brug: python -m ml.facit lav  eller  python -m ml.facit maal")
