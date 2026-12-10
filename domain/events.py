"""Domænehændelser.

Navnene står i datid, fordi en hændelse beskriver noget, der allerede er sket.
Hændelserne er uforanderlige og gemmes i tabellen domaenehaendelser i samme transaktion
som aggregatet. Hændelseslæseren og Power BI læser dem derfra (rapportens afsnit 4.4).
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from domain.katalog.value_objects import ProfilStatus


@dataclass(frozen=True)
class KonsulentProfilDeaktiveret:
    """Udsendes, når en profil bliver inaktiv eller frameldt.

    KandidatMatch bruger den til at markere kandidaten på åbne shortlister.
    """

    konsulent_id: UUID
    ny_status: ProfilStatus
    tidspunkt: datetime


@dataclass(frozen=True)
class KonsulentProfilSlettet:
    konsulent_id: UUID
    tidspunkt: datetime


@dataclass(frozen=True)
class ShortlistOprettet:
    shortlist_id: UUID
    opgave_id: UUID
    tidspunkt: datetime


@dataclass(frozen=True)
class KandidatMarkeretInaktiv:
    shortlist_id: UUID
    konsulent_id: UUID
    tidspunkt: datetime


@dataclass(frozen=True)
class KandidatAfvist:
    shortlist_id: UUID
    konsulent_id: UUID
    aarsag: str
    tidspunkt: datetime


@dataclass(frozen=True)
class ShortlistGodkendt:
    shortlist_id: UUID
    godkendt_af: str
    tidspunkt: datetime


# Én type for alle hændelser, så aggregaterne kan samle dem i én liste.
DomaeneHaendelse = (
    KonsulentProfilDeaktiveret
    | KonsulentProfilSlettet
    | ShortlistOprettet
    | KandidatMarkeretInaktiv
    | KandidatAfvist
    | ShortlistGodkendt
)
