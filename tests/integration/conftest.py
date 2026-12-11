"""Fælles opsætning af integrationstestene. Kræver en kørende MySQL.

Lokalt kommer MySQL fra docker compose. I CI kommer den fra workflowets service.
Hver test starter med det aktuelle skema og tomme tabeller, så testene ikke påvirker hinanden.
"""

import pytest

from infrastructure.database import connect
from infrastructure.db.opret_skema import opret_skema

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


@pytest.fixture
def forbindelse():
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
