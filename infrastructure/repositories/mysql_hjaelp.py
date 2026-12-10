"""Fælles hjælp til repositories: transaktioner, tidspunkter og hændelser."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime
from enum import Enum
from uuid import UUID

from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from domain.events import DomaeneHaendelse


@contextmanager
def transaktion(connection: Connection) -> Iterator[DictCursor]:
    """Alt i blokken gemmes samlet, eller slet ikke.

    Det er det, der gør, at et aggregat og dets hændelser altid gemmes sammen, så
    hændelseslæseren aldrig ser en hændelse uden ændringen eller omvendt.
    """
    try:
        with connection.cursor(DictCursor) as cursor:
            yield cursor
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def til_db_tid(tidspunkt: datetime | None) -> datetime | None:
    # MySQL's DATETIME har ingen tidszone, så alt gemmes i UTC.
    if tidspunkt is None:
        return None
    return tidspunkt.astimezone(UTC).replace(tzinfo=None)


def fra_db_tid(tidspunkt: datetime | None) -> datetime | None:
    if tidspunkt is None:
        return None
    return tidspunkt.replace(tzinfo=UTC)


def _json_vaerdi(vaerdi: object) -> object:
    if isinstance(vaerdi, UUID):
        return str(vaerdi)
    if isinstance(vaerdi, datetime):
        return til_db_tid(vaerdi).isoformat()
    if isinstance(vaerdi, date):
        return vaerdi.isoformat()
    if isinstance(vaerdi, Enum):
        return vaerdi.value
    raise TypeError(f"Kan ikke gemme {type(vaerdi).__name__} som JSON")


def gem_haendelser(
    cursor: DictCursor, aggregat_type: str, aggregat_id: UUID, haendelser: list[DomaeneHaendelse]
) -> None:
    for haendelse in haendelser:
        cursor.execute(
            "INSERT INTO domaenehaendelser"
            " (haendelsestype, aggregat_type, aggregat_id, payload_json, tidspunkt)"
            " VALUES (%s, %s, %s, %s, %s)",
            (
                type(haendelse).__name__,
                aggregat_type,
                str(aggregat_id),
                json.dumps(asdict(haendelse), default=_json_vaerdi),
                til_db_tid(haendelse.tidspunkt),
            ),
        )
