"""Henter CV-dokumenter fra en mappe. Adapteren står i stedet for SharePoint i MVP'en.

I drift skiftes den ud med en adapter, der henter nye og ændrede CV'er fra SharePoint via
Microsoft Graph. Resten af kæden er den samme, fordi begge opfylder CVDokumentKildePort.
Kildereferencen er filnavnet, som her er en konsulentkode. I SharePoint skal det være
dokumentets id, fordi filnavne der ofte indeholder personens navn.
"""

from collections.abc import Iterator
from pathlib import Path

from application.indtag.cv_indtag_service import CVDokument


class MappeCVKilde:
    def __init__(self, mappe: Path) -> None:
        self._mappe = Path(mappe)

    def hent(self) -> Iterator[CVDokument]:
        if not self._mappe.is_dir():
            raise FileNotFoundError(f"Mappen findes ikke: {self._mappe.name}")
        for fil in sorted(self._mappe.glob("*.txt")):
            yield CVDokument(
                kilde_reference=f"mappe/{fil.name}", tekst=fil.read_text(encoding="utf-8")
            )
