"""Demoens V3-regler i JavaScript skal give det samme som backendens Python.

Webudgaven på /demo regner V3-point i browseren med en JavaScript-oversættelse af
fortolk() og beregn() i infrastructure/llm/v3_point.py samt byg_opgave(), _beskeder() og
_vurder_en() i infrastructure/llm/v3_vurdering.py. Backend er den autoritative kilde.

Testen skærer reglerne, forsøgets gemte svar og demodata ud af api/demo_filer/index.html, så den
tester præcis det, siden udleverer. Reglerne kører i Node, og samme input går gennem backendens
egne funktioner. Testen kræver, at
  - begge accepterer eller begge afviser, og at fejlteksten er ordret den samme
  - score, delpoint, uafklarede skal-krav og gendannede citater er ens, tal for tal
  - genforsøget sender samme beskeder til modellen, tegn for tegn, og ender ens
  - CV-tjek, opgavebygning, JSON-teksten og Pythons afrunding, middelværdi og sum er ens
Sidens brugerflade, der viser resultaterne, er ikke dækket.

Ingen netværk, ingen database og ingen sprogmodel. Testen kræver Node. Lokalt springes den over,
hvis Node mangler. I CI fejler den i stedet, så en manglende Node ikke giver falsk grønt. CI bruger
den Node, der følger med GitHubs ubuntu-latest.
"""

import copy
import json
import os
import random
import re
import shutil
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from types import SimpleNamespace
from uuid import uuid4

import pytest

from api.demo import DEMO_MAPPE
from domain.match.opgave import Opgave
from domain.match.value_objects import OpgaveKravprofil, SkalKrav, SkalKravType
from domain.ports import VurderingFejl
from infrastructure.acl.rensning import rens_personoplysninger
from infrastructure.llm import v3_vurdering as vv
from infrastructure.llm.v3_point import UgyldigtSvar, beregn, fortolk

REPO = Path(__file__).resolve().parents[2]
BRO = Path(__file__).with_name("demo_v3_node.js")
NODE = shutil.which("node")
I_CI = os.environ.get("CI") == "true"

pytestmark = pytest.mark.skipif(NODE is None and not I_CI, reason="Node er ikke installeret")

FROE = 42
ANTAL_TILFAELDIGE = 4000

# Reglerne ligger i siden mellem disse to linjer. Flyttes eller omdøbes de, fejler testen.
REGLER_START = "/* V3-reglerne fra backend"
REGLER_SLUT = "module.exports = V3R;"


# Siden


def laes_side() -> str:
    # Git kan give siden CRLF på Windows. Indholdet er det samme.
    return (DEMO_MAPPE / "index.html").read_text(encoding="utf-8").replace("\r\n", "\n")


def regler_fra_siden(side: str) -> str:
    assert side.count(REGLER_START) == 1, "V3-reglerne er ikke fundet præcis én gang i siden"
    assert side.count(REGLER_SLUT) == 1, "Slutningen af V3-reglerne er ikke fundet i siden"
    return side[side.index(REGLER_START) : side.index(REGLER_SLUT) + len(REGLER_SLUT)]


def konstant_fra_siden(side: str, navn: str):
    noegle = f"const {navn}="
    assert side.count(noegle) == 1, f"{navn} er ikke fundet præcis én gang i siden"
    vaerdi, _ = json.JSONDecoder().raw_decode(side, side.index(noegle) + len(noegle))
    return vaerdi


def forsoegets_dato(side: str) -> str:
    fund = re.findall(r"V3_DATO='(\d{4}-\d{2}-\d{2})'", side)
    assert len(fund) == 1, "Forsøgets referencedato er ikke fundet i siden"
    return fund[0]


# Backend og demo


def backend(besked: dict, raa: str) -> dict:
    try:
        data, rettelser = fortolk(raa, besked["cv"])
        r = beregn(besked, data)
    except UgyldigtSvar as fejl:
        return {"ok": False, "fejl": str(fejl)}
    return {
        "ok": True,
        "score": r.score,
        "delpoint": r.delpoint,
        "afklar_skal": list(r.afklar_skal),
        "rettelser": rettelser,
    }


