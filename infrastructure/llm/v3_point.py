"""V3's pointmodel. Sprogmodellen leverer kun observationer: en status for hvert krav med et
ordret citat og tre trin for rolle, branche og eget bidrag. Scoren regnes her i Python efter de
samme regler som i forsøget (match_v3.py), så modellen aldrig selv sætter tallet.

Vægte: tekniske skal-krav 50, bør-krav 10, rolle 20, branche 10 og eget bidrag 10. Findes kun én
af de to teknologigrupper, får den 60. Uden branche i opgaven udgår branchen. Resten normaliseres
til 100. Dokumenteret teknologi tæller fuldt, hvis den er brugt for under to år siden, halvt ved
to til fire år eller ukendt år og en tiendedel ved fem år eller mere. Sprog og
sikkerhedsgodkendelse giver ingen point. Er et skal-krav ikke dokumenteret, skal det afklares,
og profilen kan ikke komme på listen.
"""

import json
import re
from dataclasses import dataclass
from statistics import mean

VAEGTE = {"skal": 50, "boer": 10, "rolle": 20, "branche": 10, "bidrag": 10}
MAKS_CITAT = 180
_STATUSSER = ("dokumenteret", "beslaegtet", "ikke_oplyst")


class UgyldigtSvar(ValueError):
    """Svaret følger ikke formatet, eller et citat står ikke ordret i CV'et."""


@dataclass(frozen=True)
class V3Resultat:
    kandidat: str
    score: float
    delpoint: dict[str, float]
    afklar_skal: tuple[str, ...]
    begrundelse: str
    sporgsmaal: str


def fortolk(raa: str, cv: str) -> tuple[dict, list[str]]:
    """Læser svaret som JSON og retter kun formen, aldrig vurderingen.

    Rettelserne er de samme som i forsøgets formatkontrol: en kodeblok omkring svaret fjernes, og
    et citat, der kun afviger fra CV'et i mellemrum, linjeskift eller fed skrift fra Markdown,
    erstattes af det præcise uddrag fra CV'et. Alt andet afvises af beregn().
    """
    rettelser = []
    tekst = raa.strip()
    if tekst.startswith("```"):
        tekst = tekst.strip("`").strip().removeprefix("json").strip()
        rettelser.append("Kodeblok fjernet")
    try:
        data = json.loads(tekst)
    except json.JSONDecodeError as fejl:
        raise UgyldigtSvar("Svaret er ikke gyldig JSON") from fejl
    if not isinstance(data, dict):
        raise UgyldigtSvar("Svaret er ikke et JSON-objekt")
    krav = data.get("krav")
    felter = [r for r in krav if isinstance(r, dict)] if isinstance(krav, list) else []
    felter += [data[k] for k in ("rolle", "branche", "bidrag") if isinstance(data.get(k), dict)]
    for felt in felter:
        citat = felt.get("citat")
        if isinstance(citat, str) and citat.strip() and citat not in cv:
            uddrag = _find_ordret(citat, cv)
            if uddrag is not None:
                felt["citat"] = uddrag
                rettelser.append("Citat gendannet fra CV'et")
    return data, rettelser


def beregn(besked: dict, svar: dict) -> V3Resultat:
    """Kontrollerer svaret mod opgaven og CV'et og beregner scoren fra 0 til 100."""
    try:
        return _beregn(besked, svar)
    except (KeyError, TypeError, AttributeError) as fejl:
        raise UgyldigtSvar(f"Svaret mangler et felt eller har en forkert type ({fejl})") from fejl


