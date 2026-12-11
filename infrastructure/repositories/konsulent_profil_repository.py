"""MySQL-repository for KonsulentProfil. Opfylder KonsulentProfilRepository i domain/ports.py."""

from uuid import UUID

from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from domain.events import KonsulentProfilSlettet
from domain.fejl import KonfliktVedOpdatering
from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import KompetenceErfaring, ProfilStatus
from infrastructure.repositories.mysql_hjaelp import gem_haendelser, transaktion

# Forespørgslerne står fuldt skrevet ud. SQL sat sammen med + eller f-strenge åbner for
# SQL-injektion, og Bandit afviser det. Værdier sendes altid som %s-parametre.
_HENT_PROFIL = (
    "SELECT id, status, sikkerhedsgodkendt, sprog_csv, sidst_opdateret, frameldt_dato, version"
    " FROM konsulentprofiler WHERE id = %s"
)
_HENT_ERFARINGER = (
    "SELECT konsulent_id, rolle, rolle_aar, teknologi, teknologi_aar, branche, arbejdsform"
    " FROM kompetenceerfaringer WHERE konsulent_id = %s ORDER BY id"
)
_HENT_AKTIVE_PROFILER = (
    "SELECT id, status, sikkerhedsgodkendt, sprog_csv, sidst_opdateret, frameldt_dato, version"
    " FROM konsulentprofiler WHERE status = 'aktiv' ORDER BY id"
)
_HENT_AKTIVE_ERFARINGER = (
    "SELECT e.konsulent_id, e.rolle, e.rolle_aar, e.teknologi, e.teknologi_aar, e.branche,"
    " e.arbejdsform FROM kompetenceerfaringer e"
    " JOIN konsulentprofiler p ON p.id = e.konsulent_id"
    " WHERE p.status = 'aktiv' ORDER BY e.id"
)


class MySQLKonsulentProfilRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def hent(self, konsulent_id: UUID) -> KonsulentProfil | None:
        with transaktion(self._connection) as cursor:
            cursor.execute(_HENT_PROFIL, (str(konsulent_id),))
            raekke = cursor.fetchone()
            if raekke is None:
                return None
            cursor.execute(_HENT_ERFARINGER, (str(konsulent_id),))
            return _byg_profil(raekke, cursor.fetchall())

    def hent_aktive(self) -> list[KonsulentProfil]:
        # To forespørgsler i alt i stedet for én pr. profil, så 300 profiler ikke bliver 301 kald.
        with transaktion(self._connection) as cursor:
            cursor.execute(_HENT_AKTIVE_PROFILER)
            profiler = cursor.fetchall()
            cursor.execute(_HENT_AKTIVE_ERFARINGER)
            erfaringer = cursor.fetchall()
        return [
            _byg_profil(p, [e for e in erfaringer if e["konsulent_id"] == p["id"]])
            for p in profiler
        ]

    def aktive_ids(self, konsulent_ids: set[UUID]) -> set[UUID]:
        if not konsulent_ids:
            return set()
        # FIND_IN_SET tager én kommasepareret parameter. Så bygges SQL'en aldrig af strenge,
        # og UUID'er indeholder ikke kommaer.
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "SELECT id FROM konsulentprofiler WHERE status = 'aktiv' AND FIND_IN_SET(id, %s)",
                (",".join(str(i) for i in konsulent_ids),),
            )
            return {UUID(r["id"]) for r in cursor.fetchall()}

    def gem(self, profil: KonsulentProfil) -> None:
        if any(isinstance(h, KonsulentProfilSlettet) for h in profil.haendelser):
            self._slet(profil)
            return
        with transaktion(self._connection) as cursor:
            ny_version = skriv_profil(cursor, profil)
        profil.version = ny_version
        profil.haendelser.clear()

    def _slet(self, profil: KonsulentProfil) -> None:
        """I7: profilen, dens erfaringer og koblingen til kildedokumentet forsvinder samlet.

        Hændelsen bliver, så Power BI og loggen kan se, at sletningen skete.
        """
        with transaktion(self._connection) as cursor:
            cursor.execute(
                "DELETE FROM konsulentprofiler WHERE id = %s AND version = %s",
                (str(profil.id), profil.version),
            )
            if cursor.rowcount == 0:
                raise KonfliktVedOpdatering(f"Profil {profil.id} er ændret af en anden")
            cursor.execute("DELETE FROM cv_kilder WHERE konsulent_id = %s", (str(profil.id),))
            gem_haendelser(cursor, "KonsulentProfil", profil.id, profil.haendelser)
        profil.haendelser.clear()


