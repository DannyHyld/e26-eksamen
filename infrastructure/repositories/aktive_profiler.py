"""Adapter, der giver KandidatMatch de aktive profiler fra KonsulentKatalog.

Det er her, de to contexts mødes. KandidatMatch får kun AnonymiseretProfil og ID'er, så den
aldrig ser profilens status, opdateringsdato eller versionsnummer (rapportens afsnit 3.4).
"""

from uuid import UUID

from pymysql.connections import Connection

from domain.katalog.value_objects import AnonymiseretProfil
from infrastructure.repositories.konsulent_profil_repository import MySQLKonsulentProfilRepository


class MySQLAktiveProfiler:
    def __init__(self, connection: Connection) -> None:
        self._profiler = MySQLKonsulentProfilRepository(connection)

    def aktive_profiler(self) -> list[AnonymiseretProfil]:
        return [p.til_anonymiseret_profil() for p in self._profiler.hent_aktive()]

    def aktive_ids(self, konsulent_ids: set[UUID]) -> set[UUID]:
        return self._profiler.aktive_ids(konsulent_ids)
