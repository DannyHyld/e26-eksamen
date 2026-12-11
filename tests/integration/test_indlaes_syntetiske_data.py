"""Integrationstests af indlæsning af syntetiske konsulenter mod en rigtig MySQL."""

import json
from collections import Counter
from pathlib import Path

import pytest

from infrastructure.jobs.indlaes_syntetiske_data import indlaes_syntetiske_konsulenter
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from tests.unit.testdata import TIDSPUNKT

pytestmark = pytest.mark.integration

SYNTETISKE_KONSULENTER = (
    Path(__file__).resolve().parents[2] / "data" / "synthetic" / "konsulenter.json"
)


def _raekker(forbindelse, sql: str, *parametre) -> list[tuple]:
    with forbindelse.cursor() as cursor:
        cursor.execute(sql, parametre or None)
        resultat = list(cursor.fetchall())
    forbindelse.commit()
    return resultat


def _skriv_udsnit(
    tmp_path: Path, antal: int = 10, filnavn: str = "konsulenter_udsnit.json"
) -> tuple[Path, list[dict]]:
    """Plukker deterministisk et udsnit med mindst én aktiv, én inaktiv og én frameldt profil."""
    alle = json.loads(SYNTETISKE_KONSULENTER.read_text(encoding="utf-8"))
    valgte: list[dict] = []
    valgte_ids: set[str] = set()
    for status in ("aktiv", "inaktiv", "frameldt"):
        profil = next(p for p in alle if p["status"] == status)
        valgte.append(profil)
        valgte_ids.add(profil["id"])
    for profil in alle:
        if len(valgte) >= antal:
            break
        if profil["id"] not in valgte_ids:
            valgte.append(profil)
            valgte_ids.add(profil["id"])
    sti = tmp_path / filnavn
    sti.write_text(json.dumps(valgte, ensure_ascii=False), encoding="utf-8")
    return sti, valgte


def test_indlaeser_udsnit_af_syntetiske_konsulenter_med_korrekte_statusser_og_erfaringer(
    forbindelse, tmp_path
):
    udsnit_sti, valgte = _skriv_udsnit(tmp_path, antal=10)

    oprettet, sprunget_over = indlaes_syntetiske_konsulenter(
        forbindelse, sti=udsnit_sti, tidspunkt=TIDSPUNKT
    )

    assert (oprettet, sprunget_over) == (10, 0)
    koblede = _raekker(
        forbindelse,
        "SELECT k.kilde_reference, p.status, p.frameldt_dato"
        " FROM cv_kilder k JOIN konsulentprofiler p ON p.id = k.konsulent_id",
    )
    assert len(koblede) == 10
    status_pr_kilde = {kilde: status for kilde, status, _ in koblede}
    assert status_pr_kilde == {p["kilde_reference"]: p["status"] for p in valgte}
    assert set(status_pr_kilde.values()) == {"aktiv", "inaktiv", "frameldt"}
    assert Counter(status_pr_kilde.values()) == Counter(p["status"] for p in valgte)
    for _, status, frameldt_dato in koblede:
        if status == "frameldt":
            assert frameldt_dato is not None
        else:
            assert frameldt_dato is None

    forventede_erfaringer = sum(len(p["erfaringer"]) for p in valgte)
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM kompetenceerfaringer") == [
        (forventede_erfaringer,)
    ]
    aktive = MySQLKonsulentProfilRepository(forbindelse).hent_aktive()
    assert len(aktive) == sum(1 for p in valgte if p["status"] == "aktiv")


def test_anden_koersel_af_indlaesning_er_idempotent_og_opretter_ingen_dubletter(
    forbindelse, tmp_path
):
    udsnit_sti, valgte = _skriv_udsnit(tmp_path, antal=10)
    foerste = indlaes_syntetiske_konsulenter(forbindelse, sti=udsnit_sti, tidspunkt=TIDSPUNKT)
    haendelser_efter_foerste = _raekker(forbindelse, "SELECT COUNT(*) FROM domaenehaendelser")[0][0]

    anden = indlaes_syntetiske_konsulenter(forbindelse, sti=udsnit_sti, tidspunkt=TIDSPUNKT)

    assert foerste == (10, 0)
    assert anden == (0, 10)
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == [(10,)]
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM cv_kilder") == [(10,)]
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM kompetenceerfaringer") == [
        (sum(len(p["erfaringer"]) for p in valgte),)
    ]
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM domaenehaendelser") == [
        (haendelser_efter_foerste,)
    ]


