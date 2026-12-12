"""Trækker erfaringer ud af fri CV-tekst med regler og synonymlister.

Udtrækket skal kun være groft nok til skal-krav og ML-shortlisten. Nuancerne læser LLM-trinnet
i selve CV-teksten. Reglerne er bevidst enkle, så de kan forklares og testes:

1. Teksten deles i afsnit (adskilt af tomme linjer) og afsnittene i sætninger.
2. Hver teknologi, der nævnes i en sætning, bliver til en erfaring.
3. Rollen og branchen tages fra sætningen, ellers fra afsnittet, ellers fra hele CV'et.
4. Arbejdsformen læses af verberne i sætningen, ellers i afsnittet, ellers af rollen.
5. Årene tages fra det nærmeste årstal i sætningen, ellers fra afsnittets periode.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from domain.katalog.value_objects import KompetenceErfaring

_I = re.IGNORECASE

# Ingen \b foran rollerne, så sammensatte titler som "it-arkitekt" og "systemudvikler" fanges.
# \b efter, så "arkitektur" og "udviklere" ikke tæller som en rolle.
_ROLLER = {
    "data_engineer": r"data[- ]?engineer|dataingeniør",
    "cloud_engineer": r"cloud[- ]?(?:engineer|ingeniør)|platform[- ]?engineer",
    "security_specialist": r"sikkerhedsspecialist|security[- ]specialist|sikkerhedskonsulent",
    "arkitekt": r"arkitekt\b|architect\b",
    "projektleder": r"projektleder\b|programleder\b|project manager",
    "udvikler": r"udvikler\b|programmør\b|developer\b",
}

_ARBEJDSFORMER = {
    "kodede": r"\b(?:udviklede|skrev|programmerede|kodede|vedligeholdt|vedligeholdte|fejlrettede|"
    r"implementerede|byggede|bygget|automatiserede|refaktorerede|scriptede)\b",
    "designede": r"\b(?:designede|designet|tegnede|fastlagde|modellerede|definerede|udformede|"
    r"arkitekt for)\b",
    "ledte": r"\b(?:ledte|ledet|ansvarlig for|ansvaret for|styrede|koordinerede|budgetansvar|"
    r"planlagde|faciliterede|projektstyring)\b",
}

# Rollens typiske arbejdsform, når teksten ikke siger det med et verbum.
STANDARDFORM = {
    "udvikler": "kodede",
    "data_engineer": "kodede",
    "cloud_engineer": "kodede",
    "arkitekt": "designede",
    "security_specialist": "designede",
    "projektleder": "ledte",
}

_BRANCHER = {
    "bank": r"\bbank|\bfinans|pengeinstitut|realkredit|\bforsikring",
    "offentlig": r"\boffentlig|kommune|(?<!be)styrelse|\bregion|ministeri|\bstatslig",
    "energi": r"\benergi|forsyning|vindmølle|\belnet|fjernvarme",
    "detail": r"\bdetail|\bretail|e-handel|webshop|dagligvare",
    "pharma": r"\bpharma|medicinal|lægemiddel|life science|\bfarma",
}

# Den eneste liste over teknologier. Nøglen er domænets navn, og mønstret dækker stavemåderne.
# ACL'en bruger den også til at ensrette navne i strukturerede CV'er.
_TEKNOLOGIER = {
    "COBOL": r"cobol",
    "z/OS": r"z/?os|z os",
    "CICS": r"cics",
    "DB2": r"(?:ibm )?db2",
    "JCL": r"jcl",
    "Java": r"java",
    ".NET": r"\.net|dotnet|c#",
    "Python": r"python",
    "SQL": r"sql",
    "MySQL": r"mysql",
    "Azure": r"(?:microsoft )?azure",
    "AWS": r"aws|amazon web services",
    "Kubernetes": r"kubernetes|k8s",
    "Docker": r"docker",
    "Terraform": r"terraform",
    "Power BI": r"power ?bi",
    "Spark": r"(?:py)?spark",
    "dbt": r"dbt",
    "Flask": r"flask",
    "SAP S/4HANA": r"(?:sap )?s/?4 ?hana",
    "SAP Basis": r"sap basis",
    "ABAP": r"abap",
    "Fiori": r"(?:sap )?fiori",
    "IAM": r"iam|identity and access management",
    "SIEM": r"siem",
    "ISO 27001": r"iso ?27001",
    "NIS2": r"nis ?2",
    "Zero Trust": r"zero[- ]trust",
}

_SPROG = {
    "da": r"\bdansk",
    "en": r"\bengelsk",
    "de": r"\btysk",
    "sv": r"\bsvensk",
    "no": r"\bnorsk",
}
_IKKE_GODKENDT = re.compile(
    r"ikke sikkerhedsgodkendt|ingen sikkerhedsgodkendelse|sikkerhedsgodkendelse:\s*(?:nej|ingen)",
    _I,
)
_GODKENDT = re.compile(r"sikkerhedsgodkend", _I)

_TALORD = {
    "et": 1, "ét": 1, "to": 2, "tre": 3, "fire": 4, "fem": 5, "seks": 6, "syv": 7, "otte": 8,
    "ni": 9, "ti": 10, "elleve": 11, "tolv": 12, "tretten": 13, "fjorten": 14, "femten": 15,
    "seksten": 16, "sytten": 17, "atten": 18, "nitten": 19, "tyve": 20,
}  # fmt: skip
_TAL = r"(\d{1,2}|" + "|".join(sorted(_TALORD, key=len, reverse=True)) + r")"
_AAR_ANTAL = re.compile(r"\b" + _TAL + r"\s+års?\b", _I)
_AAR_PERIODE = re.compile(r"\b((?:19|20)\d{2})\s*(?:til|-|–)\s*((?:19|20)\d{2}|nu|i dag)\b", _I)
_AAR_SIDEN = re.compile(r"\bsiden\s+((?:19|20)\d{2})\b", _I)


def _kompiler(moenstre: dict[str, str], foran: str = "", bagved: str = "") -> dict[str, re.Pattern]:
    return {navn: re.compile(f"{foran}(?:{m}){bagved}", _I) for navn, m in moenstre.items()}


_ROLLE_RE = _kompiler(_ROLLER)
_FORM_RE = _kompiler(_ARBEJDSFORMER)
_BRANCHE_RE = _kompiler(_BRANCHER)
_TEKNOLOGI_RE = _kompiler(_TEKNOLOGIER, foran=r"(?<![\w/.])", bagved=r"(?![\w])")
_SPROG_RE = _kompiler(_SPROG)


@dataclass(frozen=True)
class UdtrukketCV:
    erfaringer: tuple[KompetenceErfaring, ...]
    sprog: frozenset[str]
    sikkerhedsgodkendt: bool


def udtraek_cv(tekst: str, i_dag: date) -> UdtrukketCV:
    """Kaster ValueError, hvis teksten ikke nævner en eneste kendt teknologi."""
    cv_rolle = _hyppigste(_ROLLE_RE, tekst)
    cv_branche = _hyppigste(_BRANCHE_RE, tekst) or "ukendt"
    rolle_aar: dict[str, int] = {}
    fund: dict[tuple[str, str], dict] = {}

    for afsnit in (a for a in re.split(r"\n\s*\n", tekst) if a.strip()):
        afsnit_rolle = _hyppigste(_ROLLE_RE, afsnit) or cv_rolle
        afsnit_branche = _hyppigste(_BRANCHE_RE, afsnit) or cv_branche
        afsnit_form = _hyppigste(_FORM_RE, afsnit)
        afsnit_aar = _foerste_aar(afsnit, i_dag)
        for saetning in _saetninger(afsnit):
            aar = _aar_i(saetning, i_dag)
            saetning_rolle = _hyppigste(_ROLLE_RE, saetning)
            if saetning_rolle and aar:
                rolle_aar[saetning_rolle] = max(rolle_aar.get(saetning_rolle, 0), aar[0][1])
            rolle = saetning_rolle or afsnit_rolle or "ukendt"
            form = (
                _hyppigste(_FORM_RE, saetning) or afsnit_form or STANDARDFORM.get(rolle, "ukendt")
            )
            branche = _hyppigste(_BRANCHE_RE, saetning) or afsnit_branche
            for teknologi, position in _teknologier_i(saetning):
                noegle = (rolle, teknologi)
                post = fund.setdefault(noegle, {"aar": 0, "form": Counter(), "branche": Counter()})
                post["aar"] = max(post["aar"], _naermeste(aar, position) or afsnit_aar)
                post["form"][form] += 1
                post["branche"][branche] += 1

    if not fund:
        raise ValueError("Fandt ingen kendte teknologier i CV-teksten")

    erfaringer = []
    for (rolle, teknologi), post in fund.items():
        aar_i_rollen = rolle_aar.get(rolle) or max(
            p["aar"] for (r, _), p in fund.items() if r == rolle
        )
        erfaringer.append(
            KompetenceErfaring(
                rolle=rolle,
                # Står der ingen år i teksten, bliver det 0, så et ukendt antal år aldrig
                # opfylder et krav.
                rolle_aar=aar_i_rollen,
                teknologi=teknologi,
                teknologi_aar=post["aar"] or aar_i_rollen,
                branche=post["branche"].most_common(1)[0][0],
                arbejdsform=post["form"].most_common(1)[0][0],
            )
        )
    return UdtrukketCV(
        erfaringer=tuple(erfaringer),
        sprog=frozenset(kode for kode, m in _SPROG_RE.items() if m.search(tekst)),
        sikkerhedsgodkendt=bool(_GODKENDT.search(tekst)) and not _IKKE_GODKENDT.search(tekst),
    )


def kanonisk_teknologi(navn: str) -> str | None:
    """Domænets navn for en teknologi, fx "k8s" til "Kubernetes". None, hvis den er ukendt."""
    for kanonisk, moenster in _TEKNOLOGI_RE.items():
        if moenster.fullmatch(navn):
            return kanonisk
    return None


def naevner_teknologi(tekst: str) -> bool:
    return any(moenster.search(tekst) for moenster in _TEKNOLOGI_RE.values())


def _hyppigste(moenstre: dict[str, re.Pattern], tekst: str) -> str | None:
    """Det begreb, der nævnes flest gange. Ved lighed vinder det, der står først i teksten."""
    taelling = {}
    for navn, moenster in moenstre.items():
        fundne = list(moenster.finditer(tekst))
        if fundne:
            taelling[navn] = (len(fundne), -fundne[0].start())
    return max(taelling, key=taelling.get) if taelling else None


def _saetninger(afsnit: str) -> list[str]:
    saetninger = []
    for linje in afsnit.splitlines():
        saetninger.extend(s for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÆØÅ])", linje) if s.strip())
    return saetninger


def _teknologier_i(saetning: str) -> list[tuple[str, int]]:
    fundne = []
    for navn, moenster in _TEKNOLOGI_RE.items():
        match = moenster.search(saetning)
        if match:
            fundne.append((navn, match.start()))
    return fundne


def _aar_i(tekst: str, i_dag: date) -> list[tuple[int, int]]:
    """Alle angivelser af år som (position, antal år), i den rækkefølge de står."""
    fundne = []
    for match in _AAR_ANTAL.finditer(tekst):
        tal = match.group(1).lower()
        fundne.append((match.start(), int(tal) if tal.isdigit() else _TALORD[tal]))
    for match in _AAR_PERIODE.finditer(tekst):
        slut = match.group(2).lower()
        slut_aar = i_dag.year if not slut.isdigit() else int(slut)
        fundne.append((match.start(), max(slut_aar - int(match.group(1)), 0)))
    for match in _AAR_SIDEN.finditer(tekst):
        fundne.append((match.start(), max(i_dag.year - int(match.group(1)), 0)))
    return sorted(fundne)


def _foerste_aar(tekst: str, i_dag: date) -> int:
    fundne = _aar_i(tekst, i_dag)
    return fundne[0][1] if fundne else 0


def _naermeste(aar: list[tuple[int, int]], position: int) -> int:
    if not aar:
        return 0
    return min(aar, key=lambda fund: abs(fund[0] - position))[1]
