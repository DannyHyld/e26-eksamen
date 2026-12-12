"""Ports: de interfaces, domænet har brug for udefra.

Domænet bestemmer, hvordan interfacet ser ud, og infrastructure/ implementerer det med MySQL
og ML-modellen. Så kan domænet testes uden database, og modellen kan skiftes uden at røre
reglerne (ports and adapters, rapportens afsnit 4.2). Protocol betyder, at en klasse passer,
hvis den har metoderne. Den behøver ikke arve herfra.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.opgave import Opgave
from domain.match.shortlist import Shortlist
from domain.match.value_objects import (
    MatchResultat,
    MatchScore,
    OpgaveKravprofil,
    VurderetKandidat,
)


class KonsulentProfilRepository(Protocol):
    def hent(self, konsulent_id: UUID) -> KonsulentProfil | None: ...

    def hent_aktive(self) -> list[KonsulentProfil]: ...

    def aktive_ids(self, konsulent_ids: set[UUID]) -> set[UUID]:
        """Hvilke af de givne konsulenter er aktive lige nu. Bruges ved godkendelse (I5)."""
        ...

    def gem(self, profil: KonsulentProfil) -> None:
        """Gemmer profil og hændelser i én transaktion.

        Kaster KonfliktVedOpdatering, hvis version er ændret, siden profilen blev hentet.
        """
        ...


class AktiveProfilerPort(Protocol):
    """KandidatMatchs eneste adgang til konsulenterne.

    KandidatMatch ser kun aktive profiler og kun det anonymiserede udsnit (I1), og kender
    ikke KonsulentKatalogs tabeller (rapportens afsnit 4.1, løs kobling).
    """

    def aktive_profiler(self) -> list[AnonymiseretProfil]: ...

    def aktive_ids(self, konsulent_ids: set[UUID]) -> set[UUID]: ...


class OpgaveRepository(Protocol):
    def hent(self, opgave_id: UUID) -> Opgave | None: ...

    def gem(self, opgave: Opgave) -> None: ...


class ShortlistRepository(Protocol):
    def hent(self, shortlist_id: UUID) -> Shortlist | None: ...

    def hent_aaben_for_opgave(self, opgave_id: UUID) -> Shortlist | None:
        """Den åbne shortlist til opgaven, hvis der er en. Gør matchkaldet idempotent."""
        ...

    def hent_aabne_med_kandidat(self, konsulent_id: UUID) -> list[Shortlist]:
        """Bruges af hændelseslæseren til at finde de shortlister, en profil står på."""
        ...

    def gem(self, shortlist: Shortlist) -> None:
        """Gemmer shortlist, kandidater og hændelser i én transaktion.

        Kaster KonfliktVedOpdatering, hvis version er ændret, siden shortlisten blev hentet.
        """
        ...


class MatchScorerPort(Protocol):
    # Gemmes på hver score og i MatchRangeringUdfoert, så et forslag kan spores til modellen.
    model_version: str

    def score(self, kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> MatchScore: ...


class VurderingFejl(Exception):
    """Trin 2 kunne ikke bruges, fordi LLM'en ikke svarede, eller svaret ikke kunne læses."""


class KandidatVurderingPort(Protocol):
    """Trin 2: læser de rensede CV'er for ML-modellens forudvalg og vælger de bedste.

    Kaster VurderingFejl, hvis vurderingen ikke kan bruges. Så bruges ML-rækkefølgen.
    """

    model_version: str

    def vurder(
        self, kravprofil: OpgaveKravprofil, kandidater: Sequence[MatchResultat], antal: int
    ) -> list[VurderetKandidat]: ...
