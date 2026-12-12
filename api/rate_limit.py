"""Rate limiting: højst et antal kald i minuttet pr. IP-adresse, ellers 429.

Grænsen beskytter især mod, at nogen gætter API-nøgler ved at prøve mange. Tællerne ligger i
hukommelsen i hver Gunicorn-worker, så med to workers er den reelle grænse op til dobbelt så
høj. I drift hører grænsen hjemme i en gateway foran app'en, fx Azure API Management. Det står i
rapporten som en kendt begrænsning.
"""

import os
import threading
import time
from collections.abc import Callable

from flask import Flask, Response, current_app, jsonify, request

_UNDTAGET = ("/health", "/ready")


class Begraenser:
    """Fast vindue på 60 sekunder pr. klient. Uret kommer udefra, så testene styrer tiden."""

    def __init__(self, maks_pr_minut: int, ur: Callable[[], float] = time.monotonic) -> None:
        self._maks = maks_pr_minut
        self._ur = ur
        self._taeller: dict[str, tuple[int, int]] = {}
        self._ryddet_vindue = -1
        self._laas = threading.Lock()

    def tillad(self, klient: str) -> tuple[bool, int]:
        """Returnerer, om kaldet må komme igennem, og ellers hvor mange sekunder der skal ventes."""
        with self._laas:
            nu = self._ur()
            vindue = int(nu // 60)
            start, antal = self._taeller.get(klient, (vindue, 0))
            if start != vindue:
                antal = 0
            if antal >= self._maks:
                return False, max(1, 60 - int(nu % 60))
            self._taeller[klient] = (vindue, antal + 1)
            if len(self._taeller) > 10_000 and self._ryddet_vindue != vindue:
                # Gamle vinduer ryddes højst én gang pr. minut, så oprydningen ikke kører ved
                # hvert kald, når der er mange klienter.
                self._taeller = {k: v for k, v in self._taeller.items() if v[0] == vindue}
                self._ryddet_vindue = vindue
            return True, 0


def registrer_rate_limit(app: Flask) -> None:
    app.extensions["rate_limit"] = Begraenser(int(os.environ.get("RATE_LIMIT_PR_MINUT", "120")))

    @app.before_request
    def begraens() -> Response | None:
        if request.method == "OPTIONS" or request.path in _UNDTAGET:
            return None
        # remote_addr og ikke første led i X-Forwarded-For, som klienten selv kan sætte. Bag
        # Azure-ingressen sætter ProxyFix i create_app remote_addr til det led, ingressen tilføjede.
        klient = request.remote_addr or "ukendt"
        tilladt, vent = current_app.extensions["rate_limit"].tillad(klient)
        if tilladt:
            return None
        svar = jsonify(fejl="ForMangeKald", besked="For mange kald. Prøv igen om lidt.")
        svar.status_code = 429
        svar.headers["Retry-After"] = str(vent)
        return svar
