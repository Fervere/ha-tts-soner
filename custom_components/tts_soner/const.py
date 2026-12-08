"""Konstanter for TTS-soner."""

from __future__ import annotations

DOMAIN = "tts_soner"
NAVN = "TTS-soner"

# Oppsett (config entry options)
CONF_FELLES = "felles"
CONF_BABYROM = "babyrom"
CONF_GJESTEROM = "gjesterom"
CONF_TESTHOYTTALER = "testhoyttaler"
CONF_TTS_PLATFORM = "tts_platform"
CONF_CHIME_INFO = "chime_info"
CONF_CHIME_ADVARSEL = "chime_advarsel"
CONF_CHIME_ALARM = "chime_alarm"
CONF_CHIME_ALARM_SLUTT = "chime_alarm_slutt"
CONF_SOVN_SENSOR = "sovn_sensor"

STANDARD_TTS_PLATFORM = "edge_tts_service_edge_tts"
STANDARD_CHIME_INFO = "bright"
STANDARD_CHIME_ADVARSEL = "drumroll"
STANDARD_CHIME_ALARM = "dun_dun_dun"
STANDARD_CHIME_ALARM_SLUTT = "error"

# Tempo per prioritet (Chime TTS tts_speed, prosent)
TEMPO = {"info": 100, "advarsel": 95, "alarm": 85}

# Handling
TJENESTE_SAY = "say"
ATTR_MESSAGE = "message"
ATTR_PRIORITET = "prioritet"
ATTR_IGNORER_SOVN = "ignorer_sovn"
ATTR_VENT = "vent"

# Sekunder pause mellom to meldinger i køen
PAUSE_MELLOM = 1.0

CHIME_TTS = "chime_tts"
