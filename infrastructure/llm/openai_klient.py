"""Klient til OpenAI's Chat Completions API til LLM-trin 2.

I MVP'en kaldes OpenAI's eget API med syntetiske CV'er. Adressen kan ændres med OPENAI_BASE_URL,
fx til et projekt med EU-dataophold (https://eu.api.openai.com/v1). I drift bør trin 2 køre som
Azure OpenAI med regional udrulning i en EU-region. Det er det samme API, så skiftet kræver kun en
anden adresse og nøgle.
"""

import json
import urllib.request

TIMEOUT_SEKUNDER = 20


class OpenAIKlient:
    def __init__(
        self,
        noegle: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = TIMEOUT_SEKUNDER,
        json_format: bool = True,
        ekstra_krop: dict | None = None,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("OPENAI_BASE_URL skal bruge https")
        self._noegle = noegle
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        # V3 beder om JSON i prompten, som i forsøget, fordi ikke alle modeller hos OpenRouter
        # understøtter response_format. Svaret valideres under alle omstændigheder.
        self._json_format = json_format
        self._ekstra_krop = ekstra_krop or {}
        self.model_version = model
        # Tokens i det seneste kald. Bruges af testsættet til at regne prisen pr. match.
        self.sidste_forbrug: dict | None = None

    def svar(self, system: str, besked: str) -> str:
        krop = {
            "model": self.model_version,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": besked},
            ],
            **self._ekstra_krop,
        }
        if self._json_format:
            # Svaret skal være JSON. Adapteren validerer det alligevel bagefter.
            krop["response_format"] = {"type": "json_object"}
        anmodning = urllib.request.Request(
            f"{self._base_url}/chat/completions",
            data=json.dumps(krop).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self._noegle}",
                "Content-Type": "application/json",
            },
        )
        # Timeouten sikrer, at en hængende udbyder aldrig binder en Gunicorn-worker.
        with urllib.request.urlopen(anmodning, timeout=self._timeout) as svar:  # nosec B310
            indhold = json.loads(svar.read().decode("utf-8"))
        self.sidste_forbrug = indhold.get("usage")
        return indhold["choices"][0]["message"]["content"]
