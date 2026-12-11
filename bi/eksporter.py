"""Eksporterer stjerneskemaets views til CSV, som Power BI Desktop kan indlæse.

Kør den:  python -m bi.eksporter [mappe]

Uden argument skrives filerne til bi/eksport. Semikolon og UTF-8 med BOM, så de også åbner
rigtigt i dansk Excel.
"""

import csv
import sys
from pathlib import Path

from pymysql.connections import Connection

from infrastructure.database import connect
from infrastructure.repositories.mysql_hjaelp import transaktion

VIEWS = ("bi_fakta_kandidat", "bi_fakta_shortlist", "bi_dim_opgave", "bi_dim_kompetence")
_STANDARD_MAPPE = Path(__file__).resolve().parent / "eksport"


def eksporter(forbindelse: Connection, mappe: Path = _STANDARD_MAPPE) -> dict[str, int]:
    mappe.mkdir(parents=True, exist_ok=True)
    antal = {}
    for view in VIEWS:
        with transaktion(forbindelse) as cursor:
            cursor.execute(f"SELECT * FROM {view}")  # nosec B608 - navnet kommer fra VIEWS
            raekker = cursor.fetchall()
            kolonner = [k[0] for k in cursor.description]
        with (mappe / f"{view}.csv").open("w", encoding="utf-8-sig", newline="") as fil:
            skriver = csv.writer(fil, delimiter=";")
            skriver.writerow(kolonner)
            skriver.writerows([r[k] for k in kolonner] for r in raekker)
        antal[view] = len(raekker)
    return antal


if __name__ == "__main__":
    from infrastructure.jobs import indlaes_miljoe

    indlaes_miljoe()
    mappe = Path(sys.argv[1]) if len(sys.argv) > 1 else _STANDARD_MAPPE
    forbindelse = connect()
    try:
        for view, antal in eksporter(forbindelse, mappe).items():
            print(f"{view}: {antal} rækker")
    finally:
        forbindelse.close()
