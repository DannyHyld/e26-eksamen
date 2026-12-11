# Kilde- og AI-dokumentation for syntetiske CV-filer

- **Dato:** 2026-12-11
- **Værktøj og model:** Google Antigravity (Google DeepMind, Gemini-model med 15 parallelle forfatteragenter kørt i portioner af 20 konsulenter via `run_workflow`)
- **Inputkilde:** Udelukkende `data/synthetic/konsulenter.json` (300 profiler, inkl. inaktive og frameldte). Hverken `data/synthetic/opgaver.json`, `data/synthetic/ml_evaluering.json` eller kode i `ml/` blev åbnet under skrivningen af CV-filerne.
- **Output:** 300 frie CV-tekstfiler (`CONS-001.txt` til `CONS-300.txt`) i `data/synthetic/cv_filer/`.
- **Personoplysninger:** Samtlige personoplysninger i de 300 filer er 100 procent falske testdata i fast, genkendeligt format (`Testkonsulent 001` til `Testkonsulent 300`, `konsulent001@example.com` til `konsulent300@example.com`, `+45 00 00 00 01` til `+45 00 00 03 00` samt `Testvej 1, 0000 Testby` til `Testvej 300, 0000 Testby`). Ingen rigtige navne, adresser eller CPR-numre indgår.

## Kvalitetskontrol gennemført før aflevering

- **Antal filer:** 300 (`CONS-001.txt` til `CONS-300.txt`).
- **Længde:** Minimum 161 ord, gennemsnit 205,1 ord, maksimum 275 ord (alle inden for kravet 150 til 600 ord).
- **Automatisk kontrol på alle 300 filer (0 fejl):** Falsk navn (mindst 2 forekomster pr. fil), falsk mail, falsk telefonnummer, falsk adresse, fravær af rigtige navne og CPR-mønstre, fuld dækning af profilens teknologier uden ekstra hallucinerede teknologier, korrekt sprog samt korrekt status for sikkerhedsgodkendelse.
- **Manuelle stikprøver mod `konsulenter.json` (10 CV'er):** `CONS-004`, `CONS-017`, `CONS-055`, `CONS-088`, `CONS-124`, `CONS-167`, `CONS-201`, `CONS-235`, `CONS-271` og `CONS-300`.

## Prompt anvendt til genereringen

### Overordnet opgaveprompt fra studerende

```text
Du skal skrive syntetiske CV'er som fri tekst til et eksamensprojekt. De skal ligne rigtige CV'er, så systemet kan vise, at det henter CV'er, renser dem for personoplysninger og selv trækker kompetencerne ud af teksten.

Hvor
Repoet ligger i C:\Users\danny\Projects\e26-eksamen.
Skriv kun nye filer i den nye mappe data/synthetic/cv_filer/. Skriv én fil pr. konsulent med navnet <konsulent_kode>.txt, fx CONS-017.txt.
Læg prompten og modelnavnet i data/synthetic/cv_filer/KILDE.md. De skal i rapportens bilag og AI-erklæring.
Du må ikke ændre andre filer. Du må ikke køre pytest, committe eller pushe. Claude committer bagefter.

Kilden
Læs kun data/synthetic/konsulenter.json. Hver post har konsulent_kode, erfaringer (rolle, rolle_aar, teknologi, teknologi_aar, branche og arbejdsform), sprog, sikkerhedsgodkendt og status.
Du må ikke åbne data/synthetic/opgaver.json, data/synthetic/ml_evaluering.json eller noget i ml/. CV'erne må ikke skrives, så de passer til bestemte opgaver.

Krav til hvert CV
- Det skal passe med profilen. Alle roller, teknologier, år, brancher, sprog og sikkerhedsgodkendelsen skal kunne findes i teksten. Der må ikke være kompetencer, profilen ikke har.
- Skriv frit og varieret. Du må ikke bruge et script med skabeloner, og ingen to CV'er må have den samme opbygning sætning for sætning. Skriv dem i portioner på 20.
- Længde: 150 til 600 ord.
- Opbygning: bland kronologiske projektlister, en profiltekst med kompetencer, punktform og løbende tekst.
- Sprog: mest dansk med de engelske fagudtryk, man bruger i branchen.
- Rollen skal fremgå af det, konsulenten har gjort, ikke af et felt. Arbejdsformen skal kunne læses ud af verberne:
  kodede: udviklede, skrev, programmerede, vedligeholdt, fejlrettede
  designede: designede, var arkitekt for, tegnede løsningen, fastlagde
  ledte: ledte, var ansvarlig for, styrede, koordinerede, havde budgetansvar
- Brug synonymer for rollerne, fx "COBOL-programmør", "mainframe-udvikler" og "systemudvikler" for en udvikler, og "IT-projektleder", "delprojektleder" og "ansvarlig for leverancen" for en projektleder.
- Skriv årene på forskellige måder, fx "2014 til 2020", "i seks år" og "siden 2019". Regn ud fra, at i dag er 11. december 2026.
- Lav nogle svære tilfælde, cirka 1 ud af 10:
  en projektleder, der nævner COBOL mange gange, men aldrig selv har kodet
  en udvikler, der "deltog i styregruppemøder"
  et CV, hvor den vigtigste teknologi kun står i en projektbeskrivelse
- Tilføj støj, som rigtige CV'er har: kurser, certificeringer og et par ord om samarbejde. Ingen hobbyer, intet om helbred og ingen familieoplysninger.

Tydeligt falske personoplysninger
- Overskrift: "Testkonsulent 017" (brug tallet fra konsulentkoden).
- Mail: konsulent017@example.com.
- Telefon: "+45 00 00 00 17" (kun nuller og de sidste cifre fra koden).
- Adresse: "Testvej 17, 0000 Testby".
- I teksten: nævn navnet igen 1 eller 2 steder, fx "Testkonsulent 017 har stået for ...".
- Brug aldrig et rigtigt fornavn eller efternavn, et CPR-nummer eller en rigtig adresse.
```

### Portionsprompt anvendt pr. batch på 20 konsulenter

```text
Du skriver portion {batch_nr} af 15 (præcis 20 frie, varierede danske IT-konsulent-CV'er).
Kald IKKE nogen fil- eller terminalværktøjer. Skriv alle 20 CV'er direkte og returnér dem efter JSON-skemaet.

KRAV TIL HVERT ENKELT CV:
1. Længde: 190 til 360 ord pr. CV (altid strengt mellem 150 og 600 ord).
2. Hvert CV skal passe 100 % med sin profil i JSON-listen (alle roller, teknologier, årstal/antal år regnet ud fra 11. december 2026, brancher, sprog og sikkerhedsgodkendelse skal fremgå; ingen ekstra IT-teknologier uden for profilen).
3. Tydeligt falske personoplysninger med de eksakte værdier fra falske_persondata (overskrift + navn nævnt 1-2 gange i brødteksten; ingen rigtige navne, CPR-numre eller rigtige adresser).
4. Fri variation og opbygning uden ens sætning-for-sætning skabeloner: bland klassiske CV'er med rodede/løbende tekst-CV'er, naturlige danske rollesynonymer, arbejdsform vist gennem verberne (kodede/designede/ledte), varierede årstalsangivelser, svære tilfælde på ca. 2 ud af 20 profiler samt realistisk støj i form af kurser, metoder og samarbejde.
```
