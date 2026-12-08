"""Push til mobilappen: riktige felter for Android og iPhone.

Bygd etter dokumentasjonen til Home Assistant Companion
(companion.home-assistant.io/docs/notifications).
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from .const import KNAPP_PREFIKS, PUSH
from .logic import PRIORITET_ALARM

ANDROID = "android"
IOS = "ios"

# Android viser høyst 3 knapper.
MAKS_KNAPPER_ANDROID = 3
MAKS_KNAPPER_IOS = 10

KNAPP_KVITTER = "kvitter"
KNAPP_STILLE = "stille"

# Domener der en knapp bør kreve at telefonen er låst opp.
SIKRE_DOMENER = {"lock", "alarm_control_panel", "cover", "valve"}


def plattform(hass: HomeAssistant, mottaker: str) -> str | None:
    """Finn ut om en mobile_app-mottaker er Android eller iPhone."""
    for entry in hass.config_entries.async_entries("mobile_app"):
        navn = entry.data.get("device_name")
        if not navn or f"mobile_app_{slugify(navn)}" != mottaker:
            continue
        os_navn = str(entry.data.get("os_name") or "").lower()
        app_id = str(entry.data.get("app_id") or "").lower()
        if os_navn in ("ios", "ipados", "macos") or "robbie" in app_id:
            return IOS
        if "android" in os_navn or "android" in app_id:
            return ANDROID
    return None


def normaliser_knapper(knapper: list[Any] | None) -> list[dict[str, Any]]:
    """Godta både korte («kvitter») og fulle knapper (dict)."""
    ut: list[dict[str, Any]] = []
    for knapp in knapper or []:
        if isinstance(knapp, str):
            if knapp.lower() in (KNAPP_KVITTER, KNAPP_STILLE):
                ut.append({"type": knapp.lower()})
            continue
        if not isinstance(knapp, dict) or not knapp.get("tittel"):
            continue
        if knapp.get("uri"):
            ut.append({"type": "uri", "tittel": str(knapp["tittel"]),
                       "uri": str(knapp["uri"])})
        elif knapp.get("handling") and "." in str(knapp["handling"]):
            handling = str(knapp["handling"])
            ut.append(
                {
                    "type": "handling",
                    "tittel": str(knapp["tittel"]),
                    "handling": handling,
                    "mal": knapp.get("mal"),
                    "data": dict(knapp.get("data") or {}),
                    "krever_opplasing": bool(
                        knapp.get(
                            "krever_opplasing",
                            handling.split(".", 1)[0] in SIKRE_DOMENER,
                        )
                    ),
                }
            )
    return ut


def knapp_id(varsel_id: str, nummer: int) -> str:
    return f"{KNAPP_PREFIKS}_{varsel_id}_{nummer}"


def kvitter_id(alarm_id: str) -> str:
    return f"{KNAPP_PREFIKS}_KVITTER_{alarm_id}"


def stille_id(alarm_id: str) -> str:
    return f"{KNAPP_PREFIKS}_STILLE_{alarm_id}"


def lag_actions(
    knapper: list[dict[str, Any]],
    varsel_id: str,
    alarm_id: str | None,
    os: str | None,
) -> list[dict[str, Any]]:
    """Knappene slik mobilappen vil ha dem. Kvitter/Stille kommer først."""
    ut: list[dict[str, Any]] = []
    if alarm_id:
        ut.append({"action": kvitter_id(alarm_id), "title": "Kvitter"})
        ut.append({"action": stille_id(alarm_id), "title": "Stille"})
        if os != ANDROID:
            ut[0]["icon"] = "sfsymbols:checkmark.circle"
            ut[1]["icon"] = "sfsymbols:speaker.slash"
    for nummer, knapp in enumerate(knapper):
        if knapp["type"] in (KNAPP_KVITTER, KNAPP_STILLE):
            continue  # Kommer automatisk med når varselet må kvitteres.
        if knapp["type"] == "uri":
            ut.append({"action": "URI", "title": knapp["tittel"], "uri": knapp["uri"]})
        else:
            action: dict[str, Any] = {
                "action": knapp_id(varsel_id, nummer),
                "title": knapp["tittel"],
            }
            if knapp.get("krever_opplasing"):
                action["authenticationRequired"] = True
            ut.append(action)
    maks = MAKS_KNAPPER_ANDROID if os in (ANDROID, None) else MAKS_KNAPPER_IOS
    return ut[:maks]


def _bilde(bilde: str, os: str | None) -> dict[str, Any]:
    bilde = bilde.strip()
    if bilde.startswith("camera."):
        if os == IOS:
            return {"entity_id": bilde}  # Stillbilde + direktestrøm på iPhone.
        felt: dict[str, Any] = {"image": f"/api/camera_proxy/{bilde}"}
        if os is None:
            felt["entity_id"] = bilde
        return felt
    if bilde.startswith("image."):
        return {"image": f"/api/image_proxy/{bilde}"}
    return {"image": bilde}


def lag_push(
    *,
    os: str | None,
    prioritet: str,
    melding: str,
    tittel: str | None,
    undertittel: str | None,
    tag: str,
    bilde: str | None,
    url: str | None,
    actions: list[dict[str, Any]],
    vedvarende: bool,
) -> dict[str, Any]:
    """Data til notify.mobile_app_*. `os` None = ukjent, send for begge."""
    oppsett = PUSH[prioritet]
    data: dict[str, Any] = {"tag": tag, "group": f"tts_soner_{prioritet}"}

    if os in (ANDROID, None):
        data.update(
            {
                "ttl": oppsett["ttl"],
                "priority": oppsett["priority"],
                "importance": oppsett["importance"],
                "notification_icon": oppsett["notification_icon"],
                "channel": oppsett["channel"],
            }
        )
        if undertittel:
            data["subject"] = undertittel
        if url:
            data["clickAction"] = url
        if vedvarende:
            data["persistent"] = True
            data["sticky"] = True

    if os in (IOS, None):
        data["push"] = {
            "interruption-level": oppsett["interruption-level"],
            "sound": (
                {"name": "default", "critical": 1, "volume": 1.0}
                if prioritet == PRIORITET_ALARM
                else "default"
            ),
        }
        if undertittel:
            data["subtitle"] = undertittel
        if url:
            data["url"] = url

    if bilde:
        data.update(_bilde(bilde, os))
    if actions:
        data["actions"] = actions

    return {"title": tittel or oppsett["tittel"], "message": melding, "data": data}


def fjern_push(tag: str) -> dict[str, Any]:
    """Fjern et varsel fra telefonen (samme tag)."""
    return {"message": "clear_notification", "data": {"tag": tag}}
