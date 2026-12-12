"""Fjerner personoplysninger fra CV-tekst, før noget gemmes eller sendes videre (afsnit 3.4).

MVP'en genkender mails, telefonnumre, adresser, CPR-numre, links, fødselsdatoer og navnet.
Navnet findes ud fra, at et CV næsten altid har personens navn i toppen eller efter "Navn:".
Det fjernes overalt i teksten, uanset store og små bogstaver, og fornavn og efternavn fjernes
også hver for sig. Rigtige CV'er kræver en egentlig navnegenkendelse (NER), og det står i
rapporten som en kendt begrænsning.
"""

import re
from dataclasses import dataclass

from infrastructure.acl.cv_udtraek import naevner_teknologi

# Grænserne på længden holder mønstret hurtigt, også på 100.000 tegn uden mellemrum.
_MAIL = re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+")
_LINK = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin|github)\.com/\S+", re.IGNORECASE)
_CPR = re.compile(r"(?<![\w+])\d{6}-?\d{4}(?!\d)")
_FOEDSELSDATO = re.compile(r"\bfødt\s+(?:den\s+)?\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", re.IGNORECASE)
# Vejtyper med og uden bestemt endelse, fx "Testvænget" og "Testboulevarden".
_VEJTYPER = (
    r"(?:vej|gade|allé|alle|plads|stræde|boulevard|vænge|torv|sti|bakke|have|park|høj|toft|"
    r"eng|holm|løkke|kær|mark|lund|vang|kaj)(?:en|et|n|t)?"
)
# Kun inden for én linje, så mønstret aldrig sluger linjen ovenover.
_ADRESSE = re.compile(
    rf"\b(?:[A-ZÆØÅ][a-zæøå]*{_VEJTYPER}|(?:[A-ZÆØÅ][\w.]*[ \t]){{1,3}}(?i:{_VEJTYPER}))"
    r"[ \t]+\d+[A-Za-z]?(?:,[ \t]*\d+\.?[ \t]*(?:th|tv|mf)\.?)?"
    r"(?:,?[ \t]*\d{4}[ \t]+[A-ZÆØÅ][a-zæøå]+)?"
)
# Otte cifre, eventuelt i par adskilt af mellemrum, punktum eller bindestreg, og eventuelt med
# landekode. To årstal ("2019 2025" eller "2022-2026") og beløb ("10000000 kr") er ikke numre.
_TELEFON = re.compile(
    r"(?<![\w+])(?:\(?\+\d{2}\)?[\s.-]?)?"
    r"(?!(?:19|20)\d{2}[\s.-](?:19|20)\d{2}\b)"
    r"(?:\d{2}[\s.-]?){3}\d{2}(?!\d)(?!\s?(?:kr|dkk|,-))",
    re.IGNORECASE,
)

