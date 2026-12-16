"""Domain service, der rangerer kandidater til en opgave.

Rangeringen hører ikke til ét aggregat, fordi den ser på mange profiler på én gang.
Derfor er den en domain service (Khononov, 2021, kap. 6).
"""

from collections.abc import Iterable, Sequence

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.value_objects import (
    MatchResultat,
    MatchScore,
    OpgaveKravprofil,
    VurderetKandidat,
)
from domain.ports import MatchScorerPort

# Trin 1: ML-modellen går fra alle aktive profiler til et forudvalg, som trin 2 vælger fra.
FORUDVALG = 30
# Kolonnen model_version i shortlist_kandidater er 80 tegn, så et fuldt modelnavn er plads.
_MAKS_VERSION = 80
_MAKS_BEGRUNDELSE = 200
_MAKS_SPOERGSMAAL = 150
# Spørgsmålet gemmes som en årsag, så det følger shortlisten uden en ny kolonne. Præfikset
# skiller det fra begrundelserne, når searcheren læser dem.
SPOERGSMAAL_PRAEFIKS = "Spørg: "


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

    @staticmethod
    def anvend_vurdering(
        forudvalg: Sequence[MatchResultat],
        vurderede: Sequence[VurderetKandidat],
        antal: int,
        vurderingens_version: str,
    ) -> list[MatchResultat]:
        """Trin 2 må kun vælge blandt ML-modellens forudvalg, hver kandidat én gang og højst
        `antal`. Et ID, der ikke er i forudvalget, ignoreres, så et svar, der er manipuleret
        gennem teksten i et CV, aldrig kan tilføje en kandidat. ML-scoren bevares, og en score
        fra trin 2 (V3) gemmes ved siden af. Begrundelsen står først blandt årsagerne,
        spørgsmålet som nummer to og en eventuel bemærkning om pointlighed som nummer tre."""
        efter_id = {r.profil.konsulent_id: r for r in forudvalg}
        valgte: list[MatchResultat] = []
        for vurderet in vurderede:
            resultat = efter_id.pop(vurderet.konsulent_id, None)
            if resultat is None:
                continue
            ml = resultat.match_score
            begrundelse = vurderet.begrundelse.strip()[:_MAKS_BEGRUNDELSE]
            spoergsmaal = vurderet.spoergsmaal.strip()[:_MAKS_SPOERGSMAAL]
            bemaerkning = vurderet.bemaerkning.strip()[:_MAKS_BEGRUNDELSE]
            aarsager = (
                ((begrundelse,) if begrundelse else ())
                + ((SPOERGSMAAL_PRAEFIKS + spoergsmaal,) if spoergsmaal else ())
                + ((bemaerkning,) if bemaerkning else ())
                + ml.aarsager
            )
            version = f"{ml.model_version}+{vurderingens_version}"[:_MAKS_VERSION]
            valgte.append(
                MatchResultat(
                    profil=resultat.profil,
                    match_score=MatchScore(ml.score, version, aarsager, vurderet.score),
                )
            )
            if len(valgte) == antal:
                break
        return valgte
