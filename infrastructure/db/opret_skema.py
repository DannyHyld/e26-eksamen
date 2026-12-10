"""Opretter tabellerne fra schema.sql.

Kør den efter docker compose up:  python -m infrastructure.db.opret_skema
Integrationstestene kalder opret_skema() selv, så CI altid tester mod det aktuelle skema.
"""

from pathlib import Path

from pymysql.connections import Connection

from infrastructure.database import connect

SKEMA = Path(__file__).with_name("schema.sql")


def _saetninger(sql: str) -> list[str]:
    # PyMySQL kører kun én SQL-sætning ad gangen, så filen deles op ved semikolon.
    uden_kommentarer = "\n".join(
        linje for linje in sql.splitlines() if not linje.strip().startswith("--")
    )
    return [s.strip() for s in uden_kommentarer.split(";") if s.strip()]


def opret_skema(connection: Connection) -> None:
    with connection.cursor() as cursor:
        for saetning in _saetninger(SKEMA.read_text(encoding="utf-8")):
            cursor.execute(saetning)
    connection.commit()


if __name__ == "__main__":
    # Lokalt ligger adgangskoderne i .env. I Docker og Azure er de sat som miljøvariabler,
    # og python-dotenv er kun en udviklingspakke. Derfor bruges den kun, hvis den findes.
    try:
        from dotenv import load_dotenv
    except ImportError:
        pass
    else:
        load_dotenv()
    forbindelse = connect()
    try:
        opret_skema(forbindelse)
    finally:
        forbindelse.close()
    print("Skemaet er oprettet.")
