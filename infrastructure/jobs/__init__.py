"""Kommandoer, der køres i hånden, i tests eller skemalagt. Ikke tråde i Gunicorn."""


def indlaes_miljoe() -> None:
    """Indlæser .env lokalt.

    I Docker og Azure er værdierne sat som miljøvariabler, og python-dotenv er kun en
    udviklingspakke. Derfor bruges den kun, hvis den findes.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()
