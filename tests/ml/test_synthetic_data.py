"""Deterministiske kvalitetstests for den syntetiske datagenerator (Issue 2)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ml.generate_synthetic_data import (
    ANTAL_KONSULENTER,
    ANTAL_RAW_CVS,
    ROLLE_TIL_ARBEJDSFORM,
    SEED,
    STANDARD_UDGANGSMAPPE,
    TEKNOLOGIFAMILIER,
    generer_konsulenter,
    generer_opgaver,
    skriv_syntetiske_data,
)

EMAIL_MOENSTER = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CPR_MED_BINDESTREG = re.compile(r"\b\d{6}-\d{4}\b")
CPR_UDEN_BINDESTREG = re.compile(r"\b\d{10}\b")
TELEFON_MOENSTER = re.compile(r"\b(?:\+45\s?)?\d{8}\b")
FORBUDTE_PII_NOEGLER = {
    "navn",
    "fornavn",
    "efternavn",
    "email",
    "mail",
    "telefon",
    "adresse",
    "cpr",
    "alder",
    "koen",
    "foedselsdato",
}
RAA_ENUM_ROLLER = ("cloud_engineer", "data_engineer", "security_specialist")


def _samle_alle_noegler(obj: object) -> set[str]:
    fundne: set[str] = set()
    if isinstance(obj, dict):
        for noegle, vaerdi in obj.items():
            fundne.add(str(noegle).lower())
            fundne.update(_samle_alle_noegler(vaerdi))
    elif isinstance(obj, list):
        for element in obj:
            fundne.update(_samle_alle_noegler(element))
    return fundne


def test_generator_er_100_procent_deterministisk_med_fast_seed() -> None:
    k1 = generer_konsulenter(SEED)
    k2 = generer_konsulenter(SEED)
    o1 = generer_opgaver(k1, SEED)
    o2 = generer_opgaver(k2, SEED)

    assert len(k1) == ANTAL_KONSULENTER
    assert len(o1) == 30
    assert k1 == k2
    assert o1 == o2


def test_syntetiske_data_indeholder_ingen_pii_eller_template_laekage(tmp_path: Path) -> None:
    konsulenter, opgaver = skriv_syntetiske_data(udgangsmappe=tmp_path, seed=SEED)

    # Ingen forbudte PII-nøgler i hverken konsulenter eller opgaver.
    assert FORBUDTE_PII_NOEGLER.isdisjoint(_samle_alle_noegler(konsulenter))
    assert FORBUDTE_PII_NOEGLER.isdisjoint(_samle_alle_noegler(opgaver))

    # Tjek alle tekstfelter i konsulenter, opgaver og raw_cvs for PII-mønstre.
    tekster_til_tjek = [str(k["cv_tekst"]) for k in konsulenter]
    tekster_til_tjek.extend(str(k["kilde_reference"]) for k in konsulenter)
    tekster_til_tjek.extend(str(o["titel"]) for o in opgaver)
    tekster_til_tjek.extend(str(o["opgave_tekst"]) for o in opgaver)
    tekster_til_tjek.extend(
        fil.read_text(encoding="utf-8") for fil in (tmp_path / "raw_cvs").glob("*.txt")
    )

    for tekst in tekster_til_tjek:
        assert not EMAIL_MOENSTER.search(tekst)
        assert not CPR_MED_BINDESTREG.search(tekst)
        assert not CPR_UDEN_BINDESTREG.search(tekst)
        assert not TELEFON_MOENSTER.search(tekst)

    # CV-tekst må hverken lække konsulentkode eller rå enum-navne med underscore.
    for profil in konsulenter:
        cv = str(profil["cv_tekst"])
        assert "CONS-" not in cv
        for raa_rolle in RAA_ENUM_ROLLER:
            assert raa_rolle not in cv
        # Kontraktparitet med AnonymiseretProfil: intet skjult metoder-felt.
        assert "metoder" not in profil


def test_statusfordeling_mainframe_faelder_og_konsistente_erfaringstal() -> None:
    konsulenter = generer_konsulenter(SEED)
    statusser = [str(k["status"]) for k in konsulenter]

    assert 225 <= statusser.count("aktiv") <= 270
    assert statusser.count("inaktiv") >= 15
    assert statusser.count("frameldt") >= 10

    mainframe_tech = set(TEKNOLOGIFAMILIER["mainframe"])
    mainframe_profiler = [
        k
        for k in konsulenter
        if any(str(e["teknologi"]) in mainframe_tech for e in k["erfaringer"])  # type: ignore[union-attr]
    ]
    uden_ordet_mainframe = [
        k for k in mainframe_profiler if "mainframe" not in str(k["cv_tekst"]).lower()
    ]
    assert len(uden_ordet_mainframe) >= 20

    # Rollefælde: projektledere der har mainframe-teknologier men arbejdsform='ledte'
    mainframe_projektledere = [
        k
        for k in mainframe_profiler
        if any(
            str(e["rolle"]) == "projektleder" and str(e["arbejdsform"]) == "ledte"
            for e in k["erfaringer"]  # type: ignore[union-attr]
        )
    ]
    assert len(mainframe_projektledere) >= 8

    # Ingen konsulent må have teknologi_aar > rolle_aar på samme erfaringsrække.
    for profil in konsulenter:
        for erf in profil["erfaringer"]:  # type: ignore[union-attr]
            assert 0 <= int(erf["teknologi_aar"]) <= int(erf["rolle_aar"])


def test_konsulenter_er_blandet_uden_blok_bias() -> None:
    konsulenter = generer_konsulenter(SEED)
    mainframe_tech = set(TEKNOLOGIFAMILIER["mainframe"])

    foerste_75_mainframe = sum(
        1
        for k in konsulenter[:75]
        if str(k["erfaringer"][0]["teknologi"]) in mainframe_tech  # type: ignore[index]
    )
    sidste_225_mainframe = sum(
        1
        for k in konsulenter[75:]
        if str(k["erfaringer"][0]["teknologi"]) in mainframe_tech  # type: ignore[index]
    )

    assert foerste_75_mainframe < 40
    assert sidste_225_mainframe >= 30


def test_ingen_train_test_duplikation_og_adskilte_mainframe_testopgaver() -> None:
    konsulenter = generer_konsulenter(SEED)
    opgaver = generer_opgaver(konsulenter, SEED)

    train_opgaver = [o for o in opgaver if o["split"] == "train"]
    test_opgaver = [o for o in opgaver if o["split"] == "test"]
    assert len(train_opgaver) == 24
    assert len(test_opgaver) == 6

    def _kravsignatur(o: dict[str, object]) -> tuple[object, ...]:
        skal = frozenset((k["type"], k["vaerdi"]) for k in o["skal_krav"])  # type: ignore[union-attr]
        boer = frozenset(o["boer_krav"])  # type: ignore[arg-type]
        return (o["oensket_rolle"], o["branche"], skal, boer)

    train_signaturer = {_kravsignatur(o) for o in train_opgaver}
    for test_o in test_opgaver:
        assert _kravsignatur(test_o) not in train_signaturer
        test_facit = set(test_o["relevante_konsulent_koder"])  # type: ignore[arg-type]
        for train_o in train_opgaver:
            train_facit = set(train_o["relevante_konsulent_koder"])  # type: ignore[arg-type]
            union = test_facit | train_facit
            jaccard = len(test_facit & train_facit) / len(union) if union else 0.0
            assert jaccard <= 0.50, (
                f"For højt facit-overlap ({jaccard:.2f}) mellem "
                f"{test_o['opgave_kode']} og {train_o['opgave_kode']}"
            )

    # Opgave A (OPG-25), B (OPG-26) og C (OPG-27) skal give helt adskilte top-5
    opslag = {str(o["opgave_kode"]): o for o in opgaver}
    top5_a = set(opslag["OPG-25"]["relevante_konsulent_koder"][:5])  # type: ignore[index]
    top5_b = set(opslag["OPG-26"]["relevante_konsulent_koder"][:5])  # type: ignore[index]
    top5_c = set(opslag["OPG-27"]["relevante_konsulent_koder"][:5])  # type: ignore[index]

    assert top5_a.isdisjoint(top5_b)
    assert top5_a.isdisjoint(top5_c)
    assert top5_b.isdisjoint(top5_c)


def test_nul_fallback_forurening_og_teknologikrav_i_alt_facit() -> None:
    konsulenter = generer_konsulenter(SEED)
    opgaver = generer_opgaver(konsulenter, SEED)
    konsulent_opslag = {str(k["konsulent_kode"]): k for k in konsulenter}

    for opgave in opgaver:
        relevante: list[str] = opgave["relevante_konsulent_koder"]  # type: ignore[assignment]
        assert len(relevante) >= 5, f"{opgave['opgave_kode']} har under 5 relevante"

        oensket_arbejdsform = ROLLE_TIL_ARBEJDSFORM[str(opgave["oensket_rolle"])]
        maal_tech = {str(b).lower() for b in opgave["boer_krav"]} | {  # type: ignore[union-attr]
            str(k["vaerdi"]).lower()
            for k in opgave["skal_krav"]  # type: ignore[union-attr]
            if k["type"] == "teknologi"
        }

        for kode in relevante:
            profil = konsulent_opslag[kode]
            assert profil["status"] == "aktiv"
            har_sammenhaengende_match = any(
                str(e["arbejdsform"]) == oensket_arbejdsform
                and str(e["teknologi"]).lower() in maal_tech
                for e in profil["erfaringer"]  # type: ignore[union-attr]
            )
            assert har_sammenhaengende_match, (
                f"{kode} i {opgave['opgave_kode']} mangler arbejdsform+teknologimatch"
            )


def test_sharepoint_baseline_indeholder_ingen_fantomord() -> None:
    konsulenter = generer_konsulenter(SEED)
    opgaver = generer_opgaver(konsulenter, SEED)
    alle_cv_tekster = [str(k["cv_tekst"]).lower() for k in konsulenter]

    for opgave in opgaver:
        soegestreng = str(opgave["soegestreng_sharepoint"])
        for ord_del in soegestreng.lower().split():
            traeffere = sum(1 for cv in alle_cv_tekster if ord_del in cv)
            assert traeffere >= 5, (
                f"Fantomord '{ord_del}' i {opgave['opgave_kode']} har kun {traeffere} træffere"
            )


def test_skriv_syntetiske_data_stratificerer_og_rydder_raw_cvs(tmp_path: Path) -> None:
    # Plant en forældet fil i raw_cvs for at teste oprydningen.
    raw_dir = tmp_path / "raw_cvs"
    raw_dir.mkdir(parents=True)
    (raw_dir / "CONS-999.txt").write_text("forældet\n", encoding="utf-8")

    konsulenter, _ = skriv_syntetiske_data(udgangsmappe=tmp_path, seed=SEED)
    konsulent_opslag = {str(k["konsulent_kode"]): k for k in konsulenter}

    assert (tmp_path / "konsulenter.json").is_file()
    assert (tmp_path / "opgaver.json").is_file()
    assert not (raw_dir / "CONS-999.txt").exists()

    raw_filer = sorted(raw_dir.glob("*.txt"))
    assert len(raw_filer) == ANTAL_RAW_CVS

    familier_i_raw: set[str] = set()
    for fil in raw_filer:
        kode = fil.stem
        foerste_tech = str(konsulent_opslag[kode]["erfaringer"][0]["teknologi"])  # type: ignore[index]
        for familie, skills in TEKNOLOGIFAMILIER.items():
            if foerste_tech in skills:
                familier_i_raw.add(familie)
    assert len(familier_i_raw) >= 5


def test_genererede_filer_paa_disk_matcher_seed_42() -> None:
    konsulent_fil = STANDARD_UDGANGSMAPPE / "konsulenter.json"
    opgave_fil = STANDARD_UDGANGSMAPPE / "opgaver.json"
    # Filerne ligger i git. En stille return ville lade testen bestå uden at teste noget.
    assert konsulent_fil.is_file() and opgave_fil.is_file(), "data/synthetic mangler"

    forventede_konsulenter = generer_konsulenter(SEED)
    forventede_opgaver = generer_opgaver(forventede_konsulenter, SEED)

    faktiske_konsulenter = json.loads(konsulent_fil.read_text(encoding="utf-8"))
    faktiske_opgaver = json.loads(opgave_fil.read_text(encoding="utf-8"))

    assert faktiske_konsulenter == forventede_konsulenter
    assert faktiske_opgaver == forventede_opgaver
