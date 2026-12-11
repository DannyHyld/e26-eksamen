"""Hændelseslæseren: markerer inaktive kandidater på åbne shortlister.

Når en profil bliver inaktiv, frameldt eller slettet, gemmes en hændelse i samme transaktion
som profilen. Denne kommando læser hændelserne bagefter og opdaterer KandidatMatch. Den
kører som sin egen proces, så to Gunicorn-workers ikke læser de samme hændelser
(rapportens afsnit 4.4).

Kør den:  python -m infrastructure.jobs.behandl_haendelser
"""

import json
import logging
from datetime import UTC, datetime
from uuid import UUID

from pymysql.connections import Connection

from domain.fejl import KonfliktVedOpdatering
from infrastructure.database import connect
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository
from infrastructure.repositories.mysql_hjaelp import til_db_tid
from infrastructure.repositories.shortlist_repository import MySQLShortlistRepository

# SKIP LOCKED springer rækker over, som en anden kørsel allerede har låst. Så kan to
# kørsler arbejde samtidig uden at behandle den samme hændelse.
logger = logging.getLogger(__name__)

_HENT_UBEHANDLEDE = (
    "SELECT id, payload_json FROM domaenehaendelser"
    " WHERE behandlet IS NULL"
    " AND haendelsestype IN ('KonsulentProfilDeaktiveret', 'KonsulentProfilSlettet')"
    " ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED"
)


def behandl_haendelser(
    laas: Connection, arbejde: Connection, tidspunkt: datetime, antal: int = 100
) -> int:
    """Returnerer antallet af behandlede hændelser.

    To forbindelser: `laas` holder låsen på hændelserne, indtil de er markeret, og `arbejde`
    gemmer shortlisterne. Går noget galt halvvejs, bliver hændelsen ikke markeret og
    behandles igen næste gang. Det er sikkert, fordi marker_inaktiv ikke gør noget anden gang.
    """
    shortlister = MySQLShortlistRepository(arbejde)
    profiler = MySQLKonsulentProfilRepository(arbejde)
    behandlet = 0
    # READ COMMITTED låser kun de valgte rækker. Med MySQL's standard låser FOR UPDATE også
    # hullerne mellem rækkerne, og så kan `arbejde` ikke gemme KandidatMarkeretInaktiv i
    # samme tabel, mens låsen holdes. Uden SESSION gælder det kun den næste transaktion.
    laas.commit()
    with laas.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    try:
        with laas.cursor() as cursor:
            cursor.execute(_HENT_UBEHANDLEDE, (antal,))
            haendelser = cursor.fetchall()
            for haendelse_id, payload in haendelser:
                try:
                    konsulent_id = UUID(json.loads(payload)["konsulent_id"])
                except KeyError, TypeError, ValueError:
                    # Én ødelagt hændelse må ikke stoppe alle de andre. Den bliver stående
                    # ubehandlet, og id'et logges uden indhold, så driften kan se den.
                    logger.warning("Springer hændelse %s over: ugyldigt indhold", haendelse_id)
                    continue
                try:
                    # Er profilen blevet aktiv igen, før læseren nåede hertil, skal kandidaten
                    # ikke markeres. Markeringen kan ikke fjernes igen.
                    if not profiler.aktive_ids({konsulent_id}):
                        for shortlist in shortlister.hent_aabne_med_kandidat(konsulent_id):
                            shortlist.marker_inaktiv(konsulent_id, tidspunkt)
                            shortlister.gem(shortlist)
                except KonfliktVedOpdatering:
                    # En searcher gemte shortlisten samtidig. Hændelsen prøves igen næste gang.
                    continue
                cursor.execute(
                    "UPDATE domaenehaendelser SET behandlet = %s WHERE id = %s",
                    (til_db_tid(tidspunkt), haendelse_id),
                )
                behandlet += 1
        laas.commit()
    except Exception:
        laas.rollback()
        raise
    return behandlet


if __name__ == "__main__":
    from infrastructure.jobs import indlaes_miljoe

    indlaes_miljoe()
    laas, arbejde = connect(), connect()
    try:
        print(f"Behandlede {behandl_haendelser(laas, arbejde, datetime.now(UTC))} hændelser.")
    finally:
        laas.close()
        arbejde.close()
