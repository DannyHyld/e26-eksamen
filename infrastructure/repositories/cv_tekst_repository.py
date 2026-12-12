"""Henter den rensede CV-tekst til LLM-trinnet. Teksten er renset for personoplysninger ved
indtag, så her findes kun det, ACL'en lod passere."""

from collections.abc import Iterable
from uuid import UUID

from pymysql.connections import Connection

from infrastructure.repositories.mysql_hjaelp import transaktion


class MySQLCVTekster:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def hent(self, konsulent_ids: Iterable[UUID]) -> dict[UUID, str]:
        ids = [str(i) for i in konsulent_ids]
        if not ids:
            return {}
        pladser = ", ".join(["%s"] * len(ids))
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "SELECT konsulent_id, renset_tekst FROM cv_kilder"
                f" WHERE renset_tekst IS NOT NULL AND konsulent_id IN ({pladser})",  # nosec B608
                ids,
            )
            raekker = cursor.fetchall()
        return {UUID(r["konsulent_id"]): r["renset_tekst"] for r in raekker}
