"""API-tests af webudgaven på /demo. Ingen database: siden er statisk og kræver ikke login.

Testene bruger egne små filer i en midlertidig mappe, så de ikke afhænger af selve webudgaven.
Den sidste test tjekker de rigtige filer og springes over, indtil webudgaven er lagt ind.
"""

import pytest

from api.demo import DEMO_MAPPE, FILER


@pytest.fixture
def demo(app, tmp_path):
    (tmp_path / "index.html").write_text(
        '<!DOCTYPE html><title>Demo</title><script src="mock_demo.js"></script>', encoding="utf-8"
    )
    (tmp_path / "mock_demo.js").write_text("window.__WEB_DEMO = true;", encoding="utf-8")
    (tmp_path / "hemmelig.txt").write_text("må ikke udleveres", encoding="utf-8")
    app.config["DEMO_MAPPE"] = tmp_path
    return app.test_client()


def test_demo_uden_skraastreg_sendes_videre_til_demo_med_skraastreg(demo):
    svar = demo.get("/demo")

    assert svar.status_code == 308
    assert svar.headers["Location"].endswith("/demo/")


def test_demo_viser_siden_uden_login(demo):
    svar = demo.get("/demo/")

    assert svar.status_code == 200
    assert svar.mimetype == "text/html"
    assert b"<title>Demo</title>" in svar.data


def test_demo_henter_mock_scriptet(demo):
    svar = demo.get("/demo/mock_demo.js")

    assert svar.status_code == 200
    assert svar.mimetype in ("text/javascript", "application/javascript")
    assert b"__WEB_DEMO" in svar.data


def test_demo_maa_ikke_kalde_andre_adresser(demo):
    svar = demo.get("/demo/")

    assert "connect-src 'none'" in svar.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in svar.headers["Content-Security-Policy"]
    assert svar.headers["X-Content-Type-Options"] == "nosniff"
    assert "Set-Cookie" not in svar.headers


@pytest.mark.parametrize(
    "adresse",
    [
        "/demo/hemmelig.txt",
        "/demo/app.py",
        "/demo/..%2Fapp.py",
        "/demo/%2e%2e/app.py",
        "/demo/../api/app.py",
        "/demo/index.html/",
    ],
)
def test_demo_udleverer_kun_de_kendte_filer(demo, adresse):
    assert demo.get(adresse).status_code == 404


def test_demo_kan_kun_laeses(demo):
    assert demo.post("/demo/").status_code == 405


def test_demo_giver_404_naar_webudgaven_mangler(app, tmp_path):
    app.config["DEMO_MAPPE"] = tmp_path / "findes-ikke"

    assert app.test_client().get("/demo/").status_code == 404


@pytest.mark.skipif(
    not (DEMO_MAPPE / "index.html").is_file(), reason="Webudgaven er ikke lagt ind endnu"
)
def test_webudgaven_ligger_i_repoet_og_henter_kun_egne_filer():
    for navn in FILER:
        assert (DEMO_MAPPE / navn).is_file(), navn
    side = (DEMO_MAPPE / "index.html").read_text(encoding="utf-8")
    assert 'src="mock_demo.js"' in side
    # Censor skal kunne se, at svarene er faste, og siden må ikke hente noget udefra.
    assert "Webudgave til censor" in side + (DEMO_MAPPE / "mock_demo.js").read_text("utf-8")
    assert "http://" not in side
    assert "https://" not in side
