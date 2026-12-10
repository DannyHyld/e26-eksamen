"""Fælles syntetiske testdata. Ingen rigtige navne eller personoplysninger.

Tiden er fast, så testene giver samme resultat, uanset hvornår de køres.
"""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import AnonymiseretProfil, KompetenceErfaring, ProfilStatus
from domain.match.opgave import Opgave
from domain.match.value_objects import MatchScore, OpgaveKravprofil, SkalKrav, SkalKravType

I_DAG = date(2026, 12, 10)
TIDSPUNKT = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def lav_erfaring(teknologi: str = "COBOL") -> KompetenceErfaring:
    return KompetenceErfaring(
        rolle="Udvikler",
        rolle_aar=6,
        teknologi=teknologi,
        teknologi_aar=4,
        branche="Bank",
        arbejdsform="kodede",
    )


def lav_profil(
    teknologier=("COBOL",), sprog=("dansk",), sikkerhedsgodkendt=False, konsulent_id=None
) -> AnonymiseretProfil:
    return AnonymiseretProfil(
        konsulent_id=konsulent_id or uuid4(),
        erfaringer=tuple(lav_erfaring(t) for t in teknologier),
        sikkerhedsgodkendt=sikkerhedsgodkendt,
        sprog=frozenset(sprog),
    )


def lav_konsulent_profil(
    status: ProfilStatus = ProfilStatus.AKTIV, frameldt_dato: date | None = None
) -> KonsulentProfil:
    return KonsulentProfil(
        id=uuid4(),
        status=status,
        erfaringer=(lav_erfaring("COBOL"), lav_erfaring("z/OS")),
        sikkerhedsgodkendt=True,
        sprog=frozenset({"dansk"}),
        sidst_opdateret=date(2026, 1, 1),
        frameldt_dato=frameldt_dato,
    )


def lav_kravprofil(*skal_teknologier: str) -> OpgaveKravprofil:
    return OpgaveKravprofil(
        oensket_rolle="Udvikler",
        branche="Bank",
        skal_krav=frozenset(SkalKrav(SkalKravType.TEKNOLOGI, t) for t in skal_teknologier),
    )


def lav_opgave() -> Opgave:
    return Opgave(
        id=uuid4(),
        titel="Mainframe-migrering i bank",
        oprettet=TIDSPUNKT,
        kravprofil=OpgaveKravprofil(
            oensket_rolle="Udvikler",
            branche="Bank",
            skal_krav=frozenset(
                {
                    SkalKrav(SkalKravType.TEKNOLOGI, "COBOL"),
                    SkalKrav(SkalKravType.SIKKERHEDSGODKENDELSE),
                }
            ),
            boer_krav=frozenset({"z/OS", "DB2"}),
        ),
    )


def lav_score(score: float = 80) -> MatchScore:
    return MatchScore(score=score, model_version="test-v1", aarsager=("COBOL i bank",))


def ids(*profiler: AnonymiseretProfil) -> set[UUID]:
    return {p.konsulent_id for p in profiler}
