"""Konstanter for TTS-soner."""

from __future__ import annotations

DOMAIN = "tts_soner"
NAVN = "TTS-soner"

# Oppsett: høyttalere
CONF_FELLES = "felles"
# Høyttalergrupper (f.eks. Google Home-grupper) som brukes når alle i en gruppe skal spille.
# Medlemmene velges selv: det gruppen oppgir (group_members), stemmer ikke alltid.
GRUPPE_PLASSER = (1, 2, 3, 4, 5, 6)
CONF_GRUPPER = tuple(f"gruppe_{n}" for n in GRUPPE_PLASSER)
CONF_GRUPPE_MEDLEMMER = tuple(f"gruppe_{n}_medlemmer" for n in GRUPPE_PLASSER)
CONF_SOVEROM = "soverom"
CONF_BABYROM = "babyrom"  # vises som «Barnerom»
CONF_GJESTEROM = "gjesterom"
CONF_EKSTRA = "ekstra"
CONF_TESTHOYTTALER = "testhoyttaler"  # gammel, én høyttaler (leses fortsatt)
CONF_TESTHOYTTALERE = "testhoyttalere"
CONF_SOVN_SENSOR = "sovn_sensor"  # gammel, én sensor (leses fortsatt)
CONF_SOVN_SENSORER = "sovn_sensorer"
CONF_SOVN_MODUS = "sovn_modus"
SOVN_NOEN = "noen"
SOVN_ALLE = "alle"
# Leggemodus: «felles leggetid» (sover noen, venter alle rom i nattkøen) eller
# «delvis» (bare soverommet er stille til alle sover, fellesareal spiller videre)
CONF_LEGGEMODUS = "leggemodus"
LEGG_FELLES = "felles_leggetid"
LEGG_DELVIS = "delvis"

# Oppsett: push
CONF_MOTTAKERE = "mottakere"

# Oppsett: lyd og stemme
CONF_TTS_PLATFORM = "tts_platform"
CONF_SPRAK = "language"
CONF_STEMME = "voice"
CONF_TONEHOYDE = "tts_pitch"
CONF_CHIME_INFO = "chime_info"
CONF_CHIME_ADVARSEL = "chime_advarsel"
CONF_CHIME_ALARM = "chime_alarm"
CONF_CHIME_ALARM_SLUTT = "chime_alarm_slutt"
CONF_ALARM_GJENTA = "alarm_gjenta"
CONF_ALARM_PAUSE = "alarm_pause"
CONF_TTS_RESERVE = "tts_reserve"
CONF_RESERVE_SPRAK = "reserve_language"
CONF_RESERVE_STEMME = "reserve_voice"
CONF_RESERVE_VED_FEIL = "reserve_ved_feil"
CONF_RESERVE_SEKUNDER = "reserve_sekunder"
CONF_RESERVE_DIREKTE = "reserve_direkte"
CONF_TEMPO_INFO = "tempo_info"
CONF_TEMPO_ADVARSEL = "tempo_advarsel"
CONF_TEMPO_ALARM = "tempo_alarm"
# Advarsel på høyttalere: alltid eller bare med varsle_tts (samme valg som for alarm).
CONF_ADVARSEL_SPILL = "advarsel_spill"
# Ekstra-høyttalerne: alt (unntatt bare push), bare det sonene også får, eller advarsel og alarm.
CONF_EKSTRA_SPILL = "ekstra_spill"
EKSTRA_ALLE = "alle"
EKSTRA_SOM_SONENE = "som_sonene"
EKSTRA_ADVARSEL = "advarsel_alarm"
EKSTRA_VALG = (EKSTRA_ALLE, EKSTRA_SOM_SONENE, EKSTRA_ADVARSEL)
# Lengre meldinger enn dette leses ikke opp i sin helhet (0 = ingen grense).
CONF_TALE_MAKS = "tale_maks"
# Alarm leses flere ganger og på mange høyttalere: kortere tekst, så Chime TTS rekker det.
CONF_TALE_MAKS_ALARM = "tale_maks_alarm"
STANDARD_TALE_MAKS_ALARM = 100
CONF_PAUSE_FOR = "pause_for"
CONF_SENK_MUSIKK = "senk_musikk"

