"""Unit-tests af forbindelsesindstillingerne. pymysql.connect erstattes, så intet forbinder."""

import pytest

import infrastructure.database as database


@pytest.fixture
def indstillinger(monkeypatch):
    fanget = {}
    monkeypatch.setattr(database.pymysql, "connect", lambda **kw: fanget.update(kw))
    for navn, vaerdi in {
        "MYSQL_HOST": "db.example.com",
        "MYSQL_USER": "app",
        "MYSQL_PASSWORD": "test-adgangskode",
        "MYSQL_DATABASE": "eksamen",
    }.items():
        monkeypatch.setenv(navn, vaerdi)
    return fanget


def test_uden_ca_bruges_ingen_tls(indstillinger, monkeypatch):
    monkeypatch.delenv("MYSQL_SSL_CA", raising=False)

    database.connect()

    assert "ssl_ca" not in indstillinger


def test_med_ca_kraeves_tls_med_tjek_af_certifikat_og_vaertsnavn(indstillinger, monkeypatch):
    monkeypatch.setenv("MYSQL_SSL_CA", "/etc/ssl/certs/ca-certificates.crt")

    database.connect()

    assert indstillinger["ssl_ca"] == "/etc/ssl/certs/ca-certificates.crt"
    assert indstillinger["ssl_verify_cert"] is True
    assert indstillinger["ssl_verify_identity"] is True
