"""Domænefejl. Hver fejl hører til en forretningsregel (I1 til I7) i rapportens afsnit 4.

Domænet kaster fejlene, og API-laget oversætter dem til HTTP-statuskoder.
Derfor ved domænet intet om HTTP.
"""


class DomaeneFejl(Exception):
    """Fælles forælder, så API'et kan fange alle brud på forretningsregler ét sted."""


class InaktivProfilFejl(DomaeneFejl):
    """I1: kun aktive profiler må indgå i et match."""


class ShortlistFuldFejl(DomaeneFejl):
    """I3: en shortlist har højst fem kandidater."""


class DubletKandidatFejl(DomaeneFejl):
    """I3: den samme konsulent kan kun stå én gang på en shortlist."""


class ManglendeSkalKravFejl(DomaeneFejl):
    """I4: en kandidat skal opfylde alle opgavens skal-krav."""


class TomShortlistFejl(DomaeneFejl):
    """I5: en shortlist uden kandidater kan ikke godkendes."""


class AlleredeGodkendtFejl(DomaeneFejl):
    """I5: en shortlist kan kun godkendes én gang."""


class InaktivKandidatFejl(DomaeneFejl):
    """I5: alle kandidater skal stadig være aktive, når shortlisten godkendes."""


class ManglendeAfvisningsAarsagFejl(DomaeneFejl):
    """I6: en afvisning kræver en årsag, så konsulentchefens vurdering kan følges op."""


class ProfilFrameldtFejl(DomaeneFejl):
    """I7: en frameldt profil kan ikke genaktiveres. Den venter på at blive slettet."""
