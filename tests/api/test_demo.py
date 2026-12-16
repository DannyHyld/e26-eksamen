"""API-tests af webudgaven på /demo. Ingen database: siden er statisk og kræver ikke login.

De fleste test bruger små filer i en midlertidig mappe, så de tester routen og ikke indholdet.
De sidste test henter de rigtige filer gennem routen, så en manglende eller flyttet fil giver rødt.
"""

import re

import pytest

from api.demo import CSP, DEMO_MAPPE, FILER
from tests.api.conftest import bearer
from tests.api.test_rate_limit import med_graense


@pytest.fixture
def demo(app, tmp_path):
    (tmp_path / "index.html").write_text(
        '<!DOCTYPE html><title>Demo</title><script src="mock_demo.js"></script>', encoding="utf-8"
    )
    (tmp_path / "mock_demo.js").write_text("window.__WEB_DEMO = true;", encoding="utf-8")
    (tmp_path / "hemmelig.txt").write_text("må ikke udleveres", encoding="utf-8")
    (tmp_path / ".env").write_text("må ikke udleveres", encoding="utf-8")
    app.config["DEMO_MAPPE"] = tmp_path
    return app.test_client()


def test_demo_uden_skraastreg_sendes_videre_til_demo_med_skraastreg(demo):
    svar = demo.get("/demo")

    assert svar.status_code == 308
    assert svar.headers["Location"].endswith("/demo/")


@pytest.mark.parametrize("adresse", ["/demo/", "/demo/index.html"])
def test_demo_viser_siden_uden_login(demo, adresse):
    svar = demo.get(adresse)

    assert svar.status_code == 200
    assert svar.mimetype == "text/html"
    assert b"<title>Demo</title>" in svar.data


def test_demo_henter_mock_scriptet(demo):
    svar = demo.get("/demo/mock_demo.js")

    assert svar.status_code == 200
    assert svar.mimetype in ("text/javascript", "application/javascript")
    assert b"__WEB_DEMO" in svar.data


def test_demo_ignorerer_en_ugyldig_noegle(demo):
    # Siden har ingen login, så en forkert nøgle må hverken give 401 eller ændre svaret.
    assert demo.get("/demo/", headers=bearer("forkert-noegle")).status_code == 200


def test_api_ruter_kraever_stadig_noegle_ved_siden_af_demo(demo):
    assert demo.get("/demo/").status_code == 200
    assert demo.get("/test/kun-searcher").status_code == 401


@pytest.mark.parametrize("adresse", ["/demo/", "/demo/mock_demo.js"])
def test_demo_har_sikkerhedsheaders_paa_begge_filer(demo, adresse):
    svar = demo.get(adresse)

    # 'unsafe-inline' er bevidst: prototypen er én HTML-fil med inline script og style.
    assert svar.headers["Content-Security-Policy"] == CSP
    assert "default-src 'none'" in CSP
    assert "connect-src 'none'" in CSP
    assert "form-action 'none'" in CSP
    assert svar.headers["X-Content-Type-Options"] == "nosniff"
    assert svar.headers["Referrer-Policy"] == "no-referrer"
    assert "Set-Cookie" not in svar.headers


def test_gentagne_kald_giver_samme_svar(demo):
    foerste, andet = demo.get("/demo/"), demo.get("/demo/")

    assert (foerste.status_code, andet.status_code) == (200, 200)
    assert foerste.data == andet.data
    assert foerste.headers["Cache-Control"] == andet.headers["Cache-Control"]


def test_kendt_version_giver_304(demo):
    etag = demo.get("/demo/").headers["ETag"]

    assert demo.get("/demo/", headers={"If-None-Match": etag}).status_code == 304


@pytest.mark.parametrize(
    "adresse",
    [
        "/demo/hemmelig.txt",
        "/demo/.env",
        "/demo/app.py",
        "/demo/Index.html",
        "/demo/INDEX.HTML",
        "/demo/index.html%00",
        "/demo/index.html%20",
        "/demo/..%2Fapp.py",
        "/demo/%2e%2e/app.py",
        "/demo/../api/app.py",
        "/demo/index.html/",
    ],
)
def test_demo_udleverer_kun_de_kendte_filer(demo, adresse):
    assert demo.get(adresse).status_code == 404


@pytest.mark.parametrize("metode", ["post", "put", "delete"])
@pytest.mark.parametrize("adresse", ["/demo", "/demo/", "/demo/mock_demo.js"])
def test_demo_kan_kun_laeses(demo, metode, adresse):
    # Appens fælles fejlhåndtering svarer 405 som JSON uden Allow-header, også for API'et.
    assert getattr(demo, metode)(adresse).status_code == 405


def test_head_giver_200_uden_indhold(demo):
    svar = demo.head("/demo/")

    assert svar.status_code == 200
    assert svar.data == b""


def test_demo_giver_404_naar_mappen_mangler(app, tmp_path):
    app.config["DEMO_MAPPE"] = tmp_path / "findes-ikke"

    assert app.test_client().get("/demo/").status_code == 404


def test_demo_giver_404_naar_en_fil_mangler(app, tmp_path):
    (tmp_path / "index.html").write_text("<!DOCTYPE html>", encoding="utf-8")
    app.config["DEMO_MAPPE"] = tmp_path
    klient = app.test_client()

    assert klient.get("/demo/").status_code == 200
    assert klient.get("/demo/mock_demo.js").status_code == 404


def test_rate_limiting_gaelder_ogsaa_demo(app, demo):
    ur = med_graense(app, 1)

    svar = [demo.get("/demo/") for _ in range(2)]

    assert [s.status_code for s in svar] == [200, 429]
    assert int(svar[1].headers["Retry-After"]) > 0
    ur.nu += 60
    assert demo.get("/demo/").status_code == 200


# Adresser, der peger ud af siden: http(s), protokolrelative //host og HTML i data:.
UDEFRA = re.compile(
    r"""(?:src|href|action)\s*=\s*["']?\s*(?:https?:|//|data:text/html)"""
    r"""|url\(\s*["']?\s*(?:https?:|//)|@import|\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon""",
    re.IGNORECASE,
)


@pytest.fixture
def rigtig(app):
    app.config["DEMO_MAPPE"] = DEMO_MAPPE
    return app.test_client()


def test_de_rigtige_filer_ligger_i_repoet():
    assert {p.name for p in DEMO_MAPPE.iterdir() if p.is_file()} == FILER


def test_den_rigtige_side_og_dens_script_hentes_gennem_routen(rigtig):
    side = rigtig.get("/demo/")
    script = rigtig.get("/demo/mock_demo.js")

    assert (side.status_code, script.status_code) == (200, 200)
    assert side.headers["Content-Security-Policy"] == CSP
    # Siden henter scriptet relativt, og censor skal kunne se, at svarene er faste.
    assert b'src="mock_demo.js"' in side.data
    assert "Webudgave til censor" in script.get_data(as_text=True)


@pytest.mark.parametrize("navn", sorted(FILER))
def test_de_rigtige_filer_henter_intet_udefra(navn):
    tekst = (DEMO_MAPPE / navn).read_text(encoding="utf-8")

    assert UDEFRA.findall(tekst) == []
