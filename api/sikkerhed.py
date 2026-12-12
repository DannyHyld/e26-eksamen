"""API-nøgler og roller.

Hver rolle har sin egen nøgle i en miljøvariabel. Klienten sender den som
`Authorization: Bearer <nøgle>`. Nøglerne står aldrig i koden og logges aldrig.
"""

import hmac
import os
from collections.abc import Callable
from functools import wraps

from flask import g, jsonify, request

# Rolle -> miljøvariabel med rollens nøgle. searcher søger kandidater og godkender shortlister.
# bi_laeser må kun læse analyseudtrækket til Power BI.
ROLLER = {
    "searcher": "API_NOEGLE_SEARCHER",
    "bi_laeser": "API_NOEGLE_BI_LAESER",
}


def _rolle_for_noegle(noegle: str) -> str | None:
    fundet = None
    for rolle, miljoevariabel in ROLLER.items():
        forventet = os.environ.get(miljoevariabel)
        # En rolle uden nøgle i miljøet kan ikke logge ind. Der findes ingen standardnøgle, og
        # pladsholderne fra .env.example virker heller ikke, fordi de står i et offentligt repo.
        if not forventet or forventet.startswith("skift-mig"):
            continue
        # compare_digest bruger lige lang tid, uanset hvor tidligt nøglerne er forskellige,
        # så en angriber ikke kan gætte nøglen tegn for tegn ud fra svartiden.
        if hmac.compare_digest(noegle.encode(), forventet.encode()):
            fundet = rolle
    return fundet


def kraev_rolle(*tilladte_roller: str) -> Callable:
    """Dekorator til ruter: kun de nævnte roller får adgang."""

    def dekorator(rute: Callable) -> Callable:
        @wraps(rute)
        def beskyttet(*args, **kwargs):
            # Markerer requesten, så audit-loggen også skriver afviste forsøg.
            g.beskyttet = True
            header = request.headers.get("Authorization", "")
            if not header.startswith("Bearer "):
                return _afvis(401, "Mangler API-nøgle")
            rolle = _rolle_for_noegle(header.removeprefix("Bearer ").strip())
            if rolle is None:
                return _afvis(401, "Ugyldig API-nøgle")
            if rolle not in tilladte_roller:
                return _afvis(403, "Rollen har ikke adgang til denne handling")
            # Rollen gemmes på requesten, så audit-loggen senere kan skrive, hvem der gjorde hvad.
            g.rolle = rolle
            return rute(*args, **kwargs)

        return beskyttet

    return dekorator


def _afvis(statuskode: int, besked: str):
    svar = jsonify(fejl="IkkeAutoriseret" if statuskode == 401 else "IngenAdgang", besked=besked)
    svar.status_code = statuskode
    if statuskode == 401:
        svar.headers["WWW-Authenticate"] = "Bearer"
    return svar
