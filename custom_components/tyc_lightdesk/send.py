"""What goes out for a look, which target it waits on, and what the answer was.

A target is what a send waits on: the integration entry an entity belongs to (a bridge, a board, a Zigbee network),
or the entity itself where it belongs to none. Values go out lamp by lamp, so that each lamp's answer is read.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_prepare_call_from_config

from .tables import Look

Call = tuple[str, str, dict, dict | None]
"""Domain, action, data and target of one action call."""

SENT = "sent"
REFUSED = "refused"
NO_ANSWER = "no answer"
SHADOW = "shadow"
"""Not sent: the lamps' room is in shadow. The engine counts it as shown, as if it had been sent."""
LIMIT = 10.0
"""Seconds a call may take; a call that takes longer counts as no answer."""


@dataclass(frozen=True)
class Answer:
    answer: str
    """SENT, REFUSED, NO_ANSWER or SHADOW."""
    why: str | None = None


def target_of(hass: HomeAssistant, entity_id: str) -> str:
    entry = er.async_get(hass).async_get(entity_id)
    return entry.config_entry_id if entry and entry.config_entry_id else entity_id


def reachable(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether a call can reach the entity: Home Assistant skips an unavailable one without a word."""
    state = hass.states.get(entity_id)
    return state is not None and state.state != STATE_UNAVAILABLE


def calls_for(hass: HomeAssistant, look: Look, lamps: tuple[str, ...]) -> list[Call]:
    timing = {} if look.transition is None else {"transition": look.transition}
    if look.kind == "values":
        values = {key: value for key, value in look.body.items() if key != "state"}
        if look.body["state"]:
            return [("light", "turn_on", {**values, **timing}, {"entity_id": [lamp]}) for lamp in lamps]
        return [("light", "turn_off", dict(timing), {"entity_id": [lamp]}) for lamp in lamps]
    if look.kind == "scene":
        if look.dynamic:
            # Home Assistant's scene action recalls a Hue scene standing still; Hue's own action keeps it moving.
            return [("hue", "activate_scene", {"dynamic": True, **timing}, {"entity_id": look.body})]
        return [("scene", "turn_on", timing, {"entity_id": look.body})]
    if look.kind == "preset":
        return [("select", "select_option", {"option": look.body["option"]}, {"entity_id": look.body["select"]})]
    calls = []
    for config in look.body:
        params = async_prepare_call_from_config(hass, config)
        calls.append((params["domain"], params["service"], params["service_data"], params["target"]))
    return calls


def entity_of(look: Look) -> str | None:
    """The entity a scene or a preset is sent to."""
    if look.kind == "scene":
        return look.body
    if look.kind == "preset":
        return look.body["select"]
    return None


def gone(hass: HomeAssistant, look: Look) -> str | None:
    """What of the look Home Assistant no longer has, or None."""
    if look.kind == "scene" and hass.states.get(look.body) is None:
        return f"{look.body} is gone"
    if look.kind == "preset":
        select, option = look.body["select"], look.body["option"]
        state = hass.states.get(select)
        if state is None:
            return f"{select} is gone"
        if state.state != STATE_UNAVAILABLE and option not in state.attributes.get("options", ()):
            return f"option {option} of {select} is gone"
    if look.kind == "actions":
        for config in look.body:
            domain, _, action = str(config["action"]).partition(".")
            if not hass.services.has_service(domain, action):
                return f"action {domain}.{action} is gone"
    return None


async def async_send(hass: HomeAssistant, calls: list[Call], each: bool = False) -> Answer:
    """Make the calls in order and read each one's answer: stop at the first that is not sent, or with `each` make
    every call and answer with the first that was not.

    A call that raises is refused. A call whose action gives a response is asked for it, and a `status` of 400 or more
    there is refused too: an action such as `rest_command` only logs such an answer.
    """
    failed = None
    for call in calls:
        answer = await _async_call(hass, *call)
        if answer.answer != SENT:
            if not each:
                return answer
            failed = failed or answer
    return failed or Answer(SENT)


async def _async_call(hass: HomeAssistant, domain: str, action: str, data: dict, target: dict | None) -> Answer:
    asks = (
        hass.services.has_service(domain, action)
        and hass.services.supports_response(domain, action) != SupportsResponse.NONE
    )
    try:
        async with asyncio.timeout(LIMIT):
            response = await hass.services.async_call(
                domain, action, data, blocking=True, target=target, return_response=asks
            )
    except TimeoutError:
        return Answer(NO_ANSWER, f"{domain}.{action} gave no answer within {LIMIT:g} s")
    except Exception as err:
        return Answer(REFUSED, f"{domain}.{action}: {str(err) or type(err).__name__}")
    status = response.get("status") if isinstance(response, dict) else None
    if isinstance(status, int) and status >= 400:
        return Answer(REFUSED, f"{domain}.{action}: status {status}")
    return Answer(SENT)


def describe(calls: list[Call]) -> tuple[str, ...]:
    """Each call as its action and the entities it names."""
    named = []
    for domain, action, _, target in calls:
        ids = (target or {}).get("entity_id", [])
        ids = [ids] if isinstance(ids, str) else list(ids)
        named.append(" ".join([f"{domain}.{action}", *ids]))
    return tuple(named)
