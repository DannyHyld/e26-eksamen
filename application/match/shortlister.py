"""Use cases i KandidatMatch: opgave, match, godkendelse og afvisning.

Hver funktion henter, kalder aggregatet og gemmer. Reglerne I3 til I6 står i Shortlist og
Opgave, ikke her. Et aggregat gemmes i én transaktion (rapportens afsnit 4.3).
"""

import logging
from datetime import datetime
from uuid import UUID, uuid4

from application.fejl import IkkeFundetFejl, IngenEgnedeKandidaterFejl
from domain.match.match_ranker_service import FORUDVALG, MatchRankerService
from domain.match.opgave import Opgave
from domain.match.shortlist import MAKS_KANDIDATER, Shortlist
from domain.match.value_objects import MatchResultat, OpgaveKravprofil
from domain.ports import (
    AktiveProfilerPort,
    KandidatVurderingPort,
    OpgaveRepository,
    ShortlistRepository,
    VurderingFejl,
)

logger = logging.getLogger(__name__)


def opret_opgave(
    opgaver: OpgaveRepository, titel: str, kravprofil: OpgaveKravprofil, tidspunkt: datetime
) -> Opgave:
    opgave = Opgave(id=uuid4(), titel=titel, oprettet=tidspunkt, kravprofil=kravprofil)
    opgaver.gem(opgave)
    return opgave


def koer_match(
    opgaver: OpgaveRepository,
    profiler: AktiveProfilerPort,
    shortlister: ShortlistRepository,
    ranker: MatchRankerService,
    opgave_id: UUID,
    tidspunkt: datetime,
    vurdering: KandidatVurderingPort | None = None,
) -> tuple[Shortlist, bool]:
    """Returnerer shortlisten, og om den er ny.

    Har opgaven allerede en åben shortlist, returneres den i stedet for en ny, så samme kald
    to gange ikke giver to lister (slide 22).
    """
    opgave = opgaver.hent(opgave_id)
    if opgave is None:
        raise IkkeFundetFejl(f"Opgave {opgave_id} findes ikke")
    aaben = shortlister.hent_aaben_for_opgave(opgave_id)
    if aaben is not None:
        return aaben, False

    # Kun aktive profiler når frem til rangeringen (I1), og servicen frasorterer dem uden
    # skal-krav, før modellen kaldes (I4).
    forudvalg = ranker.ranger(opgave.kravprofil, profiler.aktive_profiler())[:FORUDVALG]
    resultater, model_version = _vaelg_endelige(ranker, vurdering, opgave.kravprofil, forudvalg)
    if not resultater:
        raise IngenEgnedeKandidaterFejl(
            f"Ingen aktive profiler opfylder skal-kravene i opgave {opgave_id}"
        )
    shortlist = Shortlist.opret(opgave_id=opgave.id, tidspunkt=tidspunkt)
    for resultat in resultater:
        # Aggregatet tjekker selv loftet på fem og skal-kravene igen (I3 og I4).
        shortlist.tilfoej_kandidat(resultat.profil, resultat.match_score, opgave.kravprofil)
    shortlist.registrer_rangering(len(resultater), model_version, tidspunkt)
    shortlister.gem(shortlist)
    return shortlist, True


def hent_shortlist(shortlister: ShortlistRepository, shortlist_id: UUID) -> Shortlist:
    shortlist = shortlister.hent(shortlist_id)
    if shortlist is None:
        raise IkkeFundetFejl(f"Shortlist {shortlist_id} findes ikke")
    return shortlist


def godkend_shortlist(
    shortlister: ShortlistRepository,
    profiler: AktiveProfilerPort,
    shortlist_id: UUID,
    searcher_id: str,
    tidspunkt: datetime,
) -> Shortlist:
    shortlist = hent_shortlist(shortlister, shortlist_id)
    # Status slås op igen lige nu og ikke fra shortlisten, så en profil, der er blevet
    # inaktiv, før hændelseslæseren har markeret den, stadig stopper godkendelsen (I5).
    aktive = profiler.aktive_ids({k.konsulent_id for k in shortlist.kandidater})
    shortlist.godkend(searcher_id, aktive, tidspunkt)
    shortlister.gem(shortlist)
    return shortlist


def afvis_kandidat(
    shortlister: ShortlistRepository,
    shortlist_id: UUID,
    konsulent_id: UUID,
    aarsag: str,
    tidspunkt: datetime,
) -> Shortlist:
    shortlist = hent_shortlist(shortlister, shortlist_id)
    shortlist.afvis_kandidat(konsulent_id, aarsag, tidspunkt)
    shortlister.gem(shortlist)
    return shortlist


def _vaelg_endelige(
    ranker: MatchRankerService,
    vurdering: KandidatVurderingPort | None,
    kravprofil: OpgaveKravprofil,
    forudvalg: list[MatchResultat],
) -> tuple[list[MatchResultat], str]:
    """Trin 2 skærer forudvalget ned. Uden trin 2, eller hvis det fejler, bruges ML-rækkefølgen,
    så searcheren altid får en shortlist."""
    reserve = forudvalg[:MAKS_KANDIDATER], ranker.model_version
    if vurdering is None or not forudvalg:
        return reserve
    try:
        vurderede = vurdering.vurder(kravprofil, forudvalg, MAKS_KANDIDATER)
    except VurderingFejl:
        logger.warning("Trin 2 fejlede. Shortlisten bygges på ML-rækkefølgen.")
        return reserve
    valgte = ranker.anvend_vurdering(forudvalg, vurderede, MAKS_KANDIDATER, vurdering.model_version)
    if not valgte:
        logger.warning("Trin 2 valgte ingen kandidater. Shortlisten bygges på ML-rækkefølgen.")
        return reserve
    return valgte, valgte[0].match_score.model_version
