"""Use cases i KandidatMatch: opgave, match, godkendelse og afvisning.

Hver funktion henter, kalder aggregatet og gemmer. Reglerne I3 til I6 står i Shortlist og
Opgave, ikke her. Et aggregat gemmes i én transaktion (rapportens afsnit 4.3).
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from application.fejl import IkkeFundetFejl, IngenEgnedeKandidaterFejl
from domain.match.match_ranker_service import FORUDVALG, MatchRankerService
from domain.match.opgave import Opgave
from domain.match.shortlist import (
    MAKS_KANDIDATER,
    METODE_ML,
    METODE_V2,
    METODER,
    Shortlist,
)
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
    opgaver: OpgaveRepository,
    titel: str,
    kravprofil: OpgaveKravprofil,
    tidspunkt: datetime,
    beskrivelse: str = "",
) -> Opgave:
    opgave = Opgave(
        id=uuid4(), titel=titel, oprettet=tidspunkt, kravprofil=kravprofil, beskrivelse=beskrivelse
    )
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
) -> tuple[Shortlist, bool, str]:
    """Returnerer shortlisten, om den er ny, og hvorfor trin 2 eventuelt ikke blev brugt.

    Har opgaven allerede en åben shortlist, returneres den i stedet for en ny, så samme kald
    to gange ikke giver to lister (slide 22).

    Modelkaldene sker mellem to korte transaktioner og aldrig inde i én. Når trin 2 er færdigt,
    tjekkes det igen, om en anden searcher har nået at oprette en liste. Så gemmes der ikke to
    åbne lister, og et sent svar kan aldrig ændre en liste, der allerede findes.
    """
    opgave = opgaver.hent(opgave_id)
    if opgave is None:
        raise IkkeFundetFejl(f"Opgave {opgave_id} findes ikke")
    aaben = shortlister.hent_aaben_for_opgave(opgave_id)
    if aaben is not None:
        return aaben, False, ""

    # Kun aktive profiler når frem til rangeringen (I1), og servicen frasorterer dem uden
    # skal-krav, før modellen kaldes (I4).
    forudvalg = ranker.ranger(opgave.kravprofil, profiler.aktive_profiler())[:FORUDVALG]
    resultater, model_version, aarsag = _vaelg_endelige(ranker, vurdering, opgave, forudvalg)
    if not resultater:
        raise IngenEgnedeKandidaterFejl(
            f"Ingen aktive profiler opfylder skal-kravene i opgave {opgave_id}"
        )
    if vurdering is not None:
        aaben = shortlister.hent_aaben_for_opgave(opgave_id)
        if aaben is not None:
            return aaben, False, "Der blev oprettet en anden liste, mens trin 2 kørte"
    shortlist = Shortlist.opret(opgave_id=opgave.id, tidspunkt=tidspunkt)
    for resultat in resultater:
        # Aggregatet tjekker selv loftet på fem og skal-kravene igen (I3 og I4).
        shortlist.tilfoej_kandidat(resultat.profil, resultat.match_score, opgave.kravprofil)
    shortlist.registrer_rangering(len(resultater), model_version, tidspunkt)
    shortlister.gem(shortlist)
    return shortlist, True, aarsag


@dataclass(frozen=True)
class MatchUdfald:
    """Svaret på et match: listen, om den er ny, og hvilken metode der blev ønsket og brugt.

    metode_aarsag er tom, når den ønskede metode også leverede listen.
    """

    shortlist: Shortlist
    ny: bool
    metode_oensket: str
    metode_leveret: str
    metode_aarsag: str


def vaelg_metode(oensket: object, slaaet_til: set[str]) -> tuple[str, str]:
    """Returnerer metoden og en årsag, hvis den ikke er slået til på serveren.

    oensket er værdien fra JSON-kroppen, som den er, så den kan være alt fra None til en liste.

    Uden ønske bruges V2, når den er slået til, ellers ML alene, så kald uden metode virker
    som før V3. En metode, der ikke er slået til, falder tilbage på ML i stedet for at fejle.
    """
    if oensket is None:
        oensket = METODE_V2 if METODE_V2 in slaaet_til else METODE_ML
    if not isinstance(oensket, str) or oensket not in METODER:
        raise ValueError(f"metode skal være en af: {', '.join(METODER)}")
    if oensket != METODE_ML and oensket not in slaaet_til:
        return oensket, f"{oensket.removeprefix('ml+').upper()} er ikke slået til på serveren"
    return oensket, ""


def koer_match_med_metode(
    opgaver: OpgaveRepository,
    profiler: AktiveProfilerPort,
    shortlister: ShortlistRepository,
    ranker: MatchRankerService,
    opgave_id: UUID,
    tidspunkt: datetime,
    metode_oensket: str,
    vurdering: KandidatVurderingPort | None = None,
    ikke_slaaet_til: str = "",
) -> MatchUdfald:
    """Kører matchet og sammenholder den ønskede metode med den, der leverede listen.

    ikke_slaaet_til er årsagen fra vaelg_metode. Den har forrang, fordi trin 2 så aldrig blev
    forsøgt.
    """
    shortlist, ny, aarsag = koer_match(
        opgaver, profiler, shortlister, ranker, opgave_id, tidspunkt, vurdering=vurdering
    )
    leveret = shortlist.leveret_metode
    if leveret == metode_oensket:
        aarsag = ""
    elif ikke_slaaet_til:
        aarsag = ikke_slaaet_til
    elif not ny and not aarsag:
        aarsag = "Opgaven har allerede en åben shortlist, som returneres uændret"
    return MatchUdfald(shortlist, ny, metode_oensket, leveret, aarsag)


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
    opgave: Opgave,
    forudvalg: list[MatchResultat],
) -> tuple[list[MatchResultat], str, str]:
    """Trin 2 skærer forudvalget ned. Uden trin 2, eller hvis det fejler, bruges ML-rækkefølgen,
    så searcheren altid får en shortlist. Den tredje værdi er årsagen til, at ML-rækkefølgen
    blev brugt i stedet for trin 2. Den er tom, når trin 2 lykkedes eller ikke var valgt."""
    if vurdering is None or not forudvalg:
        return forudvalg[:MAKS_KANDIDATER], ranker.model_version, ""
    try:
        vurderede = vurdering.vurder(opgave, forudvalg, MAKS_KANDIDATER)
    except VurderingFejl as fejl:
        logger.warning("Trin 2 fejlede (%s). Shortlisten bygges på ML-rækkefølgen.", fejl)
        return forudvalg[:MAKS_KANDIDATER], ranker.model_version, f"Trin 2 fejlede: {fejl}"
    valgte = ranker.anvend_vurdering(forudvalg, vurderede, MAKS_KANDIDATER, vurdering.model_version)
    if not valgte:
        logger.warning("Trin 2 valgte ingen kandidater. Shortlisten bygges på ML-rækkefølgen.")
        aarsag = "Trin 2 valgte ingen kandidater"
        return forudvalg[:MAKS_KANDIDATER], ranker.model_version, aarsag
    return valgte, valgte[0].match_score.model_version, ""
