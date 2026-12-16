# E26 Eksamen: Kompetence- og Matchplatform (Konsulentmægleren)

Teknisk MVP til 6.2 semestereksamen i *Design, konstruktion og implementering af digitale løsninger* (Økonomi og IT, Erhvervsakademi København, december 2026).

Platformen understøtter en anonymiseret dansk IT-konsulentmægler (*Konsulentmægleren*) med at flytte omkring 2.000 freelancekonsulenters CV'er fra ustrukturerede filer i SharePoint til en struktureret MySQL-database med et lagdelt Flask REST API, hårde domæneregler for profilstatus og shortlister (I1 til I7), en superviseret ML-ranker som domain service og et selvstændigt Power BI-dashboard koblet med eksterne IT-jobdata.

**Data og privatliv.** Repoet indeholder udelukkende 100 procent syntetiske konsulentprofiler og kundeopgaver genereret med et fast seed. Der indgår ingen rigtige personoplysninger, kundeoplysninger eller hemmeligheder i kode, testdata eller logs.

---

## Hurtig opstart lokalt (Windows PowerShell)

1. Kopiér `.env.example` til `.env` og udfyld egne lokale adgangskoder (`.env` ligger i `.gitignore` og må aldrig committes):

```powershell
Copy-Item .env.example .env
```

2. Start applikationen (Flask + Gunicorn) og MySQL 8.4 i Docker Compose:

```powershell
docker compose up --build
```

3. Kontrollér at applikationen svarer på `http://127.0.0.1:8000/health`:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Opret skemaet og indlæs de 300 syntetiske CV-filer (efter trin 4). Indlæsningen renser personoplysningerne og trækker erfaringerne ud af teksten:

```powershell
python -m infrastructure.db.opret_skema
python -m infrastructure.jobs.indlaes_cv_filer
```

4. Opret det lokale virtuelle miljø med Python 3.14 og installér udviklingspakkerne. Det skal kun gøres første gang:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

5. Aktivér det lokale virtuelle miljø og kør lint, tests og sikkerhedsscanning. Integrationstestene kræver, at MySQL fra trin 2 kører. Lokalt bruger de en separat database, `<MYSQL_DATABASE>_test`, som oprettes med root-brugeren første gang, så testene aldrig tømmer dine data. Testen af demoens V3-regler kræver Node.js. Mangler Node, springes den over lokalt. I CI fejler den i stedet. Kun den test: `pytest tests/unit/test_demo_v3_regler.py`.

```powershell
.\.venv\Scripts\Activate.ps1
ruff check .
pytest -v
bandit -r api application domain infrastructure
pip-audit -r requirements.txt
```

---

## Lagdelt arkitektur og mappestruktur

Løsningen er bygget som en modulær monolit i fire skarpt adskilte lag efter Ports and Adapters. `domain/` importerer hverken Flask, PyMySQL eller scikit-learn.

| Mappe | Ansvar |
|---|---|
| `api/` | Flask-endpoints, API-nøgle RBAC, CORS til interfacet, inputvalidering og audit-log |
| `application/` | Use cases (`CVIndtagService`, opgaveoprettelse, matchkørsel og shortlist-godkendelse) |
| `domain/` | Aggregater (`KonsulentProfil`, `Opgave`, `Shortlist`), value objects (`SkalKrav`, `MatchResultat` m.fl.), domænehændelser, domænefejl, ports og `MatchRankerService` |
| `infrastructure/` | ACL med rensning af personoplysninger og udtræk af erfaringer fra CV-tekst, mappe-adapter i stedet for SharePoint, PyMySQL-repositories, `MLMatchScorer` (`model_artifact.json`), LLM-adapter til trin 2 og CLI-jobs (outbox-læser, 30-dages slettejob og indlæsning af CV-filer) |
| `ml/` | Offline: syntetisk datagenerator (fast seed), træning på felter udtrukket af CV-teksten, evaluering mod SharePoint KQL- og nøgleords-baseline og måling af udtrækket (`maal_udtraek.py`) |
| `bi/` | Planlagt: Power BI-datamodel og eksportscripts til stjerneskemaet |
| `tests/` | Unit-tests (`tests/unit/`), integrationstests mod rigtig MySQL 8.4 (`tests/integration/`), API-tests og ML-tests |

