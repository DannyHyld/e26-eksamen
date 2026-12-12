"""Indlæser syntetiske konsulentprofiler i MySQL via ACL, domæneregler og CV-hash (I2).

Jobbet forhåndsvaliderer hele JSON-filen før første databaseskrivning, filtrerer persondata
væk i ACL'en og opretter hver profil (inkl. evt. initial inaktiv/frameldt status) atomisk i
én transaktion, så en fejl aldrig kan efterlade en inaktiv eller frameldt profil som aktiv.

Kør den:  python -m infrastructure.jobs.indlaes_syntetiske_data
"""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from pymysql.connections import Connection

from application.indtag.cv_indtag_service import CVFindesAllerede, IndkommendeCV, beregn_cv_hash
from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import ProfilStatus
from infrastructure.acl.cv_acl import oversaet_cv
from infrastructure.database import connect
from infrastructure.repositories.cv_kilde_repository import MySQLCVKildeRepository

_STANDARD_STI = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "konsulenter.json"


def indlaes_syntetiske_konsulenter(
    forbindelse: Connection,
    sti: Path | None = None,
    tidspunkt: datetime | None = None,
) -> tuple[int, int]:
    """Indlæser syntetiske konsulenter idempotent og returnerer (antal_nye, antal_eksisterende).

    Alle poster valideres før første skrivning. Eksisterende profiler efterlades urørte, så
    anden kørsel giver 0 nye profiler uden fejl og uden dobbelte domænehændelser.
    """
    filsti = _STANDARD_STI if sti is None else Path(sti)
    poster = json.loads(filsti.read_text(encoding="utf-8"))
    if not isinstance(poster, list):
        raise ValueError("Syntetiske konsulenter skal være en JSON-liste")

    nu = datetime.now(UTC) if tidspunkt is None else tidspunkt
    forberedte = _forbered_poster(poster, nu)
    cv_kilder = MySQLCVKildeRepository(forbindelse)

    antal_nye = 0
    antal_eksisterende = 0
    for cv, status, frameldt_dato in forberedte:
        cv_hash = beregn_cv_hash(cv.cv_tekst)
        if cv_kilder.find_konsulent(cv_hash) is not None:
            antal_eksisterende += 1
            continue

        profil = KonsulentProfil.opret(
            erfaringer=cv.erfaringer,
            sikkerhedsgodkendt=cv.sikkerhedsgodkendt,
            sprog=cv.sprog,
            cv_hash=cv_hash,
            i_dag=nu.date(),
            tidspunkt=nu,
        )
        if status is ProfilStatus.AKTIV:
            pass
        elif status is ProfilStatus.INAKTIV:
            profil.deaktiver(nu)
        elif status is ProfilStatus.FRAMELDT:
            if frameldt_dato is None:
                raise ValueError("frameldt_dato må ikke mangle ved frameldt status")
            profil.frameld(frameldt_dato, nu)
        else:
            raise ValueError(f"Ikke-understøttet status: {status}")

        try:
            # cv_kilder, konsulentprofiler (med endelig status), erfaringer og hændelser
            # skrives i én atomisk transaktion pr. profil.
            cv_kilder.opret(profil, cv_hash, cv.kilde_reference, renset_tekst=cv.cv_tekst)
        except CVFindesAllerede:
            antal_eksisterende += 1
            continue
        antal_nye += 1

    return antal_nye, antal_eksisterende


def _forbered_poster(
    poster: list[object], nu: datetime
) -> list[tuple[IndkommendeCV, ProfilStatus, date | None]]:
    forberedte: list[tuple[IndkommendeCV, ProfilStatus, date | None]] = []
    for indeks, post in enumerate(poster):
        if not isinstance(post, dict):
            raise ValueError(f"Post nr. {indeks} i JSON-filen skal være et objekt")
        kilde = str(post.get("kilde_reference", f"indeks {indeks}"))
        try:
            status = _laes_status(post)
            frameldt_dato = _frameldt_dato(post, nu) if status is ProfilStatus.FRAMELDT else None
            cv = oversaet_cv(post)
        except ValueError as fejl:
            raise ValueError(f"Ugyldig konsulentpost ({kilde}): {fejl}") from fejl
        forberedte.append((cv, status, frameldt_dato))
    return forberedte


def _laes_status(post: dict) -> ProfilStatus:
    raa_status = post.get("status", ProfilStatus.AKTIV.value)
    if not isinstance(raa_status, str):
        raise ValueError("status skal være aktiv, inaktiv eller frameldt")
    return ProfilStatus(raa_status.strip().lower())


def _frameldt_dato(post: dict, nu: datetime) -> date:
    raa_dato = post.get("frameldt_dato")
    if raa_dato is None:
        return nu.date()
    if not isinstance(raa_dato, str) or not raa_dato.strip():
        raise ValueError("frameldt_dato skal være en ISO-dato som tekst eller null")
    return date.fromisoformat(raa_dato.strip())


if __name__ == "__main__":
    from infrastructure.jobs import indlaes_miljoe

    indlaes_miljoe()
    valgt_sti = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    forbindelse = connect()
    try:
        nye, eksisterende = indlaes_syntetiske_konsulenter(forbindelse, sti=valgt_sti)
        print(f"Indlæste {nye} nye profiler ({eksisterende} fandtes allerede).")
    except FileNotFoundError as fejl:
        print(f"Filen blev ikke fundet: {fejl.filename}", file=sys.stderr)
        sys.exit(1)
    finally:
        forbindelse.close()
