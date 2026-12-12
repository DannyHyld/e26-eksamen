# Kilde- og AI-dokumentation for syntetiske CV-filer

- **Dato:** 2026-12-12 (opdateret fra første 150 til 600-ords udgave den 2026-12-11 til fulde 2 til 5-siders konsulent-CV'er efter anciennitet)
- **Værktøj og model:** Google Antigravity (Google DeepMind, Gemini-model kørt i små portioner på 4 til 5 konsulenter pr. forfatteragent via `run_workflow` med automatisk validering og op til 3 reparationsrunder)
- **Inputkilde:** Udelukkende `data/synthetic/konsulenter.json` (300 profiler, inkl. inaktive og frameldte). Hverken `data/synthetic/opgaver.json`, `data/synthetic/ml_evaluering.json` eller kode i `ml/` blev åbnet under skrivningen af CV-filerne.
- **Output:** 300 frie CV-tekstfiler (`CONS-001.txt` til `CONS-300.txt`) i `data/synthetic/cv_filer/`.
- **Personoplysninger:** Samtlige personoplysninger i de 300 filer er 100 procent falske testdata i fast, genkendeligt format (`Testkonsulent 001` til `Testkonsulent 300`, `konsulent001@example.com` til `konsulent300@example.com`, `+45 00 00 00 01` til `+45 00 00 03 00` samt `Testvej 1, 0000 Testby` til `Testvej 300, 0000 Testby`). Ingen rigtige personnavne, firmanavne, adresser eller CPR-numre indgår.

## Længde- og kvalitetskontrol gennemført før aflevering

- **Antal filer:** 300 (`CONS-001.txt` til `CONS-300.txt`) plus `KILDE.md`.
- **Anciennitetsstyret længde (2 til 5 normalsider à 2.400 tegn):**
  - 2 til 4 års erfaring: 550 til 1.150 ord (3 til 4 konkrete kundeprojekter)
  - 5 til 9 års erfaring: 800 til 1.450 ord (5 til 6 konkrete kundeprojekter)
  - 10 til 16 års erfaring: 1.050 til 1.950 ord (6 til 9 konkrete kundeprojekter)
- **Målte ordtal på tværs af alle 300 filer:** Minimum 647 ord, gennemsnit **1.150,1 ord**, maksimum 1.587 ord.
- **Målte tegntal på tværs af alle 300 filer:** Minimum 5.001 tegn (ca. 2,1 normalsider), gennemsnit **9.240,0 tegn** (ca. 3,85 normalsider), maksimum 13.044 tegn (ca. 5,4 normalsider), samlet 2.771.989 tegn.
- **Automatisk kontrol på alle 300 filer (0 fejl):** Længderamme efter anciennitet, falsk navn (mindst 2 forekomster pr. fil), falsk mail, falsk telefonnummer, falsk adresse, fravær af rigtige navne, kendte danske firmanavne og CPR-mønstre, fuld dækning af profilens teknologier uden ekstra hallucinerede teknologier, korrekt sprog samt korrekt status for sikkerhedsgodkendelse.
- **Manuelle stikprøver mod `konsulenter.json` (10 CV'er):** `CONS-004`, `CONS-017`, `CONS-055`, `CONS-088`, `CONS-124`, `CONS-167`, `CONS-201`, `CONS-235`, `CONS-271` og `CONS-300`.

## Prompt anvendt til genereringen

### Oprindelig opgaveprompt fra studerende (med opjustering til 2 til 5 sider efter anciennitet)

```text
Du skal skrive syntetiske CV'er som fri tekst til et eksamensprojekt. De skal ligne rigtige CV'er, så systemet kan vise, at det henter CV'er, renser dem for personoplysninger og selv trækker kompetencerne ud af teksten.

Hvor
- Repoet ligger i C:\Users\danny\Projects\e26-eksamen.
- Skriv kun nye filer i data/synthetic/cv_filer/ (<konsulent_kode>.txt samt KILDE.md).
- Du må ikke ændre andre filer, og du må ikke køre pytest, committe eller pushe.

Kilden
- Læs kun data/synthetic/konsulenter.json. Åbn ikke opgaver.json, ml_evaluering.json eller noget i ml/.

Krav til hvert CV (opgraderet fra 150-600 ord til realistiske 2 til 5 sider efter anciennitet)
- Det skal passe 100 % med profilen: alle roller, teknologier, år (regnet ud fra 11. december 2026), brancher, sprog og sikkerhedsgodkendelse skal fremgå, uden kompetencer profilen ikke har.
- Personlig og faglig profil, fyldig kronologisk projekt- og ansættelseshistorik hos forskellige anonymiserede kunder, konkrete opgaver og resultater, uddannelse/kurser samt sprog og sikkerhedsgodkendelse.
- Varieret opbygning uden skabelon-script, arbejdsform vist gennem verberne (kodede, designede, ledte), naturlige danske rollesynonymer, svære tilfælde (projektleder der nævner teknologier mange gange uden at kode, udvikler/specialist der deltog i styregruppemøder, samt CV'er uden separat kompetenceliste).
- Tydeligt falske personoplysninger: Testkonsulent NNN (overskrift + 1-2 gange i teksten), konsulentNNN@example.com, +45 00 00 0X XX, Testvej N, 0000 Testby. Ingen rigtige person- eller firmanavne, ingen CPR-numre, ingen hobbyer, helbred eller familie.
```

### Portionsprompt anvendt pr. batch på 4 til 5 konsulenter

```text
Du skriver portion {batch_nr} (præcis 4 til 5 fyldige, autentiske danske IT-freelancekonsulent-CV'er).
Kald IKKE nogen fil- eller terminalværktøjer. Skriv alle CV'er i fuld længde og returnér dem efter JSON-skemaet.

Hvert CV skal føles som et ægte, gennemarbejdet dansk konsulent-CV på 2 til 5 sider efter anciennitet:
1. En fyldig, menneskelig personlig og faglig profil (ingen hobbyer, helbred eller familie).
2. En fyldig kronologisk projekt- og ansættelseshistorik (nyeste øverst, regnet ud fra 11. december 2026) med flere forskellige anonymiserede kunder inden for konsulentens brancher. Brug aldrig rigtige firmanavne.
3. Hvert enkelt projekt har periode/årstal, kundetype/branche, rolle, forretningsmæssig baggrund, 4 til 7 konkrete linjer om konsulentens egne leverancer (med tydelige verber for arbejdsform), resultater og anvendte teknologier.
4. Uddannelse, relevante kurser og generelle metodecertificeringer samt sprog og sikkerhedsgodkendelse.
5. Streng overholdelse af min_ord til maks_ord, nøjagtig falsk kontaktinfo, navn mindst 2 gange, nul rigtige personnavne/CPR, nul hallucinerede teknologier og nul tankestreger.
```
