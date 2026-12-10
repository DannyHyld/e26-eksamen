"""Unit-tests af aggregatet Opgave."""

from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest

from domain.match.opgave import Opgave
from tests.unit.testdata import TIDSPUNKT, lav_kravprofil


def test_opgave_med_titel_oprettes():
    opgave = Opgave(uuid4(), "Mainframe-migrering", TIDSPUNKT, lav_kravprofil("COBOL"))

    assert opgave.titel == "Mainframe-migrering"


@pytest.mark.parametrize("titel", ["", "   "])
def test_opgave_uden_titel_afvises(titel):
    with pytest.raises(ValueError):
        Opgave(uuid4(), titel, TIDSPUNKT, lav_kravprofil("COBOL"))


def test_opgavens_krav_kan_ikke_aendres_under_screeningen():
    opgave = Opgave(uuid4(), "Mainframe-migrering", TIDSPUNKT, lav_kravprofil("COBOL"))

    with pytest.raises(FrozenInstanceError):
        opgave.kravprofil = lav_kravprofil("Java")
