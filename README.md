# TTS-soner for Home Assistant

Alt-i-ett varsling: push til mobil, høyttalere etter regler for babysøvn, gjester og natt, ekstra-høyttalere og varsellogg. Avspilling via [Chime TTS](https://github.com/nimroddolev/chime_tts).

## Handlinger

### `tts_soner.varsle` – alt i ett (erstatter et «Master»-script)

```yaml
action: tts_soner.varsle
data:
  message: "Vaskemaskinen er ferdig"
  prioritet: info          # info | advarsel | alarm
  varsle_tts: true         # spill på høyttalerne (advarsel spilles alltid)
  tts_melding: "Vask ferdig"   # valgfritt: egen tekst for høyttalerne
  push: true               # push til mobil
  mottakere:               # valgfritt: tomt = alle i oppsettet
    - mobile_app_kjell_vegar_mobil
  lagre: true              # lagre i varselloggen
  tag: vask                # valgfritt: samme tag erstatter forrige push
  tittel: "Vaskerom"       # valgfritt: ellers etter prioritet
  ignorer_sovn: false      # hopp over nattkøen
```

Push-innholdet følger prioriteten:

| | Info | Advarsel | Alarm |
|---|---|---|---|
| Tittel | 📢 Husvarsel | ⚠️ Advarsel | 🚨 ALARM |
| Levetid (Android) | 1 time | 0 | 0 |
| Kanal (Android) | Husvarsel | Husadvarsel | alarm_stream |
| iPhone | active | time-sensitive | critical med lyd |

### `tts_soner.say` – bare høyttalere

```yaml
action: tts_soner.say
data:
  message: "Hei"
  prioritet: info
  vent: false   # true = vent til meldingen er spilt, svaret viser hvor
```

## Høyttalerregler

| Rolle | Spiller når | Volum |
|---|---|---|
| **Felles** | Alltid | *Volum felles* |
| **Babyrom** | Innenfor *Babyrom fra–til*, og ikke når **Baby sover** er på | *Volum babyrom* |
| **Gjesterom** | Innenfor *Dagtid fra–til*, og ikke når **Gjester** er på | *Volum gjesterom* |
| **Ekstra** | Alle meldinger med en gang, uansett tid, søvn og `varsle_tts` | *Volum ekstra* |

- Utenfor dagtid er volumet høyst *Volum natt (maks)*. Når babyen sover, er det høyst *Volum når baby sover (maks)*.
- **Høyttalervarsler** av → sonene er stille (unntatt alarm). Ekstra-høyttalere har egne brytere.
- **Testmodus** → bare testhøyttaleren (og ekstra), med *Volum test*.
- **Alarm** → alle høyttalere som svarer, *Volum alarm*, gjentas (*Alarm: antall ekstra gjentakelser*).
- Utilgjengelige høyttalere hoppes over.

## Kø og nattkø

- Én melding om gangen, i rekkefølge. Alarm går foran alt som venter.
- Med en **søvnsensor** valgt: mens den er på, venter info og advarsler i **Nattkø** (huskeliste). De spilles når sensoren slås av, eller senest ved *Nattkø senest*. Ekstra-høyttalere får meldingen med en gang.
- **Gjenta siste** spiller forrige melding på nytt, etter reglene slik de er nå.

## Entiteter (enheten «TTS-soner»)

| Type | Navn |
|---|---|
| Brytere | Høyttalervarsler, Baby sover, Gjester, Testmodus, «Høyttaler …» per høyttaler, «Push …» per mottaker |
| Volum | felles, babyrom, gjesterom, ekstra, natt (maks), når baby sover (maks), alarm, test |
| Klokkeslett | Babyrom fra/til, Dagtid fra/til, Nattkø senest |
| Sensorer | Aktive høyttalere (med `detaljer`), Modus, Siste varsel (med `forrige` og `historikk`), Sist varslet |
| Huskeliste | Nattkø |
| Knapper | Spill nattkø nå, Gjenta siste |

Alt huskes over omstart.

## Oppsett

**Konfigurer** på integrasjonen gir en meny: *Høyttalere og søvn*, *Push-mottakere*, *Lyd og stemme* (TTS-plattform, språk, stemme, tonehøyde, lyder, alarmgjentakelse).

## Bytte ut et eksisterende Master-script

[`eksempler/smart_varsling_master.yaml`](eksempler/smart_varsling_master.yaml) er et script med de samme feltene som det gamle, som bare sender videre til `tts_soner.varsle`. Automasjonene som kaller det, trenger ikke endres.

## Installasjon (HACS)

1. Chime TTS må være installert.
2. HACS → ⋮ → Egendefinerte repositorier → `https://github.com/Fervere/ha-tts-soner`, kategori **Integration**.
3. Installer **TTS-soner** og start Home Assistant på nytt.
4. Innstillinger → Enheter og tjenester → Legg til integrasjon → **TTS-soner**.

## Utvikling

```bash
pip install pytest-homeassistant-custom-component
pytest
```