# Julemodus: en lokal språkmodell (AI-oppgave eller samtaleagent) skriver om
# meldingen til noe julete før den leses opp. Feiler den, leses originalen.
CONF_JUL_AGENT = "jul_agent"
CONF_JUL_INSTRUKS = "jul_instruks"
CONF_JUL_PRIORITETER = "jul_prioriteter"
CONF_JUL_SEKUNDER = "jul_sekunder"
STANDARD_JUL_PRIORITETER = ["info", "advarsel"]
STANDARD_JUL_SEKUNDER = 10
# Hvor lenge en omskrevet melding gjenbrukes (samme tekst til ekstra-høyttalerne,
# gjenta siste og gjentatte varsler), i sekunder.
JUL_HUSK_S = 300
STANDARD_JUL_INSTRUKS = (
    "Skriv om husvarselet under så det blir julete og koselig, gjerne som om nissen sier det. "
    "Behold all viktig informasjon: tall, steder, tider, navn og hva som må gjøres. "
    "Svar bare med den nye teksten på norsk bokmål, uten anførselstegn, emoji eller forklaring. "
    "Maks to korte setninger."
)

STANDARD_TTS_PLATFORM = "edge_tts_service_edge_tts"
STANDARD_CHIME_INFO = "bright"
STANDARD_CHIME_ADVARSEL = "drumroll"
STANDARD_CHIME_ALARM = "dun_dun_dun"
STANDARD_CHIME_ALARM_SLUTT = "error"
STANDARD_ALARM_GJENTA = 2
STANDARD_ALARM_PAUSE = 1000
STANDARD_RESERVE_SEKUNDER = 8
STANDARD_PAUSE_FOR = 0

# Lydene som følger med Chime TTS (brukes hvis mappen ikke kan leses).
CHIME_LYDER = [
    "airport", "ba_dum_tss", "bells", "bells_2", "bright", "chirp", "choir", "chord",
    "classical", "crickets", "ding_dong", "doorbell", "drumroll", "dun_dun_dun", "error",
    "fanfare", "glockenspiel", "hail", "knock", "marimba", "mario_coin", "microphone_tap",
    "sad_trombone", "soft", "tada", "toast", "twenty_four", "whistle",
]

# Oppsett: volumgrenser. Slideren viser 0–100, men stopper på maks.
MAKS_VOLUM = ("volum_felles", "volum_soverom", "volum_babyrom", "volum_ekstra", "volum_alarm")
CONF_MAKS_VOLUM = {felt: f"maks_{felt}" for felt in MAKS_VOLUM}

# Oppsett: alarm
CONF_ALARM_SPILL = "alarm_spill"
ALARM_SPILL_ALLTID = "alltid"
ALARM_SPILL_MED_TTS = "med_varsle_tts"
CONF_ALARM_MODUS = "alarm_modus"
CONF_ALARM_LISTE = "alarm_liste"
# Eget volum for info per høyttaler: {entity_id: prosent}
CONF_INFO_VOLUM = "info_volum"
CONF_KVITTER_GJENTA = "kvitter_gjenta_min"
CONF_KVITTER_MAKS = "kvitter_maks_min"
CONF_STILLE_MIN = "stille_min"
# Brannalarm: røykvarslere som gir alarm på alle høyttalere og kritisk push
CONF_BRANN_SENSORER = "brann_sensorer"
BRANN_ALARM_ID = "brann"
BRANN_GJENTA_MIN = 1
STANDARD_KVITTER_GJENTA = 2
STANDARD_KVITTER_MAKS = 60
STANDARD_STILLE_MIN = 15