---

## Arkitektur- og domænediagrammer

Diagrammerne beskriver koden i repoet og opdateres i samme pull request, når kode eller tabeller ændres.

### Context Map (Strategic DDD)

```mermaid
flowchart TD
    SP["SharePoint og CV-filer<br/>Ekstern kilde (U)"] -->|"Anti-Corruption Layer (ACL)"| CVI["CV-Indtag<br/>Supporting Context (D/U)"]
    CVI -->|"Customer-Supplier /<br/>Published Language"| KK["KonsulentKatalog<br/>Supporting Context (D/U)"]
    KK -->|"Open-Host Service / Published Language<br/>+ Eventual Consistency (outbox)"| KM["KandidatMatch<br/>Core Context (D/U)"]
    KM -->|"Published Language /<br/>Eventual Consistency"| AN["Analytics (Power BI)<br/>Supporting Context (D)"]
    KK -->|"Published Language /<br/>Eventual Consistency"| AN
    EXT["Eksterne IT-jobdata<br/>DST / jobtal (U)"] -->|"Conformist / ETL"| AN
```

### Overordnet container-arkitektur (C4)

```mermaid
flowchart TB
    KC["Searcher"]
    LED["Ledelse"]
    SRC["CV-filer<br/>mappe i MVP, SharePoint i drift"]
    LOV["Interface (Lovable)"]
    LLM["LLM-udbydere til trin 2<br/>OpenAI-kompatibel (V2) og OpenRouter (V3)"]
    EXT["Ekstern IT-jobdata (DST)"]

    subgraph DOCKER["Docker-container: Matchplatform (Python 3.14-slim, Flask + Gunicorn, appuser)"]
        API["api/<br/>REST, API-nøgle RBAC, CORS, validering"]
        APP["application/<br/>Use cases"]
        DOM["domain/<br/>KonsulentProfil, Opgave, Shortlist, MatchRankerService"]
        INF["infrastructure/<br/>ACL med rensning og udtræk, PyMySQL-repositories,<br/>MLMatchScorer (JSON), LLM-adapter og CLI-jobs"]

        API --> APP
        APP --> DOM
        APP --> INF
        INF -.->|"Implementerer ports"| DOM
    end

    DB[("MySQL 8.4<br/>Tabeller, domaenehaendelser og audit_log")]
    PBI["Power BI Desktop"]

    SRC -->|"Import via ACL"| API
    KC --> LOV
    LOV -->|"HTTPS / REST JSON"| API
    INF -->|"Renset CV-tekst for top 30<br/>V3 kun lokalt, slået fra i Azure"| LLM
    INF -->|"PyMySQL"| DB
    DB -->|"Analytiske udtræk / views"| PBI
    EXT -->|"CSV / ETL"| PBI
    LED -->|"Dashboard"| PBI
```

### Domænemodel (UML)

