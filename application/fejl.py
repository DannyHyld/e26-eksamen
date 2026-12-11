"""Fejl i applikationslaget.

De er ikke brud på forretningsregler og hører derfor ikke til domænet.
"""


class IkkeFundetFejl(Exception):
    """Det, kaldet peger på, findes ikke. API'et svarer 404."""
