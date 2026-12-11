"""Indlæser CV-filer fra en mappe: rens, udtræk og opret profiler.

Kør den:  python -m infrastructure.jobs.indlaes_cv_filer [mappe]

Uden argument læses data/synthetic/cv_filer. Jobbet kan køres igen uden dubletter, fordi
CV-Indtag genkender et CV på hashen af den rensede tekst (I2).
"""

import logging
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pymysql.connections import Connection

from application.indtag.cv_indtag_service import CVDokumentKildePort, CVIndtagService
from infrastructure.acl.cv_acl import oversaet_cv
from infrastructure.acl.mappe_cv_kilde import MappeCVKilde
from infrastructure.database import connect
from infrastructure.repositories.cv_kilde_repository import MySQLCVKildeRepository

logger = logging.getLogger(__name__)

_STANDARD_MAPPE = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "cv_filer"


@dataclass(frozen=True)
class IndlaesningsResultat:
    nye: int
    eksisterende: int
    afviste: int


def indlaes_cv_filer(
    forbindelse: Connection, kilde: CVDokumentKildePort, tidspunkt: datetime | None = None
) -> IndlaesningsResultat:
    nu = datetime.now(UTC) if tidspunkt is None else tidspunkt
    service = CVIndtagService(MySQLCVKildeRepository(forbindelse), ur=lambda: nu)
    nye = eksisterende = afviste = 0
    for dokument in kilde.hent():
        data = {"cv_tekst": dokument.tekst, "kilde_reference": dokument.kilde_reference}
        try:
            cv = oversaet_cv(data, nu.date())
        except ValueError as fejl:
            # Ét CV, ACL'en ikke kan læse, må ikke stoppe resten. Kun referencen logges.
            logger.warning("Springer %s over: %s", dokument.kilde_reference, fejl)
            afviste += 1
            continue
        if service.indlaes(cv).ny:
            nye += 1
        else:
            eksisterende += 1
    return IndlaesningsResultat(nye=nye, eksisterende=eksisterende, afviste=afviste)


if __name__ == "__main__":
    from infrastructure.jobs import indlaes_miljoe

    indlaes_miljoe()
    logging.basicConfig(level=logging.INFO)
    mappe = Path(sys.argv[1]) if len(sys.argv) > 1 else _STANDARD_MAPPE
    forbindelse = connect()
    try:
        resultat = indlaes_cv_filer(forbindelse, MappeCVKilde(mappe))
    finally:
        forbindelse.close()
    print(
        f"Indlæste {resultat.nye} nye profiler. {resultat.eksisterende} fandtes allerede, "
        f"og {resultat.afviste} blev sprunget over."
    )
