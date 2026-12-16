"""MySQL-repository for Shortlist. Opfylder ShortlistRepository i domain/ports.py."""

import json
from uuid import UUID

from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from domain.fejl import KonfliktVedOpdatering
from domain.match.shortlist import Shortlist, ShortlistKandidat
from domain.match.value_objects import KandidatBeslutning, MatchScore, ShortlistStatus
from infrastructure.repositories.mysql_hjaelp import (
    fra_db_tid,
    gem_haendelser,
    til_db_tid,
    transaktion,
)

_HENT_SHORTLIST = (
    "SELECT id, opgave_id, status, godkendt_af, godkendt_tidspunkt, version, oprettet"
    " FROM shortlister WHERE id = %s"
)
_HENT_KANDIDATER = (
    "SELECT konsulent_id, match_score, trin2_score, model_version, match_aarsager_json, beslutning,"
    " afvisnings_aarsag, markeret_inaktiv FROM shortlist_kandidater"
    " WHERE shortlist_id = %s ORDER BY id"
)


class MySQLShortlistRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def hent(self, shortlist_id: UUID) -> Shortlist | None:
        with transaktion(self._connection) as cursor:
            return _hent(cursor, shortlist_id)

    def hent_aaben_for_opgave(self, opgave_id: UUID) -> Shortlist | None:
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "SELECT id FROM shortlister WHERE opgave_id = %s AND status = 'aaben'"
                " ORDER BY oprettet LIMIT 1",
                (str(opgave_id),),
            )
            raekke = cursor.fetchone()
            return None if raekke is None else _hent(cursor, UUID(raekke["id"]))

    def hent_aabne_med_kandidat(self, konsulent_id: UUID) -> list[Shortlist]:
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "SELECT DISTINCT s.id FROM shortlister s"
                " JOIN shortlist_kandidater k ON k.shortlist_id = s.id"
                " WHERE k.konsulent_id = %s AND s.status = 'aaben' ORDER BY s.id",
                (str(konsulent_id),),
            )
            ids = [UUID(r["id"]) for r in cursor.fetchall()]
            return [_hent(cursor, i) for i in ids]

    def gem(self, shortlist: Shortlist) -> None:
        with transaktion(self._connection) as cursor:
            ny_version = _opdater_eller_opret(cursor, shortlist)
            # Kandidaterne skrives forfra. Fordi versionen på shortlister tælles op i samme
            # transaktion, kan to samtidige gemninger ikke tilsammen omgå loftet på fem (I3).
            cursor.execute(
                "DELETE FROM shortlist_kandidater WHERE shortlist_id = %s", (str(shortlist.id),)
            )
            cursor.executemany(
                "INSERT INTO shortlist_kandidater (shortlist_id, konsulent_id, match_score,"
                " trin2_score, model_version, match_aarsager_json, beslutning,"
                " afvisnings_aarsag, markeret_inaktiv)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        str(shortlist.id),
                        str(k.konsulent_id),
                        k.match_score.score,
                        k.match_score.trin2_score,
                        k.match_score.model_version,
                        json.dumps(list(k.match_score.aarsager)),
                        k.beslutning.value,
                        k.afvisnings_aarsag,
                        k.markeret_inaktiv,
                    )
                    for k in shortlist.kandidater
                ],
            )
            gem_haendelser(cursor, "Shortlist", shortlist.id, shortlist.haendelser)
        shortlist.version = ny_version
        shortlist.haendelser.clear()


def _opdater_eller_opret(cursor: DictCursor, shortlist: Shortlist) -> int:
    # Optimistisk låsning: opdateringen rammer kun, hvis ingen har gemt siden, vi hentede.
    cursor.execute(
        "UPDATE shortlister SET status = %s, godkendt_af = %s, godkendt_tidspunkt = %s,"
        " version = version + 1 WHERE id = %s AND version = %s",
        (
            shortlist.status.value,
            shortlist.godkendt_af,
            til_db_tid(shortlist.godkendt_tidspunkt),
            str(shortlist.id),
            shortlist.version,
        ),
    )
    if cursor.rowcount == 1:
        return shortlist.version + 1
    cursor.execute("SELECT 1 FROM shortlister WHERE id = %s", (str(shortlist.id),))
    if cursor.fetchone() is not None:
        raise KonfliktVedOpdatering(f"Shortlist {shortlist.id} er ændret af en anden")
    cursor.execute(
        "INSERT INTO shortlister (id, opgave_id, status, godkendt_af, godkendt_tidspunkt,"
        " version, oprettet) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (
            str(shortlist.id),
            str(shortlist.opgave_id),
            shortlist.status.value,
            shortlist.godkendt_af,
            til_db_tid(shortlist.godkendt_tidspunkt),
            shortlist.version,
            til_db_tid(shortlist.oprettet),
        ),
    )
    return shortlist.version


def _hent(cursor: DictCursor, shortlist_id: UUID) -> Shortlist | None:
    cursor.execute(_HENT_SHORTLIST, (str(shortlist_id),))
    raekke = cursor.fetchone()
    if raekke is None:
        return None
    cursor.execute(_HENT_KANDIDATER, (str(shortlist_id),))
    kandidater = [
        ShortlistKandidat(
            konsulent_id=UUID(k["konsulent_id"]),
            match_score=MatchScore(
                score=float(k["match_score"]),
                model_version=k["model_version"],
                aarsager=tuple(json.loads(k["match_aarsager_json"])),
                trin2_score=None if k["trin2_score"] is None else float(k["trin2_score"]),
            ),
            beslutning=KandidatBeslutning(k["beslutning"]),
            afvisnings_aarsag=k["afvisnings_aarsag"],
            markeret_inaktiv=bool(k["markeret_inaktiv"]),
        )
        for k in cursor.fetchall()
    ]
    return Shortlist(
        id=UUID(raekke["id"]),
        opgave_id=UUID(raekke["opgave_id"]),
        oprettet=fra_db_tid(raekke["oprettet"]),
        status=ShortlistStatus(raekke["status"]),
        kandidater=kandidater,
        godkendt_af=raekke["godkendt_af"],
        godkendt_tidspunkt=fra_db_tid(raekke["godkendt_tidspunkt"]),
        version=raekke["version"],
    )
