"""Simulerer searcherens arbejde, så Power BI-dashboardet har data at vise.

Kør den:  python -m bi.simuler_aktivitet

Hver af de syntetiske opgaver i data/synthetic/opgaver.json bliver oprettet og matchet med
ML-modellen. Derefter afviser searcheren 0 til 2 kandidater med en årsag, og shortlisten
godkendes efter 20 til 240 minutter. Alt bruger de rigtige use cases, så domænets regler gælder.
Seed og datoer er faste, så kørslen giver det samme hver gang på de samme profiler.
"""

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pymysql.connections import Connection

from application.fejl import IngenEgnedeKandidaterFejl
from application.match import shortlister as use_cases
from domain.match.match_ranker_service import MatchRankerService
from infrastructure.ml.ml_scorer import MLMatchScorer
from infrastructure.repositories.aktive_profiler import MySQLAktiveProfiler
from infrastructure.repositories.opgave_repository import MySQLOpgaveRepository
from infrastructure.repositories.shortlist_repository import MySQLShortlistRepository
from ml.train_and_evaluate import SEED, _til_kravprofil

OPGAVER = Path(__file__).resolve().parents[1] / "data" / "synthetic" / "opgaver.json"
START = datetime(2026, 11, 2, 8, 30, tzinfo=UTC)
AARSAGER = (
    "For lidt hands-on erfaring i rollen",
    "Mangler erfaring fra branchen",
    "Ikke ledig i perioden",
    "Teknologien er brugt for længe siden",
    "Timeprisen passer ikke til budgettet",
)


def simuler(forbindelse: Connection, opgaver: list[dict] | None = None) -> dict[str, int]:
    opgaver = json.loads(OPGAVER.read_text(encoding="utf-8")) if opgaver is None else opgaver
    tilfaeldig = random.Random(SEED)
    ranker = MatchRankerService(MLMatchScorer())
    opgave_repo = MySQLOpgaveRepository(forbindelse)
    profiler = MySQLAktiveProfiler(forbindelse)
    shortlister = MySQLShortlistRepository(forbindelse)
    resultat = {"opgaver": 0, "godkendte": 0, "afvisninger": 0, "uden_kandidater": 0}
    for nr, data in enumerate(opgaver):
        oprettet = START + timedelta(days=nr // 2, hours=nr % 2 * 3)
        opgave = use_cases.opret_opgave(
            opgave_repo,
            data["titel"],
            _til_kravprofil(data),
            oprettet,
            beskrivelse=data.get("opgave_tekst", ""),
        )
        resultat["opgaver"] += 1
        try:
            shortlist, _, _ = use_cases.koer_match(
                opgave_repo, profiler, shortlister, ranker, opgave.id, oprettet
            )
        except IngenEgnedeKandidaterFejl:
            resultat["uden_kandidater"] += 1
            continue
        kandidater = [k.konsulent_id for k in shortlist.kandidater]
        antal_afvist = min(tilfaeldig.choice((0, 0, 1, 1, 2)), len(kandidater) - 1)
        for minut, konsulent_id in enumerate(tilfaeldig.sample(kandidater, antal_afvist), 1):
            use_cases.afvis_kandidat(
                shortlister,
                shortlist.id,
                konsulent_id,
                tilfaeldig.choice(AARSAGER),
                oprettet + timedelta(minutes=10 * minut),
            )
            resultat["afvisninger"] += 1
        godkendt = oprettet + timedelta(minutes=tilfaeldig.randint(20, 240))
        use_cases.godkend_shortlist(shortlister, profiler, shortlist.id, "searcher", godkendt)
        resultat["godkendte"] += 1
    return resultat


if __name__ == "__main__":
    from infrastructure.database import connect
    from infrastructure.jobs import indlaes_miljoe

    indlaes_miljoe()
    forbindelse = connect()
    try:
        print(simuler(forbindelse))
    finally:
        forbindelse.close()