def _beregn(besked: dict, svar: dict) -> V3Resultat:
    opgave, cv = besked["opgave"], besked["cv"]
    aar = int(besked["dato"][:4])
    _kraev(svar["kandidat"] == besked["kandidat"], "Forkert kandidatetiket")

    forventet: dict[str, tuple[str, dict]] = {}
    set_foer: set[tuple[str, str]] = set()
    for gruppe in ("skal", "boer"):
        for krav in opgave[gruppe]:
            noegle = (krav["type"], krav["vaerdi"].strip().casefold())
            _kraev(noegle not in set_foer and krav["id"] not in forventet, "Duplikeret krav")
            set_foer.add(noegle)
            forventet[krav["id"]] = (gruppe, krav)

    vaerdier: dict[str, list[float]] = {"skal": [], "boer": []}
    afklar: list[str] = []
    _kraev(isinstance(svar["krav"], list), "krav skal være en liste")
    for raekke in svar["krav"]:
        _kraev(raekke["id"] in forventet, "Ukendt eller gentaget krav")
        gruppe, krav = forventet.pop(raekke["id"])
        status = raekke["status"]
        _kraev(status in _STATUSSER, "Ukendt status")
        _tjek_citat(cv, raekke["citat"], kraevet=status != "ikke_oplyst")
        sidst = raekke["sidst"]
        _kraev(sidst is None or (type(sidst) is int and 1900 <= sidst <= aar), "Ugyldigt år")
        if gruppe == "skal" and status != "dokumenteret":
            afklar.append(raekke["id"])
        teknisk = krav["type"] == "teknologi"
        if status != "dokumenteret" or (teknisk and (sidst is None or aar - sidst >= 2)):
            sporgsmaal = raekke["sporgsmaal"]
            _kraev(isinstance(sporgsmaal, str) and sporgsmaal.strip(), "Mangler spørgsmål")
        if teknisk:
            vaerdier[gruppe].append(_aktualitet(aar, sidst) if status == "dokumenteret" else 0.0)
    _kraev(not forventet, "Et krav blev ikke besvaret")

    dele = {gruppe: mean(v) for gruppe, v in vaerdier.items() if v}
    for noegle in ("rolle", "branche", "bidrag"):
        felt = svar[noegle]
        _kraev(type(felt["trin"]) is int and 0 <= felt["trin"] <= 2, "Ukendt trin")
        _tjek_citat(cv, felt["citat"], kraevet=felt["trin"] > 0)
        if noegle != "branche" or opgave.get("branche"):
            dele[noegle] = felt["trin"] / 2
    for noegle in ("begrundelse", "sporgsmaal"):
        _kraev(isinstance(svar[noegle], str) and svar[noegle].strip(), "Mangler tekst")
    for noegle in ("kundeafklaring", "risici"):
        liste = svar[noegle]
        _kraev(isinstance(liste, list) and all(isinstance(t, str) for t in liste), "Ugyldig liste")

    vaegte = {k: VAEGTE[k] for k in dele}
    # Når kun én gruppe har teknologier, går hele teknologivægten på 60 til den.
    if ("skal" in vaegte) != ("boer" in vaegte):
        vaegte["skal" if "skal" in vaegte else "boer"] = 60
    total = sum(vaegte.values())
    point = {k: 100 * vaegte[k] * v / total for k, v in dele.items()}
    return V3Resultat(
        kandidat=svar["kandidat"],
        score=round(sum(point.values()), 1),
        delpoint={k: round(v, 2) for k, v in point.items()},
        afklar_skal=tuple(afklar),
        begrundelse=svar["begrundelse"],
        sporgsmaal=svar["sporgsmaal"],
    )


def _aktualitet(aar: int, sidst: int | None) -> float:
    if sidst is None:
        return 0.5
    alder = aar - sidst
    return 1.0 if alder < 2 else 0.5 if alder < 5 else 0.1


def _tjek_citat(cv: str, citat: object, kraevet: bool) -> None:
    _kraev(isinstance(citat, str) and len(citat) <= MAKS_CITAT, "Citatet er for langt")
    if kraevet:
        _kraev(bool(citat.strip()) and citat in cv, "Citatet står ikke ordret i CV'et")
    else:
        _kraev(citat == "", "Citat uden belæg")


def _kraev(betingelse: object, besked: str) -> None:
    if not betingelse:
        raise UgyldigtSvar(besked)


def _find_ordret(citat: str, cv: str) -> str | None:
    """Finder citatet i CV'et, når kun mellemrum, linjeskift eller fed skrift afviger."""
    moenster = r"\s+".join(map(re.escape, citat.split()))
    fundet = re.search(moenster, cv)
    if fundet:
        return fundet.group()
    # Modellen udelader ofte ** fra Markdown. Søg i en udgave uden dem, og tag uddraget fra
    # det oprindelige CV, så citatet stadig står ordret.
    udeladt: set[int] = set()
    for par in re.finditer(r"\*\*[^*\r\n]+\*\*", cv):
        udeladt.update((par.start(), par.start() + 1, par.end() - 2, par.end() - 1))
    positioner = [i for i in range(len(cv)) if i not in udeladt]
    ren = "".join(cv[i] for i in positioner)
    fundet = re.search(moenster, ren)
    if fundet:
        return cv[positioner[fundet.start()] : positioner[fundet.end() - 1] + 1]
    return None
