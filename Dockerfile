# slim er Debian uden compilere og dokumentation, så imaget er lille og har færre sårbarheder.
FROM python:3.14-slim

# Kobler pakken i GHCR til repoet, så den vises under repoets Packages.
LABEL org.opencontainers.image.source="https://github.com/DannyHyld/e26-eksamen"

# Ingen .pyc-filer i imaget, og logs kommer ud med det samme.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# En almindelig bruger uden login. Bryder nogen ind i appen, er de ikke root i containeren.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser

# Afhængigheder først, så Docker genbruger laget, når kun koden ændrer sig.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ api/
COPY application/ application/
COPY domain/ domain/
COPY infrastructure/ infrastructure/

USER appuser

EXPOSE 8000

# Gunicorn i stedet for Flasks udviklingsserver, som ikke er lavet til drift.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "api.app:create_app()"]