```mermaid
classDiagram
    class KonsulentProfil {
        <<Aggregate Root>>
        +UUID id
        +ProfilStatus status
        +tuple~KompetenceErfaring~ erfaringer
        +bool sikkerhedsgodkendt
        +frozenset~str~ sprog
        +date sidst_opdateret
        +date frameldt_dato
        +int version
        +kan_matches() bool
        +aktiver(i_dag, tidspunkt) void
        +deaktiver(tidspunkt) void
        +frameld(i_dag, tidspunkt) void
        +slet_efter_frist(i_dag, tidspunkt, frist_dage) void
        +til_anonymiseret_profil() AnonymiseretProfil
    }

    class KompetenceErfaring {
        <<Value Object>>
        +str rolle
        +int rolle_aar
        +str teknologi
        +int teknologi_aar
        +str branche
        +str arbejdsform
    }

    class AnonymiseretProfil {
        <<Value Object>>
        +UUID konsulent_id
        +tuple~KompetenceErfaring~ erfaringer
        +bool sikkerhedsgodkendt
        +frozenset~str~ sprog
    }

    class Opgave {
        <<Aggregate Root>>
        +UUID id
        +str titel
        +datetime oprettet
        +OpgaveKravprofil kravprofil
        +str beskrivelse
    }

    class OpgaveKravprofil {
        <<Value Object>>
        +str oensket_rolle
        +str branche
        +frozenset~SkalKrav~ skal_krav
        +frozenset~str~ boer_krav
        +opfyldes_af(profil) bool
    }

    class SkalKrav {
        <<Value Object>>
        +SkalKravType type
        +str vaerdi
        +opfyldes_af(profil) bool
    }

    class Shortlist {
        <<Aggregate Root>>
        +UUID id
        +UUID opgave_id
        +ShortlistStatus status
        +str godkendt_af
        +datetime godkendt_tidspunkt
        +datetime oprettet
        +int version
        +opret(opgave_id, tidspunkt) Shortlist$
        +tilfoej_kandidat(profil, match_score, kravprofil) void
        +afvis_kandidat(konsulent_id, aarsag, tidspunkt) void
        +marker_inaktiv(konsulent_id, tidspunkt) void
        +godkend(searcher_id, aktive_ids, tidspunkt) void
        +leveret_metode() str
    }

    class ShortlistKandidat {
        <<Entity>>
        +UUID konsulent_id
        +MatchScore match_score
        +KandidatBeslutning beslutning
        +str afvisnings_aarsag
        +bool markeret_inaktiv
    }

    class MatchScore {
        <<Value Object>>
        +float score
        +str model_version
        +tuple~str~ aarsager
        +float trin2_score
    }

    class MatchResultat {
        <<Value Object>>
        +AnonymiseretProfil profil
        +MatchScore match_score
    }

    class MatchRankerService {
        <<Domain Service>>
        +ranger(kravprofil, profiler) list~MatchResultat~
        +anvend_vurdering(forudvalg, vurderede, antal, version) list~MatchResultat~
    }

    class VurderetKandidat {
        <<Value Object>>
        +UUID konsulent_id
        +str begrundelse
        +str spoergsmaal
        +float score
        +str bemaerkning
    }

    class KandidatVurderingPort {
        <<interface>>
        +str model_version
        +vurder(opgave, kandidater, antal) list~VurderetKandidat~
    }

    KonsulentProfil "1" *-- "1..*" KompetenceErfaring
    KonsulentProfil ..> AnonymiseretProfil : producerer
    Opgave "1" *-- "1" OpgaveKravprofil
    OpgaveKravprofil "1" *-- "0..*" SkalKrav
    Shortlist ..> Opgave : refererer via opgave_id
    Shortlist "1" *-- "0..5" ShortlistKandidat
    Shortlist ..> OpgaveKravprofil : validerer I4
    Shortlist ..> AnonymiseretProfil : modtager ved tilfoej_kandidat
    ShortlistKandidat "1" *-- "1" MatchScore
    MatchResultat "1" *-- "1" AnonymiseretProfil
    MatchResultat "1" *-- "1" MatchScore
    MatchRankerService ..> OpgaveKravprofil : læser
    MatchRankerService ..> AnonymiseretProfil : filtrerer og scorer
    MatchRankerService ..> MatchResultat : returnerer
    KandidatVurderingPort ..> VurderetKandidat : returnerer
    MatchRankerService ..> VurderetKandidat : må kun vælge fra forudvalget
```

### Fysisk datamodel (ERD i MySQL 8.4)

