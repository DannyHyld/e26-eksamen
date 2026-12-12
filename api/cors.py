"""CORS, så et interface på et andet domæne, fx Lovable, må kalde API'et fra browseren.

Kun oprindelser i miljøvariablen CORS_TILLADTE_OPRINDELSER må kalde. Den er kommasepareret og
må have stjerner, fx "https://*.lovable.app". Uden variablen sendes ingen CORS-headers, og
browseren afviser kald fra andre domæner. CORS erstatter ikke API-nøglen. Den styrer kun,
hvilke websider browseren lader kalde.
"""

import os
from fnmatch import fnmatchcase

from flask import Flask, Response, current_app, request


def registrer_cors(app: Flask) -> None:
    raa = os.environ.get("CORS_TILLADTE_OPRINDELSER", "")
    app.config["CORS_TILLADTE_OPRINDELSER"] = [o.strip() for o in raa.split(",") if o.strip()]

    @app.after_request
    def tilfoej_cors(svar: Response) -> Response:
        oprindelse = request.headers.get("Origin")
        if oprindelse:
            # Altid, så en cache aldrig giver ét domænes svar til et andet.
            svar.headers.add("Vary", "Origin")
        if oprindelse and _tilladt(oprindelse):
            svar.headers["Access-Control-Allow-Origin"] = oprindelse
            svar.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            svar.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, OPTIONS"
            svar.headers["Access-Control-Max-Age"] = "600"
            # Så interfacet kan læse, hvor længe det skal vente efter 429.
            svar.headers["Access-Control-Expose-Headers"] = "Retry-After"
        return svar


def _tilladt(oprindelse: str) -> bool:
    return any(
        fnmatchcase(oprindelse, moenster)
        for moenster in current_app.config["CORS_TILLADTE_OPRINDELSER"]
    )