def test_delvis_indlaesning_tilfoejer_kun_nye_profiler_ved_naeste_koersel(forbindelse, tmp_path):
    alle_sti, alle_valgte = _skriv_udsnit(tmp_path, antal=10, filnavn="alle_10.json")
    del_sti = tmp_path / "foerste_4.json"
    del_sti.write_text(json.dumps(alle_valgte[:4], ensure_ascii=False), encoding="utf-8")

    foerste = indlaes_syntetiske_konsulenter(forbindelse, sti=del_sti, tidspunkt=TIDSPUNKT)
    anden = indlaes_syntetiske_konsulenter(forbindelse, sti=alle_sti, tidspunkt=TIDSPUNKT)

    assert foerste == (4, 0)
    assert anden == (6, 4)
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == [(10,)]
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM cv_kilder") == [(10,)]


def test_forhaandsvalidering_stopper_hele_filen_foer_foerste_skrivning(forbindelse, tmp_path):
    _, valgte = _skriv_udsnit(tmp_path, antal=2)
    ugyldig = dict(valgte[1])
    ugyldig["status"] = "ukendt_status"
    sti = tmp_path / "ugyldig_post.json"
    sti.write_text(json.dumps([valgte[0], ugyldig], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=ugyldig["kilde_reference"]):
        indlaes_syntetiske_konsulenter(forbindelse, sti=sti, tidspunkt=TIDSPUNKT)

    assert _raekker(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == [(0,)]
    assert _raekker(forbindelse, "SELECT COUNT(*) FROM cv_kilder") == [(0,)]


def test_persondata_i_indlaesningsfil_filtreres_vaek_af_acl(forbindelse, tmp_path):
    _, valgte = _skriv_udsnit(tmp_path, antal=1)
    med_pii = dict(valgte[0])
    med_pii["navn"] = "Hemmeligt Testnavn"
    med_pii["email"] = "hemmelig@example.dk"
    med_pii["cpr"] = "010190-1234"
    sti = tmp_path / "med_pii.json"
    sti.write_text(json.dumps([med_pii], ensure_ascii=False), encoding="utf-8")

    oprettet, eksisterende = indlaes_syntetiske_konsulenter(
        forbindelse, sti=sti, tidspunkt=TIDSPUNKT
    )

    assert (oprettet, eksisterende) == (1, 0)
    haendelser = _raekker(forbindelse, "SELECT payload_json FROM domaenehaendelser")
    samlet_payload = " ".join(str(r[0]) for r in haendelser)
    assert "Hemmeligt Testnavn" not in samlet_payload
    assert "hemmelig@example.dk" not in samlet_payload
    assert "010190-1234" not in samlet_payload


def _frameldt_med_ugyldig_dato() -> str:
    alle = json.loads(SYNTETISKE_KONSULENTER.read_text(encoding="utf-8"))
    post = dict(next(p for p in alle if p["status"] == "frameldt"))
    post["frameldt_dato"] = "ikke-en-dato"
    return json.dumps([post])


@pytest.mark.parametrize(
    ("indhold", "fejl"),
    [
        ("{ikke json", json.JSONDecodeError),
        ('{"status": "aktiv"}', ValueError),
        ("[1, 2]", ValueError),
        (_frameldt_med_ugyldig_dato(), ValueError),
    ],
    ids=["oedelagt json", "ikke en liste", "post er ikke et objekt", "ugyldig frameldt_dato"],
)
def test_ugyldig_fil_afvises_uden_at_skrive_noget(forbindelse, tmp_path, indhold, fejl):
    sti = tmp_path / "konsulenter.json"
    sti.write_text(indhold, encoding="utf-8")

    with pytest.raises(fejl):
        indlaes_syntetiske_konsulenter(forbindelse, sti, TIDSPUNKT)

    assert _raekker(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == [(0,)]


def test_manglende_fil_afvises_uden_at_skrive_noget(forbindelse, tmp_path):
    with pytest.raises(FileNotFoundError):
        indlaes_syntetiske_konsulenter(forbindelse, tmp_path / "findes_ikke.json", TIDSPUNKT)

    assert _raekker(forbindelse, "SELECT COUNT(*) FROM konsulentprofiler") == [(0,)]
