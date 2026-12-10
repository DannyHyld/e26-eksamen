"""Aggregatet Opgave. En kundeopgave med én fast kravprofil."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from domain.match.value_objects import OpgaveKravprofil


@dataclass(frozen=True)
class Opgave:
    """Frozen, så kravene ikke kan ændres under en igangværende screening.

    Ændrer kunden kravene, oprettes en ny opgave, og den gamle shortlist peger stadig på
    de krav, kandidaterne blev vurderet efter (rapportens afsnit 4.3).
    """

    id: UUID
    titel: str
    oprettet: datetime
    kravprofil: OpgaveKravprofil

    def __post_init__(self) -> None:
        if not self.titel.strip():
            raise ValueError("En opgave skal have en titel")
