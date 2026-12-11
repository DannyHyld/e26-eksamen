"""Nøgleords-baselinen: efterligner dagens søgning i SharePoint.

Den leder efter opgavens ord blandt profilens roller, teknologier og brancher, præcis som de
står, uden synonymer og uden at skelne mellem felterne. Derfor finder den ikke en specialist,
der skriver COBOL, når opgaven siger mainframe, og den kan ikke se forskel på en udvikler og en
projektleder, der nævner samme teknologi. Det er netop de svagheder, ML-modellen skal slå (M2).
"""

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.value_objects import MatchScore, OpgaveKravprofil, SkalKravType


class NoegleordsScorer:
    model_version = "noegleord-v1"

    def score(self, kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> MatchScore:
        soegeord = _soegeord(kravprofil)
        profilens_ord = set()
        for erfaring in profil.erfaringer:
            profilens_ord |= {erfaring.rolle.lower(), erfaring.teknologi.lower()}
            profilens_ord.add(erfaring.branche.lower())
        fundne = [ord_ for ord_ in soegeord if ord_.lower() in profilens_ord]
        andel = len(fundne) / len(soegeord) if soegeord else 0
        return MatchScore(
            score=round(100 * andel, 2),
            model_version=self.model_version,
            aarsager=tuple(f"Fandt '{ord_}'" for ord_ in fundne),
        )


def _soegeord(kravprofil: OpgaveKravprofil) -> list[str]:
    # Sprog og sikkerhedsgodkendelse er filtre, som skal-kravene allerede har tjekket.
    # Sorteret, så samme opgave altid giver samme rækkefølge af årsager.
    teknologier = {k.vaerdi for k in kravprofil.skal_krav if k.type is SkalKravType.TEKNOLOGI}
    ord_ = {kravprofil.oensket_rolle, kravprofil.branche} | teknologier | set(kravprofil.boer_krav)
    return sorted(o.strip() for o in ord_ if o.strip())
