"""Webudgaven af prototypen til censor på /demo.

Siden er statisk og kører uden login, ligesom /health. Den kalder ikke API'et og sender intet
ud af browseren: alle data er syntetiske og ligger i filerne, og svarene fra trin 2 er de gemte
svar fra V3-forsøget. Derfor må den være offentlig, mens alle API-ruter kræver en nøgle.

Kun filerne i FILER udleveres. Et navn, der ikke står på listen, giver 404, så en adresse
aldrig kan pege uden for mappen.

Ruten skrives ikke i audit_log, fordi den ikke er beskyttet, men rate limiting gælder som for
API'et. Filerne er bygget af prototypens byggescripts i vaultet og kopieret hertil uændret. De
er genererede og ikke skrevet i hånden.
"""

from pathlib import Path

from flask import Blueprint, Response, abort, current_app, redirect, send_from_directory

demo_bp = Blueprint("demo", __name__)

DEMO_MAPPE = Path(__file__).parent / "demo_filer"
FILER = frozenset({"index.html", "mock_demo.js"})

# Siden må kun hente sine egne filer og må ikke kalde andre adresser (connect-src 'none').
# Inline script og style er nødvendige, fordi prototypen er bygget som én HTML-fil.
CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


@demo_bp.get("/demo")
def demo_uden_skraastreg():
    # Siden henter mock_demo.js med en relativ adresse, som kun virker under /demo/.
    return redirect("/demo/", code=308)


@demo_bp.get("/demo/")
def demo_forside():
    return _udlever("index.html")


@demo_bp.get("/demo/<navn>")
def demo_fil(navn: str):
    if navn not in FILER:
        abort(404)
    return _udlever(navn)


def _udlever(navn: str) -> Response:
    mappe = Path(current_app.config.get("DEMO_MAPPE", DEMO_MAPPE))
    if not (mappe / navn).is_file():
        abort(404)
    svar = send_from_directory(mappe, navn, max_age=300)
    svar.headers["Content-Security-Policy"] = CSP
    svar.headers["X-Content-Type-Options"] = "nosniff"
    svar.headers["Referrer-Policy"] = "no-referrer"
    return svar
