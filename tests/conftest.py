"""Fælles opsætning for alle tests.

Fixtures med database kræver en kørende MySQL: lokalt fra docker compose, i CI fra
workflowets service. Hver test, der bruger dem, starter med det aktuelle skema og tomme
tabeller, så testene ikke påvirker hinanden.
"""

import os
import re
import urllib.request

import pymysql
import pytest
from dotenv import load_dotenv

from infrastructure.database import connect
from infrastructure.db.opret_skema import opret_skema

# Lokalt ligger adgangskoderne i .env. I CI sætter workflowet dem som miljøvariabler,
# og load_dotenv overskriver ikke variabler, der allerede er sat.
load_dotenv()

# I CI er databasen en tom service-container, der smides væk bagefter. Lokalt kører testene
# mod en separat testdatabase, så de ikke tømmer de data, man selv har indlæst.
_I_CI = os.environ.get("CI") == "true"
if not _I_CI:
    os.environ["MYSQL_DATABASE"] = os.environ.get(
        "MYSQL_TEST_DATABASE", f"{os.environ.get('MYSQL_DATABASE', 'eksamen')}_test"
    )

# Rækkefølgen er ligegyldig, fordi fremmednøglerne er slået fra, mens tabellerne tømmes.
_TOEM_TABELLER = (
    "SET FOREIGN_KEY_CHECKS = 0",
    "TRUNCATE TABLE kompetenceerfaringer",
    "TRUNCATE TABLE konsulentprofiler",
    "TRUNCATE TABLE cv_kilder",
    "TRUNCATE TABLE shortlist_kandidater",
    "TRUNCATE TABLE shortlister",
    "TRUNCATE TABLE opgaver",
    "TRUNCATE TABLE domaenehaendelser",
    "TRUNCATE TABLE audit_log",
    "SET FOREIGN_KEY_CHECKS = 1",
)


@pytest.fixture(autouse=True)
def _ingen_rigtig_llm(monkeypatch):
    """En lokal .env kan slå trin 2 til med en rigtig nøgle. Ingen test må kalde udbyderen.

    Trin 2 er derfor slået fra, nøglen er fjernet, og urlopen fejler. En test, der har brug
    for en LLM eller for urlopen, sætter selv en falsk ind.
    """
    monkeypatch.setenv("LLM_UDBYDER", "ingen")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("V3_UDBYDER", "ingen")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    def _intet_netvaerk(*args, **kwargs):
        raise RuntimeError("En test må ikke kalde netværket")

    monkeypatch.setattr(urllib.request, "urlopen", _intet_netvaerk)


@pytest.fixture(scope="session", autouse=True)
def _testdatabase():
    """Opretter testdatabasen lokalt første gang og giver app-brugeren adgang til den."""
    navn = os.environ["MYSQL_DATABASE"]
    if _I_CI or not re.fullmatch(r"\w+_test", navn):
        return
    try:
        root = pymysql.connect(
            host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
            port=int(os.environ.get("MYSQL_PORT", "3306")),
            user="root",
            password=os.environ["MYSQL_ROOT_PASSWORD"],
            connect_timeout=5,
        )
    except KeyError, pymysql.err.OperationalError:
        # Ingen MySQL eller ingen root-adgang. Tests uden database kan stadig køre.
        return
    with root.cursor() as cursor:
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{navn}`")
        cursor.execute(
            f"GRANT ALL PRIVILEGES ON `{navn}`.* TO %s@'%%'", (os.environ["MYSQL_USER"],)
        )
    root.close()


@pytest.fixture
def forbindelse():
    navn = os.environ["MYSQL_DATABASE"]
    if not (_I_CI or navn.endswith("_test")):
        # Værn: fixturen tømmer alle tabeller og må aldrig ramme en database med rigtige data.
        pytest.exit(f"Testene tømmer tabellerne og må kun køre mod en testdatabase, ikke {navn}.")
    connection = connect()
    opret_skema(connection)
    with connection.cursor() as cursor:
        for saetning in _TOEM_TABELLER:
            cursor.execute(saetning)
    connection.commit()
    yield connection
    connection.close()


@pytest.fixture
def anden_forbindelse(forbindelse):
    """En ekstra forbindelse, der spiller en anden request, som arbejder på samme tid."""
    connection = connect()
    yield connection
    connection.close()