def skriv_profil(cursor: DictCursor, profil: KonsulentProfil) -> int:
    """Skriver profil, erfaringer og hændelser i den transaktion, cursoren hører til.

    Står for sig selv, så CV-indtaget kan skrive profilen og rækken i cv_kilder i samme
    transaktion. Returnerer den nye version.
    """
    ny_version = _opdater_eller_opret(cursor, profil)
    # Erfaringer er value objects uden egen identitet, så de skrives forfra.
    cursor.execute("DELETE FROM kompetenceerfaringer WHERE konsulent_id = %s", (str(profil.id),))
    cursor.executemany(
        "INSERT INTO kompetenceerfaringer (konsulent_id, rolle, rolle_aar, teknologi,"
        " teknologi_aar, branche, arbejdsform) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        [
            (
                str(profil.id),
                e.rolle,
                e.rolle_aar,
                e.teknologi,
                e.teknologi_aar,
                e.branche,
                e.arbejdsform,
            )
            for e in profil.erfaringer
        ],
    )
    gem_haendelser(cursor, "KonsulentProfil", profil.id, profil.haendelser)
    return ny_version


def _opdater_eller_opret(cursor: DictCursor, profil: KonsulentProfil) -> int:
    # Optimistisk låsning: opdateringen rammer kun, hvis ingen har gemt siden, vi hentede.
    cursor.execute(
        "UPDATE konsulentprofiler SET status = %s, sikkerhedsgodkendt = %s, sprog_csv = %s,"
        " sidst_opdateret = %s, frameldt_dato = %s, version = version + 1"
        " WHERE id = %s AND version = %s",
        (*_profil_vaerdier(profil), str(profil.id), profil.version),
    )
    if cursor.rowcount == 1:
        return profil.version + 1
    cursor.execute("SELECT 1 FROM konsulentprofiler WHERE id = %s", (str(profil.id),))
    if cursor.fetchone() is not None:
        raise KonfliktVedOpdatering(f"Profil {profil.id} er ændret af en anden")
    cursor.execute(
        "INSERT INTO konsulentprofiler (status, sikkerhedsgodkendt, sprog_csv, sidst_opdateret,"
        " frameldt_dato, id, version) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (*_profil_vaerdier(profil), str(profil.id), profil.version),
    )
    return profil.version


def _profil_vaerdier(profil: KonsulentProfil) -> tuple:
    return (
        profil.status.value,
        profil.sikkerhedsgodkendt,
        ",".join(sorted(profil.sprog)),
        profil.sidst_opdateret,
        profil.frameldt_dato,
    )


def _byg_profil(raekke: dict, erfaringer: list[dict]) -> KonsulentProfil:
    return KonsulentProfil(
        id=UUID(raekke["id"]),
        status=ProfilStatus(raekke["status"]),
        erfaringer=tuple(
            KompetenceErfaring(
                rolle=e["rolle"],
                rolle_aar=e["rolle_aar"],
                teknologi=e["teknologi"],
                teknologi_aar=e["teknologi_aar"],
                branche=e["branche"],
                arbejdsform=e["arbejdsform"],
            )
            for e in erfaringer
        ),
        sikkerhedsgodkendt=bool(raekke["sikkerhedsgodkendt"]),
        sprog=frozenset(s for s in raekke["sprog_csv"].split(",") if s),
        sidst_opdateret=raekke["sidst_opdateret"],
        frameldt_dato=raekke["frameldt_dato"],
        version=raekke["version"],
    )
