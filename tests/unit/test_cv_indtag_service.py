"""Unit-tests af CV-indtaget (I2) med en port i hukommelsen i stedet for MySQL."""

from uuid import UUID, uuid4

from application.indtag.cv_indtag_service import (
    CVFindesAllerede,
    CVIndtagService,
    IndkommendeCV,
    beregn_cv_hash,
)
from domain.events import CVIndlaest
from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import CVHash
from tests.unit.testdata import TIDSPUNKT, lav_erfaring


class CVKilderIHukommelsen:
    def __init__(self) -> None:
        self.kilder: dict[str, UUID] = {}
        self.profiler: list[KonsulentProfil] = []

    def find_konsulent(self, cv_hash: CVHash) -> UUID | None:
        return self.kilder.get(cv_hash.vaerdi)

    def opret(
        self, profil: KonsulentProfil, cv_hash: CVHash, kilde_reference: str, renset_tekst=None
    ) -> None:
        if cv_hash.vaerdi in self.kilder:
            raise CVFindesAllerede
        self.kilder[cv_hash.vaerdi] = profil.id
        self.profiler.append(profil)


def lav_cv(tekst: str = "Syntetisk CV. Udvikler med COBOL i bank.") -> IndkommendeCV:
    return IndkommendeCV(
        cv_tekst=tekst,
        kilde_reference="syntetisk/cv/CONS-001.txt",
        erfaringer=(lav_erfaring("COBOL"),),
        sikkerhedsgodkendt=False,
        sprog=frozenset({"dansk"}),
    )


def service(port) -> CVIndtagService:
    return CVIndtagService(port, ur=lambda: TIDSPUNKT)


def test_nyt_cv_giver_ny_aktiv_profil_med_haendelse():
    port = CVKilderIHukommelsen()

    resultat = service(port).indlaes(lav_cv())

    assert resultat.ny
    [profil] = port.profiler
    assert profil.id == resultat.konsulent_id
    assert isinstance(profil.haendelser[0], CVIndlaest)


def test_samme_cv_giver_samme_profil_og_ingen_ny():
    port = CVKilderIHukommelsen()
    foerste = service(port).indlaes(lav_cv())

    anden = service(port).indlaes(lav_cv())

    assert not anden.ny
    assert anden.konsulent_id == foerste.konsulent_id
    assert len(port.profiler) == 1


def test_samme_cv_med_anden_formatering_er_stadig_samme_cv():
    port = CVKilderIHukommelsen()
    foerste = service(port).indlaes(lav_cv("Syntetisk CV. Udvikler med COBOL i bank."))

    anden = service(port).indlaes(lav_cv("  SYNTETISK cv.\n Udvikler   med COBOL i bank. "))

    assert anden.konsulent_id == foerste.konsulent_id
    assert len(port.profiler) == 1


def test_kaploeb_mellem_to_ens_cv_giver_den_profil_der_vandt():
    vinder = uuid4()

    class KaploebsPort(CVKilderIHukommelsen):
        """Opslaget finder intet, men et andet kald når at gemme, før vi gør."""

        def __init__(self) -> None:
            super().__init__()
            self.opslag = 0

        def find_konsulent(self, cv_hash: CVHash) -> UUID | None:
            self.opslag += 1
            return None if self.opslag == 1 else vinder

        def opret(self, profil, cv_hash, kilde_reference, renset_tekst=None) -> None:
            raise CVFindesAllerede

    resultat = service(KaploebsPort()).indlaes(lav_cv())

    assert not resultat.ny
    assert resultat.konsulent_id == vinder


def test_forskellige_cv_giver_forskellige_hashes():
    assert beregn_cv_hash("CV en") != beregn_cv_hash("CV to")
