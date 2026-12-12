"""MySQL-implementering af CVKildePort til CV-indtaget (I2)."""

from uuid import UUID, uuid4

import pymysql
from pymysql.connections import Connection

from application.indtag.cv_indtag_service import CVFindesAllerede
from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import CVHash
from infrastructure.repositories.konsulent_profil_repository import skriv_profil
from infrastructure.repositories.mysql_hjaelp import transaktion

# MySQL's fejlkode for en værdi, der allerede findes i en unik kolonne.
_DUBLET = 1062


class MySQLCVKildeRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def find_konsulent(self, cv_hash: CVHash) -> UUID | None:
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "SELECT konsulent_id FROM cv_kilder WHERE cv_hash = %s", (cv_hash.vaerdi,)
            )
            raekke = cursor.fetchone()
        return None if raekke is None else UUID(raekke["konsulent_id"])

    def opret(
        self,
        profil: KonsulentProfil,
        cv_hash: CVHash,
        kilde_reference: str,
        renset_tekst: str | None = None,
    ) -> None:
        try:
            with transaktion(self._connection) as cursor:
                # cv_kilder først: findes hashen allerede, fejler det med det samme, og
                # transaktionen ruller profilen tilbage, så der aldrig ligger en forældreløs profil.
                cursor.execute(
                    "INSERT INTO cv_kilder (id, cv_hash, konsulent_id, kilde_reference,"
                    " renset_tekst) VALUES (%s, %s, %s, %s, %s)",
                    (str(uuid4()), cv_hash.vaerdi, str(profil.id), kilde_reference, renset_tekst),
                )
                ny_version = skriv_profil(cursor, profil)
        except pymysql.err.IntegrityError as fejl:
            if fejl.args[0] == _DUBLET and "uq_cv_hash" in str(fejl):
                raise CVFindesAllerede from fejl
            raise
        profil.version = ny_version
        profil.haendelser.clear()
