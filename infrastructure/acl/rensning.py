"""Fjerner personoplysninger fra CV-tekst, før noget gemmes eller sendes videre (afsnit 3.4).

MVP'en genkender mails, telefonnumre, adresser og navnet i CV'ets overskrift. Navnet findes ud
fra, at et CV næsten altid starter med personens navn på første linje. Det fjernes også dér,
hvor det står igen i teksten. Rigtige CV'er kræver en egentlig navnegenkendelse (NER), og det
står i rapporten som en kendt begrænsning.
"""

import re
from dataclasses import dataclass

_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_ADRESSE = re.compile(
    r"\b[A-ZÆØÅ][a-zæøå]*(?:vej|gade|allé|alle|plads|stræde|boulevard|vænge|torv)\s+\d+[A-Za-z]?"
    r"(?:,\s*\d{4}\s+[A-ZÆØÅ][a-zæøå]+)?"
)
# Otte cifre i par, eventuelt med landekode: +45 12 34 56 78 eller 12345678.
_TELEFON = re.compile(r"(?<![\w+])(?:\+\d{2}\s?)?(?:\d{2}\s?){3}\d{2}(?!\d)")
_TEGN_DER_IKKE_STAAR_I_ET_NAVN = re.compile(r"[.:;,@|()]")
# En etiket foran navnet, fx "CV:" eller "Konsulentprofil:".
_ETIKET = re.compile(r"^[^\W\d_][\w ]{0,24}:\s*")


@dataclass(frozen=True)
class RensetTekst:
    tekst: str
    antal_fjernet: int


def rens_personoplysninger(tekst: str) -> RensetTekst:
    antal = 0
    navn = _navn_i_overskrift(tekst)
    if navn:
        antal += tekst.count(navn)
        tekst = tekst.replace(navn, "Konsulenten")
    # Mail og adresse før telefon, så et postnummer aldrig læses som en del af et nummer.
    for moenster, erstatning in (
        (_MAIL, "[mail]"),
        (_ADRESSE, "[adresse]"),
        (_TELEFON, "[telefon]"),
    ):
        tekst, fundet = moenster.subn(erstatning, tekst)
        antal += fundet
    return RensetTekst(tekst=tekst, antal_fjernet=antal)


def _navn_i_overskrift(tekst: str) -> str | None:
    """Første linje med indhold er navnet, hvis den ligner et: 2 til 4 ord uden tegnsætning.

    Overskriften kan også være "Navn | mail | telefon" eller "CV: Navn". Så bruges det første
    felt før en lodret streg, uden etiketten.
    """
    for linje in tekst.splitlines():
        if not linje.strip():
            continue
        kandidat = _ETIKET.sub("", linje.split("|")[0].strip()).strip()
        ord_ = kandidat.split()
        if 2 <= len(ord_) <= 4 and len(kandidat) <= 50:
            if not _TEGN_DER_IKKE_STAAR_I_ET_NAVN.search(kandidat):
                return kandidat
        return None
    return None