# Navnet søges i de øverste linjer og i linjer, der starter med "Navn:".
_LINJER_I_TOPPEN = 3
_KORT_LINJE = 60
_NAVNELINJE = re.compile(r"^\s*(?:navn|name|personlige oplysninger)\s*:", re.IGNORECASE)
# Felterne i en kort linje i toppen eller i en navnelinje. Lange linjer deles ikke, fordi
# kommalister som "AWS, Azure, SAP Basis" ellers giver felter, der ligner navne.
_FELTSKILLE = re.compile(r"\s*[|–—•·,]\s*|\s+-\s+")
# Markdown omkring navnet, fx "**Navn**" eller "# Curriculum Vitae".
_MARKDOWN = re.compile(r"[*_#>`]+")
_ETIKET = re.compile(r"^[^\W\d_][\w ]{0,24}:\s*")
# En etiket uden kolon, fx "CV for Navn" eller "Profil af Navn".
_LEDENDE_ETIKET = re.compile(
    r"^(?:cv|curriculum vitae|konsulentprofil|profil)\s+(?:for|af|over)\s+", re.IGNORECASE
)
# Småord står i titler som "Specialist og Arkitekt", men næsten aldrig i et navn.
_SMAAORD = {"og", "i", "for", "af", "med", "til", "hos", "som", "and", "of", "the"}
_NAVNEORD = re.compile(r"[A-ZÆØÅ][\w'-]*\.?|\d+")
_OVERSKRIFT = re.compile(
    r"\[|\b(?:cv|curriculum|vitae|profil|konsulentprofil|resum[eé]|kontakt|kompetencer|"
    r"projekter|erfaring|uddannelse|sprog)\b",
    re.IGNORECASE,
)
# Ord i en titel. Et felt uden tal, hvor alle ord er af den slags, er en titel og ikke et navn.
_TITELORD = re.compile(
    r"udvikler|arkitekt|leder|programmør|engineer|ingeniør|specialist|developer|manager|"
    r"konsulent|chef|senior|junior|lead|enterprise|it|cloud|data|selvstændig",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RensetTekst:
    tekst: str
    antal_fjernet: int


def rens_personoplysninger(tekst: str) -> RensetTekst:
    antal = 0
    # Kontaktoplysningerne først, så en adresse i toppen aldrig læses som et navn.
    for moenster, erstatning in (
        (_MAIL, "[mail]"),
        (_LINK, "[link]"),
        (_FOEDSELSDATO, "[fødselsdato]"),
        (_CPR, "[cpr]"),
        (_ADRESSE, "[adresse]"),
        (_TELEFON, "[telefon]"),
    ):
        tekst, fundet = moenster.subn(erstatning, tekst)
        antal += fundet
    navn = _find_navn(tekst)
    if navn:
        tekst, fundet = _fjern(navn, tekst, store_og_smaa=True)
        antal += fundet
        # Fornavn og efternavn hver for sig, men aldrig et titelord som "Arkitekt".
        for del_ in navn.split():
            if len(del_) >= 3 and not del_[0].isdigit() and not _TITELORD.fullmatch(del_):
                for form in {del_.title(), del_.upper()}:
                    tekst, fundet = _fjern(form, tekst, store_og_smaa=False)
                    antal += fundet
    return RensetTekst(tekst=tekst, antal_fjernet=antal)


def _fjern(ord_: str, tekst: str, store_og_smaa: bool) -> tuple[str, int]:
    flag = re.IGNORECASE if store_og_smaa else 0
    return re.subn(rf"(?<!\w){re.escape(ord_)}(?!\w)", "Konsulenten", tekst, flags=flag)


def _find_navn(tekst: str) -> str | None:
    linjer = [_MARKDOWN.sub(" ", linje).strip() for linje in tekst.splitlines()]
    linjer = [linje for linje in linjer if linje]
    for linje in linjer[:_LINJER_I_TOPPEN]:
        if len(linje) <= _KORT_LINJE or "|" in linje:
            navn = _navn_i(_FELTSKILLE.split(linje))
            if navn:
                return navn
    for linje in linjer:
        if _NAVNELINJE.match(linje):
            navn = _navn_i(_FELTSKILLE.split(_ETIKET.sub("", linje)))
            if navn:
                return navn
    return None


def _navn_i(felter: list[str]) -> str | None:
    """Det første felt med 2 til 5 ord, der alle har stort begyndelsesbogstav eller er tal, og
    som hverken er en overskrift, en teknologi eller en titel som "Senior Udvikler". En titel
    har aldrig et tal, så "Test Projektleder 30" kan godt være et navn."""
    for felt in felter:
        kandidat = _LEDENDE_ETIKET.sub("", _ETIKET.sub("", felt).strip()).strip()
        ord_ = kandidat.split()
        bogstavord = [o for o in ord_ if not o.isdigit()]
        if (
            2 <= len(ord_) <= 5
            and all(_NAVNEORD.fullmatch(o) for o in ord_)
            and not any(o.lower() in _SMAAORD for o in ord_)
            and not _OVERSKRIFT.search(kandidat)
            and not naevner_teknologi(kandidat)
            and not (len(bogstavord) == len(ord_) and all(_TITELORD.search(o) for o in ord_))
        ):
            return kandidat
    return None
