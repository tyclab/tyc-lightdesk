"""What goes out for a look: Home Assistant action calls, worked out at the send."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.service import async_prepare_call_from_config

from .tables import Look

Call = tuple[str, str, dict, dict | None]
"""Domain, action, data and target of one action call."""


def calls_for(hass: HomeAssistant, look: Look, lamps: tuple[str, ...]) -> list[Call]:
    timing = {} if look.transition is None else {"transition": look.transition}
    if look.kind == "values":
        values = {key: value for key, value in look.body.items() if key != "state"}
        if look.body["state"]:
            return [("light", "turn_on", {**values, **timing}, {"entity_id": list(lamps)})]
        return [("light", "turn_off", timing, {"entity_id": list(lamps)})]
    if look.kind == "scene":
        return [("scene", "turn_on", timing, {"entity_id": look.body})]
    if look.kind == "preset":
        return [("select", "select_option", {"option": look.body["option"]}, {"entity_id": look.body["select"]})]
    calls = []
    for config in look.body:
        params = async_prepare_call_from_config(hass, config)
        calls.append((params["domain"], params["service"], params["service_data"], params["target"]))
    return calls


async def async_send(hass: HomeAssistant, calls: list[Call]) -> None:
    for domain, action, data, target in calls:
        await hass.services.async_call(domain, action, data, blocking=True, target=target)
