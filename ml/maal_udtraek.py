"""Måler, hvor godt CV-udtrækket rammer de syntetiske profiler.

Kør den:  python -m ml.maal_udtraek

Hver CV-fil i data/synthetic/cv_filer er skrevet ud fra en profil i konsulenter.json. Scriptet
renser og udtrækker hver fil og sammenligner resultatet med profilen. Det giver precision og
recall for teknologierne og andelen af rigtige roller, arbejdsformer og brancher.
"""

import json
from datetime import date
from pathlib import Path
from statistics import mean

from infrastructure.acl.cv_udtraek import udtraek_cv
from infrastructure.acl.rensning import rens_personoplysninger

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic"
I_DAG = date(2026, 12, 11)


def maal(mappe: Path = DATA / "cv_filer") -> dict:
    profiler = {
        p["konsulent_kode"]: p
        for p in json.loads((DATA / "konsulenter.json").read_text(encoding="utf-8"))
    }
    tp = fp = fn = 0
    rolle_rigtig, form_rigtig, branche_rigtig, aar_fejl, godkendt_rigtig = [], [], [], [], []
    for fil in sorted(mappe.glob("*.txt")):
        profil = profiler[fil.stem]
        renset = rens_personoplysninger(fil.read_text(encoding="utf-8")).tekst
        udtraek = udtraek_cv(renset, I_DAG)
        facit = {e["teknologi"]: e for e in profil["erfaringer"]}
        fundet = {e.teknologi: e for e in udtraek.erfaringer}
        tp += len(facit.keys() & fundet.keys())
        fp += len(fundet.keys() - facit.keys())
        fn += len(facit.keys() - fundet.keys())
        for teknologi in facit.keys() & fundet.keys():
            f, u = facit[teknologi], fundet[teknologi]
            rolle_rigtig.append(f["rolle"] == u.rolle)
            form_rigtig.append(f["arbejdsform"] == u.arbejdsform)
            branche_rigtig.append(f["branche"] == u.branche)
            aar_fejl.append(abs(f["teknologi_aar"] - u.teknologi_aar))
        godkendt_rigtig.append(profil["sikkerhedsgodkendt"] == udtraek.sikkerhedsgodkendt)
    return {
        "antal_cv": len(godkendt_rigtig),
        "teknologi_precision": round(tp / (tp + fp), 3),
        "teknologi_recall": round(tp / (tp + fn), 3),
        "rolle_rigtig": round(mean(rolle_rigtig), 3),
        "arbejdsform_rigtig": round(mean(form_rigtig), 3),
        "branche_rigtig": round(mean(branche_rigtig), 3),
        "teknologi_aar_gns_fejl": round(mean(aar_fejl), 2),
        "sikkerhedsgodkendt_rigtig": round(mean(godkendt_rigtig), 3),
    }


if __name__ == "__main__":
    for noegle, vaerdi in maal().items():
        print(f"{noegle}: {vaerdi}")
