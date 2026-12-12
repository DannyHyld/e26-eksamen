"""CV-indtag som transaction script (I2).

CV-Indtag er et supporting subdomain uden indviklede regler, så det bygges som én simpel
funktion i stedet for et aggregat (Khononov, 2021, kap. 5). Reglen er kun én: samme CV må
aldrig blive til to profiler.
"""

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import CVHash, KompetenceErfaring


@dataclass(frozen=True)
class IndkommendeCV:
    """Et CV, efter at ACL'en har fjernet persondata. Teksten bruges kun til hashen."""

    cv_tekst: str
    kilde_reference: str
    erfaringer: tuple[KompetenceErfaring, ...]
    sikkerhedsgodkendt: bool
    sprog: frozenset[str]


@dataclass(frozen=True)
class IndlaesResultat:
    konsulent_id: UUID
    ny: bool


@dataclass(frozen=True)
class CVDokument:
    """Et CV, som det ligger i kilden, før ACL'en har renset det."""

    kilde_reference: str
    tekst: str


class CVDokumentKildePort(Protocol):
    """Henter CV-dokumenter. I MVP'en fra en mappe, i drift fra SharePoint via Microsoft Graph."""

    def hent(self) -> Iterable[CVDokument]: ...


class CVFindesAllerede(Exception):
    """Databasen afviste rækken i cv_kilder, fordi hashen allerede findes."""


class CVKildePort(Protocol):
    def find_konsulent(self, cv_hash: CVHash) -> UUID | None: ...

    def opret(
        self,
        profil: KonsulentProfil,
        cv_hash: CVHash,
        kilde_reference: str,
        renset_tekst: str | None = None,
    ) -> None:
        """Gemmer profil, erfaringer, hændelser og cv_kilder i én transaktion.

        Kaster CVFindesAllerede, hvis hashen allerede findes.
        """
        ...


def beregn_cv_hash(cv_tekst: str) -> CVHash:
    # Mellemrum, linjeskift og store bogstaver ensrettes, så det samme CV med en anden
    # formatering giver samme hash.
    ensrettet = " ".join(cv_tekst.split()).lower()
    return CVHash(hashlib.sha256(ensrettet.encode("utf-8")).hexdigest())


class CVIndtagService:
    def __init__(
        self, cv_kilder: CVKildePort, ur: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        # Uret kommer ind udefra, så testene kan bruge et fast tidspunkt.
        self._cv_kilder = cv_kilder
        self._ur = ur

    def indlaes(self, cv: IndkommendeCV) -> IndlaesResultat:
        cv_hash = beregn_cv_hash(cv.cv_tekst)
        eksisterende = self._cv_kilder.find_konsulent(cv_hash)
        if eksisterende is not None:
            return IndlaesResultat(konsulent_id=eksisterende, ny=False)

        tidspunkt = self._ur()
        profil = KonsulentProfil.opret(
            erfaringer=cv.erfaringer,
            sikkerhedsgodkendt=cv.sikkerhedsgodkendt,
            sprog=cv.sprog,
            cv_hash=cv_hash,
            i_dag=tidspunkt.date(),
            tidspunkt=tidspunkt,
        )
        try:
            # Teksten er allerede renset af ACL'en. LLM-trinnet læser den senere.
            self._cv_kilder.opret(profil, cv_hash, cv.kilde_reference, renset_tekst=cv.cv_tekst)
        except CVFindesAllerede:
            # Et andet kald med samme CV nåede først, mellem opslaget og indsættelsen.
            # UNIQUE (cv_hash) i databasen fangede det, så vi svarer med den profil, der vandt.
            return IndlaesResultat(konsulent_id=self._cv_kilder.find_konsulent(cv_hash), ny=False)
        return IndlaesResultat(konsulent_id=profil.id, ny=True)
