"""ML-baseret match-scorer: logistisk regression uden tunge runtime-pakker.

Modellen trænes offline i ml/ med scikit-learn og gemmes som rene tal i model_artifact.json.
Her beregnes sandsynligheden med ren Python-stdlib, så Docker-imaget undgår scikit-learn,
joblib og pickle-deserialisering (Bandit B301), mens domænet kun ser MatchScorerPort.
"""

import json
import math
from pathlib import Path

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.value_objects import MatchScore, OpgaveKravprofil
from infrastructure.ml.features import FEATURE_NAVN, ParAnalyse, analyser_par, forklar_match

_STANDARD_ARTEFAKT = Path(__file__).resolve().parent / "model_artifact.json"


class MLMatchScorer:
    """Implementerer MatchScorerPort med vægte fra en trænet logistisk regression."""

    def __init__(self, artefakt_sti: Path | None = None) -> None:
        sti = _STANDARD_ARTEFAKT if artefakt_sti is None else Path(artefakt_sti)
        try:
            tekst = sti.read_text(encoding="utf-8")
        except OSError as fejl:
            # En tydelig besked i opstartsloggen frem for en rå traceback fra filsystemet.
            raise ValueError(f"Modelartefaktet kunne ikke læses: {sti.name}") from fejl
        data = json.loads(tekst)
        if not isinstance(data, dict):
            raise ValueError("Modelartefakt skal være et JSON-objekt")

        model_version = data.get("model_version")
        if not isinstance(model_version, str) or not model_version.strip():
            raise ValueError("model_version skal være en ikke-tom tekst")

        forventede_navne = list(FEATURE_NAVN)
        # Fejler tidligt ved opstart, hvis artefaktet er trænet på andre features end koden.
        if data.get("feature_names") != forventede_navne:
            raise ValueError("feature_names i modelartefakt matcher ikke FEATURE_NAVN")

        antal = len(forventede_navne)
        self._mean = _laes_vektor(data, "scaler_mean", antal)
        self._scale = _laes_vektor(data, "scaler_scale", antal)
        if any(vaerdi <= 0.0 for vaerdi in self._scale):
            raise ValueError("scaler_scale må kun indeholde positive tal over 0")
        self._coefficients = _laes_vektor(data, "coefficients", antal)
        self._intercept = _laes_tal(data.get("intercept"), "intercept")
        self.model_version: str = model_version.strip()

    def sandsynlighed(self, kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> float:
        """Returnerer rå sandsynlighed i [0, 1] uden afrunding til to decimaler."""
        _, _, prob = self._beregn(kravprofil, profil)
        return prob

    def score(self, kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> MatchScore:
        analyse, bidrag, prob = self._beregn(kravprofil, profil)
        score = round(100.0 * prob, 2)
        aarsager = tuple(
            forklar_match(kravprofil, profil, analyse.features, bidrag, analyse=analyse)
        )
        return MatchScore(score=score, model_version=self.model_version, aarsager=aarsager)

    def _beregn(
        self, kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil
    ) -> tuple[ParAnalyse, dict[str, float], float]:
        analyse = analyser_par(kravprofil, profil)
        bidrag: dict[str, float] = {}
        for navn, mean, scale, coef in zip(
            FEATURE_NAVN, self._mean, self._scale, self._coefficients, strict=True
        ):
            z = (analyse.features[navn] - mean) / scale
            bidrag[navn] = coef * z

        logit = self._intercept + sum(bidrag.values())
        # Afgrænser logit, så math.exp aldrig giver OverflowError ved ekstreme feature-værdier.
        prob = 1.0 / (1.0 + math.exp(-max(-500.0, min(500.0, logit))))
        return analyse, bidrag, prob


def _laes_vektor(data: dict, felt: str, forventet_laengde: int) -> tuple[float, ...]:
    raekke = data.get(felt)
    if not isinstance(raekke, list) or len(raekke) != forventet_laengde:
        raise ValueError(f"{felt} skal være en liste med {forventet_laengde} tal")
    return tuple(_laes_tal(vaerdi, felt) for vaerdi in raekke)


def _laes_tal(vaerdi: object, felt: str) -> float:
    # bool arver fra int i Python, så den afvises for sig for at fange korrupte artefakter.
    if isinstance(vaerdi, bool) or not isinstance(vaerdi, int | float):
        raise ValueError(f"{felt} må kun indeholde tal")
    tal = float(vaerdi)
    if not math.isfinite(tal):
        raise ValueError(f"{felt} må kun indeholde endelige tal")
    return tal
