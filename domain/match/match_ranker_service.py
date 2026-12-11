"""Domain service, der rangerer kandidater til en opgave.

Rangeringen hører ikke til ét aggregat, fordi den ser på mange profiler på én gang.
Derfor er den en domain service (Khononov, 2021, kap. 6).
"""

from collections.abc import Iterable

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.value_objects import MatchResultat, OpgaveKravprofil
from domain.ports import MatchScorerPort


class MatchRankerService:
    def __init__(self, scorer: MatchScorerPort) -> None:
        # Modellen kommer ind udefra, så testene kan bruge en simpel stub i stedet for ML.
        self._scorer = scorer

    @property
    def model_version(self) -> str:
        return self._scorer.model_version

    def ranger(
        self, kravprofil: OpgaveKravprofil, profiler: Iterable[AnonymiseretProfil]
    ) -> list[MatchResultat]:
        # Skal-kravene tjekkes før modellen, så en kandidat uden et ufravigeligt krav aldrig
        # får en score, uanset hvad modellen mener (I4).
        resultater = [
            MatchResultat(profil=profil, match_score=self._scorer.score(kravprofil, profil))
            for profil in profiler
            if kravprofil.opfyldes_af(profil)
        ]
        # sorted er stabil, så kandidater med samme score beholder rækkefølgen. Det gør
        # resultatet ens fra kørsel til kørsel.
        return sorted(resultater, key=lambda r: r.match_score.score, reverse=True)
