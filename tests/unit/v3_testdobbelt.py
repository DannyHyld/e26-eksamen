"""Testdobbelt for V3-modellen. Den svarer som sprogmodellen ville, men uden netværk.

Citatet er altid CV'ets første sætning, så det står ordret i CV'et. Står "Erfaren" i CV'et, giver
den trin 2 for rolle, branche og bidrag, ellers trin 1. Står "Mangler COBOL" i CV'et, er det
første skal-krav ikke dokumenteret. Så kan testene styre scoren og uafklarede skal-krav.
"""

import json
import threading


def laes_besked(besked: str) -> dict:
    # Et genforsøg får en præcisering efter JSON-objektet. Kun objektet læses.
    data, _ = json.JSONDecoder().raw_decode(besked)
    return data


def lav_svar(data: dict) -> dict:
    cv = data["cv"]
    citat = cv.split(".")[0] + "."
    trin = 2 if "Erfaren" in cv else 1
    aar = int(data["dato"][:4])
    krav = []
    for nr, k in enumerate(data["opgave"]["skal"] + data["opgave"]["boer"]):
        mangler = nr == 0 and "Mangler COBOL" in cv
        krav.append(
            {
                "id": k["id"],
                "status": "ikke_oplyst" if mangler else "dokumenteret",
                "citat": "" if mangler else citat,
                "sidst": None if mangler else aar,
                "sporgsmaal": "Har du selv kodet COBOL?" if mangler else "",
            }
        )
    return {
        "kandidat": data["kandidat"],
        "krav": krav,
        "rolle": {"trin": trin, "citat": citat},
        "branche": {"trin": trin, "citat": citat},
        "bidrag": {"trin": trin, "citat": citat},
        "begrundelse": "Egen udvikling er dokumenteret.",
        "sporgsmaal": "Hvad leverede du selv?",
        "kundeafklaring": [],
        "risici": [],
    }


class FalskV3:
    """Gemmer hver besked. `fejl` er en liste af svar eller undtagelser, der bruges før de gode
    svar, fx [ugyldig JSON, HTTPError 429]."""

    model_version = "falsk-model:free"

    def __init__(self, fejl: list | None = None) -> None:
        self.beskeder: list[str] = []
        self._fejl = list(fejl or [])
        self._laas = threading.Lock()

    def svar(self, system: str, besked: str) -> str:
        with self._laas:
            self.beskeder.append(besked)
            naeste = self._fejl.pop(0) if self._fejl else None
        if isinstance(naeste, Exception):
            raise naeste
        if isinstance(naeste, str):
            return naeste
        return json.dumps(lav_svar(laes_besked(besked)), ensure_ascii=False)
