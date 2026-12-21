# TTS-soner for Home Assistant

Alt-i-ett varsling: push til Android og iPhone (med bilde og knapper), høyttalere etter regler for babysøvn, gjester og natt, alarmer som må kvitteres, en varsellogg du kan filtrere, og en enhetsvakt som sier fra når utstyr slutter å virke. Avspilling via [Chime TTS](https://github.com/nimroddolev/chime_tts).

## Egen side i menyen: «Varsling»

Når integrasjonen er lastet, får du **Varsling** i sidemenyen (som Effektstyring). Den har åtte faner:

- **Oversikt**: aktiv alarm med *Stille* og *Kvitter*, modus og brytere (Høyttalervarsler, Baby sover, Overnattingsgjester, Testmodus, Julemodus), hvilke høyttalere som får en melding akkurat nå og hvorfor ikke, volum, tider, nattkø og et skjema for å sende et varsel. Volumet er låst med en hengelås, så det ikke endres ved et uhell; trykk på låsen for å endre, så låses det igjen etter ett minutt uten endringer.
- **Alarmliste**: alle advarsler og alarmer som ikke er ferdige, som på en båt eller i en fabrikk. Se [Alarmliste](#alarmliste).
- **Høyttalere**: velg rolle for hver høyttaler fra en liste gruppert på rom, og hvilke som er test- og alarmhøyttalere. Test og Alarm lagres med en gang; nye roller krever Lagre (integrasjonen lastes da på nytt).
- **Varsler**: loggen med filter på info, advarsel og alarm, periode og søk. Trykk på et varsel for detaljer og hvem som trykket på knapper. Åpne et varsel for å slette det, eller søk og slett alle som vises (bare administratorer).
- **Innstillinger**: push-mottakere (med Android/iPhone og testknapp), søvnsensorer, alarm, lyd og stemme, hvor lenge loggen beholdes, og enhetsvakten.
- **Enhetsvakt**: hva som ikke virker akkurat nå, med *Åpne* og *Ignorer*, og det som er ignorert.
- **Statistikk**: meldinger per dag og time, tid til lyd per høyttaler, hvor lang tid stemmen bruker, og når reservestemmen tok over.
- **Info**: hvordan det henger sammen, og hvordan du bruker handlingene og entitetene i automasjoner, med eksempler du kan kopiere.

Bare administratorer kan endre innstillingene; andre brukere ser dem, men kan ikke lagre. Alle kort kan legges sammen ved å trykke på overskriften, og nettleseren husker hva du har lagt sammen. Under *Innstillinger* er kortene lukket hver gang du åpner siden. Alt som lagres her, er det samme som under *Konfigurer* på integrasjonen.

## `tts_soner.varsle` – alt i ett

```yaml
action: tts_soner.varsle
data:
  message: "Ytterdøra har stått åpen i 10 minutter"
  prioritet: advarsel        # info | advarsel | alarm
  varsle_tts: true           # spill på høyttalerne (advarsel og alarm etter oppsettet)
  tts_melding: "Ytterdøra er åpen"   # valgfritt: egen tekst for høyttalerne
  tale: true                 # false = bare push og logg, ingen høyttaler (heller ikke ekstra)
  mottakere:                 # valgfritt: tomt = alle i oppsettet
    - mobile_app_kjell_vegar_mobil
  tittel: "Inngang"          # valgfritt: ellers etter prioritet
  undertittel: "Ytterdør"
  bilde: camera.inngang      # camera.x, image.x eller /media/local/fil.jpg
  url: /lovelace/kamera      # åpnes når du trykker på varselet
  knapper:
    - tittel: Lås døra
      handling: lock.lock
      mal: lock.ytterdor
    - tittel: Se kamera
      uri: /lovelace/kamera
  lagre: true                # lagre i loggen
  tag: ytterdor              # samme tag erstatter forrige push
```

### Android og iPhone

Integrasjonen ser selv om mottakeren bruker Android eller iPhone, og sender de feltene hver app forstår:

| | Android | iPhone |
|---|---|---|
| Kamerabilde | stillbilde (`/api/camera_proxy`) | stillbilde + direktestrøm når du åpner varselet |
| Lenke | `clickAction` | `url` |
| Undertittel | `subject` | `subtitle` |
| Knapper | høyst 3 | opptil 10, med ikoner |
| Alarm | kanal `alarm_stream`, `ttl: 0`, vedvarende til kvittert | `critical` med lyd selv på lydløs |
| Levering | alle prioriteter sendes med `priority: high`, så de kommer med en gang også når telefonen er i strømsparing | – |

Knapper som låser, åpner porter eller slår av alarm krever at telefonen er låst opp. Knappene virker i 7 dager, og hvem som trykket hva, lagres i loggen.

## Alarmer som må kvitteres

```yaml
action: tts_soner.varsle
data:
  message: "Vannlekkasje på badet!"
  prioritet: alarm
  kvittering: true
  alarm_id: vann             # samme id erstatter en aktiv alarm
  gjenta_hvert: 2            # minutter (tomt = oppsettet)
  maks_varighet: 60          # minutter (0 = aldri gi opp)
  alarm_hoyttalere: alle     # alle | regler | valgte | av
  knapper:
    - tittel: Steng vannet
      handling: valve.close_valve
      mal: valve.hovedkran
```

- Push og høyttalere gjentas til noen trykker **Kvitter**. Det kan gjøres i push-varselet, med knappen på dashbordet eller med `tts_soner.kvitter`.
- **Stille** stopper lyden nå og holder høyttalerne stille en stund. Push fortsetter, og alarmen må fortsatt kvitteres.
- **Aktiv alarm** (binary_sensor) er på så lenge noe venter på kvittering.
- **Kort tale.** En alarm leses flere ganger på mange høyttalere, så teksten som leses opp, er kortere enn for andre meldinger: *Lengste alarm som leses opp* (standard 100 tegn, under *Innstillinger → Alarm*). Lengre tekst gir tittelen, eller hele setninger som får plass. Push får alltid hele teksten. Vil du bestemme selv, send en egen `tts_melding`.
- **Kvitteres eller stilnes** alarmen mens talen lages eller den venter i køen, spilles den ikke. Gjentakelser hoper seg ikke opp: venter alarmen allerede i køen, legges den ikke inn en gang til.
- **Feiler avspillingen** (f.eks. går Chime TTS ut på tid), prøves alarmen én gang til, enklere: én gjennomlesning, uten å vente på at musikk pauses.

Eksempel: person i hagen om natta.

```yaml
action: tts_soner.varsle
data:
  message: "Person oppdaget i hagen"
  prioritet: alarm
  kvittering: true
  alarm_id: hage
  alarm_hoyttalere: valgte   # bare soverommet, ikke babyrommet
  bilde: camera.hage
  knapper:
    - tittel: Lys ute
      handling: light.turn_on
      mal: light.utelys
```

## Alarmliste

Fanen **Alarmliste** viser advarsler og alarmer slik et alarmsystem på en båt eller i en bedrift gjør det. Alt med prioritet advarsel eller alarm havner her: fra automasjonene dine, brannalarmen og enhetsvakten (når den er satt til advarsel eller alarm). Info havner ikke her.

| Slik ser raden ut | Betyr | Forsvinner når |
|---|---|---|
| Blinker (rødt = alarm, gult = advarsel) | Aktiv og ikke kvittert | Kvittert og feilen er borte |
| Lyseblå | Gikk over av seg selv før noen kvitterte | Noen kvitterer |
| Fast rød eller gul | Kvittert, men feilen er der fortsatt | Feilen er borte |

- **Kvitter** i lista, i push-varselet eller med `tts_soner.kvitter`. Det er samme kvittering som før, så en alarm som gjentas, stopper også. *Kvitter alle* kvitterer alt.
- **Når er feilen borte?** Brannalarmen vet det fra røykvarslerne, og enhetsvakten vet det når utstyret virker igjen. Sikkerhetsutstyr som ikke svarer (røykvarslere, vannsensorer, gass, CO og låser) er en advarsel som standard, så det havner i lista og blir lyseblått når det svarer igjen. For egne varsler velger du en entitet i `entitet` (under *Alarmlista* i `tts_soner.varsle`). Raden går til normal når entiteten får `normal_tilstand` (standard `off`, flere kan skilles med komma). Du kan også kalle `tts_soner.normal` med samme `alarm_id`.
- **Uten entitet** er varselet en engangshendelse: det blinker til det kvitteres, og forsvinner da.
- **Samme `alarm_id`** er samme rad. Kommer feilen igjen, blinker raden på nytt og teller hvor mange ganger.
- **Historikk** under lista viser ferdige alarmer: når de kom, hvor lenge de var aktive, når de ble kvittert og av hvem, og hvor lang tid det tok. Trykk på en rad for alt som skjedde. Historikken beholdes like lenge som varselloggen (*Innstillinger → Varsellogg*).
- `alarmliste: false` holder et varsel utenfor lista. Lista overlever omstart, og sensoren *Alarmliste* viser antall ukvitterte.

```yaml
- action: tts_soner.varsle
  data:
    message: Vannlekkasje under oppvaskmaskinen
    prioritet: alarm
    alarm_id: vann_kjokken
    entitet: binary_sensor.vannlekkasje_kjokken
```

## Brannalarm

Velg røykvarslerne under *Innstillinger → Alarm* (eller *Konfigurer → Alarm og kvittering*). Når en av dem melder røyk:

- Alarm som må kvitteres, på **alle** høyttalere med alarmvolum, også babyrommet, gjesterommet og om natta.
- Kritisk push til alle mottakerne (lyd selv på lydløs på iPhone, alarmkanalen på Android), med *Kvitter*. Den går også til telefoner der push er slått av med bryteren.
- Gjentas hvert minutt og gir aldri opp før noen kvitterer.
- Når røyken er borte, kommer en push om det, men alarmen må fortsatt kvitteres. I alarmlista blir den lyseblå.
- En røykvarsler som mister kontakten, er ikke brann: det melder enhetsvakten som sikkerhetsutstyr.

Effektstyring bruker de samme røykvarslerne til å slå av lader, ovner og bereder, og sender da bare en kort info om at strømmen er koblet ut. Røykvarslernes egen sirene er det viktigste; dette kommer i tillegg.

## Stemme og reservestemme

Under *Lyd og stemme* velger du motor, språk og stemme fra lister, og kan trykke **Prøv** for å høre den på en høyttaler før du lagrer. En **reservestemme** (f.eks. Piper, som går lokalt) brukes:

- når hovedstemmen feiler (f.eks. uten nett),
- når den bruker mer enn et antall sekunder (standard 8),
- og alltid for prioritetene du velger, for meldinger som haster.

Talen lages før den sendes til Chime TTS, så det er dette som måles og som avgjør om reserven tar over. Tempo og lyd velges per prioritet, og du kan legge inn stillhet før meldingen hvis starten kuttes på Cast-høyttalere.

## Julemodus 🎄

Slå på bryteren **Julemodus**, så skriver en lokal språkmodell om hver melding til noe julete før den leses opp («Vaskemaskinen er ferdig» blir kanskje «Ho ho ho, nissen melder at vaskemaskinen er ferdig!»). Push og loggen får alltid originalteksten.

- **Språkmodell**: en AI-oppgave (`ai_task.…`, anbefalt: husker ingen samtale og styrer ikke huset) eller en samtaleagent (`conversation.…`), f.eks. Ollama eller llama.cpp. Tom = standard AI-oppgave i Home Assistant.
- **Instruks**: hva modellen skal gjøre. Meldingen legges til nederst.
- **Prioriteter**: info og advarsel som standard. Alarm skrives ikke om, så den aldri blir tvetydig eller forsinket.
- **Vent maks** (10 s): svarer ikke modellen i tide, eller feiler den, leses den vanlige meldingen. Et varsel blir aldri borte på grunn av nissen. Etter en feil hviler julemodus i to minutter, så meldingene ikke venter på en modell som er nede.
- Den innebygde agenten «Home Assistant» kan ikke velges: den er ingen språkmodell og ville tolket meldingen som en kommando.
- Samme melding gjenbruker omskrivingen i fem minutter (ekstra-høyttalere, «Gjenta siste»).
- Statistikk-fanen viser den julete teksten og hvor lang tid modellen brukte.

Innstillingene ligger under *Innstillinger → Julemodus* på siden, eller i integrasjonens oppsett.

## Høyttalerregler

> **Fra 0.12.0** følger gjesterommet felles: samme volum, og det spiller også om natta (med nattvolum). `number.tts_soner_volum_gjesterom` er fjernet – bruk `number.tts_soner_volum_felles` i automasjoner.

> **Fra 0.19.0** heter rollene *Fellesareal*, *Soverom*, *Barnerom* (før «Babyrom», samme nøkkel `babyrom`), *Gjesterom* og *Ekstra*, og hvert rom har egne **natteregler**.

| Rolle | Spiller når | Volum |
|---|---|---|
| **Fellesareal** | Alltid, om natta etter natteregler (standard: info og advarsler) | *Volum felles* |
| **Soverom** | På dagtid når ingen sover. Natt utenfor dagtid **og** når noen sover, også på dagtid. Standard om natta: bare advarsler og alarm | *Volum soverom* |
| **Barnerom** | Bare mellom *Babyrom fra* og *til*, og aldri mens **Baby sover** er på | *Volum babyrom* |
| **Gjesterom** | Som fellesareal, men aldri mens **Overnattingsgjester** er på. Med **Sover på gjesterommet** følger det soverommets regler | *Volum felles* |
| **Ekstra** | Meldinger med en gang, uansett tid og søvn (se under) | *Volum ekstra* |

- **Ekstra-høyttalere spiller** (*Lyd og stemme*): *alt* (standard), *bare det sonene også spiller* (info bare med `varsle_tts`) eller *bare advarsel og alarm*. Meldinger med `tale: false` spilles aldri, og alarm alltid.
- **Lange meldinger** leses ikke opp i sin helhet: er teksten lengre enn *Lengste melding som leses opp* (standard 250 tegn), leses tittelen, eller hele setninger som får plass. Emoji, punkttegn og linjeskift fjernes alltid før tale. En egen `tts_melding` leses som den er.
- **Natteregler** (*Konfigurer → Natteregler* eller Innstillinger på siden): velg for hvert rom om *info* og *advarsler* spilles om natta (med nattvolum) eller er stille. Alarm går alltid ut. «Natt» er utenfor dagtid, for soverommet også når noen sover, og for barnerommet utenfor babytid.
- Utenfor dagtid er volumet høyst *Volum natt (maks)*. Når babyen sover, er det høyst *Volum når baby sover (maks)*. Ekstra påvirkes ikke.
- Alarmer spilles med *Volum alarm*. Utenfor dagtid er det høyst *Volum alarm om natta (maks)* (standard 100 % = ingen forskjell), f.eks. for å få alarmen på soverommet uten full styrke. Ekstra får fullt alarmvolum.
- **Info-volum per høyttaler** (fanen Høyttalere på siden): et eget volum for *info*-meldinger på hver høyttaler, siden de kommer oftest. Tomt felt betyr rollens volum. Advarsel og alarm bruker rollens volum som før, og nattvolum og «Baby sover»-taket gjelder fortsatt.
- **Volumgrenser** (*Konfigurer → Volumgrenser*): et tak for felles, babyrom, ekstra og alarm. Slideren viser fortsatt 0–100 %, men stopper på grensen, og heller ikke automasjoner kan gå over. Står volumet over når grensen settes, settes det ned til grensen.
- **Advarsel** spilles alltid eller bare med `varsle_tts`. Det velges under *Lyd og stemme → Advarsel på høyttalere*. Standard er *Alltid*.
- **Alarm** kan spilles alltid eller bare med `varsle_tts`, på alle høyttalere, etter reglene (med alarmvolum), på valgte høyttalere eller ingen. Det velges i oppsettet og kan overstyres per varsel.

### Høyttalergrupper (spill i takt)

Høyttalere som spilles hver for seg, starter ikke helt samtidig. Under **Innstillinger → Høyttalergrupper** kan du
velge opptil seks grupper, for eksempel Google Home-grupper for *felles*, *felles + gjesterom* og *alle*, og hvilke
høyttalere hver av dem har. For hver
melding brukes den største gruppen der alle høyttalerne skal spille, og høyttalerne utenfor (f.eks. en
Voice-satellitt) spilles samtidig som før.

| Situasjon | Gruppe som brukes |
|---|---|
| Dagtid, alle spiller | *alle* |
| Baby sover (babyrom er ute) | *felles + gjesterom* |
| Gjesterom er ute (gjester) mens babyrom spiller | *felles + babyrom* |
| Natt | *felles + gjesterom* |
| Natt med gjester | *felles* |
| En høyttaler er slått av med bryteren | en gruppe uten den, ellers hver for seg |
| En høyttaler er utilgjengelig (f.eks. dratt ut) | samme gruppe som ellers (den spiller ikke uansett) |

- En gruppe spiller på alle høyttalerne sine. Er en av dem slått av eller ute på grunn av reglene (baby sover,
  gjester, natt), brukes derfor den største gruppen uten den. Lag gjerne en gruppe for de vanligste tilfellene.
- Volumet settes på hver høyttaler etter rollen før meldingen, og tilbake etterpå. Derfor kan høyttalere med
  forskjellig volum være i samme gruppe. Gruppevolumet på Google-grupper endrer bare høyttalerne i forhold til
  hverandre, så det brukes ikke.
- Velg nøyaktig de høyttalerne som er i gruppen i Google Home-appen. Det gruppen selv oppgir i Home Assistant
  (`group_members`), stemmer ikke alltid, og en høyttaler for lite i listen kan gjøre at gruppen spiller i babyrommet
  når babyen sover. Oversikten sier fra om en gruppe ikke kan brukes, og merker høyttalerne som spilles i takt.
- Chime TTS sitt `join_players` brukes ikke: det virker bare på systemer som kan koble sammen høyttalere selv.

## Automatikk: Baby sover, Overnattingsgjester og bortemodus

- **Baby sover** kan styres av sensorer, f.eks. en trykksensor i senga eller Frigate-tellingen på krybbekameraet (tall over 0 regnes som på). Den slås på etter *Vent før på* (standard 1 min) og av etter *Vent før av* (standard 15 min), så et kort besøk eller en baby som snur seg ikke slår den av og på. Slår du den **på** selv, er den låst på til neste *Babyrom fra* (standard 07:00): sensoren får ikke slå den av før da, heller ikke etter en omstart. Attributtet `laast_til` viser til når. Slår du den **av** selv, styrer sensoren igjen fra neste endring. En sensor som mister kontakt, endrer ingenting.
- **Sover på gjesterommet**: sover dere selv der, slår du på denne bryteren (`switch.tts_soner_sover_pa_gjesterommet`). Da er gjesterommet et soverom: stille utenfor dagtid, som felles på dagtid. Alarm spilles som før. Meldinger gjesterommet gikk glipp av, spilles der (og bare der) når det ikke er natt der lenger: ved dagtid når ingen sover, når du slår av bryteren, eller senest ved *Nattkø senest*. Antallet står i `i_gjesterom_ko` på *Aktive høyttalere*. Med **Overnattingsgjester** spilles ingenting der, heller ikke om morgenen. I Effektstyring kan du velge den under «Sover når» på ovnen i gjesterommet, så den ovnen prioriteres mens dere sover der.
- **Overnattingsgjester** (overnattingsbesøk på gjesterommet, `switch.tts_soner_gjester`) kan følge en bryter dere allerede har (f.eks. `input_boolean.gjeste_modus`). Bryteren i TTS-soner styrer da den, begge veier. Er ingen valgt, har TTS-soner sin egen.
- **Bortemodus**: velg *personer som må være ute*. Når alle er ute, og verken Overnattingsgjester eller noen av *andre tegn på at noen er hjemme* (f.eks. `input_boolean.barnevakt`) er på, spilles ikke info og advarsler på sonene. De venter i **Nattkø** og sendes på push (har varselet alt push, sendes det ikke to ganger, og med `push: false` sendes det ingen). Køen spilles når noen kommer hjem. Med en *hjemkomst-sensor* (f.eks. inngangsdøren) spilles den når dere er inne: *Vent etter at døren åpnes* (standard 2 minutter) etter at døren åpnes, også før telefonen har meldt hjemme. Melder telefonen hjemme først (ofte i oppkjørselen), venter køen på døren, høyst *Spill likevel etter* (standard 20 minutter) i tilfelle dere kom inn en annen vei. En BLE-sporer (device_tracker) under *andre tegn på at noen er hjemme* spiller køen med en gang den sier «home». Sover noen da, venter den til morgenen som vanlig. Alarmer spilles alltid, og ekstra-høyttalerne får meldingen med en gang. Ukjent posisjon teller som hjemme.

- **Dagtid** (som styrer nattvolumet) kan bestemmes av klokkeslett, av søvnsensorene (dag når ingen sover), eller begge. Sensoren `binary_sensor.tts_soner_dagtid` viser resultatet og kan brukes i andre automasjoner.
- Søvnsensorer kan være av/på-sensorer (f.eks. søvnmodus på klokka) eller tekst-sensorer som fokusnavnet fra iPhone: tekst som «Søvn» eller «Sleep» regnes som sover.

Velges under *Automatikk* på Varsling-siden eller i Konfigurer.

## Køen

Meldingene til høyttalerne spilles én etter én, så de ikke snakker i munnen på hverandre, og alarmer går foran alt som venter. Bruker én melding mer enn 3 minutter (f.eks. fordi en høyttaler ikke svarer), stoppes den og køen går videre, så ingenting blir stående og vente. Aktive alarmer lagres og gjentas også etter en omstart.

## Søvn og nattkø

Velg én eller flere **søvnsensorer** (f.eks. søvnmodus på hver klokke), og om nattkøen skal brukes når *noen* eller *alle* sover. Info og advarsler venter i **Nattkø** og spilles når ingen sover lenger, eller senest ved *Nattkø senest*.

**Leggemodus** bestemmer hva søvn gjelder:
- *Felles leggetid* (standard): sover noen (eller alle, etter valget over), venter alle rom i nattkøen.
- *Delvis*: bare soverommet er stille mens noen sover. Fellesareal spiller videre, og nattkøen brukes først når alle søvnsensorene sover. En klokke som mister kontakt, regnes ikke som at noen har stått opp.

## Varsellogg

- Varsler lagres i 90 dager (kan endres).
- I **Kalender** i sidemenyen finnes *Varsler info*, *Varsler advarsel* og *Varsler alarm*. Kryss av for det du vil se.
- `tts_soner.hent_logg` søker og filtrerer:

```yaml
action: tts_soner.hent_logg
data:
  prioritet: [alarm, advarsel]
  siden: "2026-12-01 00:00:00"
  sok: "dør"
  antall: 100
response_variable: logg
```

## Enhetsvakt

Sier fra når utstyr slutter å virke, uten faste lister: den finner selv det som skal følges med på, også utstyr du legger til senere.

| Kategori | Hva | Standard |
|---|---|---|
| Sikkerhetsutstyr | Røykvarslere, gass, CO, vannlekkasje, sikkerhetssensorer og låser som mister kontakten | Straks, etter 5 min |
| Problem-sensorer | Binærsensorer med enhetsklasse *problem* som slår inn (papirstopp, feil på støvsugeren, utdatert backup …) | Straks, etter 1 min |
| Tjenester | Tjenester i Uptime Kuma som er nede | Straks, etter 1 min |
| Frakoblet utstyr | Enheter der alle hovedsensorene er utilgjengelige. Én død sensor på en enhet som ellers virker (f.eks. et rom støvsugeren ikke har), regnes ikke. Diagnose- og innstillingssensorer teller ikke | Daglig samlemelding, etter 60 min |

- Hver kategori kan varsles **straks**, tas med i en **daglig samlemelding** eller slås **av**, med egen prioritet og ventetid.
- Varsler gjelder per enhet: en røykvarsler med fem sensorer gir ett varsel, og den meldes bare som sikkerhetsutstyr, ikke også som frakoblet. Knappene er *Åpne enheten* og *Ignorer*.
- Mer enn 3 nye feil av samme type på én gang (f.eks. når Zigbee faller ut) kommer i ett varsel. Det fjernes når alle er rettet.
- Når feilen er rettet, fjernes varselet fra telefonene.
- Samlemeldingen kommer på valgt klokkeslett, bare når noe **nytt** har falt ut, og sier hvor mye som fortsatt er nede fra før. Den kan slås av.
- *Ignorer* på fanen Enhetsvakt kan gjelde bare sensorene, **hele enheten** (også sensorer som kommer senere), **hele rommet** eller **hele integrasjonen**. *Ignorer* i et push-varsel gjelder sensorene i varselet. Alt som er ignorert, kan tas med igjen på siden.
- Fanen Enhetsvakt viser feilene gruppert per rom, med filter per type og søk.
- Frakoblede sensorer uten enhet (malsensorer, grupper) tas bare med hvis du slår det på.
- Enhetsvaktens varsler lagres ikke i varselloggen («Siste varsel» og Varsellogg), med mindre du slår på *Lagre i varselloggen*.
- Når hver feil startet, lagres, så en omstart av Home Assistant ikke gjør gamle feil nye. De første 10 minuttene etter en omstart varsles ingenting, så alt rekker å koble til.
- Varslene er push til mottakerne du velger. Enhetsvakten kan ikke slås på uten mottakere, og sender aldri til alle. De spilles aldri på høyttalerne, heller ikke på ekstra-høyttalerne: de skal noteres, ikke leses opp.
- Problem-sensorene til Effektstyring (avvik, *Problem*, *Sensoralarm*) følges ikke: Effektstyring sender sine egne varsler gjennom TTS-soner.
- Enhetsvakten er av til du slår den på, under *Innstillinger → Enhetsvakt* eller i Konfigurer.
- Skjulte og deaktiverte entiteter følges ikke med på, og heller ikke knapper, scener, skript, automasjoner og hjelpere.

## Andre handlinger

- `tts_soner.say`: bare høyttalere, uten push.
- `tts_soner.kvitter` / `tts_soner.stille`: for én `alarm_id`, eller alle. Kvitter gjelder også alarmlista.
- `tts_soner.normal`: feilen bak `alarm_id` i alarmlista er borte.
- `tts_soner.enhetsvakt_ignorer`: enhetsvakten varsler ikke lenger om disse entitetene (`entity_id`), enhetene (`device_id`), rommene (`area_id`) eller integrasjonene (`integrasjon`).
- `tts_soner.enhetsvakt_samlemelding`: send samlemeldingen nå (`alle: true` tar med også det som er meldt før).

## Entiteter (enheten «TTS-soner»)

| Type | Navn |
|---|---|
| Brytere | Høyttalervarsler, Baby sover, Overnattingsgjester, Sover på gjesterommet, Testmodus, Julemodus, «Høyttaler …» per høyttaler, «Push …» per mottaker |
| Volum | felles (også gjesterom), soverom, babyrom, ekstra, natt (maks), når baby sover (maks), alarm, alarm om natta (maks), test |
| Klokkeslett | Babyrom fra/til, Dagtid fra/til, Nattkø senest |
| Sensorer | Aktive høyttalere, Modus, Siste varsel, Sist varslet, Aktiv alarm, Enhetsvakt (antall feil, med lista per kategori), Alarmliste (antall ukvitterte) |
| Kalendere | Varsler info, Varsler advarsel, Varsler alarm |
| Huskeliste | Nattkø |
| Knapper | Spill nattkø nå, Gjenta siste, Kvitter alarm, Stille alarm |

## Oppsett

**Konfigurer** på integrasjonen gir en meny: *Høyttalere og søvn*, *Push-mottakere*, *Volumgrenser*, *Lyd og stemme*, *Alarm og kvittering*, *Varsellogg*, *Enhetsvakt*.

## Feilsøking

Under *Innstillinger → Enheter og tjenester → TTS-soner → ⋮ → Last ned diagnostikk* får du en fil med oppsettet, hva som spiller og hvorfor, aktive alarmer og de siste avspillingene (med tid og feil fra Chime TTS). Push-mottakere og personer er skjult.

## Bytte ut et eksisterende Master-script

[`eksempler/smart_varsling_master.yaml`](eksempler/smart_varsling_master.yaml) har de samme feltene som det gamle scriptet og sender alt videre til `tts_soner.varsle`. Automasjonene som kaller det, trenger ikke endres.

## Installasjon (HACS)

[![Åpne i HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Fervere&repository=ha-tts-soner&category=integration)

1. Chime TTS må være installert.
2. Legg til repoet i HACS (knappen over, eller Egendefinerte repositorier → `https://github.com/Fervere/ha-tts-soner`, kategori Integration).
3. Installer **TTS-soner** og start Home Assistant på nytt.
4. Innstillinger → Enheter og tjenester → Legg til integrasjon → **TTS-soner**, og trykk Send.
5. Åpne **Varsling** i sidemenyen og velg høyttalere og push-mottakere. Kortet «Kom i gang» viser hva som mangler.

## Utvikling

```bash
pip install pytest-homeassistant-custom-component
pytest
```