Stiplede linjer er ID-referencer på tværs af bounded contexts uden fremmednøgle. `SHORTLIST_KANDIDATER` har en sammensat unik nøgle på `(shortlist_id, konsulent_id)`.

```mermaid
erDiagram
    KONSULENTPROFILER ||--o{ KOMPETENCEERFARINGER : har
    OPGAVER ||--o{ SHORTLISTER : faar
    SHORTLISTER ||--o{ SHORTLIST_KANDIDATER : indeholder
    SHORTLIST_KANDIDATER }o..|| KONSULENTPROFILER : "ID-reference"
    CV_KILDER |o..|| KONSULENTPROFILER : "ID-reference"

    KONSULENTPROFILER {
        char36 id PK
        varchar20 status
        boolean sikkerhedsgodkendt
        varchar100 sprog_csv
        date sidst_opdateret
        date frameldt_dato
        int version
        datetime oprettet
    }

    KOMPETENCEERFARINGER {
        bigint id PK
        char36 konsulent_id FK
        varchar60 rolle
        int rolle_aar
        varchar80 teknologi
        int teknologi_aar
        varchar60 branche
        varchar30 arbejdsform
    }

    CV_KILDER {
        char36 id PK
        char64 cv_hash UK
        char36 konsulent_id
        varchar255 kilde_reference
        mediumtext renset_tekst
        datetime oprettet
    }

    OPGAVER {
        char36 id PK
        varchar120 titel
        varchar60 oensket_rolle
        varchar60 branche
        json skal_krav_json
        json boer_krav_json
        text beskrivelse "kundens tekst, valgfri"
        datetime oprettet
    }

    SHORTLISTER {
        char36 id PK
        char36 opgave_id FK
        varchar20 status
        varchar60 godkendt_af
        datetime godkendt_tidspunkt
        int version
        datetime oprettet
    }

    SHORTLIST_KANDIDATER {
        bigint id PK
        char36 shortlist_id FK
        char36 konsulent_id
        decimal52 match_score
        decimal52 trin2_score "V3-point, tom uden V3"
        varchar80 model_version "ML-model, LLM og promptversion"
        json match_aarsager_json "begrundelse, Spørg: og ML-årsager"
        varchar20 beslutning
        varchar255 afvisnings_aarsag
        boolean markeret_inaktiv
    }

    DOMAENEHAENDELSER {
        bigint id PK
        varchar80 haendelsestype
        varchar40 aggregat_type
        char36 aggregat_id
        json payload_json
        datetime tidspunkt
        datetime behandlet
    }

    AUDIT_LOG {
        bigint id PK
        varchar60 aktoer_id
        varchar60 handling
        varchar40 ressource_type
        char36 ressource_id
        int statuskode
        datetime tidspunkt
    }
```

---

## Trin 2: ML, ML + V2 eller ML + V3

Searcheren vælger metoden pr. match. Uden valg virker kaldet som før: ML + V2, når V2 er slået til, ellers ML alene. Alle tre metoder starter med samme ML-forudvalg af højst 30 aktive profiler, der opfylder skal-kravene.

**Hvor metoden afgøres.** Routen i `api/match.py` læser kun kroppen, kobler den valgte metode til sin adapter og formaterer svaret. Reglerne ligger i de indre lag:

- `vaelg_metode` i `application/match/shortlister.py` vælger standardmetoden, afviser en ukendt metode og giver årsagen, hvis metoden ikke er slået til på serveren.
- `koer_match_med_metode` i samme fil kører matchet og returnerer `MatchUdfald` med ønsket metode, leveret metode og årsag, også når en åben liste returneres uændret.
- `Shortlist.leveret_metode` i domænet udleder metoden af kandidaternes scorer: en `trin2_score` betyder V3, et plus i modelversionen betyder V2, ellers ML. Metoden gemmes ikke i databasen, så den udledes ét sted.

