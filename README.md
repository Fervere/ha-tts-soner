# TTS-soner for Home Assistant

Bestemmer hvilke høyttalere som får spille TTS-varsler, og hvor høyt, og spiller av via [Chime TTS](https://github.com/nimroddolev/chime_tts). Laget for et hus der en baby sover på dagtid, med gjesterom og nattero.

## Slik virker reglene

| Rolle | Spiller når |
|---|---|
| **Felles** | Alltid (om natta med nattvolum) |
| **Babyrom** | Innenfor *Babyrom fra–til*, og bare når **Baby sover** er av |
| **Gjesterom** | Innenfor *Dagtid fra–til*, og bare når **Gjester** er av |

- **Høyttalervarsler** av → ingenting spilles, unntatt alarm.
- **Testmodus** på → bare testhøyttaleren, med testvolum.
- **Alarm** → alle høyttalere som svarer, med alarmvolum, uansett regler.
- En høyttaler som er **utilgjengelig** hoppes over, så avspillingen ikke henger.

## Kø og nattkø

- Meldinger spilles **én om gangen**, i rekkefølge, så de ikke snakker i munnen på hverandre. Alle høyttalerne for én melding spiller samtidig.
- **Alarm** går foran alt som venter (men avbryter ikke en melding som allerede spilles).
- Velg en **søvnsensor** i oppsettet (f.eks. søvnmodus fra klokka). Mens den er på, legges info og advarsler i **Nattkø**, en vanlig huskeliste du kan se og rydde i. Den spilles når sensoren slås av, eller senest ved *Nattkø senest* (standard 12:00). Mister sensoren kontakt, ventes det.
- Testmodus og alarm hopper alltid over nattkøen.

Volumet velges slik: alarm → *Volum alarm*, utenfor dagtid → *Volum natt*, baby sover → *Volum når baby sover*, ellers *Volum*.

## Entiteter (enheten «TTS-soner»)

| Type | Navn |
|---|---|
| Brytere | Høyttalervarsler, Baby sover, Gjester, Testmodus, og én «Høyttaler …» per høyttaler |
| Volum | Volum, Volum når baby sover, Volum natt, Volum alarm, Volum test |
| Klokkeslett | Babyrom fra/til, Dagtid fra/til, Nattkø senest |
| Sensorer | Aktive høyttalere (med `detaljer`: hvem spiller og hvorfor ikke), Modus |
| Huskeliste | Nattkø |
| Knapp | Spill nattkø nå |

Alt huskes over omstart.

## Handling: `tts_soner.say`

```yaml
action: tts_soner.say
data:
  message: "Vaskemaskinen er ferdig"
  prioritet: info        # info | advarsel | alarm
  ignorer_sovn: false    # true = hopp over nattkøen
  vent: false            # true = vent til meldingen er spilt
response_variable: svar  # valgfritt
```

Uten `vent` svarer handlingen med en gang (`status: i_ko` eller `nattko`). Med `vent: true` venter den, og svaret viser om meldingen ble spilt, hvor, med hvilket volum, og eventuelt hvorfor ikke.

## Installasjon (HACS)

1. Chime TTS må være installert.
2. HACS → ⋮ → Egendefinerte repositorier → `https://github.com/Fervere/ha-tts-soner`, kategori **Integration**.
3. Installer **TTS-soner** og start Home Assistant på nytt.
4. Innstillinger → Enheter og tjenester → Legg til integrasjon → **TTS-soner**, og velg høyttalere for hver rolle.

Roller og lyder endres senere under integrasjonens **Konfigurer**.

## Utvikling

```bash
pip install pytest-homeassistant-custom-component
pytest
```
