"""Anti-Corruption Layer for CV-indtag.

CV'er kommer udefra i en form, domænet ikke styrer. ACL'en læser kun de felter, domænet må
se. Alt andet, også navn, mail, telefon, alder og køn, bliver ignoreret og når aldrig domænet
eller databasen (rapportens afsnit 3.4). Teknologinavne skrives ens, så "cobol", "Cobol"
og "COBOL" bliver det samme fagbegreb.

Et CV kan komme ind på to måder: med færdige erfaringer eller kun som tekst. Kommer det kun som
tekst, trækker ACL'en selv erfaringerne ud. Teksten renses for personoplysninger i begge
tilfælde, før den bruges til noget, også til hashen.
"""

from datetime import UTC, date, datetime

from application.indtag.cv_indtag_service import IndkommendeCV
from domain.katalog.value_objects import KompetenceErfaring
from infrastructure.acl.cv_udtraek import udtraek_cv
from infrastructure.acl.rensning import rens_personoplysninger

# Små bogstaver -> den skrivemåde, domænet bruger. Ukendte navne beholdes som de er.
TEKNOLOGINAVNE = {
    "cobol": "COBOL",
    "z/os": "z/OS",
    "zos": "z/OS",
    "z os": "z/OS",
    "cics": "CICS",
    "db2": "DB2",
    "ibm db2": "DB2",
    "jcl": "JCL",
    "azure": "Azure",
    "microsoft azure": "Azure",
    "aws": "AWS",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "python": "Python",
    "sql": "SQL",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "java": "Java",
    ".net": ".NET",
    "dotnet": ".NET",
    "sap s/4hana": "SAP S/4HANA",
    "s/4hana": "SAP S/4HANA",
    "abap": "ABAP",
}

_ERFARINGSFELTER = ("rolle", "rolle_aar", "teknologi", "teknologi_aar", "branche", "arbejdsform")


def ensret_teknologi(navn: str) -> str:
    renset = " ".join(navn.split())
    return TEKNOLOGINAVNE.get(renset.lower(), renset)


def oversaet_cv(data: dict, i_dag: date | None = None) -> IndkommendeCV:
    """Kaster ValueError ved manglende eller forkerte felter. API'et svarer så 400."""
    cv_tekst = rens_personoplysninger(_tekst(data, "cv_tekst", maks=100_000)).tekst
    kilde_reference = _tekst(data, "kilde_reference", maks=255)
    if "erfaringer" not in data:
        udtraek = udtraek_cv(cv_tekst, i_dag or datetime.now(UTC).date())
        return IndkommendeCV(
            cv_tekst=cv_tekst,
            kilde_reference=kilde_reference,
            erfaringer=udtraek.erfaringer,
            sikkerhedsgodkendt=udtraek.sikkerhedsgodkendt,
            sprog=udtraek.sprog,
        )
    erfaringer = data.get("erfaringer")
    if not isinstance(erfaringer, list) or not erfaringer:
        raise ValueError("erfaringer skal være en liste med mindst én erfaring")
    sprog = data.get("sprog", [])
    if not isinstance(sprog, list) or not all(isinstance(s, str) and s.strip() for s in sprog):
        raise ValueError("sprog skal være en liste af tekster")
    sikkerhedsgodkendt = data.get("sikkerhedsgodkendt", False)
    if not isinstance(sikkerhedsgodkendt, bool):
        raise ValueError("sikkerhedsgodkendt skal være true eller false")
    return IndkommendeCV(
        cv_tekst=cv_tekst,
        kilde_reference=kilde_reference,
        erfaringer=tuple(_erfaring(e) for e in erfaringer),
        sikkerhedsgodkendt=sikkerhedsgodkendt,
        sprog=frozenset(s.strip().lower() for s in sprog),
    )


def _erfaring(data: object) -> KompetenceErfaring:
    if not isinstance(data, dict) or any(f not in data for f in _ERFARINGSFELTER):
        raise ValueError(f"En erfaring skal have felterne {', '.join(_ERFARINGSFELTER)}")
    for felt in ("rolle_aar", "teknologi_aar"):
        # bool er en underklasse af int i Python, så den afvises for sig.
        if not isinstance(data[felt], int) or isinstance(data[felt], bool):
            raise ValueError(f"{felt} skal være et helt tal")
    return KompetenceErfaring(
        rolle=_tekst(data, "rolle", maks=60),
        rolle_aar=data["rolle_aar"],
        teknologi=ensret_teknologi(_tekst(data, "teknologi", maks=80)),
        teknologi_aar=data["teknologi_aar"],
        branche=_tekst(data, "branche", maks=60),
        arbejdsform=_tekst(data, "arbejdsform", maks=30),
    )


def _tekst(data: dict, felt: str, maks: int) -> str:
    vaerdi = data.get(felt)
    if not isinstance(vaerdi, str) or not vaerdi.strip():
        raise ValueError(f"{felt} skal være en tekst, der ikke er tom")
    # Grænserne svarer til kolonnebredderne i schema.sql.
    if len(vaerdi.strip()) > maks:
        raise ValueError(f"{felt} må højst være {maks} tegn")
    return vaerdi.strip()