```mermaid
sequenceDiagram
    participant R as api/match.py
    participant U as application (use case)
    participant S as Shortlist (domæne)
    participant A as Adapter til V2 eller V3
    R->>U: vaelg_metode(ønsket, slået til)
    U-->>R: metode og evt. årsag
    R->>U: koer_match_med_metode(metode, adapter)
    U->>A: vurder(opgave, forudvalg, 5)
    A-->>U: VurderetKandidat eller VurderingFejl
    U->>S: opret og tilfoej_kandidat
    U->>S: leveret_metode
    U-->>R: MatchUdfald (liste, ny, ønsket, leveret, årsag)
    R-->>R: kun JSON
```

| Metode | Hvad sker der | Hvor står scoren |
|---|---|---|
| `ml` | ML-rækkefølgen, de fem bedste | `score` |
| `ml+v2` | Én LLM-vurdering af alle 30 med de første 4.000 tegn pr. CV. Modellen vælger højst fem | `score` (ML) |
| `ml+v3` | Ét kald pr. CV med hele opgaven og hele det rensede CV (højst 30.000 tegn). Modellen giver kun belæg og trin, og Python regner point fra 0 til 100 | `score` (ML) og `trin2_score` (V3) |

**Sådan virker V3.** Prompten ligger i `infrastructure/llm/prompts/trin2-v3.txt` og er den samme som i forsøget. Hvert CV får en kandidatetiket (K1, K2 ...) i en blandet rækkefølge med fast frø, og modellen ser hverken ML-score, ML-placering eller andre kandidater. Svaret skal citere CV'et ordret. `infrastructure/llm/v3_point.py` tjekker citaterne og regner point:

- Skal-krav 50, bør-krav 10, rolle 20, branche 10 og eget bidrag 10. Findes kun én slags teknologikrav, får den 60. Mangler en del, normaliseres resten til 100.
- Teknologi vægtes efter seneste brug: under 2 år giver fuld vægt, 2 til 4 år eller ukendt år halv vægt og 5 år eller mere en tiendedel.
- Et skal-krav uden belæg holder kandidaten ude af top 5, indtil searcheren har afklaret det.
- Står kandidat 5 og 6 lige, får de valgte en bemærkning om pointlighed.
- Alder og timepris indgår ikke. Searcheren godkender altid listen.

**Fejl giver ML-listen, aldrig en halv V3-liste.** Hvert CV får ét genforsøg ved ugyldigt svar, timeout, 429 eller serverfejl. 401, 402 og 403 (ingen adgang til modellen) stopper alle kald med det samme. Mangler bare ét svar, er et CV over 30.000 tegn, eller rammes den samlede tidsgrænse, gemmes ML-listen med årsagen i `metode_aarsag`. Ingen databasetransaktion er åben, mens modellen arbejder, og før listen gemmes, tjekkes det igen, om en anden liste er kommet til. Et sent svar kan derfor ikke ændre en liste, der allerede findes.

**Opsætning.** V3 slås til i `.env`, og `docker compose up` sender værdierne videre til appen:

```powershell
V3_UDBYDER=openrouter
OPENROUTER_API_KEY=<din nøgle>
V3_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
```

Kun modeller, der ender på `:free`, accepteres, og OpenRouter får besked på ikke at skifte til en anden udbyder. Standardgrænsen er 25 sekunder i alt, så et match holder sig under Gunicorns grænse på 30 sekunder. Med den gratis model rækker det ikke til ét eneste CV, så standarden giver ML-listen. Ét kald tog 131 sekunder i liveprøven, og forsøget brugte op til 6 minutter pr. kald. Til en liveprøve skal begge grænser hæves. Et kald må vare lige så længe som hele trinnet, medmindre `V3_TIMEOUT_SEKUNDER` er sat:

```powershell
GUNICORN_CMD_ARGS=--timeout 400
V3_SAMLET_SEKUNDER=360
```

