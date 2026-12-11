"""Feature-udtrækning og forklaring til ML-rangering af konsulenter.

Modulet bruger udelukkende Python-standardbiblioteket og domænets value objects,
så både træningsscriptet og produktions-scoreren i Docker deler præcis samme
feature-definition uden train/serving-skew og uden tunge afhængigheder.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.value_objects import OpgaveKravprofil, SkalKravType

FEATURE_NAVN: tuple[str, ...] = (
    "rolle_match",
    "arbejdsform_match",
    "teknologi_overlap",
    "synonym_familie_overlap",
    "haandvaerk_aar_kerneteknologi",
    "rolle_erfaring_aar",
    "branche_match_samme_raekke",
    "antal_matchede_teknologier",
)

SYNONYM_FAMILIER: dict[str, frozenset[str]] = {
    "mainframe": frozenset(
        {"mainframe", "cobol", "z/os", "zos", "cics", "db2", "jcl", "stormaskine"}
    ),
    "cloud": frozenset(
        {"cloud", "azure", "aws", "kubernetes", "k8s", "terraform", "docker", "devops"}
    ),
    "data": frozenset({"data", "python", "sql", "power bi", "powerbi", "spark", "dbt", "bi"}),
    "sap": frozenset(
        {"sap", "sap s/4hana", "s/4hana", "s4hana", "abap", "fiori", "sap basis", "erp"}
    ),
    "backend": frozenset(
        {"backend", "java", ".net", "dotnet", "c#", "python", "flask", "mysql", "api"}
    ),
    "security": frozenset(
        {
            "security",
            "sikkerhed",
            "iam",
            "siem",
            "nis2",
            "zero trust",
            "zerotrust",
            "iso 27001",
            "iso27001",
        }
    ),
}

ROLLE_TIL_ARBEJDSFORM: dict[str, str] = {
    "udvikler": "kodede",
    "projektleder": "ledte",
    "arkitekt": "designede",
    "cloud_engineer": "kodede",
    "data_engineer": "kodede",
    "security_specialist": "designede",
}


@dataclass(frozen=True)
class ParAnalyse:
    """Samlet resultat af feature-udtrækning og forklaringssignaler for ét opgave-profil-par."""

    features: dict[str, float]
    har_teknologikrav: bool
    oensket_arbejdsform: str | None
    matchede_tech_vis: tuple[str, ...]
    familie_tech_vis: tuple[str, ...]
    matchede_familier: tuple[str, ...]
    maks_tech_aar: int
    maks_rolle_aar: int


def _normaliser(tekst: str) -> str:
    return tekst.strip().lower()


def _normaliser_rolle(rolle: str) -> str:
    return _normaliser(rolle).replace(" ", "_").replace("-", "_")


def _oensket_arbejdsform(oensket_rolle: str) -> str | None:
    return ROLLE_TIL_ARBEJDSFORM.get(_normaliser_rolle(oensket_rolle))


def _familier_for_teknologi(teknologi: str) -> set[str]:
    norm = _normaliser(teknologi)
    if not norm:
        return set()
    return {familie for familie, medlemmer in SYNONYM_FAMILIER.items() if norm in medlemmer}


def _opgave_teknologier(kravprofil: OpgaveKravprofil) -> set[str]:
    skal_tech = {
        _normaliser(krav.vaerdi)
        for krav in kravprofil.skal_krav
        if krav.type is SkalKravType.TEKNOLOGI and krav.vaerdi.strip()
    }
    boer_tech = {_normaliser(krav) for krav in kravprofil.boer_krav if krav.strip()}
    return skal_tech | boer_tech


def analyser_par(kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> ParAnalyse:
    """Udtrækker både numeriske features og konkrete detaljer til forklaringer i ét gennemløb."""
    oensket_rolle = _normaliser_rolle(kravprofil.oensket_rolle)
    oensket_branche = _normaliser(kravprofil.branche)
    oensket_arbejdsform = _oensket_arbejdsform(kravprofil.oensket_rolle)
    maal_teknologier = _opgave_teknologier(kravprofil)

    maal_familier: set[str] = set()
    for tech in maal_teknologier:
        maal_familier |= _familier_for_teknologi(tech)

    if oensket_arbejdsform is not None:
        arbejdsform_raekker = [
            e for e in profil.erfaringer if _normaliser(e.arbejdsform) == oensket_arbejdsform
        ]
    else:
        arbejdsform_raekker = [
            e for e in profil.erfaringer if _normaliser_rolle(e.rolle) == oensket_rolle
        ]

    direkte_raekker = [
        e for e in arbejdsform_raekker if _normaliser(e.teknologi) in maal_teknologier
    ]
    familie_raekker = [
        e
        for e in arbejdsform_raekker
        if bool(_familier_for_teknologi(e.teknologi) & maal_familier)
    ]

    if not maal_teknologier:
        kerne_raekker = arbejdsform_raekker
    elif direkte_raekker:
        kerne_raekker = direkte_raekker
    else:
        kerne_raekker = familie_raekker

    rolle_kerne_raekker = [
        e for e in kerne_raekker if _normaliser_rolle(e.rolle) == oensket_rolle
    ]

    matchede_tech_opslag: dict[str, str] = {}
    for e in direkte_raekker:
        norm = _normaliser(e.teknologi)
        matchede_tech_opslag.setdefault(norm, e.teknologi.strip())

    familie_tech_opslag: dict[str, str] = {}
    profil_familier: set[str] = set()
    for e in familie_raekker:
        profil_familier |= _familier_for_teknologi(e.teknologi)
        norm = _normaliser(e.teknologi)
        familie_tech_opslag.setdefault(norm, e.teknologi.strip())

    matchede_familier = tuple(sorted(maal_familier & profil_familier))

    teknologi_overlap = (
        len(matchede_tech_opslag) / len(maal_teknologier) if maal_teknologier else 0.0
    )
    synonym_familie_overlap = (
        len(matchede_familier) / len(maal_familier) if maal_familier else 0.0
    )

    maks_tech_aar = max((e.teknologi_aar for e in kerne_raekker), default=0)
    maks_rolle_aar = max((e.rolle_aar for e in rolle_kerne_raekker), default=0)
    branche_match = bool(
        oensket_branche and any(_normaliser(e.branche) == oensket_branche for e in kerne_raekker)
    )

    features: dict[str, float] = {
        "rolle_match": 1.0 if rolle_kerne_raekker else 0.0,
        "arbejdsform_match": 1.0 if kerne_raekker else 0.0,
        "teknologi_overlap": float(teknologi_overlap),
        "synonym_familie_overlap": float(synonym_familie_overlap),
        "haandvaerk_aar_kerneteknologi": float(math.log1p(maks_tech_aar)),
        "rolle_erfaring_aar": float(math.log1p(maks_rolle_aar)),
        "branche_match_samme_raekke": 1.0 if branche_match else 0.0,
        "antal_matchede_teknologier": float(len(matchede_tech_opslag)),
    }

    return ParAnalyse(
        features=features,
        har_teknologikrav=bool(maal_teknologier),
        oensket_arbejdsform=oensket_arbejdsform,
        matchede_tech_vis=tuple(sorted(matchede_tech_opslag.values())),
        familie_tech_vis=tuple(sorted(familie_tech_opslag.values())),
        matchede_familier=matchede_familier,
        maks_tech_aar=maks_tech_aar,
        maks_rolle_aar=maks_rolle_aar,
    )


def udtraek_features(
    kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil
) -> dict[str, float]:
    """Beregner de 8 navngivne par-features mellem opgave og anonymiseret profil."""
    return analyser_par(kravprofil, profil).features


def feature_vektor(kravprofil: OpgaveKravprofil, profil: AnonymiseretProfil) -> list[float]:
    """Returnerer de 8 features som en liste i den faste rækkefølge FEATURE_NAVN."""
    features = udtraek_features(kravprofil, profil)
    return [features[navn] for navn in FEATURE_NAVN]


def forklar_match(
    kravprofil: OpgaveKravprofil,
    profil: AnonymiseretProfil,
    features: dict[str, float],
    bidrag: dict[str, float],
    analyse: ParAnalyse | None = None,
) -> tuple[str, ...]:
    """Genererer 2 til 4 korte, retvisende danske årsager til MatchScore.aarsager."""
    par = analyser_par(kravprofil, profil) if analyse is None else analyse
    oensket_arbejdsform = par.oensket_arbejdsform
    matchede_tech_vis = par.matchede_tech_vis
    familie_tech_vis = par.familie_tech_vis
    matchede_familier = par.matchede_familier
    maks_tech_aar = par.maks_tech_aar
    maks_rolle_aar = par.maks_rolle_aar

    rolle_vis = kravprofil.oensket_rolle.strip().replace("_", " ")
    branche_vis = kravprofil.branche.strip()

    positive: list[tuple[float, int, str]] = []
    mangler: list[tuple[float, int, str]] = []

    if matchede_tech_vis:
        tech_tekst = ", ".join(matchede_tech_vis[:4])
        label = "Matcher teknologierne" if len(matchede_tech_vis) > 1 else "Matcher teknologien"
        tech_bidrag = max(
            bidrag.get("teknologi_overlap", 0.0),
            bidrag.get("antal_matchede_teknologier", 0.0),
        )
        positive.append((tech_bidrag, 1, f"{label} {tech_tekst}"))
    elif matchede_familier and features.get("synonym_familie_overlap", 0.0) > 0.0:
        fam_tekst = ", ".join(matchede_familier)
        eksempler = ", ".join(familie_tech_vis[:3])
        fam_aarsag = (
            f"Matcher synonymfamilien {fam_tekst} via {eksempler}"
            if eksempler
            else f"Matcher synonymfamilien {fam_tekst}"
        )
        positive.append((bidrag.get("synonym_familie_overlap", 0.0), 2, fam_aarsag))

    rolle_bidrag = bidrag.get("rolle_match", 0.0) + bidrag.get("arbejdsform_match", 0.0)
    if features.get("rolle_match", 0.0) >= 1.0:
        if maks_rolle_aar > 0 and oensket_arbejdsform:
            rolle_aarsag = f"Erfaren {rolle_vis} ({maks_rolle_aar} år, {oensket_arbejdsform})"
        elif oensket_arbejdsform:
            rolle_aarsag = f"Matcher rollen {rolle_vis} ({oensket_arbejdsform})"
        else:
            rolle_aarsag = f"Matcher rollen {rolle_vis}"
        positive.append((rolle_bidrag, 3, rolle_aarsag))
    elif features.get("arbejdsform_match", 0.0) >= 1.0 and oensket_arbejdsform:
        positive.append(
            (
                bidrag.get("arbejdsform_match", 0.0),
                4,
                f"Matcher arbejdsformen ({oensket_arbejdsform}), men i anden rolle",
            )
        )
        mangler.append(
            (
                bidrag.get("rolle_match", 0.0),
                1,
                f"Mangler dokumenteret erfaring som {rolle_vis} inden for opgavens teknologier",
            )
        )
    else:
        if par.har_teknologikrav:
            rolle_mangel = (
                f"Mangler dokumenteret erfaring som {rolle_vis} inden for opgavens teknologier"
            )
        else:
            rolle_mangel = f"Mangler dokumenteret erfaring i rollen {rolle_vis}"
        mangler.append((bidrag.get("rolle_match", 0.0), 1, rolle_mangel))

    if maks_tech_aar > 0 and features.get("haandvaerk_aar_kerneteknologi", 0.0) > 0.0:
        if oensket_arbejdsform == "kodede":
            dybde_aarsag = f"{maks_tech_aar} års praktisk erfaring i kerneteknologi"
        else:
            dybde_aarsag = f"{maks_tech_aar} års erfaring med kerneteknologi"
        positive.append((bidrag.get("haandvaerk_aar_kerneteknologi", 0.0), 5, dybde_aarsag))

    if features.get("branche_match_samme_raekke", 0.0) >= 1.0 and branche_vis:
        positive.append(
            (
                bidrag.get("branche_match_samme_raekke", 0.0),
                6,
                f"Relevant brancheerfaring fra {branche_vis}",
            )
        )
    elif branche_vis:
        mangler.append(
            (
                bidrag.get("branche_match_samme_raekke", 0.0),
                3,
                f"Ingen brancheerfaring fra {branche_vis} på kernekrav",
            )
        )

    if par.har_teknologikrav and not matchede_tech_vis and not matchede_familier:
        mangler.append(
            (
                bidrag.get("teknologi_overlap", 0.0),
                2,
                "Ingen direkte teknologimatch i ønsket arbejdsform",
            )
        )
    if features.get("arbejdsform_match", 0.0) < 1.0 and oensket_arbejdsform:
        if par.har_teknologikrav:
            arb_mangel = (
                f"Mangler erfaring med arbejdsformen {oensket_arbejdsform} på opgavens teknologier"
            )
        else:
            arb_mangel = f"Mangler erfaring med arbejdsformen {oensket_arbejdsform}"
        mangler.append((bidrag.get("arbejdsform_match", 0.0), 4, arb_mangel))

    sorterede_pos = sorted(positive, key=lambda post: (-post[0], post[1]))
    sorterede_mangler = sorted(mangler, key=lambda post: (post[0], post[1]))

    # Reserver op til én plads til den væsentligste mangel, så forklaringen altid er balanceret.
    maks_pos = 3 if sorterede_mangler else 4
    valgte: list[str] = []
    for _, _, tekst in sorterede_pos:
        if tekst not in valgte:
            valgte.append(tekst)
        if len(valgte) >= maks_pos:
            break

    for _, _, tekst in sorterede_mangler:
        if tekst not in valgte:
            valgte.append(tekst)
        if len(valgte) >= 4 or (sorterede_pos and len(valgte) >= len(sorterede_pos) + 1):
            break

    if len(valgte) < 2:
        for _, _, tekst in sorterede_mangler:
            if tekst not in valgte:
                valgte.append(tekst)
            if len(valgte) >= 2:
                break

    if len(valgte) < 2:
        valgte.append("Begrænset overlap med opgavens kravprofil")

    return tuple(valgte[:4])