# Oppsett: automatikk
CONF_BABY_SENSORER = "baby_sensorer"
CONF_BABY_PA_MIN = "baby_pa_min"
CONF_BABY_AV_MIN = "baby_av_min"
CONF_GJESTER_ENTITET = "gjester_entitet"
# Bortemodus: sonevarsler venter i nattkøen til noen kommer hjem
CONF_BORTE_PERSONER = "borte_personer"
CONF_HJEMME_TEGN = "hjemme_tegn"  # gjester, barnevakt …: noen er hjemme
CONF_HJEMKOMST = "hjemkomst_sensorer"  # f.eks. inngangsdøren: spill køen når den åpnes
# Minutter etter at døren åpnes: dere skal rekke å komme inn og høre det.
CONF_HJEMKOMST_VENT = "hjemkomst_vent"
STANDARD_HJEMKOMST_VENT = 2
# Melder telefonen «hjemme» og døren ikke åpnes (f.eks. inn via garasjen):
# spill køen likevel etter så mange minutter.
CONF_HJEMKOMST_RESERVE = "hjemkomst_reserve"
STANDARD_HJEMKOMST_RESERVE = 20
CONF_DAGTID_KILDE = "dagtid_kilde"
DAGTID_TID = "tid"
DAGTID_SOVN = "sovn"
DAGTID_BEGGE = "begge"
STANDARD_BABY_PA_MIN = 1
STANDARD_BABY_AV_MIN = 15

# Oppsett: logg
CONF_LOGG_DAGER = "logg_dager"
STANDARD_LOGG_DAGER = 90
LOGG_MAKS = 5000

# Oppsett: enhetsvakt (passer på at utstyr virker)
EV_SIKKERHET = "sikkerhet"
EV_PROBLEM = "problem"
EV_TJENESTE = "tjeneste"
EV_FRAKOBLET = "frakoblet"
EV_KATEGORIER = (EV_SIKKERHET, EV_PROBLEM, EV_TJENESTE, EV_FRAKOBLET)
EV_STRAKS = "straks"
EV_DAGLIG = "daglig"
EV_AV = "av"
EV_MODUSER = (EV_STRAKS, EV_DAGLIG, EV_AV)

CONF_EV_PA = "ev_pa"
CONF_EV_MOTTAKERE = "ev_mottakere"
CONF_EV_SAMLE_PA = "ev_samle_pa"
CONF_EV_SAMLE_TID = "ev_samle_tid"
CONF_EV_UNNTAK = "ev_unntak"
CONF_EV_UNNTAK_ENHETER = "ev_unntak_enheter"
CONF_EV_UNNTAK_OMRADER = "ev_unntak_omrader"
CONF_EV_UNNTAK_INTEGRASJONER = "ev_unntak_integrasjoner"
CONF_EV_UTEN_ENHET = "ev_uten_enhet"
CONF_EV_LAGRE = "ev_lagre"
# Integrasjoner som sender sine egne varsler gjennom TTS-soner: problem-sensorene
# deres (avvik, samlesensorer) er ikke utstyr som har sluttet å virke.
EV_EGNE_VARSLER = {"effektstyring"}
# Flere nye feil av samme type på én gang enn dette: ett felles varsel.
EV_MANGE = 3
CONF_EV_MODUS = {k: f"ev_{k}_modus" for k in EV_KATEGORIER}
CONF_EV_PRIORITET = {k: f"ev_{k}_prioritet" for k in EV_KATEGORIER}
CONF_EV_VENT = {k: f"ev_{k}_vent" for k in EV_KATEGORIER}
STANDARD_EV_MODUS = {
    EV_SIKKERHET: EV_STRAKS,
    EV_PROBLEM: EV_STRAKS,
    EV_TJENESTE: EV_STRAKS,
    EV_FRAKOBLET: EV_DAGLIG,
}
# Sikkerhetsutstyr som ikke svarer (røykvarslere, vannsensorer, låser) er en
# advarsel, så det havner i alarmlista. Resten er info.
STANDARD_EV_PRIORITET = {
    EV_SIKKERHET: "advarsel",
    EV_PROBLEM: "info",
    EV_TJENESTE: "info",
    EV_FRAKOBLET: "info",
}
# Minutter feilen må vare før den regnes med.
STANDARD_EV_VENT = {EV_SIKKERHET: 5, EV_PROBLEM: 1, EV_TJENESTE: 1, EV_FRAKOBLET: 60}
STANDARD_EV_SAMLE_TID = "18:00:00"
# Etter omstart av Home Assistant: vent så integrasjonene rekker å starte.
EV_OPPSTART_MIN = 10
TJENESTE_EV_IGNORER = "enhetsvakt_ignorer"
TJENESTE_EV_SAMLE = "enhetsvakt_samlemelding"

