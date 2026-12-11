"""Slettejobbet: sletter profiler, der har været frameldt længere end opbevaringsfristen (I7).

SQL'en finder kun kandidaterne. Om sletningen er tilladt, afgør aggregatet i
slet_efter_frist, og repositoriet sletter profilen, erfaringerne og rækken i cv_kilder
samlet, så personreferencen ikke overlever (rapportens afsnit 4.4).

Kør den:  python -m infrastructure.jobs.slet_frameldte
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from pymysql.connections import Connection

from domain.fejl import KonfliktVedOpdatering, OpbevaringsfristIkkeUdloebetFejl
from domain.katalog.konsulent_profil import OPBEVARINGSFRIST_DAGE
from infrastructure.database import connect
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from infrastructure.repositories.mysql_hjaelp import transaktion


def slet_frameldte(
    connection: Connection,
    i_dag: date,
    tidspunkt: datetime,
    frist_dage: int = OPBEVARINGSFRIST_DAGE,
) -> int:
    """Returnerer antallet af slettede profiler."""
    with transaktion(connection) as cursor:
        cursor.execute(
            "SELECT id FROM konsulentprofiler WHERE status = 'frameldt' AND frameldt_dato <= %s",
            (i_dag - timedelta(days=frist_dage),),
        )
        ids = [UUID(r["id"]) for r in cursor.fetchall()]

    repo = MySQLKonsulentProfilRepository(connection)
    slettet = 0
    for konsulent_id in ids:
        profil = repo.hent(konsulent_id)
        if profil is None:
            continue
        try:
            profil.slet_efter_frist(i_dag, tidspunkt, frist_dage)
            repo.gem(profil)
        except OpbevaringsfristIkkeUdloebetFejl:
            # Domænet har sidste ord. Er det uenigt med SQL'en, springes profilen over.
            continue
        except KonfliktVedOpdatering:
            # Profilen blev ændret imens. Den tages med næste gang, hvis den stadig er frameldt.
            continue
        slettet += 1
    return slettet


if __name__ == "__main__":
    from infrastructure.jobs import indlaes_miljoe

    indlaes_miljoe()
    forbindelse = connect()
    try:
        nu = datetime.now(UTC)
        print(f"Slettede {slet_frameldte(forbindelse, nu.date(), nu)} frameldte profiler.")
    finally:
        forbindelse.close()