def koer_demo(regelfil: Path, opgaver: dict) -> dict:
    assert NODE, "Node mangler i CI. Testen af demoens regler kan ikke køre."
    ud = subprocess.run(
        [NODE, str(BRO), str(regelfil)],
        input=json.dumps(opgaver),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert ud.returncode == 0, f"Node fejlede: {ud.stderr[-2000:]}"
    return json.loads(ud.stdout)


def tjek_ens(py: dict, js: dict, navn: str) -> None:
    assert "nedbrud" not in js, f"{navn}: demoen gik ned: {js.get('nedbrud')}"
    assert py["ok"] == js["ok"], f"{navn}: backend {py} men demo {js}"
    if py["ok"]:
        for felt in ("score", "delpoint", "afklar_skal", "rettelser"):
            assert py[felt] == js[felt], f"{navn}: {felt} backend {py[felt]} demo {js[felt]}"
    else:
        assert py["fejl"] == js["fejl"], f"{navn}: backend {py['fejl']!r} demo {js['fejl']!r}"


# Testdata, kun syntetisk

LANG = (
    "Jeg dokumenterede selv hele migreringen af batchjob, testede hver kørsel mod "
    "produktionsdata og skrev drejebogen, som driften stadig bruger til genstart, overvågning "
    "og fejlsøgning hver nat."
)
CV = (
    "Profil\nUdvikler med fokus på data.\n\n"
    "**Projekt 2025:** I 2025 udviklede jeg en datapipeline i Python for en bank. "
    "Jeg byggede selv\nkontrollerne.\n\n"
    "I 2021 skrev jeg SQL-rapporter til et forsikringsselskab med “data” fra kunden.\n\n"
    "Jeg ledte teamet i 2019 og koordinerede leverancen.\n"
    f"{LANG}\n"
    "Taler dansk og engelsk.\n"
)
assert len(LANG) > 181

CITAT_PY = "I 2025 udviklede jeg en datapipeline i Python for en bank."
CITAT_SQL = "I 2021 skrev jeg SQL-rapporter til et forsikringsselskab"
CITAT_SPROG = "Taler dansk og engelsk."
CITAT_LEDER = "Jeg ledte teamet i 2019 og koordinerede leverancen."
OPDIGTET = "Har ledet 40 udviklere i ti år hos en stor bank."


def opgave(skal=None, boer=None, branche="Bank") -> dict:
    skal = skal if skal is not None else [("teknologi", "Python"), ("sprog", "dansk")]
    boer = boer if boer is not None else ["SQL", "Kubernetes"]
    return {
        "rolle": "Udvikler",
        "branche": branche,
        "titel": "Datapipeline i bank",
        "tekst": "Kunden søger en udvikler.",
        "skal": [{"id": f"S{i}", "type": t, "vaerdi": v} for i, (t, v) in enumerate(skal, 1)],
        "boer": [{"id": f"B{i}", "type": "teknologi", "vaerdi": v} for i, v in enumerate(boer, 1)],
    }


def besked(dato="2026-12-11", **kw) -> dict:
    return {"kandidat": "K1", "opgave": opgave(**kw), "dato": dato, "cv": CV}


def raekke(id_, status="dokumenteret", citat=CITAT_PY, sidst=2025, sporgsmaal=""):
    return {"id": id_, "status": status, "citat": citat, "sidst": sidst, "sporgsmaal": sporgsmaal}


def svar_til(b: dict) -> dict:
    """Et gyldigt svar til opgaven i b."""
    krav = []
    for k_ in b["opgave"]["skal"] + b["opgave"]["boer"]:
        if k_["type"] == "sprog":
            krav.append(raekke(k_["id"], citat=CITAT_SPROG, sidst=None))
        elif k_["type"] == "sikkerhedsgodkendelse":
            krav.append(raekke(k_["id"], "ikke_oplyst", "", None, "Har du en aktiv godkendelse?"))
        elif k_["vaerdi"] == "SQL":
            krav.append(raekke(k_["id"], citat=CITAT_SQL, sidst=2021, sporgsmaal="Hvornår sidst?"))
        elif k_["vaerdi"] == "Python":
            krav.append(raekke(k_["id"]))
        else:
            krav.append(raekke(k_["id"], "ikke_oplyst", "", None, f"Har du brugt {k_['vaerdi']}?"))
    return {
        "kandidat": "K1",
        "krav": krav,
        "rolle": {"trin": 1, "citat": CITAT_LEDER},
        "branche": {"trin": 2, "citat": CITAT_PY},
        "bidrag": {"trin": 2, "citat": "Jeg byggede selv\nkontrollerne."},
        "begrundelse": "Egen udvikling i Python er dokumenteret. Kubernetes mangler.",
        "sporgsmaal": "Hvilke kontroller byggede du selv?",
        "kundeafklaring": [],
        "risici": [],
    }


BASIS = besked()


def k(id_):
    return lambda s: next(r for r in s["krav"] if r["id"] == id_)


def _maal(s, sti):
    maal = s
    for del_ in sti[:-1]:
        maal = del_(maal) if callable(del_) else maal[del_]
    return maal


def saet(sti, vaerdi):
    def f(s):
        _maal(s, sti)[sti[-1]] = vaerdi

    return f


def slet(sti):
    def f(s):
        del _maal(s, sti)[sti[-1]]

    return f


def opdater(id_, **felter):
    return lambda s: k(id_)(s).update(**felter)


# (navn, ændring af svaret) til BASIS. Hver ændring rammer én regel i backend.
AENDRINGER = [
    ("gyldigt svar", lambda s: None),
    ("forkert kandidatetiket", saet(["kandidat"], "K2")),
    ("kandidatetiket som tal", saet(["kandidat"], 1)),
    ("mangler kandidat", slet(["kandidat"])),
    ("krav er et objekt", saet(["krav"], {})),
    ("mangler krav", slet(["krav"])),
    ("krav mangler en række", lambda s: s["krav"].pop()),
    ("ukendt krav-ID", saet([k("B2"), "id"], "B9")),
    ("krav-ID som tal", saet([k("B2"), "id"], 2)),
    ("krav-ID som liste", saet([k("B2"), "id"], ["B2"])),
    ("krav-ID som objekt", saet([k("B2"), "id"], {"id": "B2"})),
    ("gentaget krav-ID", lambda s: s["krav"].append(copy.deepcopy(s["krav"][0]))),
    ("krav-række er tekst", lambda s: s["krav"].__setitem__(0, "S1")),
    ("krav-række er null", lambda s: s["krav"].__setitem__(0, None)),
    ("krav-række er liste", lambda s: s["krav"].__setitem__(0, ["S1"])),
    ("række mangler id", slet([k("S1"), "id"])),
    ("række mangler status", slet([k("S1"), "status"])),
    ("ukendt status", saet([k("S1"), "status"], "maaske")),
    ("status med stort", saet([k("S1"), "status"], "Dokumenteret")),
    ("status som liste", saet([k("S1"), "status"], ["dokumenteret"])),
    ("række mangler citat", slet([k("S1"), "citat"])),
    ("citat ikke i CV", saet([k("S1"), "citat"], OPDIGTET)),
    ("citat på 180 tegn", saet([k("S1"), "citat"], LANG[:180])),
    ("citat på 181 tegn", saet([k("S1"), "citat"], LANG[:181])),
    ("citat som tal", saet([k("S1"), "citat"], 5)),
    ("citat er kun mellemrum", saet([k("S1"), "citat"], "   ")),
    ("citat med andre mellemrum gendannes", saet(["bidrag", "citat"], "Jeg byggede selv kontrol")),
    ("citat uden fed skrift gendannes", saet([k("S1"), "citat"], "Projekt 2025: I 2025 udvikl")),
    ("citat med lige anførselstegn afvises", saet([k("B1"), "citat"], 'selskab med "data" fra')),
    ("citat med andet bindestreg afvises", saet([k("B1"), "citat"], "skrev jeg SQL–rapporter")),
    ("ikke_oplyst med citat", saet([k("B2"), "citat"], CITAT_PY)),
    ("ikke_oplyst med mellemrum som citat", saet([k("B2"), "citat"], " ")),
    ("beslaegtet uden citat", opdater("B2", status="beslaegtet")),
    ("beslaegtet med citat og spørgsmål", opdater("B2", status="beslaegtet", citat=CITAT_PY)),
    ("række mangler sidst", slet([k("S1"), "sidst"])),
    ("sidst som kommatal", saet([k("S1"), "sidst"], 2025.0)),
    ("sidst som sand", saet([k("S1"), "sidst"], True)),
    ("sidst som tekst", saet([k("S1"), "sidst"], "2025")),
    ("sidst 1899", saet([k("S1"), "sidst"], 1899)),
    ("sidst 1900 kræver spørgsmål", saet([k("S1"), "sidst"], 1900)),
    ("sidst 1900 med spørgsmål", opdater("S1", sidst=1900, sporgsmaal="Hvornår?")),
    ("sidst efter referenceåret", saet([k("S1"), "sidst"], 2027)),
    ("sidst i referenceåret", saet([k("S1"), "sidst"], 2026)),
    ("sidst NaN", saet([k("S1"), "sidst"], float("nan"))),
    ("sidst Infinity", saet([k("S1"), "sidst"], float("inf"))),
    ("sidst stort heltal", saet([k("S1"), "sidst"], 10**20)),
    ("ukendt år kræver spørgsmål", saet([k("S1"), "sidst"], None)),
    ("ukendt år med spørgsmål", opdater("S1", sidst=None, sporgsmaal="Hvornår?")),
    ("to år gammelt kræver spørgsmål", saet([k("S1"), "sidst"], 2024)),
    ("forældet uden spørgsmålsfelt", slet([k("B1"), "sporgsmaal"])),
    ("nyt og dokumenteret uden spørgsmålsfelt", slet([k("S1"), "sporgsmaal"])),
    ("uafklaret uden spørgsmål", saet([k("B2"), "sporgsmaal"], "")),
    ("uafklaret med mellemrum som spørgsmål", saet([k("B2"), "sporgsmaal"], "  ")),
    ("spørgsmål som liste", saet([k("B2"), "sporgsmaal"], ["Hvornår?"])),
    (
        "sprogkrav ikke oplyst giver afklaring",
        opdater("S2", status="ikke_oplyst", citat="", sidst=None, sporgsmaal="Taler du dansk?"),
    ),
    (
        "teknisk skal-krav beslægtet giver afklaring",
        opdater("S1", status="beslaegtet", sporgsmaal="Hvad lavede du selv i Python?"),
    ),
    ("mangler rolle", slet(["rolle"])),
    ("rolle er tekst", saet(["rolle"], "2")),
    ("rolle er liste", saet(["rolle"], [2])),
    ("rolle er null", saet(["rolle"], None)),
    ("rolle mangler trin", slet(["rolle", "trin"])),
    ("rolle mangler citat", slet(["rolle", "citat"])),
    ("trin 3", saet(["rolle", "trin"], 3)),
    ("trin -1", saet(["rolle", "trin"], -1)),
    ("trin som kommatal", saet(["rolle", "trin"], 1.0)),
    ("trin som sand", saet(["rolle", "trin"], True)),
    ("trin 0 med citat", saet(["rolle", "trin"], 0)),
    ("trin 0 uden citat", lambda s: s["rolle"].update(trin=0, citat="")),
    ("trin 2 uden citat", lambda s: s["bidrag"].update(citat="")),
    ("branche med citat, der ikke findes", saet(["branche", "citat"], "Ti år i en stor bank.")),
    ("begrundelse tom", saet(["begrundelse"], "")),
    ("begrundelse mellemrum", saet(["begrundelse"], " ")),
    ("begrundelse som tal", saet(["begrundelse"], 1)),
    ("mangler begrundelse", slet(["begrundelse"])),
    ("hovedspørgsmål tomt", saet(["sporgsmaal"], "")),
    ("mangler hovedspørgsmål", slet(["sporgsmaal"])),
    ("kundeafklaring med tal", saet(["kundeafklaring"], ["Onsite?", 3])),
    ("kundeafklaring som tekst", saet(["kundeafklaring"], "Onsite?")),
    ("mangler risici", slet(["risici"])),
    ("risici med tekst", saet(["risici"], ["Eget bidrag er uklart."])),
    ("ekstra felt telefon godtages", saet(["telefon"], [{"spm": "Hvad?", "godt_svar": "Svar"}])),
    ("ekstra felt med NaN godtages", saet(["ekstra"], float("nan"))),
]

# Rå svar, der tester fortolkningen af teksten.
GYLDIG = json.dumps(svar_til(BASIS), ensure_ascii=False)
AAR = '"sidst": 2025'
RAA = [
    ("kodeblok med json", f"```json\n{GYLDIG}\n```"),
    ("kodeblok uden sprog", f"```\n{GYLDIG}\n```"),
    ("mellemrum før og efter", f"  \n{GYLDIG}\n\t "),
    ("Python-mellemrum \\x1c før", "\x1c" + GYLDIG),
    ("BOM før", "﻿" + GYLDIG),
    ("tekst før JSON", "Her er svaret: " + GYLDIG),
    ("tekst efter JSON", GYLDIG + " Håber det hjælper."),
    ("to objekter", GYLDIG + GYLDIG),
    ("afkortet svar", GYLDIG[:-5]),
    ("liste i stedet for objekt", f"[{GYLDIG}]"),
    ("tom tekst", ""),
    ("kun null", "null"),
    ("komma til sidst", GYLDIG[:-1] + ",}"),
    ("ASCII-escapes", json.dumps(svar_til(BASIS), ensure_ascii=True)),
    ("enkelte anførselstegn", GYLDIG.replace('"', "'")),
    ("NaN som år i teksten", GYLDIG.replace(AAR, '"sidst": NaN', 1)),
    ("-Infinity som år", GYLDIG.replace(AAR, '"sidst": -Infinity', 1)),
    ("1e3 som år", GYLDIG.replace(AAR, '"sidst": 2.025e3', 1)),
    ("2025. som år", GYLDIG.replace(AAR, '"sidst": 2025.', 1)),
    ("dobbelt nøgle", GYLDIG.replace('"kandidat": "K1"', '"kandidat": "K2", "kandidat": "K1"', 1)),
    ("styretegn i tekst", GYLDIG.replace("Egen udvikling", "Egen\x01udvikling", 1)),
]

# Opgaver, der rammer vægtene: kun bør, kun skal, ingen teknologi, ingen branche, dubleret krav
# og andre referenceår.
OPGAVER = [
    ("standardopgave", besked()),
    ("uden branche", besked(branche="")),
    ("branche null", besked(branche=None)),
    ("kun bør-krav", besked(skal=[("sprog", "dansk")])),
    ("kun skal-krav", besked(boer=[])),
    ("ingen teknologi", besked(skal=[("sprog", "dansk"), ("sikkerhedsgodkendelse", "")], boer=[])),
    ("dubleret krav", besked(skal=[("teknologi", "Python"), ("teknologi", "python ")])),
    ("referenceår 2027", besked(dato="2027-01-02")),
    ("referenceår 2031", besked(dato="2031-06-01")),
]


def afrundingssager():
    """Ét skal-krav og fire bør-krav med aktualitet 1, 1, ½ og 0. Scoren lander præcis på en
    halv tiendedel (fx 56,25). Python runder til lige ciffer (56,2), en naiv afrunding i
    JavaScript ville give 56,3."""
    b = besked(skal=[("teknologi", "Python")], boer=["SQL", "Kubernetes", "Terraform", "Docker"])
    ud = []
    for trin in [(0, 0, 0), (1, 1, 1), (2, 2, 2), (2, 1, 0), (0, 2, 1)]:
        s = svar_til(b)
        s["krav"] = [
            raekke("S1"),
            raekke("B1"),
            raekke("B2", sidst=2026),
            raekke("B3", sidst=2023, sporgsmaal="Hvornår brugte du det sidst?"),
            raekke("B4", "ikke_oplyst", "", None, "Har du brugt Docker?"),
        ]
        for n, t in zip(("rolle", "branche", "bidrag"), trin, strict=True):
            s[n] = {"trin": t, "citat": CITAT_PY if t else ""}
        ud.append((f"afrunding trin {trin}", b, json.dumps(s, ensure_ascii=False)))
    return ud


def sager_haandlavede():
    ud = afrundingssager()
    for navn, f in AENDRINGER:
        s = svar_til(BASIS)
        f(s)
        ud.append((navn, BASIS, json.dumps(s, ensure_ascii=False)))
    for navn, raa in RAA:
        ud.append((navn, BASIS, raa))
    for navn, b in OPGAVER:
        ud.append(("opgave: " + navn, b, json.dumps(svar_til(b), ensure_ascii=False)))
    return ud


# Tilfældige ændringer med fast frø. Hver sag er et gyldigt svar med nul til tre ændringer.

VAERDIER = [
    None, True, False, 0, 1, 2, 3, -1, 1899, 1900, 2019, 2021, 2024, 2025, 2026, 2027, 10**20,
    2.0, 1.0, 2025.0, 0.5, float("nan"), float("inf"), "", " ", " ", "\x1c", "K1", "K2",
    "S1", "S2", "B1", "B2", "B9", "dokumenteret", "beslaegtet", "ikke_oplyst", "Dokumenteret",
    CITAT_PY, CITAT_SQL, CITAT_SPROG, CITAT_LEDER, "Jeg byggede selv kontrollerne.",
    "Projekt 2025: I 2025", LANG[:180], LANG[:181], "Ti år i en stor bank.", "Hvornår?", [],
    ["a"], [1], {}, {"trin": 2, "citat": ""}, {"trin": 0, "citat": ""},
]  # fmt: skip
NOEGLER_TOP = [
    "kandidat", "krav", "rolle", "branche", "bidrag", "begrundelse", "sporgsmaal",
    "kundeafklaring", "risici",
]  # fmt: skip
NOEGLER_RAEKKE = ["id", "status", "citat", "sidst", "sporgsmaal"]
NOEGLER_FELT = ["trin", "citat"]


def aendr(s: dict, rng: random.Random) -> None:
    valg = rng.random()
    if valg < 0.45 and isinstance(s.get("krav"), list) and s["krav"]:
        r = rng.choice(s["krav"])
        if isinstance(r, dict):
            n = rng.choice(NOEGLER_RAEKKE)
            if rng.random() < 0.15:
                r.pop(n, None)
            else:
                r[n] = copy.deepcopy(rng.choice(VAERDIER))
        return
    if valg < 0.7:
        n = rng.choice(["rolle", "branche", "bidrag"])
        if isinstance(s.get(n), dict):
            m = rng.choice(NOEGLER_FELT)
            if rng.random() < 0.15:
                s[n].pop(m, None)
            else:
                s[n][m] = copy.deepcopy(rng.choice(VAERDIER))
        return
    if valg < 0.85:
        n = rng.choice(NOEGLER_TOP)
        if rng.random() < 0.3:
            s.pop(n, None)
        else:
            s[n] = copy.deepcopy(rng.choice(VAERDIER))
        return
    if isinstance(s.get("krav"), list) and s["krav"]:
        op = rng.choice(["fjern", "dubler", "byt"])
        if op == "fjern":
            s["krav"].pop(rng.randrange(len(s["krav"])))
        elif op == "dubler":
            s["krav"].append(copy.deepcopy(rng.choice(s["krav"])))
        else:
            rng.shuffle(s["krav"])


def sager_tilfaeldige():
    rng = random.Random(FROE)
    ud = []
    for i in range(ANTAL_TILFAELDIGE):
        _, b = rng.choice(OPGAVER)
        s = svar_til(b)
        for _ in range(rng.choice([0, 1, 1, 2, 3])):
            aendr(s, rng)
        raa = json.dumps(s, ensure_ascii=rng.random() < 0.3)
        r = rng.random()
        if r < 0.1:
            raa = f"```json\n{raa}\n```"
        elif r < 0.15:
            raa = raa[: rng.randrange(len(raa))]
        elif r < 0.2:
            raa = rng.choice([" ", "\n", "\x1c", " ", "﻿"]) + raa
        ud.append((f"tilfældig {i}", b, raa))
    return ud


# De gemte svar: backendens fem testsvar og forsøgets svar, som siden viser.


def sager_gemte(side: str):
    ud = []
    fil = REPO / "tests/fixtures/v3_gemte_svar.json"
    for noegle, post in sorted(json.loads(fil.read_text(encoding="utf-8")).items()):
        cv_fil = REPO / f"data/synthetic/cv_filer/{post['konsulent_kode']}.txt"
        b = {
            "kandidat": post["kandidat"],
            "opgave": post["opgave"],
            "dato": post["dato"],
            "cv": rens_personoplysninger(cv_fil.read_text(encoding="utf-8")).tekst,
        }
        raa = json.dumps(post["svar"], ensure_ascii=False)
        ud.append((f"backendens gemte svar {noegle}", b, raa, post["forventet"]))
    v3 = konstant_fra_siden(side, "V3")
    cv = {p[0]: p[5] for p in konstant_fra_siden(side, "DATA")[0]}
    dato = forsoegets_dato(side)
    for noegle, g in sorted(v3["svar"].items()):
        o, c = noegle.split("_")
        b = {
            "kandidat": g["svar"]["kandidat"],
            "opgave": v3["opgaver"][o],
            "dato": dato,
            "cv": cv[c],
        }
        forventet = {"match_score": g["score"], "afklar_skal": g["afklar"]}
        raa = json.dumps(g["svar"], ensure_ascii=False)
        ud.append((f"forsøgets svar {noegle}", b, raa, forventet))
    return ud


# Genforsøg: ét ekstra kald ved et ugyldigt svar, med præcis fejlbeskrivelse.


class FalskKlient:
    model_version = "falsk"

    def __init__(self, svar):
        self._svar = list(svar)
        self.beskeder = []

    def svar(self, system: str, besked: str) -> str:
        self.beskeder.append(besked)
        return self._svar.pop(0)


def backend_genforsoeg(b: dict, svar: list[str]) -> dict:
    klient = FalskKlient(svar)
    v = vv.V3KandidatVurdering(klient, None, mellemrum=0.0, sov=lambda _s: None)
    try:
        r = v._vurder_en(b, time.monotonic() + 100, threading.Event())
    except VurderingFejl as fejl:
        return {"ok": False, "fejl": str(fejl), "sendt": klient.beskeder}
    return {
        "ok": True,
        "score": r.score,
        "delpoint": r.delpoint,
        "afklar_skal": list(r.afklar_skal),
        "sendt": klient.beskeder,
    }


def genforsoeg_sager():
    gyldig = json.dumps(svar_til(BASIS), ensure_ascii=False)
    s = svar_til(BASIS)
    k("S1")(s)["citat"] = OPDIGTET
    opdigtet = json.dumps(s, ensure_ascii=False)
    s2 = svar_til(BASIS)
    k("B2")(s2)["sporgsmaal"] = ""
    uden_spm = json.dumps(s2, ensure_ascii=False)
    return [
        ("gyldigt første gang", [gyldig]),
        ("opdigtet citat, så gyldigt", [opdigtet, gyldig]),
        ("ikke JSON, så gyldigt", ["Jeg kan ikke svare i JSON.", gyldig]),
        ("opdigtet citat to gange", [opdigtet, opdigtet]),
        ("opdigtet citat, så manglende spørgsmål", [opdigtet, uden_spm]),
        ("afkortet, så kodeblok", [gyldig[:40], f"```json\n{gyldig}\n```"]),
    ]


# CV-tjek og opgavebygning


def lav_opgave(skal, boer, branche="Bank", beskrivelse="Kunden søger en udvikler.") -> Opgave:
    return Opgave(
        id=uuid4(),
        titel="Datapipeline i bank",
        oprettet=datetime(2026, 12, 11, tzinfo=UTC),
        kravprofil=OpgaveKravprofil(
            oensket_rolle="Udvikler",
            branche=branche,
            skal_krav=frozenset(SkalKrav(SkalKravType(t), v) for t, v in skal),
            boer_krav=frozenset(boer),
        ),
        beskrivelse=beskrivelse,
    )


def backend_cv(cv: str) -> str:
    v = vv.V3KandidatVurdering(
        SimpleNamespace(model_version="x"), SimpleNamespace(hent=lambda ids: {ids[0]: cv})
    )
    kandidat = SimpleNamespace(profil=SimpleNamespace(konsulent_id=uuid4()))
    try:
        v._beskeder(lav_opgave([], []), [kandidat])
    except VurderingFejl as fejl:
        return str(fejl)
    return ""


# Syntetiske mønstre til test af CV-tjekket, fx noget der ligner CPR og mail.
# Ingen rigtige personer.
CV_SAGER = [
    "", "   ", "\x1c\n", "x" * 30_000, "x" * 30_001, "æ" * 30_000, "Skriv til a@b",
    "CPR 123456-7890 her", "Nummer 1234567890.", "a1234567890", "12345678901", "_1234567890",
    "١٢٣٤٥٦-٧٨٩٠", "12345-67890", "Jeg arbejdede 2019-2025 i en bank.", CV,
]  # fmt: skip

BYG_SAGER = [
    ([("teknologi", "Python"), ("sprog", "dansk")], ["SQL", "Kubernetes"]),
    (
        [("teknologi", "Python"), ("sikkerhedsgodkendelse", ""), ("sprog", "dansk")],
        ["python", "SQL", " "],
    ),
    (
        [("teknologi", "Azure"), ("teknologi", "COBOL"), ("teknologi", "cics")],
        ["DB2", "azure", "Ældre system"],
    ),
    ([], ["Terraform", "Kubernetes", "Azure"]),
    ([("sprog", "engelsk")], []),
    ([("teknologi", " Python ")], ["Python"]),
]


def til_demo(o: Opgave) -> dict:
    """Opgaven i den form, demoens v3BygOpgave tager imod."""
    kp = o.kravprofil
    return {
        "rolle": kp.oensket_rolle,
        "branche": kp.branche,
        "titel": o.titel,
        "tekst": o.beskrivelse,
        "skal": [{"type": x.type.value, "vaerdi": x.vaerdi} for x in kp.skal_krav],
        "boer": list(kp.boer_krav),
    }


# Testene


@pytest.fixture(scope="module")
def koersel(tmp_path_factory):
    side = laes_side()
    regelfil = tmp_path_factory.mktemp("demo_v3") / "v3_regler.js"
    regelfil.write_text(regler_fra_siden(side), encoding="utf-8")

    haand = sager_haandlavede()
    tilf = sager_tilfaeldige()
    gemte = sager_gemte(side)
    gen = genforsoeg_sager()
    rng = random.Random(FROE)
    afrund = [[k_ / 1000, n] for k_ in range(0, 100_001, 7) for n in (1, 2)]
    afrund += [[k_ / 8, n] for k_ in range(0, 801) for n in (1, 2)]
    afrund += [[rng.uniform(0, 100), rng.choice((1, 2))] for _ in range(20_000)]
    afrund += [
        [100 * w * v / t, n]
        for w in (10, 20, 50, 60)
        for v in (0.1, 0.25, 0.5, 0.55, 1 / 3, 0.7)
        for t in (70, 80, 90, 100)
        for n in (1, 2)
    ]
    middel = [
        [rng.choice((1.0, 0.5, 0.1, 0.0)) for _ in range(rng.randint(1, 9))] for _ in range(5_000)
    ]
    middel += [[rng.uniform(0, 1) for _ in range(rng.randint(1, 9))] for _ in range(5_000)]
    summer = [[0.1, 0.2, 0.3]]
    summer += [[rng.uniform(0, 60) for _ in range(rng.randint(2, 5))] for _ in range(10_000)]
    byg = [lav_opgave(s, b) for s, b in BYG_SAGER]
    besk = [{**BASIS, "opgave": vv.byg_opgave(o)} for o in byg]

    sager = [{"besked": b, "raa": r} for _, b, r in haand + tilf]
    sager += [{"besked": b, "raa": r} for _, b, r, _ in gemte]
    js = koer_demo(
        regelfil,
        {
            "sager": sager,
            "genforsoeg": [{"besked": BASIS, "svar": s} for _, s in gen],
            "byg": [til_demo(o) for o in byg],
            "cv": CV_SAGER,
            "afrund": afrund,
            "middel": middel,
            "sum": summer,
            "dumps": besk,
        },
    )
    return SimpleNamespace(
        haand=haand,
        tilf=tilf,
        gemte=gemte,
        gen=gen,
        js=js,
        afrund=afrund,
        middel=middel,
        summer=summer,
        byg=byg,
        besk=besk,
    )


def test_haandlavede_svar_giver_samme_resultat(koersel):
    sager = koersel.js["sager"][: len(koersel.haand)]
    for (navn, b, raa), js in zip(koersel.haand, sager, strict=True):
        tjek_ens(backend(b, raa), js, navn)


def test_score_paa_en_halv_tiendedel_rundes_som_i_python(koersel):
    sager = zip(koersel.haand, koersel.js["sager"], strict=False)
    scorer = [js["score"] for (navn, _, _), js in sager if navn.startswith("afrunding trin")]

    assert scorer == [56.2, 76.2, 96.2, 81.2, 71.2]


def test_tilfaeldige_svar_giver_samme_resultat(koersel):
    start = len(koersel.haand)
    sager = koersel.js["sager"][start : start + len(koersel.tilf)]
    for (navn, b, raa), js in zip(koersel.tilf, sager, strict=True):
        tjek_ens(backend(b, raa), js, navn)


def test_gemte_svar_giver_samme_resultat_og_forsoegets_score(koersel):
    start = len(koersel.haand) + len(koersel.tilf)
    # Låst med vilje: 5 svar i tests/fixtures/v3_gemte_svar.json og 51 i siden. Ændres et af
    # tallene, skal det ske bevidst.
    assert len(koersel.gemte) == 56
    for (navn, b, raa, forventet), js in zip(
        koersel.gemte, koersel.js["sager"][start:], strict=True
    ):
        py = backend(b, raa)
        tjek_ens(py, js, navn)
        assert py["ok"], f"{navn}: {py}"
        assert py["score"] == forventet["match_score"], navn
        assert py["afklar_skal"] == forventet["afklar_skal"], navn
        if "delpoint" in forventet:
            assert py["delpoint"] == forventet["delpoint"], navn


def test_genforsoeg_sender_samme_beskeder_og_ender_ens(koersel):
    for (navn, svar), js in zip(koersel.gen, koersel.js["genforsoeg"], strict=True):
        py = backend_genforsoeg(BASIS, svar)
        assert "nedbrud" not in js, js
        assert py["sendt"] == js["sendt"], f"{navn}: beskederne til modellen er forskellige"
        tjek_ens({**py, "rettelser": None}, {**js, "rettelser": None}, navn)


def test_cv_tjek_giver_samme_afvisning(koersel):
    for cv, js in zip(CV_SAGER, koersel.js["cv"], strict=True):
        assert backend_cv(cv) == js, repr(cv[:40])


def test_opgaven_bygges_ens(koersel):
    for o, js in zip(koersel.byg, koersel.js["byg"], strict=True):
        assert vv.byg_opgave(o) == js


def test_json_teksten_skrives_tegn_for_tegn_som_python(koersel):
    # Den faktiske besked til modellen sammenlignes i genforsøgstesten. Her er det kun
    # serialiseringen (json.dumps med ensure_ascii=False) for forskellige opgaver.
    for b, js in zip(koersel.besk, koersel.js["dumps"], strict=True):
        assert json.dumps(b, ensure_ascii=False) == js


def test_afrunding_som_python(koersel):
    for (x, n), js in zip(koersel.afrund, koersel.js["afrund"], strict=True):
        assert round(x, n) == js, (x, n)


def test_middelvaerdi_som_statistics_mean(koersel):
    for xs, js in zip(koersel.middel, koersel.js["middel"], strict=True):
        assert mean(xs) == js, xs


def test_sum_som_python(koersel):
    for xs, js in zip(koersel.summer, koersel.js["sum"], strict=True):
        assert sum(xs) == js, xs


def test_testen_daekker_baade_accept_og_afvisning(koersel):
    """Ikke en regel, men et tjek af, at testen rammer begge udfald, og at intet gik ned."""
    js = koersel.js["sager"]
    ok = sum(1 for x in js if x.get("ok") is True)
    afvist = sum(1 for x in js if x.get("ok") is False)

    assert ok + afvist == len(js)
    # Målt 16/12: 783 accepteret, 3.390 afvist, 17 fejltekster. Grænserne ligger lidt under, så de
    # kun slår ud, hvis testdata bliver for ensartede til at teste begge udfald.
    assert ok > 400
    assert afvist > 2000
    fejltyper = {x["fejl"].split(" (")[0] for x in js if x.get("ok") is False}
    assert len(fejltyper) >= 15, sorted(fejltyper)
