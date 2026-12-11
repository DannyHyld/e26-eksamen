"""Use case: en searcher skifter en profils status.

Reglerne (fx at en frameldt profil ikke kan genaktiveres, I7) ligger i aggregatet. Her hentes,
kaldes og gemmes kun.
"""

from datetime import datetime
from uuid import UUID

from application.fejl import IkkeFundetFejl
from domain.katalog.konsulent_profil import KonsulentProfil
from domain.katalog.value_objects import ProfilStatus
from domain.ports import KonsulentProfilRepository


def skift_status(
    repo: KonsulentProfilRepository, konsulent_id: UUID, ny_status: str, tidspunkt: datetime
) -> KonsulentProfil:
    # ProfilStatus kaster ValueError ved en ukendt status, og API'et svarer så 400.
    status = ProfilStatus(ny_status)
    profil = repo.hent(konsulent_id)
    if profil is None:
        raise IkkeFundetFejl(f"Profil {konsulent_id} findes ikke")
    if status is ProfilStatus.AKTIV:
        profil.aktiver(tidspunkt.date(), tidspunkt)
    elif status is ProfilStatus.INAKTIV:
        profil.deaktiver(tidspunkt)
    else:
        profil.frameld(tidspunkt.date(), tidspunkt)
    repo.gem(profil)
    return profil
