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


# Kolonner, der er kommet til efter første version. CREATE TABLE IF NOT EXISTS ændrer ikke en
# tabel, der allerede findes, så de tilføjes her, hvis de mangler.
_NYE_KOLONNER = (
    ("cv_kilder", "renset_tekst", "ALTER TABLE cv_kilder ADD COLUMN renset_tekst MEDIUMTEXT NULL"),
)


def opret_skema(connection: Connection) -> None:
    with connection.cursor() as cursor:
        for saetning in _saetninger(SKEMA.read_text(encoding="utf-8")):
            cursor.execute(saetning)
        for tabel, kolonne, tilfoej in _NYE_KOLONNER:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.COLUMNS"
                " WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
                (tabel, kolonne),
            )
            if cursor.fetchone()[0] == 0:
                cursor.execute(tilfoej)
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
