"""Deterministisk generator for syntetiske konsulentprofiler og kundeopgaver.

Scriptet bruger et fast seed (SEED = 42), så datasættet kan genskabes ens på enhver maskine
og i CI. Der indgår ingen rigtige personoplysninger eller fortrolige virksomhedsdata.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

SEED = 42
ANTAL_KONSULENTER = 300
ANTAL_RAW_CVS = 40
REFERENCE_DATO = date(2026, 12, 10)
FACIT_TAERSKEL = 58.0

REPO_ROD = Path(__file__).resolve().parent.parent
STANDARD_UDGANGSMAPPE = REPO_ROD / "data" / "synthetic"

BRANCHER = ("bank", "offentlig", "energi", "pharma", "detail")

TEKNOLOGIFAMILIER: dict[str, tuple[str, ...]] = {
    "mainframe": ("COBOL", "z/OS", "CICS", "DB2", "JCL"),
    "cloud": ("Azure", "AWS", "Kubernetes", "Terraform", "Docker"),
    "data": ("Python", "SQL", "Power BI", "Spark", "dbt"),
    "sap": ("SAP S/4HANA", "ABAP", "Fiori", "SAP Basis"),
    "backend": ("Java", ".NET", "Python", "Flask", "MySQL"),
    "security": ("IAM", "SIEM", "NIS2", "Zero Trust", "ISO 27001"),
}

ROLLE_TIL_ARBEJDSFORM: dict[str, str] = {
    "udvikler": "kodede",
    "projektleder": "ledte",
    "arkitekt": "designede",
    "cloud_engineer": "kodede",
    "data_engineer": "kodede",
    "security_specialist": "designede",
}

# Naturlige danske titler til CV-teksten, så interne enum-navne med underscore ikke lækkes.
ROLLE_TITLER: dict[str, tuple[str, ...]] = {
    "udvikler": (
        "softwareudvikler",
        "systemudvikler",
        "seniorudvikler",
        "udvikler",
        "programmør",
    ),
    "projektleder": (
        "projektleder",
        "it-projektleder",
        "programleder",
        "leveranceleder",
        "teknisk projektleder",
    ),
    "arkitekt": (
        "løsningsarkitekt",
        "it-arkitekt",
        "systemarkitekt",
        "enterprise-arkitekt",
        "arkitekt",
    ),
    "cloud_engineer": (
        "cloud engineer",
        "cloud-ingeniør",
        "platformsingeniør",
        "DevOps-specialist",
        "cloud-specialist",
    ),
    "data_engineer": (
        "data engineer",
        "dataingeniør",
        "BI- og dataspecialist",
        "dataplatform-udvikler",
        "analytics engineer",
    ),
    "security_specialist": (
        "sikkerhedsspecialist",
        "it-sikkerhedskonsulent",
        "cybersecurity-specialist",
        "informationssikkerhedsspecialist",
        "sikkerhedsrådgiver",
    ),
}

BRANCHE_FRASER: dict[str, tuple[str, ...]] = {
    "bank": ("banksektoren", "finanssektoren", "danske banker", "bank og finans"),
    "offentlig": (
        "den offentlige sektor",
        "stat og styrelser",
        "offentlige myndigheder",
        "det offentlige",
    ),
    "energi": ("energisektoren", "energi og forsyning", "energiselskaber", "forsyningsbranchen"),
    "pharma": ("pharmabranchen", "life science og pharma", "medicinalindustrien", "pharma"),
    "detail": ("detailhandlen", "retail og detail", "større detailkæder", "detailbranchen"),
}

FAMILIE_FRASER: dict[str, tuple[str, ...]] = {
    "mainframe_med_ord": (
        "på mainframe-platforme",
        "i forretningskritiske mainframe-miljøer",
        "på store mainframe-løsninger",
        "omkring kernefunktioner på mainframe",
    ),
    "mainframe_uden_ord": (
        "på centrale kernesystemer",
        "i ældre transaktionstunge platforme",
        "på forretningskritiske stormaskinemiljøer",
        "i stabile batch- og betalingssystemer",
        "på virksomhedskritiske kerneplatforme",
    ),
    "cloud": (
        "i cloud- og containerplatforme",
        "på skalerbare cloud-miljøer",
        "med infrastruktur som kode og cloud",
        "på moderne platformsløsninger i skyen",
        "i driftssikre hybrid-cloud-opsætninger",
    ),
    "data": (
        "med fokus på dataplatforme og BI",
        "omkring datavarehuse og analyser",
        "på datapipelines og rapportering",
        "med dataanalyse og ledelsesinformation",
        "i moderne dataplatforme",
    ),
    "sap": (
        "i komplekse SAP- og ERP-løsninger",
        "på forretningskritiske ERP-platforme",
        "med fokus på forsyningskæde og ERP",
        "i større SAP-landskaber",
        "omkring økonomi- og produktionssystemer",
    ),
    "backend": (
        "på API- og backend-løsninger",
        "i forretningskritiske integrationsplatforme",
        "på skalerbare backend-tjenester",
        "med fokus på kerne-API'er og databaser",
        "i moderne web- og servicesystemer",
    ),
    "security": (
        "med fokus på it-sikkerhed og compliance",
        "omkring adgangsstyring og sikkerhed",
        "i regulatoriske sikkerhedsmiljøer",
        "med fokus på overvågning og risikostyring",
        "på tværgående sikkerhedsplatforme",
    ),
}

ARBEJDSFORM_FRASER: dict[str, tuple[str, ...]] = {
    "kodede": (
        "Arbejder primært hands-on med udvikling, test og fejlretning i {tech}.",
        "Har bygget og vedligeholdt produktionskode med {tech}.",
        "Løser tekniske implementeringsopgaver direkte i koden med {tech}.",
        "Har dagligt udviklingsansvar for nye moduler og integrationer i {tech}.",
        "Fokuserer på konkret kodning, automatisering og optimering i {tech}.",
    ),
    "designede": (
        "Har haft ansvar for arkitektur, snitflader og tekniske beslutninger omkring {tech}.",
        "Udarbejder målbilleder, designprincipper og tekniske vejvalg for løsninger i {tech}.",
        "Rådgiver udviklingsteams og forretning om design og struktur med {tech}.",
        "Har stået for teknisk design, kvalitetssikring og roadmaps på {tech}.",
        "Varetager løsningsdesign, risikovurdering og samspil på tværs af {tech}.",
    ),
    "ledte": (
        "Har ledet leverancer, tidsplaner og interessenter i programmer omkring {tech}.",
        "Styrer økonomi, risici og eksterne leverandører i større initiativer med {tech}.",
        "Arbejder som teknisk sparringspartner for styregrupper i projekter om {tech}.",
        "Koordinerer tværfaglige teams og fremdrift i overgange med {tech}.",
        "Har projekt- og programledelsesansvar tæt på tekniske teams inden for {tech}.",
    ),
}

METODE_SMAG: dict[str, tuple[str, ...]] = {
    "udvikler": ("Scrum", "Kanban", "CI/CD", "automatiseret test"),
    "projektleder": ("PRINCE2", "SAFe", "Scrum", "ITIL", "leverandørstyring"),
    "arkitekt": ("TOGAF", "SAFe", "DDD", "integrationsarkitektur"),
    "cloud_engineer": ("DevOps", "ITIL", "GitOps", "infrastruktur som kode"),
    "data_engineer": ("Scrum", "DataOps", "stjerneskemaer", "datakvalitet"),
    "security_specialist": ("risikovurdering", "ITIL", "compliance", "audit"),
}

# Kontrollerede kohorter for de 300 konsulenter (sum = 300), så ingen opgave løber tør.
# Hver række: (antal, familie, rolle, branchemuligheder, fast_sikkerhed_andel, ekstra_cloud)
KONSULENT_KVOTER: tuple[tuple[int, str, str, tuple[str, ...], float, bool], ...] = (
    # Mainframe: 64 profiler fordelt på bank, offentlig og energi/detail
    (15, "mainframe", "udvikler", ("bank",), 0.30, True),
    (15, "mainframe", "udvikler", ("offentlig",), 0.85, False),
    (8, "mainframe", "udvikler", ("energi", "detail"), 0.25, False),
    (14, "mainframe", "arkitekt", ("offentlig", "bank"), 0.85, True),
    (14, "mainframe", "projektleder", ("bank", "offentlig"), 0.85, False),
    # Cloud: 49 profiler
    (20, "cloud", "cloud_engineer", BRANCHER, 0.45, False),
    (17, "cloud", "arkitekt", BRANCHER, 0.40, False),
    (12, "cloud", "projektleder", BRANCHER, 0.35, False),
    # Data: 47 profiler
    (23, "data", "data_engineer", BRANCHER, 0.30, False),
    (12, "data", "arkitekt", BRANCHER, 0.30, False),
    (12, "data", "projektleder", BRANCHER, 0.40, False),
    # SAP: 44 profiler
    (20, "sap", "udvikler", BRANCHER, 0.35, False),
    (12, "sap", "arkitekt", BRANCHER, 0.30, False),
    (12, "sap", "projektleder", BRANCHER, 0.35, False),
    # Backend: 49 profiler
    (19, "backend", "udvikler", BRANCHER, 0.30, False),
    (18, "backend", "arkitekt", BRANCHER, 0.45, False),
    (12, "backend", "projektleder", BRANCHER, 0.35, False),
    # Security: 45 profiler
    (21, "security", "security_specialist", BRANCHER, 0.75, False),
    (12, "security", "arkitekt", BRANCHER, 0.65, False),
    (12, "security", "projektleder", BRANCHER, 0.85, False),
)

# Opgaveskabeloner: 24 til træning og 6 usete kombinationer til test (inkl. Opgave A, B og C).
# Alle boer_krav består udelukkende af teknologier fra TEKNOLOGIFAMILIER, så datakontrakten
# matcher AnonymiseretProfil 100 procent uden train/serving-skew.
OPGAVESKABELONER: list[dict[str, object]] = [
    # --- 24 træningsopgaver ---
    {
        "opgave_kode": "OPG-01",
        "split": "train",
        "titel": "Mainframe løsningsarkitekt til offentlig modernisering",
        "oensket_rolle": "arkitekt",
        "branche": "offentlig",
        "familie": "mainframe",
        "skal_krav": [
            {"type": "sikkerhedsgodkendelse", "vaerdi": ""},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["z/OS", "CICS", "DB2", "COBOL"],
        "soegestreng_sharepoint": "mainframe arkitekt offentlig",
        "opgave_tekst": (
            "Offentlig styrelse søger sikkerhedsgodkendt løsningsarkitekt til at "
            "designe modernisering og snitflader omkring z/OS, CICS og DB2."
        ),
    },
    {
        "opgave_kode": "OPG-02",
        "split": "train",
        "titel": "JCL og z/OS batchudvikler til afregning i energisektoren",
        "oensket_rolle": "udvikler",
        "branche": "energi",
        "familie": "mainframe",
        "skal_krav": [
            {"type": "teknologi", "vaerdi": "JCL"},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["z/OS", "DB2"],
        "soegestreng_sharepoint": "mainframe energi JCL",
        "opgave_tekst": (
            "Energiselskab søger hands-on udvikler til batchkørsler og "
            "afregningsmoduler i JCL, z/OS og DB2."
        ),
    },
    {
        "opgave_kode": "OPG-03",
        "split": "train",
        "titel": ".NET og MySQL-udvikler til offentlig digitalisering",
        "oensket_rolle": "udvikler",
        "branche": "offentlig",
        "familie": "backend",
        "skal_krav": [
            {"type": "teknologi", "vaerdi": ".NET"},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["MySQL", "Java", "Python"],
        "soegestreng_sharepoint": ".NET offentlig MySQL",
        "opgave_tekst": (
            "Offentlig myndighed søger softwareudvikler til "
            "videreudvikling af borgerservices i .NET og MySQL."
        ),
    },
    {
        "opgave_kode": "OPG-04",
        "split": "train",
        "titel": "Mainframe løsningsarkitekt til API-integration i bank",
        "oensket_rolle": "arkitekt",
        "branche": "bank",
        "familie": "mainframe",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["CICS", "DB2", "Azure", "COBOL"],
        "soegestreng_sharepoint": "mainframe arkitekt bank",
        "opgave_tekst": (
            "Bank søger løsningsarkitekt til at designe API-lag foran eksisterende "
            "mainframe-systemer med CICS, DB2 og Azure."
        ),
    },
    {
        "opgave_kode": "OPG-05",
        "split": "train",
        "titel": "Azure cloud engineer til infrastruktur som kode i energi",
        "oensket_rolle": "cloud_engineer",
        "branche": "energi",
        "familie": "cloud",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Azure"}],
        "boer_krav": ["Terraform", "Kubernetes", "Docker"],
        "soegestreng_sharepoint": "Azure energi Terraform",
        "opgave_tekst": (
            "Energiselskab søger cloud engineer til opbygning af landing zones i Azure "
            "med Terraform, Kubernetes og Docker."
        ),
    },
    {
        "opgave_kode": "OPG-06",
        "split": "train",
        "titel": "AWS og Kubernetes-specialist til offentlig platform",
        "oensket_rolle": "cloud_engineer",
        "branche": "offentlig",
        "familie": "cloud",
        "skal_krav": [
            {"type": "teknologi", "vaerdi": "Kubernetes"},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["AWS", "Terraform", "Docker"],
        "soegestreng_sharepoint": "Kubernetes offentlig AWS",
        "opgave_tekst": (
            "Offentlig digitaliseringsenhed søger cloud engineer med stærk erfaring i "
            "Kubernetes, AWS og container-automatisering."
        ),
    },
    {
        "opgave_kode": "OPG-07",
        "split": "train",
        "titel": "Multi-cloud arkitekt til AWS og Kubernetes i bank",
        "oensket_rolle": "arkitekt",
        "branche": "bank",
        "familie": "cloud",
        "skal_krav": [{"type": "teknologi", "vaerdi": "AWS"}],
        "boer_krav": ["Kubernetes", "Terraform", "Docker"],
        "soegestreng_sharepoint": "AWS arkitekt bank",
        "opgave_tekst": (
            "Dansk bank søger cloud-arkitekt til design af skalerbar platform på "
            "AWS og Kubernetes med høje krav til oppetid."
        ),
    },
    {
        "opgave_kode": "OPG-08",
        "split": "train",
        "titel": "IT-projektleder til cloud-migrering i detailhandel",
        "oensket_rolle": "projektleder",
        "branche": "detail",
        "familie": "cloud",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["Azure", "AWS", "Docker", "Kubernetes"],
        "soegestreng_sharepoint": "cloud projektleder detail",
        "opgave_tekst": (
            "Detailkoncern søger projektleder til flytning af e-handelsplatforme "
            "til Azure og Kubernetes med fokus på tidsplan og leverandørstyring."
        ),
    },
    {
        "opgave_kode": "OPG-09",
        "split": "train",
        "titel": "Data engineer til Spark og dbt-dataplatform i bank",
        "oensket_rolle": "data_engineer",
        "branche": "bank",
        "familie": "data",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Spark"}],
        "boer_krav": ["Python", "SQL", "dbt"],
        "soegestreng_sharepoint": "Spark Python bank",
        "opgave_tekst": (
            "Finanshus søger data engineer til automatiserede pipelines i Spark, "
            "Python, SQL og dbt til risikorapportering."
        ),
    },
    {
        "opgave_kode": "OPG-10",
        "split": "train",
        "titel": "Power BI og SQL-specialist til energianalyse",
        "oensket_rolle": "data_engineer",
        "branche": "energi",
        "familie": "data",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Power BI"}],
        "boer_krav": ["SQL", "dbt"],
        "soegestreng_sharepoint": "Power BI energi SQL",
        "opgave_tekst": (
            "Energiselskab søger specialist i Power BI, SQL og dbt til "
            "stjerneskemaer og forbrugsrapportering."
        ),
    },
    {
        "opgave_kode": "OPG-11",
        "split": "train",
        "titel": "Data-arkitekt til pharma datawarehouse",
        "oensket_rolle": "arkitekt",
        "branche": "pharma",
        "familie": "data",
        "skal_krav": [{"type": "sprog", "vaerdi": "en"}],
        "boer_krav": ["SQL", "Spark", "dbt", "Python"],
        "soegestreng_sharepoint": "arkitekt pharma SQL",
        "opgave_tekst": (
            "International pharmavirksomhed søger data-arkitekt til design af "
            "skalerbart datagrundlag i Spark, SQL og dbt."
        ),
    },
    {
        "opgave_kode": "OPG-12",
        "split": "train",
        "titel": "Projektleder til BI- og dataplatform i offentlig sektor",
        "oensket_rolle": "projektleder",
        "branche": "offentlig",
        "familie": "data",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["Power BI", "SQL", "Python", "dbt"],
        "soegestreng_sharepoint": "projektleder offentlig SQL",
        "opgave_tekst": (
            "Offentlig myndighed søger projektleder til udrulning af fælles "
            "ledelsesinformation i Power BI og SQL."
        ),
    },
    {
        "opgave_kode": "OPG-13",
        "split": "train",
        "titel": "SAP S/4HANA og ABAP-udvikler til pharma-produktion",
        "oensket_rolle": "udvikler",
        "branche": "pharma",
        "familie": "sap",
        "skal_krav": [{"type": "teknologi", "vaerdi": "ABAP"}],
        "boer_krav": ["SAP S/4HANA", "Fiori", "SAP Basis"],
        "soegestreng_sharepoint": "SAP ABAP pharma",
        "opgave_tekst": (
            "Pharmavirksomhed søger erfaren ABAP-udvikler til tilpasninger og "
            "integrationer i SAP S/4HANA og Fiori."
        ),
    },
    {
        "opgave_kode": "OPG-14",
        "split": "train",
        "titel": "SAP S/4HANA projektleder til detailkoncern",
        "oensket_rolle": "projektleder",
        "branche": "detail",
        "familie": "sap",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["SAP S/4HANA", "Fiori", "SAP Basis", "ABAP"],
        "soegestreng_sharepoint": "SAP projektleder detail",
        "opgave_tekst": (
            "Detailkæde søger projektleder til opgradering af ERP til SAP S/4HANA "
            "med styring af forretning og eksterne leverandører."
        ),
    },
    {
        "opgave_kode": "OPG-15",
        "split": "train",
        "titel": "SAP-arkitekt til energiforsyning",
        "oensket_rolle": "arkitekt",
        "branche": "energi",
        "familie": "sap",
        "skal_krav": [{"type": "teknologi", "vaerdi": "SAP S/4HANA"}],
        "boer_krav": ["SAP Basis", "Fiori", "ABAP"],
        "soegestreng_sharepoint": "SAP arkitekt energi",
        "opgave_tekst": (
            "Energiselskab søger SAP-arkitekt til integration mellem SAP S/4HANA, "
            "afregningssystemer og eksterne datakilder."
        ),
    },
    {
        "opgave_kode": "OPG-16",
        "split": "train",
        "titel": "SAP Basis-udvikler til offentlig økonomistyring",
        "oensket_rolle": "udvikler",
        "branche": "offentlig",
        "familie": "sap",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["SAP Basis", "SAP S/4HANA", "ABAP"],
        "soegestreng_sharepoint": "SAP offentlig ABAP",
        "opgave_tekst": (
            "Styrelse søger SAP-specialist til opgradering og teknisk fejlretning "
            "i SAP Basis, ABAP og SAP S/4HANA."
        ),
    },
    {
        "opgave_kode": "OPG-17",
        "split": "train",
        "titel": "Python og Flask backend-udvikler til API-platform",
        "oensket_rolle": "udvikler",
        "branche": "detail",
        "familie": "backend",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Python"}],
        "boer_krav": ["Flask", "MySQL", "Java"],
        "soegestreng_sharepoint": "Python Flask detail",
        "opgave_tekst": (
            "Detailvirksomhed søger backend-udvikler til REST API i Python, Flask "
            "og MySQL med automatiserede tests."
        ),
    },
    {
        "opgave_kode": "OPG-18",
        "split": "train",
        "titel": "Java backend-udvikler til bankintegration",
        "oensket_rolle": "udvikler",
        "branche": "bank",
        "familie": "backend",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Java"}],
        "boer_krav": ["MySQL", "Flask", ".NET"],
        "soegestreng_sharepoint": "Java bank MySQL",
        "opgave_tekst": (
            "Dansk bank søger erfaren Java-udvikler til højtydende API-services "
            "og databasedesign mod MySQL."
        ),
    },
    {
        "opgave_kode": "OPG-19",
        "split": "train",
        "titel": ".NET-arkitekt til offentlig sagsbehandling",
        "oensket_rolle": "arkitekt",
        "branche": "offentlig",
        "familie": "backend",
        "skal_krav": [
            {"type": "teknologi", "vaerdi": ".NET"},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["MySQL", "Java", "Python"],
        "soegestreng_sharepoint": ".NET arkitekt offentlig",
        "opgave_tekst": (
            "Offentlig myndighed søger softwarearkitekt til modernisering af "
            "sagsbehandlingssystem på .NET og MySQL."
        ),
    },
    {
        "opgave_kode": "OPG-20",
        "split": "train",
        "titel": "Backend projektleder til API-modernisering i energi",
        "oensket_rolle": "projektleder",
        "branche": "energi",
        "familie": "backend",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["Python", "Java", ".NET", "MySQL"],
        "soegestreng_sharepoint": "projektleder energi Java",
        "opgave_tekst": (
            "Energiselskab søger teknisk projektleder til koordinering af "
            "tre backend-teams på en ny API-platform i Java og Python."
        ),
    },
    {
        "opgave_kode": "OPG-21",
        "split": "train",
        "titel": "IT-sikkerhedsspecialist til Zero Trust i bank",
        "oensket_rolle": "security_specialist",
        "branche": "bank",
        "familie": "security",
        "skal_krav": [{"type": "teknologi", "vaerdi": "IAM"}],
        "boer_krav": ["Zero Trust", "SIEM", "ISO 27001"],
        "soegestreng_sharepoint": "IAM bank SIEM",
        "opgave_tekst": (
            "Finansiel institution søger sikkerhedsspecialist til udrulning af "
            "IAM, Zero Trust og overvågning i SIEM."
        ),
    },
    {
        "opgave_kode": "OPG-22",
        "split": "train",
        "titel": "NIS2-specialist til kritisk energiinfrastruktur",
        "oensket_rolle": "security_specialist",
        "branche": "energi",
        "familie": "security",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["NIS2", "ISO 27001", "Zero Trust"],
        "soegestreng_sharepoint": "NIS2 energi",
        "opgave_tekst": (
            "Energiselskab søger sikkerhedsspecialist til gap-analyse og teknisk "
            "implementering af NIS2 og ISO 27001."
        ),
    },
    {
        "opgave_kode": "OPG-23",
        "split": "train",
        "titel": "Sikkerhedsarkitekt til pharma cloud-miljø",
        "oensket_rolle": "arkitekt",
        "branche": "pharma",
        "familie": "security",
        "skal_krav": [{"type": "sprog", "vaerdi": "en"}],
        "boer_krav": ["Zero Trust", "IAM", "ISO 27001", "SIEM"],
        "soegestreng_sharepoint": "arkitekt pharma IAM",
        "opgave_tekst": (
            "Pharmakoncern søger arkitekt til design af adgangsstyring "
            "og Zero Trust på tværs af internationale miljøer."
        ),
    },
    {
        "opgave_kode": "OPG-24",
        "split": "train",
        "titel": "Projektleder til NIS2 og sikkerhedsprogram i offentlig sektor",
        "oensket_rolle": "projektleder",
        "branche": "offentlig",
        "familie": "security",
        "skal_krav": [
            {"type": "sikkerhedsgodkendelse", "vaerdi": ""},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["NIS2", "ISO 27001", "IAM", "SIEM"],
        "soegestreng_sharepoint": "NIS2 projektleder offentlig",
        "opgave_tekst": (
            "Offentlig styrelse søger sikkerhedsgodkendt projektleder til "
            "tværgående NIS2- og ISO 27001-complianceprogram."
        ),
    },
    # --- 6 usete testopgaver (80/20 split på opgaver, ingen kloner fra train) ---
    {
        "opgave_kode": "OPG-25",
        "split": "test",
        "titel": "Mainframe-udvikler til cloud-migrering i bank (Opgave A)",
        "oensket_rolle": "udvikler",
        "branche": "bank",
        "familie": "mainframe",
        "skal_krav": [
            {"type": "teknologi", "vaerdi": "Azure"},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["COBOL", "CICS", "DB2"],
        "soegestreng_sharepoint": "mainframe bank Azure",
        "opgave_tekst": (
            "Større dansk bank skal migrere kernefunktioner fra mainframe til Azure "
            "og søger en hands-on udvikler med solid erfaring i COBOL, CICS, DB2 og "
            "API-integration mod Azure."
        ),
    },
    {
        "opgave_kode": "OPG-26",
        "split": "test",
        "titel": "Mainframe-udvikler til offentlig stabilisering med clearance (Opgave B)",
        "oensket_rolle": "udvikler",
        "branche": "offentlig",
        "familie": "mainframe",
        "skal_krav": [
            {"type": "sikkerhedsgodkendelse", "vaerdi": ""},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["z/OS", "JCL", "COBOL", "DB2"],
        "soegestreng_sharepoint": "mainframe offentlig z/OS",
        "opgave_tekst": (
            "Offentlig styrelse søger sikkerhedsgodkendt mainframe-udvikler til "
            "batch-kørsler og stabilisering i z/OS, JCL, COBOL og DB2."
        ),
    },
    {
        "opgave_kode": "OPG-27",
        "split": "test",
        "titel": "Mainframe-projektleder til moderniseringsprogram i bank (Opgave C)",
        "oensket_rolle": "projektleder",
        "branche": "bank",
        "familie": "mainframe",
        "skal_krav": [{"type": "sprog", "vaerdi": "da"}],
        "boer_krav": ["COBOL", "z/OS", "CICS", "DB2"],
        "soegestreng_sharepoint": "mainframe projektleder bank",
        "opgave_tekst": (
            "Dansk bank søger en stærk it-projektleder til at lede et "
            "mainframe-moderniseringsprogram omkring COBOL og z/OS med flere "
            "leverandører og tæt dialog med forretningen."
        ),
    },
    {
        "opgave_kode": "OPG-28",
        "split": "test",
        "titel": "Cloud-arkitekt til Azure og Kubernetes i energisektoren",
        "oensket_rolle": "arkitekt",
        "branche": "energi",
        "familie": "cloud",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Azure"}],
        "boer_krav": ["Kubernetes", "Terraform", "Docker"],
        "soegestreng_sharepoint": "Azure arkitekt energi",
        "opgave_tekst": (
            "Energiselskab søger cloud-arkitekt til at designe containerplatform på "
            "Azure og Kubernetes med automatiseret infrastruktur i Terraform."
        ),
    },
    {
        "opgave_kode": "OPG-29",
        "split": "test",
        "titel": "Data engineer til Python, SQL og Power BI i pharma",
        "oensket_rolle": "data_engineer",
        "branche": "pharma",
        "familie": "data",
        "skal_krav": [{"type": "teknologi", "vaerdi": "Python"}],
        "boer_krav": ["SQL", "Power BI", "dbt"],
        "soegestreng_sharepoint": "Python Power BI pharma",
        "opgave_tekst": (
            "Pharmavirksomhed søger data engineer til opbygning af kliniske "
            "datapipelines i Python, SQL og dbt med afrapportering i Power BI."
        ),
    },
    {
        "opgave_kode": "OPG-30",
        "split": "test",
        "titel": "Sikkerhedsspecialist til NIS2 og IAM i offentlig sektor",
        "oensket_rolle": "security_specialist",
        "branche": "offentlig",
        "familie": "security",
        "skal_krav": [
            {"type": "sikkerhedsgodkendelse", "vaerdi": ""},
            {"type": "sprog", "vaerdi": "da"},
        ],
        "boer_krav": ["NIS2", "IAM", "ISO 27001", "SIEM"],
        "soegestreng_sharepoint": "NIS2 IAM offentlig",
        "opgave_tekst": (
            "Offentlig myndighed søger sikkerhedsgodkendt specialist til teknisk "
            "implementering af NIS2, IAM-roller og sikkerhedsovervågning i SIEM."
        ),
    },
]


def _deterministisk_uuid(navn: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"konsulentmaegleren:{navn}"))


def _sha256_hex(tekst: str) -> str:
    return hashlib.sha256(tekst.encode("utf-8")).hexdigest()


def _tilfaeldig_opdateringsdato(rng: random.Random) -> date:
    # Spreder opdateringsdatoer over 3 år, så både BI og aktualitetsvurdering har variation.
    dage_tilbage = rng.randint(5, 1150)
    return REFERENCE_DATO - timedelta(days=dage_tilbage)


def _byg_cv_tekst(
    rng: random.Random,
    primaer_rolle: str,
    primaer_rolle_aar: int,
    primaer_familie: str,
    primaer_branche: str,
    erfaringer: list[dict[str, object]],
    sikkerhedsgodkendt: bool,
    sprog: list[str],
    skriv_mainframe_ord: bool,
) -> str:
    arbejdsform = ROLLE_TIL_ARBEJDSFORM[primaer_rolle]
    rolle_titel = rng.choice(ROLLE_TITLER[primaer_rolle])
    branche_frase = rng.choice(BRANCHE_FRASER[primaer_branche])
    teknologier = [str(e["teknologi"]) for e in erfaringer]
    tech_tekst = ", ".join(teknologier)

    if primaer_familie == "mainframe":
        fam_noegle = "mainframe_med_ord" if skriv_mainframe_ord else "mainframe_uden_ord"
    else:
        fam_noegle = primaer_familie
    domaene_frase = rng.choice(FAMILIE_FRASER[fam_noegle])

    handling_tekst = rng.choice(ARBEJDSFORM_FRASER[arbejdsform]).format(tech=tech_tekst)
    metode_pulje = METODE_SMAG[primaer_rolle]
    valgte_metoder = sorted(rng.sample(metode_pulje, k=rng.randint(1, 2)))
    metode_tekst = " og ".join(valgte_metoder)

    sikkerhed_linje = rng.choice(
        (
            "Har gyldig sikkerhedsgodkendelse til fortrolige opgaver.",
            "Sikkerhedsgodkendt til arbejde i offentlige miljøer.",
        )
        if sikkerhedsgodkendt
        else (
            "Ingen aktiv sikkerhedsgodkendelse.",
            "Ikke sikkerhedsgodkendt på nuværende tidspunkt.",
        )
    )
    sprog_tekst = " og ".join("dansk" if s == "da" else "engelsk" for s in sprog)

    sekundaere_brancher = sorted({str(e["branche"]) for e in erfaringer} - {primaer_branche})
    sekundaer_linje = ""
    if sekundaere_brancher:
        side_fraser = [rng.choice(BRANCHE_FRASER[b]) for b in sekundaere_brancher]
        sekundaer_linje = f" Supplerende opgaveerfaring fra {', '.join(side_fraser)}."

    skabeloner = (
        (
            f"Erfaren {rolle_titel} med {primaer_rolle_aar} års praksis i {branche_frase} "
            f"{domaene_frase}. {handling_tekst} Bruger til daglig {metode_tekst}."
            f"{sekundaer_linje} Arbejdssprog: {sprog_tekst}. {sikkerhed_linje}"
        ),
        (
            f"Har arbejdet {primaer_rolle_aar} år som {rolle_titel} {domaene_frase} "
            f"hos kunder i {branche_frase}. {handling_tekst} Vant til {metode_tekst}."
            f"{sekundaer_linje} Taler {sprog_tekst}. {sikkerhed_linje}"
        ),
        (
            f"Selvstændig {rolle_titel} ({primaer_rolle_aar} år) med tyngde i {branche_frase} "
            f"{domaene_frase}. {handling_tekst} Arbejdsform understøttet af {metode_tekst}."
            f"{sekundaer_linje} Sprog: {sprog_tekst}. {sikkerhed_linje}"
        ),
        (
            f"Specialiseret {rolle_titel} {domaene_frase} med {primaer_rolle_aar} års "
            f"erfaring fra {branche_frase}. {handling_tekst} Stærk erfaring med {metode_tekst}."
            f"{sekundaer_linje} Kommunikation på {sprog_tekst}. {sikkerhed_linje}"
        ),
        (
            f"Gennem {primaer_rolle_aar} år som {rolle_titel} i {branche_frase} har fokus "
            f"ligget {domaene_frase}. {handling_tekst} Leverer struktureret med {metode_tekst}."
            f"{sekundaer_linje} Sprogfærdigheder: {sprog_tekst}. {sikkerhed_linje}"
        ),
    )
    return rng.choice(skabeloner)


def generer_konsulenter(seed: int = SEED) -> list[dict[str, object]]:
    """Generér 300 balancerede, deterministiske konsulentprofiler uden persondata."""
    rng = random.Random(seed)
    raadata: list[dict[str, object]] = []

    for antal, primaer_familie, primaer_rolle, branche_pulje, clearance_andel, ekstra_cloud in (
        KONSULENT_KVOTER
    ):
        for lokal_i in range(antal):
            # Jævn fordeling over branche_pulje sikrer dækning i alle brancher.
            primaer_branche = branche_pulje[lokal_i % len(branche_pulje)]
            sikkerhedsgodkendt = rng.random() < clearance_andel

            # Statusfordeling: ca. 84 % aktiv, 10 % inaktiv, 6 % frameldt
            status_lod = rng.random()
            if status_lod < 0.84:
                status = "aktiv"
                frameldt_dato: str | None = None
            elif status_lod < 0.94:
                status = "inaktiv"
                frameldt_dato = None
            else:
                status = "frameldt"
                frameldt_dato = (REFERENCE_DATO - timedelta(days=rng.randint(1, 60))).isoformat()

            primaer_rolle_aar = rng.randint(2, 16)
            arbejdsform = ROLLE_TIL_ARBEJDSFORM[primaer_rolle]
            fam_skills = list(TEKNOLOGIFAMILIER[primaer_familie])
            antal_skills = rng.randint(3, min(4, len(fam_skills)))
            valgte_skills = rng.sample(fam_skills, k=antal_skills)

            erfaringer: list[dict[str, object]] = []
            for skill in valgte_skills:
                if primaer_rolle == "projektleder":
                    raw_tech_aar = rng.randint(2, 5)
                else:
                    raw_tech_aar = rng.randint(max(1, primaer_rolle_aar - 4), primaer_rolle_aar)
                tech_aar = min(raw_tech_aar, primaer_rolle_aar)
                erfaringer.append(
                    {
                        "rolle": primaer_rolle,
                        "rolle_aar": primaer_rolle_aar,
                        "teknologi": skill,
                        "teknologi_aar": tech_aar,
                        "branche": primaer_branche,
                        "arbejdsform": arbejdsform,
                    }
                )

            # Bank-migreringsprofiler får konkret cloud-bro (Azure eller Docker)
            if ekstra_cloud and rng.random() < 0.78:
                cloud_skill = "Azure" if rng.random() < 0.82 else "Docker"
                erfaringer.append(
                    {
                        "rolle": primaer_rolle,
                        "rolle_aar": primaer_rolle_aar,
                        "teknologi": cloud_skill,
                        "teknologi_aar": min(rng.randint(2, 5), primaer_rolle_aar),
                        "branche": primaer_branche,
                        "arbejdsform": arbejdsform,
                    }
                )

            # Gråzone-profiler (ca. 22 %): sideerfaring i en anden familie eller branche
            if rng.random() < 0.22:
                side_familie = rng.choice([f for f in TEKNOLOGIFAMILIER if f != primaer_familie])
                side_skill = rng.choice(TEKNOLOGIFAMILIER[side_familie])
                side_rolle = "udvikler" if primaer_rolle == "arkitekt" else primaer_rolle
                side_rolle_aar = rng.randint(1, 3)
                side_tech_aar = min(rng.randint(1, 2), side_rolle_aar)
                side_branche = rng.choice(BRANCHER)
                if side_skill not in {str(e["teknologi"]) for e in erfaringer}:
                    erfaringer.append(
                        {
                            "rolle": side_rolle,
                            "rolle_aar": side_rolle_aar,
                            "teknologi": side_skill,
                            "teknologi_aar": side_tech_aar,
                            "branche": side_branche,
                            "arbejdsform": ROLLE_TIL_ARBEJDSFORM[side_rolle],
                        }
                    )

            sprog = ["da", "en"] if rng.random() < 0.78 else ["da"]
            # Halvdelen af mainframe-profilerne udelader ordet "mainframe" (uafhængigt af indeks)
            skriv_mainframe_ord = (rng.random() < 0.50) if primaer_familie == "mainframe" else False

            cv_tekst = _byg_cv_tekst(
                rng=rng,
                primaer_rolle=primaer_rolle,
                primaer_rolle_aar=primaer_rolle_aar,
                primaer_familie=primaer_familie,
                primaer_branche=primaer_branche,
                erfaringer=erfaringer,
                sikkerhedsgodkendt=sikkerhedsgodkendt,
                sprog=sprog,
                skriv_mainframe_ord=skriv_mainframe_ord,
            )

            sidst_opdateret = _tilfaeldig_opdateringsdato(rng).isoformat()
            raadata.append(
                {
                    "primaer_familie": primaer_familie,
                    "status": status,
                    "frameldt_dato": frameldt_dato,
                    "sikkerhedsgodkendt": sikkerhedsgodkendt,
                    "sprog": sprog,
                    "sidst_opdateret": sidst_opdateret,
                    "erfaringer": erfaringer,
                    "cv_tekst": cv_tekst,
                }
            )

    if len(raadata) != ANTAL_KONSULENTER:
        raise ValueError(f"Forventede {ANTAL_KONSULENTER}, fik {len(raadata)}")

    # Bland rækkefølgen deterministisk før CONS-001..CONS-300 tildeles, så blok-bias fjernes.
    rng.shuffle(raadata)

    konsulenter: list[dict[str, object]] = []
    for indeks, post in enumerate(raadata, start=1):
        konsulent_kode = f"CONS-{indeks:03d}"
        cv_tekst = str(post["cv_tekst"])
        konsulenter.append(
            {
                "id": _deterministisk_uuid(konsulent_kode),
                "konsulent_kode": konsulent_kode,
                "kilde_reference": f"syntetisk/cv/{konsulent_kode}.txt",
                "cv_hash": _sha256_hex(cv_tekst),
                "status": post["status"],
                "frameldt_dato": post["frameldt_dato"],
                "sikkerhedsgodkendt": post["sikkerhedsgodkendt"],
                "sprog": post["sprog"],
                "sidst_opdateret": post["sidst_opdateret"],
                "erfaringer": post["erfaringer"],
                "cv_tekst": cv_tekst,
            }
        )

    return konsulenter


def _opfylder_skal_krav(konsulent: dict[str, object], skal_krav: list[dict[str, str]]) -> bool:
    if konsulent["status"] != "aktiv":
        return False
    konsulent_sprog = {str(s).lower() for s in konsulent["sprog"]}  # type: ignore[union-attr]
    konsulent_tech = {
        str(e["teknologi"]).lower()
        for e in konsulent["erfaringer"]  # type: ignore[union-attr]
    }
    for krav in skal_krav:
        krav_type = krav["type"]
        vaerdi = krav["vaerdi"].strip().lower()
        if krav_type == "sikkerhedsgodkendelse":
            if not konsulent["sikkerhedsgodkendt"]:
                return False
        elif krav_type == "sprog":
            if vaerdi not in konsulent_sprog:
                return False
        elif krav_type == "teknologi":
            if vaerdi not in konsulent_tech:
                return False
    return True


def _opgave_teknologier(opgave: dict[str, object]) -> set[str]:
    skal_tech = {
        str(k["vaerdi"]).strip().lower()
        for k in opgave["skal_krav"]  # type: ignore[union-attr]
        if k["type"] == "teknologi"
    }
    boer_tech = {str(b).strip().lower() for b in opgave["boer_krav"]}  # type: ignore[union-attr]
    return skal_tech | boer_tech


def _ekspert_facit_score(
    konsulent: dict[str, object],
    opgave: dict[str, object],
    rng: random.Random,
) -> float | None:
    """Beregner sammenhængende, ikke-lineær ekspertscore før ML-træning.

    Returnerer None, hvis kandidaten mangler både korrekt arbejdsform og mindst ét
    teknologimatch på en række med den rigtige arbejdsform.
    """
    erfaringer: list[dict[str, object]] = konsulent["erfaringer"]  # type: ignore[assignment]
    oensket_rolle = str(opgave["oensket_rolle"])
    oensket_branche = str(opgave["branche"])
    oensket_arbejdsform = ROLLE_TIL_ARBEJDSFORM[oensket_rolle]
    maal_tech = _opgave_teknologier(opgave)

    # Kun erfaringsrækker med den rigtige arbejdsform og en relevant teknologi tæller som kerne.
    relevante_raekker = [
        e
        for e in erfaringer
        if str(e["arbejdsform"]) == oensket_arbejdsform
        and str(e["teknologi"]).lower() in maal_tech
    ]
    if not relevante_raekker:
        return None

    # Sammenhængende vurdering på tværs af de relevante rækker (ingen kryds-række-blanding).
    matchede_tech = {str(e["teknologi"]).lower() for e in relevante_raekker}
    overlap_andel = len(matchede_tech) / max(1, len(maal_tech))

    rolle_raekker = [e for e in relevante_raekker if str(e["rolle"]) == oensket_rolle]
    branche_raekker = [e for e in relevante_raekker if str(e["branche"]) == oensket_branche]

    rolle_score = 30.0 if rolle_raekker else 10.0
    maks_rolle_aar = max(int(e["rolle_aar"]) for e in relevante_raekker)  # type: ignore[arg-type]
    # Aftagende afkast på senioritet (ikke-lineær kurve).
    senioritet_score = min(12.0, 3.2 * math.sqrt(maks_rolle_aar))

    # Teknologi-overlap og ikke-lineær straf for overfladisk erfaring (< 2 år på alle kernekrav).
    maks_tech_aar = max(
        int(e["teknologi_aar"]) for e in relevante_raekker  # type: ignore[arg-type]
    )
    overlap_score = overlap_andel * 34.0
    dybde_justering = -10.0 if maks_tech_aar < 2 else min(8.0, 2.2 * math.sqrt(maks_tech_aar))

    # Branchematch vægtes højest når branchen optræder på de samme relevante rækker.
    if branche_raekker:
        branche_score = 16.0
    elif any(str(e["branche"]) == oensket_branche for e in erfaringer):
        branche_score = 4.0
    else:
        branche_score = 0.0

    # Ikke-lineær synergi: præcis rolle + branche + mindst to kernekrav på samme arbejdsform.
    synergi = 9.0 if (rolle_raekker and branche_raekker and len(matchede_tech) >= 2) else 0.0

    # Latent faktor uden for AnonymiseretProfil: profilaktualitet og uforudsigelig kundevurdering.
    opdateret = date.fromisoformat(str(konsulent["sidst_opdateret"]))
    alder_dage = (REFERENCE_DATO - opdateret).days
    aktualitet = 4.0 if alder_dage <= 180 else (-7.0 if alder_dage > 730 else 0.0)
    stoej = rng.gauss(0.0, 8.5)

    return (
        rolle_score
        + senioritet_score
        + overlap_score
        + dybde_justering
        + branche_score
        + synergi
        + aktualitet
        + stoej
    )


def generer_opgaver(
    konsulenter: list[dict[str, object]],
    seed: int = SEED,
) -> list[dict[str, object]]:
    """Generér 30 opgaver (24 train, 6 test) med forudbestemt, uforurenet facit."""
    opgaver: list[dict[str, object]] = []

    for skabelon in OPGAVESKABELONER:
        opgave_kode = str(skabelon["opgave_kode"])
        opgave_rng = random.Random(f"{seed}:{opgave_kode}")
        skal_krav: list[dict[str, str]] = skabelon["skal_krav"]  # type: ignore[assignment]

        kandidat_scores: list[tuple[float, str]] = []
        for konsulent in konsulenter:
            if not _opfylder_skal_krav(konsulent, skal_krav):
                continue
            score = _ekspert_facit_score(konsulent, skabelon, opgave_rng)
            if score is None:
                continue
            kandidat_scores.append((score, str(konsulent["konsulent_kode"])))

        kandidat_scores.sort(key=lambda par: (-par[0], par[1]))
        # Ren kalibreret tærskel uden blind fallback og uden vilkårligt top-12-loft.
        relevante = [kode for score, kode in kandidat_scores if score >= FACIT_TAERSKEL]
        if len(relevante) < 5:
            raise ValueError(
                f"Opgave {opgave_kode} har kun {len(relevante)} kvalificerede kandidater "
                f"over tærsklen {FACIT_TAERSKEL}"
            )

        opgaver.append(
            {
                "id": _deterministisk_uuid(opgave_kode),
                "opgave_kode": opgave_kode,
                "split": skabelon["split"],
                "titel": skabelon["titel"],
                "opgave_tekst": skabelon["opgave_tekst"],
                "oensket_rolle": skabelon["oensket_rolle"],
                "branche": skabelon["branche"],
                "skal_krav": skal_krav,
                "boer_krav": skabelon["boer_krav"],
                "soegestreng_sharepoint": skabelon["soegestreng_sharepoint"],
                "relevante_konsulent_koder": relevante,
            }
        )

    return opgaver


def _primaer_familie_for_konsulent(konsulent: dict[str, object]) -> str:
    erfaringer: list[dict[str, object]] = konsulent["erfaringer"]  # type: ignore[assignment]
    foerste_tech = str(erfaringer[0]["teknologi"])
    for familie, skills in TEKNOLOGIFAMILIER.items():
        if foerste_tech in skills:
            return familie
    return "ukendt"


def skriv_syntetiske_data(
    udgangsmappe: Path = STANDARD_UDGANGSMAPPE,
    seed: int = SEED,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Generér og skriv JSON-filer samt 40 stratificerede CV-tekstfiler til M1-tidtagning."""
    udgangsmappe.mkdir(parents=True, exist_ok=True)
    raw_cv_mappe = udgangsmappe / "raw_cvs"
    raw_cv_mappe.mkdir(parents=True, exist_ok=True)

    konsulenter = generer_konsulenter(seed=seed)
    opgaver = generer_opgaver(konsulenter, seed=seed)

    (udgangsmappe / "konsulenter.json").write_text(
        json.dumps(konsulenter, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (udgangsmappe / "opgaver.json").write_text(
        json.dumps(opgaver, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Stratificeret udvælgelse af 40 CV'er: 5 pr. hovedopgave (OPG-25/26/27) + 5 pr. øvrig familie.
    udvalgte_koder: list[str] = []
    for kode in ("OPG-25", "OPG-26", "OPG-27"):
        opgave = next(o for o in opgaver if o["opgave_kode"] == kode)
        for k_kode in opgave["relevante_konsulent_koder"][:5]:  # type: ignore[index]
            if k_kode not in udvalgte_koder:
                udvalgte_koder.append(str(k_kode))

    for familie in ("cloud", "data", "sap", "backend", "security"):
        tilfoejet = 0
        for konsulent in konsulenter:
            if tilfoejet >= 5:
                break
            kode = str(konsulent["konsulent_kode"])
            if kode in udvalgte_koder:
                continue
            if _primaer_familie_for_konsulent(konsulent) == familie:
                udvalgte_koder.append(kode)
                tilfoejet += 1

    for konsulent in konsulenter:
        if len(udvalgte_koder) >= ANTAL_RAW_CVS:
            break
        kode = str(konsulent["konsulent_kode"])
        if kode not in udvalgte_koder:
            udvalgte_koder.append(kode)

    # Ryd gamle CONS-*.txt, så mappen altid kun indeholder de aktuelle 40 filer.
    for gammel_fil in raw_cv_mappe.glob("CONS-*.txt"):
        gammel_fil.unlink()

    konsulent_opslag = {str(k["konsulent_kode"]): k for k in konsulenter}
    for kode in udvalgte_koder[:ANTAL_RAW_CVS]:
        tekst = str(konsulent_opslag[kode]["cv_tekst"])
        (raw_cv_mappe / f"{kode}.txt").write_text(tekst + "\n", encoding="utf-8")

    return konsulenter, opgaver


if __name__ == "__main__":
    profiler, opgave_liste = skriv_syntetiske_data()
    aktive = sum(1 for p in profiler if p["status"] == "aktiv")
    min_rel = min(len(o["relevante_konsulent_koder"]) for o in opgave_liste)  # type: ignore[arg-type]
    maks_rel = max(len(o["relevante_konsulent_koder"]) for o in opgave_liste)  # type: ignore[arg-type]
    print(
        f"Genererede {len(profiler)} konsulenter ({aktive} aktive), "
        f"{len(opgave_liste)} opgaver (facit {min_rel}-{maks_rel} pr. opgave) "
        f"og {ANTAL_RAW_CVS} tekst-CV'er i {STANDARD_UDGANGSMAPPE}"
    )