**API-eksempler.**

```powershell
$h = @{ Authorization = "Bearer $env:API_NOEGLE_SEARCHER" }
$opgave = @{
  titel = "Mainframe-migrering i bank"; oensket_rolle = "Udvikler"; branche = "Bank"
  skal_krav = @(@{ type = "teknologi"; vaerdi = "COBOL" }); boer_krav = @("DB2")
  beskrivelse = "Konsulenten skal selv kode batchjob i COBOL."
} | ConvertTo-Json -Depth 4
$id = (Invoke-RestMethod -Method Post http://127.0.0.1:8000/opgaver -Headers $h -Body $opgave -ContentType application/json).opgave_id
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/opgaver/$id/match" -Headers $h -Body '{"metode": "ml+v3"}' -ContentType application/json
```

Svaret viser, hvad searcheren bad om, hvad der blev leveret, og hvorfor de er forskellige:

```json
{
  "metode_oensket": "ml+v3",
  "metode_leveret": "ml",
  "metode_aarsag": "Trin 2 fejlede: Ingen adgang til modellen (HTTP 401)",
  "kandidater": [{"konsulent_id": "...", "score": 91.2, "trin2_score": null, "model_version": "logreg-v2", "aarsager": ["..."]}]
}
```

`GET /shortlister/<id>` viser også `metode_leveret` og `trin2_score`. En ukendt metode giver `400`. Har opgaven allerede en åben shortlist, returneres den uændret med `200` og en årsag, hvis metoden ikke passer.

**Tests af V3.** Alt kører uden netværk:

```powershell
pytest tests/unit/test_v3_point.py tests/unit/test_v3_vurdering.py tests/unit/test_v3_use_case.py tests/unit/test_v3_klient.py tests/unit/test_match_metode.py
pytest tests/api/test_match_v3.py tests/integration/test_opgave_repository.py tests/integration/test_shortlist_repository.py
```

| Testet med | Hvad |
|---|---|
| Gemte svar fra forsøget (`tests/fixtures/v3_gemte_svar.json`, uden CV-tekst) | Fem svar fra opgave 29 og 30 giver samme point som forsøget, også et CV på over 10.000 tegn med citat efter tegn 4.000, et uafklaret skal-krav og pointlighed på 80 |
| Testdobbelt (`tests/unit/v3_testdobbelt.py`) | Blinding, rækkefølge, højst fem, pointlighed, 30.000-grænsen, ugyldigt svar og genforsøg, 429, 401 til 403, tidsgrænse, alle tre metoder gennem API'et, framelding efter en V3-liste og ML som reserve |
| Rigtig udbyder | Én liveprøve 15/12 med ét syntetisk CV (opgave 30) gennem OpenRouter. Gyldigt svar i første forsøg, 131 sekunder, 85 point mod forsøgets 80. Forskellen er trinnet for eget bidrag, så samme model kan give et andet trin. Et helt match med 30 CV'er er ikke kørt |

**Begrænsninger.**

- Kaldet er synkront. Med 30 CV'er og omkring to minutter pr. kald tager et match med fire kald ad gangen omkring et kvarter. Azure Container Apps afbryder en HTTP-anmodning efter 240 sekunder, så V3 kan ikke køre et helt match i Azure. Det kræver en baggrundskø, som ikke er bygget. V3 er derfor slået fra i Azure og vises lokalt.
- Forsøget kaldte modellen gennem OMP med Dannys login. Serveren kalder OpenRouter direkte med en nøgle, så den kan ikke bruge et OMP-login.
- Forsøgets formatkontrol rettede 21 svar med Codex bagefter. Backend retter kun kodeblokke og citater, der afviger i mellemrum, linjeskift eller fed skrift. Resten giver ML-listen.
- Prototypen til searcheren findes i to udgaver, og ingen af dem kalder API'et i dag. Den fulde version er et Claude Artifact uden for repoet. API-kontrakten ovenfor er det, den skal kalde, og forbindelsen er ikke testet. Webudgaven på `/demo` har faste data og skal ikke kalde API'et (se næste afsnit).
- **Metoden gemmes ikke, den udledes.** `Shortlist.leveret_metode` læser den af kandidaternes scorer: en `trin2_score` betyder V3, og et plus i `model_version` betyder V2 (fx `logreg-v2+model/trin2-v2`). Plusset er en konvention, som adapterne til trin 2 sætter, og ingen test knytter adapterne og domænet sammen. Får en ML-model en dag et plus i sin version, vil listen fejlagtigt stå som V2. Løsningen er en kolonne `metode` på shortlisten, der gemmes, når listen laves. Den kræver en migration og er ikke lavet.

