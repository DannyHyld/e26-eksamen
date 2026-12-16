-- Databaseskema for e26-eksamen i MySQL 8.4.
-- CREATE TABLE IF NOT EXISTS gør, at filen kan køres igen uden at røre eksisterende data.
-- Fremmednøgler bruges kun inden for samme context. På tværs af contexts gemmes kun ID'et,
-- så en profil kan slettes efter I7 uden at ødelægge gamle shortlister.
-- Brug ikke semikolon i kommentarer, fordi filen deles op ved semikolon.

-- KonsulentKatalog

CREATE TABLE IF NOT EXISTS konsulentprofiler (
    id CHAR(36) NOT NULL PRIMARY KEY,
    status VARCHAR(20) NOT NULL,
    sikkerhedsgodkendt BOOLEAN NOT NULL,
    sprog_csv VARCHAR(100) NOT NULL,
    sidst_opdateret DATE NOT NULL,
    frameldt_dato DATE NULL,
    version INT NOT NULL DEFAULT 1,
    oprettet DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_profil_status CHECK (status IN ('aktiv', 'inaktiv', 'frameldt'))
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS kompetenceerfaringer (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    konsulent_id CHAR(36) NOT NULL,
    rolle VARCHAR(60) NOT NULL,
    rolle_aar INT NOT NULL,
    teknologi VARCHAR(80) NOT NULL,
    teknologi_aar INT NOT NULL,
    branche VARCHAR(60) NOT NULL,
    arbejdsform VARCHAR(30) NOT NULL,
    CONSTRAINT fk_erfaring_profil FOREIGN KEY (konsulent_id)
        REFERENCES konsulentprofiler (id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- CV-Indtag. UNIQUE på cv_hash er databasens værn mod dubletprofiler (I2).

CREATE TABLE IF NOT EXISTS cv_kilder (
    id CHAR(36) NOT NULL PRIMARY KEY,
    cv_hash CHAR(64) NOT NULL,
    konsulent_id CHAR(36) NOT NULL,
    kilde_reference VARCHAR(255) NOT NULL,
    -- CV-teksten efter rensning. LLM-trinnet læser den. Den slettes sammen med profilen (I7).
    renset_tekst MEDIUMTEXT NULL,
    oprettet DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_cv_hash UNIQUE (cv_hash)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- KandidatMatch

CREATE TABLE IF NOT EXISTS opgaver (
    id CHAR(36) NOT NULL PRIMARY KEY,
    titel VARCHAR(120) NOT NULL,
    oensket_rolle VARCHAR(60) NOT NULL,
    branche VARCHAR(60) NOT NULL,
    skal_krav_json JSON NOT NULL,
    boer_krav_json JSON NOT NULL,
    beskrivelse TEXT NULL,
    oprettet DATETIME NOT NULL
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS shortlister (
    id CHAR(36) NOT NULL PRIMARY KEY,
    opgave_id CHAR(36) NOT NULL,
    status VARCHAR(20) NOT NULL,
    godkendt_af VARCHAR(60) NULL,
    godkendt_tidspunkt DATETIME NULL,
    version INT NOT NULL DEFAULT 1,
    oprettet DATETIME NOT NULL,
    CONSTRAINT ck_shortlist_status CHECK (status IN ('aaben', 'godkendt')),
    CONSTRAINT fk_shortlist_opgave FOREIGN KEY (opgave_id) REFERENCES opgaver (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- UNIQUE på (shortlist_id, konsulent_id) er et ekstra værn mod dubletter, hvis koden fejler (I3).
CREATE TABLE IF NOT EXISTS shortlist_kandidater (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    shortlist_id CHAR(36) NOT NULL,
    konsulent_id CHAR(36) NOT NULL,
    match_score DECIMAL(5, 2) NOT NULL,
    trin2_score DECIMAL(5, 2) NULL,
    model_version VARCHAR(80) NOT NULL,
    match_aarsager_json JSON NOT NULL,
    beslutning VARCHAR(20) NOT NULL,
    afvisnings_aarsag VARCHAR(255) NULL,
    markeret_inaktiv BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT uq_kandidat_paa_shortlist UNIQUE (shortlist_id, konsulent_id),
    CONSTRAINT fk_kandidat_shortlist FOREIGN KEY (shortlist_id)
        REFERENCES shortlister (id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- Fælles for alle contexts

-- behandlet er NULL, indtil hændelseslæseren har behandlet hændelsen.
CREATE TABLE IF NOT EXISTS domaenehaendelser (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    haendelsestype VARCHAR(80) NOT NULL,
    aggregat_type VARCHAR(40) NOT NULL,
    aggregat_id CHAR(36) NOT NULL,
    payload_json JSON NOT NULL,
    tidspunkt DATETIME NOT NULL,
    behandlet DATETIME NULL,
    INDEX ix_ubehandlede (behandlet, id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS audit_log (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    aktoer_id VARCHAR(60) NOT NULL,
    handling VARCHAR(60) NOT NULL,
    ressource_type VARCHAR(40) NOT NULL,
    ressource_id CHAR(36) NULL,
    statuskode INT NOT NULL,
    tidspunkt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- Analyse (Power BI). Stjerneskema som views, så Power BI læser de samme tal som API'et.
-- Ingen navne eller CV-tekst, kun pseudonyme konsulent-ID'er.

CREATE OR REPLACE VIEW bi_fakta_kandidat AS
SELECT k.shortlist_id, s.opgave_id, k.konsulent_id, k.match_score, k.model_version,
       k.beslutning, k.afvisnings_aarsag, k.markeret_inaktiv, DATE(s.oprettet) AS dato
FROM shortlist_kandidater k
JOIN shortlister s ON s.id = k.shortlist_id;

CREATE OR REPLACE VIEW bi_fakta_shortlist AS
SELECT s.id AS shortlist_id, s.opgave_id, s.status, s.oprettet, s.godkendt_tidspunkt,
       TIMESTAMPDIFF(MINUTE, o.oprettet, s.godkendt_tidspunkt) AS minutter_til_godkendt
FROM shortlister s
JOIN opgaver o ON o.id = s.opgave_id;

CREATE OR REPLACE VIEW bi_dim_opgave AS
SELECT id AS opgave_id, titel, oensket_rolle, branche, DATE(oprettet) AS dato
FROM opgaver;

CREATE OR REPLACE VIEW bi_dim_kompetence AS
SELECT e.konsulent_id, e.rolle, e.teknologi, e.branche, e.arbejdsform, e.rolle_aar,
       e.teknologi_aar, p.status
FROM kompetenceerfaringer e
JOIN konsulentprofiler p ON p.id = e.konsulent_id;
