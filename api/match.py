"""Endpoints for opgaver og shortlister. Ruterne oversætter kun mellem HTTP og use cases."""

from datetime import UTC, datetime
from uuid import UUID

from flask import Blueprint, current_app, g, jsonify, request

from api.db import db
from api.sikkerhed import kraev_rolle
from application.match import shortlister as use_cases
from domain.match.match_ranker_service import MatchRankerService
from domain.match.shortlist import METODE_V2, METODE_V3, Shortlist
from domain.match.value_objects import OpgaveKravprofil, SkalKrav, SkalKravType
from domain.ports import KandidatVurderingPort
from infrastructure.llm.kandidat_vurdering import LLMKandidatVurdering
from infrastructure.llm.v3_vurdering import V3KandidatVurdering
from infrastructure.repositories.aktive_profiler import MySQLAktiveProfiler
from infrastructure.repositories.cv_tekst_repository import MySQLCVTekster
from infrastructure.repositories.opgave_repository import MySQLOpgaveRepository
from infrastructure.repositories.shortlist_repository import MySQLShortlistRepository

match_bp = Blueprint("match", __name__)

# Svarer til kolonnen opgaver.beskrivelse (TEXT), med god margen.
MAKS_BESKRIVELSE = 10_000


@match_bp.post("/opgaver")
@kraev_rolle("searcher")
def opret_opgave():
    data = _json()
    opgave = use_cases.opret_opgave(
        MySQLOpgaveRepository(db()),
        _tekst(data, "titel", maks=120),
        _kravprofil(data),
        _nu(),
        beskrivelse=_valgfri_tekst(data, "beskrivelse", maks=MAKS_BESKRIVELSE),
    )
    g.ressource = ("Opgave", opgave.id)
    return jsonify(opgave_id=str(opgave.id)), 201


@match_bp.post("/opgaver/<uuid:opgave_id>/match")
@kraev_rolle("searcher")
def koer_match(opgave_id: UUID):
    """Valgfri krop: {"metode": "ml" | "ml+v2" | "ml+v3"}. Uden metode virker kaldet som før:
    V2, når den er slået til, ellers ML alene. Svaret viser både den ønskede og den metode, der
    faktisk leverede listen, og årsagen, når de er forskellige."""
    g.ressource = ("Opgave", opgave_id)
    metode, ikke_slaaet_til = use_cases.vaelg_metode(_oensket_metode(), _slaaet_til())
    udfald = use_cases.koer_match_med_metode(
        MySQLOpgaveRepository(db()),
        MySQLAktiveProfiler(db()),
        MySQLShortlistRepository(db()),
        MatchRankerService(current_app.extensions["match_scorer"]),
        opgave_id,
        _nu(),
        metode_oensket=metode,
        vurdering=None if ikke_slaaet_til else _vurdering(metode),
        ikke_slaaet_til=ikke_slaaet_til,
    )
    svar = _som_json(udfald.shortlist)
    svar["metode_oensket"] = udfald.metode_oensket
    svar["metode_aarsag"] = udfald.metode_aarsag
    return jsonify(svar), 201 if udfald.ny else 200


@match_bp.get("/shortlister/<uuid:shortlist_id>")
@kraev_rolle("searcher")
def vis_shortlist(shortlist_id: UUID):
    g.ressource = ("Shortlist", shortlist_id)
    return jsonify(
        _som_json(use_cases.hent_shortlist(MySQLShortlistRepository(db()), shortlist_id))
    )


@match_bp.post("/shortlister/<uuid:shortlist_id>/godkend")
@kraev_rolle("searcher")
def godkend(shortlist_id: UUID):
    g.ressource = ("Shortlist", shortlist_id)
    # Nøglerne er pr. rolle, ikke pr. person, så rollen er det ID, der kan gemmes i dag.
    shortlist = use_cases.godkend_shortlist(
        MySQLShortlistRepository(db()), MySQLAktiveProfiler(db()), shortlist_id, g.rolle, _nu()
    )
    return jsonify(_som_json(shortlist))


@match_bp.post("/shortlister/<uuid:shortlist_id>/afvis")
@kraev_rolle("searcher")
def afvis(shortlist_id: UUID):
    g.ressource = ("Shortlist", shortlist_id)
    data = _json()
    aarsag = data.get("aarsag") if isinstance(data.get("aarsag"), str) else ""
    # Grænsen svarer til kolonnen afvisnings_aarsag. Ellers ville MySQL give en 500-fejl.
    if len(aarsag.strip()) > 255:
        raise ValueError("aarsag må højst være 255 tegn")
    shortlist = use_cases.afvis_kandidat(
        MySQLShortlistRepository(db()),
        shortlist_id,
        _uuid(data, "konsulent_id"),
        # En tom årsag sendes videre, så domænet afviser den (I6) i stedet for API'et.
        aarsag,
        _nu(),
    )
    return jsonify(_som_json(shortlist))


