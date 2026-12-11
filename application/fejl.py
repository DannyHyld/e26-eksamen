"""Fejl i applikationslaget.

De er ikke brud på forretningsregler og hører derfor ikke til domænet.
"""


class IkkeFundetFejl(Exception):
    """Det, kaldet peger på, findes ikke. API'et svarer 404."""


class IngenEgnedeKandidaterFejl(Exception):
    """Ingen aktive profiler opfylder opgavens skal-krav. API'et svarer 422.

    Så gemmes der ingen tom shortlist, som aldrig kan godkendes og ville spærre et nyt match.
    """
