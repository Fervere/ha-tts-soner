# TTS-soner for Home Assistant

Egen integrasjon som bestemmer hvilke høyttalere som får spille TTS-varsler.

## Planlagt funksjon

- Hver høyttaler får en rolle: **felles**, **baby**, **gjest** eller **av**
- En bryter per høyttaler ("Spill TTS her") for rask av/på fra dashbordet
- Sensor som viser hvilke høyttalere som er aktive nå, og hvorfor
- Handlingen `tts_soner.say` som velger riktige høyttalere og spiller meldingen

## Installasjon (HACS)

1. HACS → Integrasjoner → ⋮ → Egendefinerte repositorier
2. Legg til `https://github.com/Fervere/ha-tts-soner`, kategori **Integration**
3. Installer, start Home Assistant på nytt
4. Innstillinger → Enheter og tjenester → Legg til integrasjon → **TTS-soner**

## Status

Under utvikling.
