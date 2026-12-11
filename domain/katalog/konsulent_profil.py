"""Aggregatet KonsulentProfil. Det ejer profilens status og livscyklus (I1 og I7)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID, uuid4

from domain.events import (
    CVIndlaest,
    DomaeneHaendelse,
    KonsulentProfilAktiveret,
    KonsulentProfilDeaktiveret,
    KonsulentProfilSlettet,
)
from domain.fejl import InaktivProfilFejl, OpbevaringsfristIkkeUdloebetFejl, ProfilFrameldtFejl
from domain.katalog.value_objects import (
    AnonymiseretProfil,
    CVHash,
    KompetenceErfaring,
    ProfilStatus,
)

# Opbevaringsfristen efter framelding (I7). Står ét sted, så slettejobbet og domænet er enige.
OPBEVARINGSFRIST_DAGE = 30


@dataclass(kw_only=True)
class KonsulentProfil:
    """En konsulents profil i netværket.

    Status må kun ændres gennem metoderne, så reglerne ikke kan omgås fra API eller SQL.
    Hændelserne samles i haendelser, og repositoriet gemmer dem i samme transaktion som profilen.
    version tælles op af repositoriet ved hver gemning, ikke her, fordi det er databasen,
    der ved, om en anden har gemt imens.
    """

    id: UUID
    status: ProfilStatus
    erfaringer: tuple[KompetenceErfaring, ...]
    sikkerhedsgodkendt: bool
    sprog: frozenset[str]
    sidst_opdateret: date
    frameldt_dato: date | None = None
    version: int = 1
    haendelser: list[DomaeneHaendelse] = field(default_factory=list)

    @classmethod
    def opret(
        cls,
        *,
        erfaringer: tuple[KompetenceErfaring, ...],
        sikkerhedsgodkendt: bool,
        sprog: frozenset[str],
        cv_hash: CVHash,
        i_dag: date,
        tidspunkt: datetime,
    ) -> "KonsulentProfil":
        """Ny, aktiv profil fra et indlæst CV.

        Konstruktøren udsender ingen hændelse, fordi repositoriet også bruger den, når en gemt
        profil hentes. Derfor oprettes nye profiler her.
        """
        # Uden erfaringer kan profilen aldrig matches, så CV'et er ikke indlæst rigtigt.
        if not erfaringer:
            raise ValueError("En profil skal have mindst én erfaring")
        profil = cls(
            id=uuid4(),
            status=ProfilStatus.AKTIV,
            erfaringer=tuple(erfaringer),
            sikkerhedsgodkendt=sikkerhedsgodkendt,
            sprog=frozenset(sprog),
            sidst_opdateret=i_dag,
        )
        profil.haendelser.append(
            CVIndlaest(konsulent_id=profil.id, cv_hash=cv_hash.vaerdi, tidspunkt=tidspunkt)
        )
        return profil

    def kan_matches(self) -> bool:
        """I1: kun aktive profiler må indgå i et match."""
        return self.status is ProfilStatus.AKTIV

    def til_anonymiseret_profil(self) -> AnonymiseretProfil:
        """Laver det udsnit, KandidatMatch må se.

        Fejlen kastes her og ikke først i KandidatMatch, så en inaktiv profil aldrig når frem
        til ML-modellen (I1).
        """
        if not self.kan_matches():
            raise InaktivProfilFejl(f"Profil {self.id} er {self.status.value} og kan ikke matches")
        return AnonymiseretProfil(
            konsulent_id=self.id,
            erfaringer=self.erfaringer,
            sikkerhedsgodkendt=self.sikkerhedsgodkendt,
            sprog=self.sprog,
        )

    def aktiver(self, i_dag: date, tidspunkt: datetime) -> None:
        # I7: en frameldt konsulent har bedt om at forlade netværket og venter på sletning.
        if self.status is ProfilStatus.FRAMELDT:
            raise ProfilFrameldtFejl(f"Profil {self.id} er frameldt og kan ikke genaktiveres")
        self.status = ProfilStatus.AKTIV
        self.sidst_opdateret = i_dag
        self.haendelser.append(KonsulentProfilAktiveret(konsulent_id=self.id, tidspunkt=tidspunkt))

    def deaktiver(self, tidspunkt: datetime) -> None:
        # Uden denne spærre kunne en frameldt profil gå via inaktiv tilbage til aktiv og omgå I7.
        if self.status is ProfilStatus.FRAMELDT:
            raise ProfilFrameldtFejl(f"Profil {self.id} er frameldt og kan ikke ændre status")
        # Allerede inaktiv: ingen ny hændelse, så hændelseslæseren ikke får dobbelt arbejde.
        if self.status is ProfilStatus.INAKTIV:
            return
        self.status = ProfilStatus.INAKTIV
        self.haendelser.append(
            KonsulentProfilDeaktiveret(
                konsulent_id=self.id, ny_status=ProfilStatus.INAKTIV, tidspunkt=tidspunkt
            )
        )

    def frameld(self, i_dag: date, tidspunkt: datetime) -> None:
        # Gentaget framelding må ikke flytte datoen, for så ville opbevaringsfristen starte forfra.
        if self.status is ProfilStatus.FRAMELDT:
            return
        self.status = ProfilStatus.FRAMELDT
        self.frameldt_dato = i_dag
        self.haendelser.append(
            KonsulentProfilDeaktiveret(
                konsulent_id=self.id, ny_status=ProfilStatus.FRAMELDT, tidspunkt=tidspunkt
            )
        )

    def slet_efter_frist(
        self, i_dag: date, tidspunkt: datetime, frist_dage: int = OPBEVARINGSFRIST_DAGE
    ) -> None:
        """I7: udsender KonsulentProfilSlettet, når fristen er udløbet.

        Selve sletningen af rækkerne, også i cv_kilder, sker i repositoriet. Domænet afgør kun,
        om sletningen er tilladt.
        """
        if self.status is not ProfilStatus.FRAMELDT or self.frameldt_dato is None:
            raise OpbevaringsfristIkkeUdloebetFejl(f"Profil {self.id} er ikke frameldt")
        dage_siden_framelding = (i_dag - self.frameldt_dato).days
        if dage_siden_framelding < frist_dage:
            raise OpbevaringsfristIkkeUdloebetFejl(
                f"Profil {self.id} kan først slettes {frist_dage} dage efter frameldingen"
            )
        self.haendelser.append(KonsulentProfilSlettet(konsulent_id=self.id, tidspunkt=tidspunkt))
