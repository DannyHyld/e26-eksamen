"""MySQL-repository for Opgave. Opfylder OpgaveRepository i domain/ports.py."""

import json
from uuid import UUID

from pymysql.connections import Connection

from domain.match.opgave import Opgave
from domain.match.value_objects import OpgaveKravprofil, SkalKrav, SkalKravType
from infrastructure.repositories.mysql_hjaelp import fra_db_tid, til_db_tid, transaktion


class MySQLOpgaveRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def hent(self, opgave_id: UUID) -> Opgave | None:
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "SELECT id, titel, oensket_rolle, branche, skal_krav_json, boer_krav_json,"
                " beskrivelse, oprettet"
                " FROM opgaver WHERE id = %s",
                (str(opgave_id),),
            )
            raekke = cursor.fetchone()
        if raekke is None:
            return None
        return Opgave(
            id=UUID(raekke["id"]),
            titel=raekke["titel"],
            oprettet=fra_db_tid(raekke["oprettet"]),
            kravprofil=OpgaveKravprofil(
                oensket_rolle=raekke["oensket_rolle"],
                branche=raekke["branche"],
                skal_krav=frozenset(
                    SkalKrav(SkalKravType(k["type"]), k["vaerdi"])
                    for k in json.loads(raekke["skal_krav_json"])
                ),
                boer_krav=frozenset(json.loads(raekke["boer_krav_json"])),
            ),
            beskrivelse=raekke["beskrivelse"] or "",
        )

    def gem(self, opgave: Opgave) -> None:
        # En opgave ændres aldrig (den er frozen). Gemmes den igen, sker der intet, så et
        # gentaget kald ikke giver fejl.
        krav = opgave.kravprofil
        skal_krav = sorted(
            ({"type": k.type.value, "vaerdi": k.vaerdi} for k in krav.skal_krav),
            key=lambda k: (k["type"], k["vaerdi"]),
        )
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "INSERT INTO opgaver (id, titel, oensket_rolle, branche, skal_krav_json,"
                " boer_krav_json, beskrivelse, oprettet) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                " ON DUPLICATE KEY UPDATE id = id",
                (
                    str(opgave.id),
                    opgave.titel,
                    krav.oensket_rolle,
                    krav.branche,
                    json.dumps(skal_krav),
                    json.dumps(sorted(krav.boer_krav)),
                    opgave.beskrivelse or None,
                    til_db_tid(opgave.oprettet),
                ),
            )
