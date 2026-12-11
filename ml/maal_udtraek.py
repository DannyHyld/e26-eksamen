"""Måler, hvor godt CV-udtrækket rammer de syntetiske profiler.

Kør den:  python -m ml.maal_udtraek

Hver CV-fil er skrevet ud fra en profil i konsulenter.json. Scriptet renser og udtrækker hver
fil og sammenligner resultatet med profilen. Det måles på to sæt:

- cv_filer: 300 CV'er fra Gemini. Briefen gav de samme verber og rolletitler, som udtrækket
  leder efter, så tallene viser genkendelse af et kendt ordforråd, ikke nøjagtighed.
- cv_filer_uafhaengige: 25 CV'er fra en anden model, der hverken så briefen eller koden.

Baselinen svarer altid med den hyppigste rolle og læser arbejdsformen ud fra rollen alene.
Tallene gemmes i data/synthetic/udtraek_maaling.json, så rapporten kan citere dem.
"""

import json
from collections import Counter
from datetime import date
from pathlib import Path

from infrastructure.acl.cv_udtraek import STANDARDFORM, udtraek_cv
from infrastructure.acl.rensning import rens_personoplysninger

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic"
I_DAG = date(2026, 12, 11)


def maal(mappe: Path, profiler_fil: Path = DATA / "konsulenter.json") -> dict:
    profiler = {
        p["konsulent_kode"]: p for p in json.loads(profiler_fil.read_text(encoding="utf-8"))
    }
    filer = [f for f in sorted(Path(mappe).glob("*.txt")) if f.stem in profiler]
    if not filer:
        raise ValueError("Ingen CV-filer med en kendt profil i mappen")

    alle_roller = Counter(e["rolle"] for p in profiler.values() for e in p["erfaringer"])
    hyppigste_rolle = alle_roller.most_common(1)[0][0]
    tp = fp = fn = fejlede = 0
    rolle, form, branche, aar_fejl, godkendt = [], [], [], [], []
    baseline_rolle, baseline_form = [], []
    for fil in filer:
        profil = profiler[fil.stem]
        facit = {(e["rolle"], e["teknologi"]): e for e in profil["erfaringer"]}
        facit_tek = {t for _, t in facit}
        try:
            renset = rens_personoplysninger(fil.read_text(encoding="utf-8")).tekst
            udtraek = udtraek_cv(renset, I_DAG)
        except ValueError:
            # Et CV, udtrækket ikke kan læse, tæller som missede teknologier.
            fejlede += 1
            fn += len(facit_tek)
            continue
        fundet = {(e.rolle, e.teknologi): e for e in udtraek.erfaringer}
        fundet_tek = {t for _, t in fundet}
        tp += len(facit_tek & fundet_tek)
        fp += len(fundet_tek - facit_tek)
        fn += len(facit_tek - fundet_tek)
        for (r, t), f in facit.items():
            if t not in fundet_tek:
                continue
            rolle.append((r, t) in fundet)
            baseline_rolle.append(r == hyppigste_rolle)
            baseline_form.append(STANDARDFORM.get(r) == f["arbejdsform"])
            if (r, t) in fundet:
                u = fundet[(r, t)]
                form.append(u.arbejdsform == f["arbejdsform"])
                branche.append(u.branche == f["branche"])
                aar_fejl.append(abs(u.teknologi_aar - f["teknologi_aar"]))
        godkendt.append(udtraek.sikkerhedsgodkendt == profil["sikkerhedsgodkendt"])

    def andel(vaerdier: list) -> float:
        return round(sum(vaerdier) / len(vaerdier), 3) if vaerdier else 0.0

    return {
        "antal_cv": len(filer),
        "fejlede_cv": fejlede,
        "teknologi_precision": round(tp / (tp + fp), 3) if tp + fp else 0.0,
        "teknologi_recall": round(tp / (tp + fn), 3) if tp + fn else 0.0,
        "rolle_rigtig": andel(rolle),
        "arbejdsform_rigtig": andel(form),
        "branche_rigtig": andel(branche),
        "teknologi_aar_gns_fejl": round(sum(aar_fejl) / len(aar_fejl), 2) if aar_fejl else 0.0,
        "sikkerhedsgodkendt_rigtig": andel(godkendt),
        "baseline_rolle_hyppigste": andel(baseline_rolle),
        "baseline_arbejdsform_fra_rolle": andel(baseline_form),
    }


def maal_og_gem(gem_som: Path = DATA / "udtraek_maaling.json") -> dict:
    resultat = {"dato": I_DAG.isoformat()}
    for navn in ("cv_filer", "cv_filer_uafhaengige"):
        if (DATA / navn).is_dir():
            resultat[navn] = maal(DATA / navn)
    gem_som.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return resultat


if __name__ == "__main__":
    print(json.dumps(maal_og_gem(), ensure_ascii=False, indent=2))
