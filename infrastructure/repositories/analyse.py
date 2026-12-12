"""Læsemodel til analyse: tal på tværs af profiler, opgaver og shortlister.

Det er ikke forretningsregler, men optællinger, så de ligger som SQL her og ikke i domænet. Der
indgår ingen ID'er eller CV-tekst, kun antal, statusser, modelversioner og searcherens
afvisningsårsager.
"""

from statistics import median

from pymysql.connections import Connection

from infrastructure.repositories.mysql_hjaelp import transaktion


def hent_oversigt(connection: Connection) -> dict:
    with transaktion(connection) as cursor:
        cursor.execute("SELECT status, COUNT(*) AS antal FROM konsulentprofiler GROUP BY status")
        profiler = {r["status"]: r["antal"] for r in cursor.fetchall()}
        cursor.execute("SELECT COUNT(*) AS antal FROM opgaver")
        opgaver = cursor.fetchone()["antal"]
        cursor.execute("SELECT status, COUNT(*) AS antal FROM shortlister GROUP BY status")
        shortlister = {r["status"]: r["antal"] for r in cursor.fetchall()}
        cursor.execute(
            "SELECT beslutning, COUNT(*) AS antal FROM shortlist_kandidater GROUP BY beslutning"
        )
        beslutninger = {r["beslutning"]: r["antal"] for r in cursor.fetchall()}
        cursor.execute(
            "SELECT afvisnings_aarsag AS aarsag, COUNT(*) AS antal FROM shortlist_kandidater"
            " WHERE afvisnings_aarsag IS NOT NULL GROUP BY afvisnings_aarsag"
            " ORDER BY antal DESC, aarsag LIMIT 10"
        )
        aarsager = [{"aarsag": r["aarsag"], "antal": r["antal"]} for r in cursor.fetchall()]
        cursor.execute(
            "SELECT model_version, COUNT(DISTINCT shortlist_id) AS shortlister"
            " FROM shortlist_kandidater GROUP BY model_version ORDER BY model_version"
        )
        modeller = [
            {"model_version": r["model_version"], "shortlister": r["shortlister"]}
            for r in cursor.fetchall()
        ]
        # M1: tiden fra en opgave oprettes, til dens shortlist er godkendt.
        cursor.execute(
            "SELECT TIMESTAMPDIFF(SECOND, o.oprettet, s.godkendt_tidspunkt) AS sekunder"
            " FROM shortlister s JOIN opgaver o ON o.id = s.opgave_id"
            " WHERE s.status = 'godkendt'"
        )
        varigheder = [r["sekunder"] / 60 for r in cursor.fetchall()]
    return {
        "konsulenter": {s: profiler.get(s, 0) for s in ("aktiv", "inaktiv", "frameldt")},
        "opgaver": opgaver,
        "shortlister": {s: shortlister.get(s, 0) for s in ("aaben", "godkendt")},
        "kandidater": {b: beslutninger.get(b, 0) for b in ("foreslaaet", "afvist", "godkendt")},
        "afvisningsaarsager": aarsager,
        "modelversioner": modeller,
        "m1_median_minutter_til_godkendt_shortlist": (
            round(median(varigheder), 1) if varigheder else None
        ),
    }
