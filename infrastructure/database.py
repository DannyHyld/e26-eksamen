import os

import pymysql


def connect() -> pymysql.connections.Connection:
    # Alt kommer fra miljøvariabler, så samme kode kører i compose, i CI og i Azure.
    # Adgangskoden har ingen standardværdi: mangler den, skal det fejle med det samme.
    indstillinger = {
        "host": os.environ.get("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.environ.get("MYSQL_PORT", "3306")),
        "user": os.environ["MYSQL_USER"],
        "password": os.environ["MYSQL_PASSWORD"],
        "database": os.environ["MYSQL_DATABASE"],
        "connect_timeout": 5,
    }
    # Azure Database for MySQL kræver TLS. Med MYSQL_SSL_CA bliver forbindelsen krypteret, og
    # både certifikatet og værtsnavnet tjekkes. Lokalt og i CI er variablen ikke sat.
    ca = os.environ.get("MYSQL_SSL_CA")
    if ca:
        indstillinger |= {"ssl_ca": ca, "ssl_verify_cert": True, "ssl_verify_identity": True}
    return pymysql.connect(**indstillinger)