---

## Webudgaven af prototypen på /demo

`/demo` viser en webudgave af prototypen til searcheren, så den kan ses uden Claude-login. Lokalt: `http://127.0.0.1:8000/demo`.

- **Indhold:** kunder, opgaver, ML-forudvalg, vurdering af CV mod opgave og godkendelse af en shortlist. Alle data er syntetiske: konsulenterne er CV'erne i `data/synthetic/`, og kunderne Bank Alfa, Styrelse Beta, Energi Gamma og Pharma Delta er opdigtede. Kundevidenen starter med fire syntetiske kundedokumenter.
- **V3-point:** siden viser de gemte svar fra V3-forsøget med Nemotron for 51 par af opgave og konsulent og regner point med en JavaScript-udgave af reglerne i `infrastructure/llm/v3_point.py`. `tests/unit/test_demo_v3_regler.py` sammenligner de to udgaver. Den skærer reglerne, forsøgets gemte svar og demodata ud af `index.html`, kører reglerne i Node og sender de samme 4.173 svar gennem backendens egne funktioner. Begge skal acceptere eller afvise, med samme fejltekst og samme point, og de 51 gemte svar skal give forsøgets score. Par uden et gemt svar står som "Ikke vurderet i forsøget". Sparring og forslag er faste demosvar. Et mærke øverst på siden siger det.
- **Filer:** `api/demo_filer/index.html` og `mock_demo.js`. De er genereret af prototypens byggescripts, som ligger uden for repoet, og er kopieret ind uændret. Data gemmes kun i browserfanen (`sessionStorage`).
- **Uden login, bevidst:** ruten er offentlig ligesom `/health`. Siden kalder ikke API'et og bruger hverken nøgle eller database. Kun de to filer kan hentes, og alle andre navne giver 404. CSP med `connect-src 'none'` og `form-action 'none'` forhindrer, at siden sender noget ud af browseren. Rate limiting gælder som for API'et, med samme begrænsning som beskrevet i `api/rate_limit.py`. Ruten skrives ikke i `audit_log`, fordi `api/audit.py` kun logger beskyttede ruter.
- **Kendt begrænsning:** CSP tillader inline script og style, fordi prototypen er én HTML-fil. Risikoen er lav, fordi siden ikke kan sende noget ud.
- **Test:** `pytest tests/api/test_demo.py` (uden database). Testene dækker redirect, sikkerhedsheaders, ukendte navne og sti-traversal, metoder, gentagne kald, rate limiting på `/demo/`, og at de rigtige filer findes og ikke indeholder kendte mønstre for adresser udefra. Regnereglerne testes af `pytest tests/unit/test_demo_v3_regler.py`, som kræver Node. Ikke testet i repoet: at ruten holdes ude af `audit_log`, at browseren faktisk blokerer efter CSP, og selve sidens brugerflade. Siden er afprøvet manuelt i en browser.

## Hårde invarianter (I1 til I7) og API-status

