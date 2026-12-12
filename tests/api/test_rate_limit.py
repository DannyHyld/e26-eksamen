"""API-tests af rate limiting. Uret er fast, så testene styrer vinduet."""

from api.rate_limit import Begraenser


class Ur:
    def __init__(self) -> None:
        self.nu = 1_000.0

    def __call__(self) -> float:
        return self.nu


def med_graense(app, maks: int) -> Ur:
    ur = Ur()
    app.extensions["rate_limit"] = Begraenser(maks, ur=ur)
    return ur


def test_kald_over_graensen_giver_429_med_retry_after(app, klient):
    med_graense(app, 2)

    svar = [klient.get("/test/kun-searcher") for _ in range(3)]

    assert [s.status_code for s in svar] == [401, 401, 429]
    assert svar[2].get_json()["fejl"] == "ForMangeKald"
    assert int(svar[2].headers["Retry-After"]) > 0


def test_et_nyt_minut_giver_nye_kald(app, klient):
    ur = med_graense(app, 1)
    klient.get("/test/kun-searcher")

    ur.nu += 60

    assert klient.get("/test/kun-searcher").status_code == 401


def test_health_ready_og_preflight_taeller_ikke_med(app, klient):
    med_graense(app, 1)

    statuskoder = [klient.get("/health").status_code for _ in range(3)]
    statuskoder += [klient.options("/konsulenter").status_code for _ in range(3)]

    assert statuskoder == [200] * 6


def test_graensen_gaelder_pr_klient():
    begraenser = Begraenser(1, ur=Ur())

    assert begraenser.tillad("10.0.0.1")[0]
    assert begraenser.tillad("10.0.0.2")[0]
    assert not begraenser.tillad("10.0.0.1")[0]


def test_en_falsk_adresse_forrest_i_x_forwarded_for_omgaar_ikke_graensen(app, klient):
    med_graense(app, 2)
    # Ingressen tilføjer klientens rigtige adresse sidst. Det første led kan klienten selv skrive.
    headers = [{"X-Forwarded-For": f"10.9.9.{nr}, 203.0.113.5"} for nr in range(3)]

    statuskoder = [klient.get("/test/kun-searcher", headers=h).status_code for h in headers]

    assert statuskoder == [401, 401, 429]


def test_to_rigtige_klienter_har_hver_sin_graense(app, klient):
    med_graense(app, 1)

    foerste = klient.get("/test/kun-searcher", headers={"X-Forwarded-For": "203.0.113.5"})
    anden = klient.get("/test/kun-searcher", headers={"X-Forwarded-For": "203.0.113.6"})

    assert (foerste.status_code, anden.status_code) == (401, 401)
