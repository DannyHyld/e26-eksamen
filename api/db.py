"""Én databaseforbindelse pr. request.

Forbindelsen åbnes først, når en rute har brug for den, og lukkes altid, når requesten er
færdig. Så deler to requests aldrig forbindelse, og /health åbner aldrig en.
"""

from flask import Flask, g
from pymysql.connections import Connection

from infrastructure.database import connect


def db() -> Connection:
    if "db" not in g:
        g.db = connect()
    return g.db


def registrer_db(app: Flask) -> None:
    @app.teardown_appcontext
    def luk_db(_fejl=None) -> None:
        forbindelse = g.pop("db", None)
        if forbindelse is not None:
            forbindelse.close()
