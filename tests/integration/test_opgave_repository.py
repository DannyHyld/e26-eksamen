"""Integrationstests af MySQLOpgaveRepository mod en rigtig MySQL. Syntetiske data."""

from dataclasses import replace
from uuid import uuid4

import pytest

from infrastructure.repositories.opgave_repository import MySQLOpgaveRepository
from tests.unit.testdata import lav_opgave

pytestmark = pytest.mark.integration


def test_gemt_opgave_kan_hentes_med_skal_og_boer_krav(forbindelse):
    repo = MySQLOpgaveRepository(forbindelse)
    opgave = lav_opgave()

    repo.gem(opgave)

    assert repo.hent(opgave.id) == opgave


def test_samme_opgave_kan_gemmes_to_gange_uden_fejl(forbindelse):
    repo = MySQLOpgaveRepository(forbindelse)
    opgave = lav_opgave()

    repo.gem(opgave)
    repo.gem(opgave)

    with forbindelse.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM opgaver WHERE id = %s", (str(opgave.id),))
        assert cursor.fetchone() == (1,)
    forbindelse.commit()


def test_ukendt_opgave_giver_none(forbindelse):
    assert MySQLOpgaveRepository(forbindelse).hent(uuid4()) is None


def test_kundens_beskrivelse_gemmes_og_hentes(forbindelse):
    repo = MySQLOpgaveRepository(forbindelse)
    opgave = replace(lav_opgave(), beskrivelse="Kunden ønsker, at konsulenten selv koder COBOL.")

    repo.gem(opgave)

    assert repo.hent(opgave.id).beskrivelse == "Kunden ønsker, at konsulenten selv koder COBOL."
