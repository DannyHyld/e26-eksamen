"""Value objects i KandidatMatch.

AnonymiseretProfil kommer fra KonsulentKatalog. Det er det aftalte format mellem de to contexts,
så KandidatMatch aldrig ser hele konsulentprofilen (rapportens afsnit 3.4).
"""

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from domain.katalog.value_objects import AnonymiseretProfil


class ShortlistStatus(Enum):
    AABEN = "aaben"
    GODKENDT = "godkendt"


class KandidatBeslutning(Enum):
    FORESLAAET = "foreslaaet"
    AFVIST = "afvist"
    GODKENDT = "godkendt"


class SkalKravType(Enum):
    TEKNOLOGI = "teknologi"
    SPROG = "sprog"
    SIKKERHEDSGODKENDELSE = "sikkerhedsgodkendelse"


@dataclass(frozen=True)
class SkalKrav:
    """Et ufravigeligt krav fra kunden. Mangler kandidaten det, kan kandidaten ikke komme på (I4).

    Skal-krav matches på præcis værdi uden synonymer. Synonymer som COBOL og mainframe hører til
    rangeringen, fordi et ufravigeligt krav ikke må opfyldes af et gæt.
    """

    type: SkalKravType
    vaerdi: str = ""

    def __post_init__(self) -> None:
        if self.type is not SkalKravType.SIKKERHEDSGODKENDELSE and not self.vaerdi.strip():
            raise ValueError("Et krav om teknologi eller sprog skal have en værdi")

    def opfyldes_af(self, profil: AnonymiseretProfil) -> bool:
        if self.type is SkalKravType.SIKKERHEDSGODKENDELSE:
            return profil.sikkerhedsgodkendt
        oensket = self.vaerdi.strip().lower()
        if self.type is SkalKravType.SPROG:
            return oensket in {sprog.lower() for sprog in profil.sprog}
        return oensket in {erfaring.teknologi.lower() for erfaring in profil.erfaringer}


@dataclass(frozen=True)
class OpgaveKravprofil:
    """Kundens krav til en opgave. Ændres kravene, oprettes en ny opgave (rapportens afsnit 4.3)."""

    oensket_rolle: str
    branche: str
    skal_krav: frozenset[SkalKrav] = frozenset()
    boer_krav: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.oensket_rolle.strip():
            raise ValueError("En opgave skal have en ønsket rolle")

    def opfyldes_af(self, profil: AnonymiseretProfil) -> bool:
        return all(krav.opfyldes_af(profil) for krav in self.skal_krav)


@dataclass(frozen=True)
class MatchScore:
    """Modellens vurdering fra 0 til 100.

    Modelversionen gemmes med, så en score altid kan spores tilbage til den model, der gav den.
    """

    score: float
    model_version: str
    aarsager: tuple[str, ...] = ()
    # Trin 2's egen score, når trin 2 giver en (V3). Den holdes adskilt fra ML-scoren, så
    # searcheren kan se begge og ved, hvilken metode der satte rækkefølgen.
    trin2_score: float | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.score <= 100:
            raise ValueError("MatchScore skal ligge mellem 0 og 100")
        if self.trin2_score is not None and not 0 <= self.trin2_score <= 100:
            raise ValueError("Trin 2's score skal ligge mellem 0 og 100")
        if not self.model_version.strip():
            raise ValueError("MatchScore skal have en modelversion")


@dataclass(frozen=True)
class MatchResultat:
    """Det, MatchRankerService returnerer: profilen og dens score.

    Servicen returnerer et value object og ikke en ShortlistKandidat, så kun Shortlist selv
    kan oprette kandidater og dermed altid tjekke I3 og I4 (rapportens afsnit 4.3).
    """

    profil: AnonymiseretProfil
    match_score: MatchScore


@dataclass(frozen=True)
class VurderetKandidat:
    """Trin 2's valg: en kandidat fra ML-modellens forudvalg, en kort begrundelse og et
    spørgsmål til kandidatens svageste punkt, som searcheren kan stille ved første opkald."""

    konsulent_id: UUID
    begrundelse: str
    spoergsmaal: str = ""
    # V3 giver en score fra 0 til 100 og kan markere pointlighed omkring femtepladsen.
    score: float | None = None
    bemaerkning: str = ""
