"""Value objects i KonsulentKatalog.

Et value object er defineret af sine værdier, ikke af et ID, og kan ikke ændres.
Derfor er klasserne frozen, og samlinger gemmes som tuple og frozenset i stedet for list og set.
"""

import re
from dataclasses import dataclass
from enum import Enum
from uuid import UUID

# SHA-256 skrevet som hex giver altid 64 tegn. Kun små bogstaver, så samme CV altid giver
# samme tekst, og UNIQUE (cv_hash) i databasen kan fange dubletter (I2).
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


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


@dataclass(frozen=True)
class CVHash:
    """Fingeraftryk af et CV.

    Samme CV giver samme hash, så det ikke kan blive til to profiler (I2).
    """

    vaerdi: str

    def __post_init__(self) -> None:
        if not _SHA256_HEX.fullmatch(self.vaerdi):
            raise ValueError("CVHash skal være 64 tegn i små bogstaver og tal (SHA-256)")
