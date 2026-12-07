import pytest

from infrastructure.database import connect

# Kræver en kørende MySQL: lokalt fra docker compose, i CI fra workflowets service.
pytestmark = pytest.mark.integration


def test_forbinder_til_mysql():
    connection = connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            assert cursor.fetchone() == (1,)
    finally:
        connection.close()