def _oensket_metode() -> str | None:
    data = request.get_json(silent=True)
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Forventede et JSON-objekt")
    return data.get("metode")


def _slaaet_til() -> set[str]:
    slaaet_til = set()
    if current_app.extensions["llm_klient"] is not None:
        slaaet_til.add(METODE_V2)
    if current_app.extensions["v3"] is not None:
        slaaet_til.add(METODE_V3)
    return slaaet_til


def _vurdering(metode: str) -> KandidatVurderingPort | None:
    """Kobler den valgte metode til sin adapter. Valget af metode ligger i use casen."""
    if metode == METODE_V2:
        return LLMKandidatVurdering(current_app.extensions["llm_klient"], MySQLCVTekster(db()))
    if metode == METODE_V3:
        v3 = current_app.extensions["v3"]
        return V3KandidatVurdering(
            v3.klient,
            MySQLCVTekster(db()),
            samlet_frist=v3.samlet_frist,
            parallelle=v3.parallelle,
            mellemrum=v3.mellemrum,
        )
    return None


def _nu() -> datetime:
    return datetime.now(UTC)


def _json() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Forventede et JSON-objekt")
    return data


def _tekst(data: dict, felt: str, maks: int) -> str:
    vaerdi = data.get(felt)
    if not isinstance(vaerdi, str) or not vaerdi.strip():
        raise ValueError(f"{felt} skal være en tekst, der ikke er tom")
    # Grænserne svarer til kolonnebredderne i schema.sql, så for lang tekst giver 400 og
    # ikke en 500-fejl fra MySQL.
    if len(vaerdi.strip()) > maks:
        raise ValueError(f"{felt} må højst være {maks} tegn")
    return vaerdi.strip()


def _valgfri_tekst(data: dict, felt: str, maks: int) -> str:
    vaerdi = data.get(felt, "")
    if not isinstance(vaerdi, str):
        raise ValueError(f"{felt} skal være en tekst")
    if len(vaerdi.strip()) > maks:
        raise ValueError(f"{felt} må højst være {maks} tegn")
    return vaerdi.strip()


def _uuid(data: dict, felt: str) -> UUID:
    vaerdi = data.get(felt)
    if not isinstance(vaerdi, str):
        raise ValueError(f"{felt} skal være et ID")
    return UUID(vaerdi)


def _kravprofil(data: dict) -> OpgaveKravprofil:
    skal_krav = data.get("skal_krav", [])
    boer_krav = data.get("boer_krav", [])
    if not isinstance(skal_krav, list) or not all(isinstance(k, dict) for k in skal_krav):
        raise ValueError("skal_krav skal være en liste af objekter med type og vaerdi")
    if not isinstance(boer_krav, list) or not all(isinstance(b, str) for b in boer_krav):
        raise ValueError("boer_krav skal være en liste af tekster")
    return OpgaveKravprofil(
        oensket_rolle=_tekst(data, "oensket_rolle", maks=60),
        branche=_tekst(data, "branche", maks=60),
        # SkalKravType og SkalKrav kaster ValueError ved en ukendt type eller en tom værdi.
        skal_krav=frozenset(
            SkalKrav(SkalKravType(k.get("type")), str(k.get("vaerdi", ""))) for k in skal_krav
        ),
        boer_krav=frozenset(b.strip() for b in boer_krav if b.strip()),
    )


def _som_json(shortlist: Shortlist) -> dict:
    return {
        "shortlist_id": str(shortlist.id),
        "opgave_id": str(shortlist.opgave_id),
        "status": shortlist.status.value,
        "metode_leveret": shortlist.leveret_metode,
        "godkendt_af": shortlist.godkendt_af,
        "godkendt_tidspunkt": (
            shortlist.godkendt_tidspunkt.isoformat() if shortlist.godkendt_tidspunkt else None
        ),
        "kandidater": [
            {
                "konsulent_id": str(k.konsulent_id),
                "score": k.match_score.score,
                "trin2_score": k.match_score.trin2_score,
                "model_version": k.match_score.model_version,
                "aarsager": list(k.match_score.aarsager),
                "beslutning": k.beslutning.value,
                "afvisnings_aarsag": k.afvisnings_aarsag,
                "markeret_inaktiv": k.markeret_inaktiv,
            }
            for k in shortlist.kandidater
        ],
    }
