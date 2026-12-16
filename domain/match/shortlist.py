"""Aggregatet Shortlist og den interne entity ShortlistKandidat (I3, I4, I5 og I6)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from domain.events import (
    DomaeneHaendelse,
    KandidatAfvist,
    KandidatMarkeretInaktiv,
    MatchRangeringUdfoert,
    ShortlistGodkendt,
    ShortlistOprettet,
)
from domain.fejl import (
    AlleredeGodkendtFejl,
    DubletKandidatFejl,
    InaktivKandidatFejl,
    KandidatIkkePaaShortlistFejl,
    ManglendeAfvisningsAarsagFejl,
    ManglendeSkalKravFejl,
    ShortlistFuldFejl,
    TomShortlistFejl,
)
from domain.katalog.value_objects import AnonymiseretProfil
from domain.match.value_objects import (
    KandidatBeslutning,
    MatchScore,
    OpgaveKravprofil,
    ShortlistStatus,
)

MAKS_KANDIDATER = 5

# De tre måder, en shortlist kan laves på: ML alene eller ML plus trin 2 med V2 eller V3.
METODE_ML = "ml"
METODE_V2 = "ml+v2"
METODE_V3 = "ml+v3"
METODER = (METODE_ML, METODE_V2, METODE_V3)


@dataclass(kw_only=True)
class ShortlistKandidat:
    """En kandidat på én shortlist. Lever kun inde i Shortlist og ændres kun gennem den."""

    konsulent_id: UUID
    match_score: MatchScore
    beslutning: KandidatBeslutning = KandidatBeslutning.FORESLAAET
    afvisnings_aarsag: str | None = None
    markeret_inaktiv: bool = False


@dataclass(kw_only=True)
class Shortlist:
    """Forslaget til én opgave, som searcheren skal godkende.

    Alle regler om kandidaterne ligger her, så de håndhæves ét sted, uanset om kaldet kommer
    fra API'et eller hændelseslæseren. version tælles op af repositoriet ved hver gemning.
    """

    id: UUID
    opgave_id: UUID
    oprettet: datetime
    status: ShortlistStatus = ShortlistStatus.AABEN
    kandidater: list[ShortlistKandidat] = field(default_factory=list)
    godkendt_af: str | None = None
    godkendt_tidspunkt: datetime | None = None
    version: int = 1
    haendelser: list[DomaeneHaendelse] = field(default_factory=list)

    @classmethod
    def opret(cls, opgave_id: UUID, tidspunkt: datetime) -> "Shortlist":
        """Opretter en ny shortlist med hændelse.

        Konstruktøren udsender ingen hændelse, fordi repositoriet også bruger den, når en
        gemt shortlist hentes fra databasen.
        """
        shortlist = cls(id=uuid4(), opgave_id=opgave_id, oprettet=tidspunkt)
        shortlist.haendelser.append(
            ShortlistOprettet(shortlist_id=shortlist.id, opgave_id=opgave_id, tidspunkt=tidspunkt)
        )
        return shortlist

    @property
    def leveret_metode(self) -> str:
        """Den metode, der lavede listen, udledt af kandidaternes scorer.

        Metoden gemmes ikke, så den udledes her, ét sted i domænet. Kun V3 giver en egen score,
        og kun trin 2 sætter et plus i modelversionen (fx "logreg-v2+model/trin2-v2").
        """
        scores = [k.match_score for k in self.kandidater]
        if any(s.trin2_score is not None for s in scores):
            return METODE_V3
        if any("+" in s.model_version for s in scores):
            return METODE_V2
        return METODE_ML

    def tilfoej_kandidat(
        self, profil: AnonymiseretProfil, match_score: MatchScore, kravprofil: OpgaveKravprofil
    ) -> None:
        self._kraev_aaben()
        # Afviste kandidater tæller med, så en afvist konsulent ikke kan sættes på igen,
        # og så afvisningen stadig kan ses, når shortlisten evalueres.
        if self._find(profil.konsulent_id) is not None:
            raise DubletKandidatFejl(f"Konsulent {profil.konsulent_id} står allerede på listen")
        if len(self.kandidater) >= MAKS_KANDIDATER:
            raise ShortlistFuldFejl(f"En shortlist har højst {MAKS_KANDIDATER} kandidater")
        if not kravprofil.opfyldes_af(profil):
            raise ManglendeSkalKravFejl(
                f"Konsulent {profil.konsulent_id} opfylder ikke alle skal-krav"
            )
        self.kandidater.append(
            ShortlistKandidat(konsulent_id=profil.konsulent_id, match_score=match_score)
        )

    def afvis_kandidat(self, konsulent_id: UUID, aarsag: str, tidspunkt: datetime) -> None:
        self._kraev_aaben()
        # I6: årsagen bruges til at evaluere modellen i Power BI, så en tom årsag er værdiløs.
        if not aarsag.strip():
            raise ManglendeAfvisningsAarsagFejl("En afvisning kræver en årsag")
        kandidat = self._find(konsulent_id)
        if kandidat is None:
            raise KandidatIkkePaaShortlistFejl(f"Konsulent {konsulent_id} står ikke på listen")
        # Samme afvisning to gange, fx når en request sendes igen efter en timeout, må ikke
        # give en ekstra hændelse og tælle dobbelt i Power BI.
        if (
            kandidat.beslutning is KandidatBeslutning.AFVIST
            and kandidat.afvisnings_aarsag == aarsag.strip()
        ):
            return
        kandidat.beslutning = KandidatBeslutning.AFVIST
        kandidat.afvisnings_aarsag = aarsag.strip()
        self.haendelser.append(
            KandidatAfvist(
                shortlist_id=self.id,
                konsulent_id=konsulent_id,
                aarsag=kandidat.afvisnings_aarsag,
                tidspunkt=tidspunkt,
            )
        )

    def registrer_rangering(
        self, antal_kandidater: int, model_version: str, tidspunkt: datetime
    ) -> None:
        """Noterer, hvilken model der lavede forslaget.

        Hændelsen gemmes sammen med shortlisten, så Power BI kan følge hver modelversion, og
        så en afvist kandidat altid kan spores tilbage til den model, der foreslog den.
        """
        self.haendelser.append(
            MatchRangeringUdfoert(
                opgave_id=self.opgave_id,
                antal_kandidater=antal_kandidater,
                model_version=model_version,
                tidspunkt=tidspunkt,
            )
        )

    def marker_inaktiv(self, konsulent_id: UUID, tidspunkt: datetime) -> None:
        """Kaldes af hændelseslæseren, når en profil er blevet inaktiv eller frameldt.

        Metoden kaster aldrig fejl og gør intet ved gentagelse. Hændelseslæseren kan nemlig
        køre den samme hændelse igen efter et nedbrud, og det må ikke give fejl eller
        dobbelte hændelser.
        """
        # En godkendt shortlist er historik og ændres ikke bagefter.
        if self.status is ShortlistStatus.GODKENDT:
            return
        kandidat = self._find(konsulent_id)
        if kandidat is None or kandidat.markeret_inaktiv:
            return
        kandidat.markeret_inaktiv = True
        self.haendelser.append(
            KandidatMarkeretInaktiv(
                shortlist_id=self.id, konsulent_id=konsulent_id, tidspunkt=tidspunkt
            )
        )

    def godkend(self, searcher_id: str, aktive_ids: set[UUID], tidspunkt: datetime) -> None:
        """I5: searcherens godkendelse.

        aktive_ids hentes fra KonsulentKatalog lige før kaldet. Det er sikkerhedsnettet, hvis
        hændelseslæseren endnu ikke har nået at markere en kandidat som inaktiv.
        """
        if self.status is ShortlistStatus.GODKENDT:
            raise AlleredeGodkendtFejl(f"Shortlist {self.id} er allerede godkendt")
        if not searcher_id.strip():
            raise ValueError("En godkendelse kræver en searcher")
        # Afviste kandidater sendes ikke til kunden, så deres status er ligegyldig her.
        ikke_afviste = [k for k in self.kandidater if k.beslutning is not KandidatBeslutning.AFVIST]
        if not ikke_afviste:
            raise TomShortlistFejl(f"Shortlist {self.id} har ingen kandidater at godkende")
        inaktive = [
            k.konsulent_id
            for k in ikke_afviste
            if k.markeret_inaktiv or k.konsulent_id not in aktive_ids
        ]
        if inaktive:
            raise InaktivKandidatFejl(f"Disse kandidater er ikke længere aktive: {inaktive}")
        for kandidat in ikke_afviste:
            kandidat.beslutning = KandidatBeslutning.GODKENDT
        self.status = ShortlistStatus.GODKENDT
        self.godkendt_af = searcher_id.strip()
        self.godkendt_tidspunkt = tidspunkt
        self.haendelser.append(
            ShortlistGodkendt(
                shortlist_id=self.id, godkendt_af=self.godkendt_af, tidspunkt=tidspunkt
            )
        )

    def _kraev_aaben(self) -> None:
        if self.status is ShortlistStatus.GODKENDT:
            raise AlleredeGodkendtFejl(f"Shortlist {self.id} er godkendt og kan ikke ændres")

    def _find(self, konsulent_id: UUID) -> ShortlistKandidat | None:
        return next((k for k in self.kandidater if k.konsulent_id == konsulent_id), None)
