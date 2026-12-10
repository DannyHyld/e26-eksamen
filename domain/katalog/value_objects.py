"""Value objects i KonsulentKatalog.

Et value object er defineret af sine værdier, ikke af et ID, og kan ikke ændres.
Derfor er klasserne frozen, og samlinger gemmes som tuple og frozenset i stedet for list og set.
"""

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class ProfilStatus(Enum):
    AKTIV = "aktiv"
    INAKTIV = "inaktiv"
    FRAMELDT = "frameldt"


@dataclass(frozen=True)
class KompetenceErfaring:
    """Erfaring i to akser: rolle og år i rollen, kombineret med teknologi, branche og arbejdsform.

    Akserne holdes adskilt, fordi en projektleder og en udvikler kan nævne den samme teknologi
    uden at kunne løse den samme opgave (rapportens afsnit 3.5).
    """

    rolle: str
    rolle_aar: int
    teknologi: str
    teknologi_aar: int
    branche: str
    arbejdsform: str

    def __post_init__(self) -> None:
        if self.rolle_aar < 0 or self.teknologi_aar < 0:
            raise ValueError("Antal år kan ikke være negativt")


@dataclass(frozen=True)
class AnonymiseretProfil:
    """Det udsnit af en profil, som KandidatMatch og ML-modellen må se.

    Navn, kontaktoplysninger, køn og alder er bevidst ikke med, så de ikke kan påvirke rangeringen.
    """

    konsulent_id: UUID
    erfaringer: tuple[KompetenceErfaring, ...]
    sikkerhedsgodkendt: bool
    sprog: frozenset[str]