# Tempo per prioritet (Chime TTS tts_speed, prosent)
TEMPO = {"info": 100, "advarsel": 95, "alarm": 85}
TEMPO_NOKLER = {"info": CONF_TEMPO_INFO, "advarsel": CONF_TEMPO_ADVARSEL, "alarm": CONF_TEMPO_ALARM}

# Statistikk over avspillinger
STAT_MAKS = 5000

# Handlinger og felter
TJENESTE_SAY = "say"
TJENESTE_VARSLE = "varsle"
ATTR_MESSAGE = "message"
ATTR_PRIORITET = "prioritet"
ATTR_IGNORER_SOVN = "ignorer_sovn"
ATTR_VENT = "vent"
ATTR_VARSLE_TTS = "varsle_tts"
ATTR_TALE = "tale"
ATTR_TTS_MELDING = "tts_melding"
ATTR_PUSH = "push"
ATTR_MOTTAKERE = "mottakere"
ATTR_LAGRE = "lagre"
ATTR_TAG = "tag"
ATTR_TITTEL = "tittel"
ATTR_UNDERTITTEL = "undertittel"
ATTR_BILDE = "bilde"
ATTR_URL = "url"
ATTR_KNAPPER = "knapper"
ATTR_KVITTERING = "kvittering"
ATTR_ALARM_ID = "alarm_id"
ATTR_GJENTA_HVERT = "gjenta_hvert"
ATTR_MAKS_VARIGHET = "maks_varighet"
ATTR_ALARM_HOYTTALERE = "alarm_hoyttalere"
ATTR_ALARMLISTE = "alarmliste"
ATTR_ENTITET = "entitet"
ATTR_NORMAL_TILSTAND = "normal_tilstand"
ATTR_ANTALL = "antall"
ATTR_SIDEN = "siden"
ATTR_SOK = "sok"

TJENESTE_KVITTER = "kvitter"
TJENESTE_STILLE = "stille"
TJENESTE_NORMAL = "normal"
TJENESTE_HENT_LOGG = "hent_logg"

# Prefiks på knapper i push, så vi kjenner igjen våre egne
KNAPP_PREFIKS = "TTSSONER"

# Sekunder pause mellom to meldinger i køen
PAUSE_MELLOM = 1.0


CHIME_TTS = "chime_tts"

# Push per prioritet, samme som i det gamle Master-scriptet.
# Feltene virker på både Android og iPhone; hver app bruker sine og ser bort fra resten.
PUSH = {
    "info": {
        "tittel": "📢 Husvarsel",
        "ttl": 3600,
        "priority": "high",  # Leveres med en gang, også når telefonen er i strømsparing.
        "importance": "default",
        "notification_icon": "mdi:bell",
        "channel": "Husvarsel",
        "interruption-level": "active",
    },
    "advarsel": {
        "tittel": "⚠️ Advarsel",
        "ttl": 0,
        "priority": "high",
        "importance": "high",
        "notification_icon": "mdi:alert-outline",
        "channel": "Husadvarsel",
        "interruption-level": "time-sensitive",
    },
    "alarm": {
        "tittel": "🚨 ALARM",
        "ttl": 0,
        "priority": "high",
        "importance": "high",
        "notification_icon": "mdi:alert",
        "channel": "alarm_stream",
        "interruption-level": "critical",
    },
}