| ID | Invariant håndhævet i `domain/` (og `CVIndtagService`) | HTTP-status |
|---|---|---|
| **I1** | Kun profiler med `ProfilStatus.AKTIV` må indgå i søgning og match | `422` (filtreres før ML) |
| **I2** | Samme `CVHash` opretter aldrig en dubletprofil (idempotens i `cv_kilder`) | `200 OK` med eksisterende ID |
| **I3** | En `Shortlist` må højst rumme fem kandidater (inkl. afviste) og ingen dubletter | `409 Conflict` |
| **I4** | En kandidat uden alle ufravigelige `SkalKrav` blokeres | `422 Unprocessable Entity` |
| **I5** | Godkendelse kræver mindst én ikke-afvist kandidat, at alle ikke-afviste er aktive, og anden godkendelse afvises | `422` (tom) / `409 Conflict` |
| **I6** | Afvisning af en kandidat på åben shortlist kræver ikke-tom `AfvisningsAarsag` | `422` / `404` / `409` |
| **I7** | En frameldt profil kan ikke genaktiveres og slettes sammen med sin række i `cv_kilder` efter opbevaringsfristen (30 dage) | `422 Unprocessable Entity` |

**Implementeringsstatus:**
- Implementeret nu: `GET /health`, `GET /ready`, API-nøgle RBAC, CORS, rate limiting (429) og `audit_log`, `GET /analyse/oversigt` til BI-rollen, Docker (non-root `appuser`), `docker-compose.yml` med MySQL 8.4, CI (`lint`, `test`, `security`, `build` og push til GHCR), hele `domain/` (I1 til I7), webudgaven af prototypen på `/demo`, CV-indtag fra fri tekst med rensning og udtræk, match i to trin (ML-modellen `logreg-v2` vælger top 30, og en LLM skærer ned til fem med reserve i ML-rækkefølgen), shortlist med godkendelse og afvisning, outbox-læser og slettejob, samt scripts til Azure Container Apps og MySQL.
- Implementeret og kun testet lokalt: V3 som tredje valg i trin 2 (se afsnittet om trin 2 ovenfor). V3 er slået fra i Azure.
- Under opbygning: automatisk deploy fra GitHub til Azure og Power BI-dashboard (`bi/`).

---

## Brug af AI i koden

Repoet er udviklet med **Claude Code**, **Oh My Pi** og **Antigravity (Gemini)**. Roller som code-reviewer og qa kører lokalt hos den studerende før hver pull request og ligger ikke i repoet. Gemini har skrevet de 300 syntetiske CV'er i `data/synthetic/cv_filer/`, og en anden model har skrevet de 25 uafhængige CV'er, der bruges til at måle udtrækket. Begge mapper har en `KILDE.md` med model og fremgangsmåde.

- **Arbejdsdeling.** Arkitektur, domænemodel, diagrammer og rapport udarbejdes og krydstjekkes på tværs af værktøjerne, mens kode, migreringer og tests bygges på separate feature-branches.
- **Kvalitetssikring og ansvar.** Alle forretningsregler, afgrænsninger og arkitekturvalg godkendes af den studerende, som står inde for alt indhold og kan forklare koden ved den mundtlige prøve. Hver pull request skal bestå automatisk `ruff`-lint, `pytest` (unit- og integrationstests mod rigtig MySQL 8.4), `Bandit`, `pip-audit` og Docker-build før merge til `main`.
- **V3 i backend.** Integrationen af V3 (pointmodel, adapter, API-valg og tests) er skrevet med Claude Code ud fra en brief fra den studerende. Prompten og pointreglerne er flyttet uændret fra forsøget, hvor Nemotron 3 Ultra blev kaldt gennem Oh My Pi, og Codex rettede formatet på 21 af 180 svar. De gemte svar i `tests/fixtures/` er syntetiske og indeholder ingen CV-tekst.
- **Fuld AI-deklaration.** Den samlede oversigt over anvendte AI-værktøjer, formål og kontrol fremgår af rapportens bilag A.
