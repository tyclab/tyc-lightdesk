"""What goes out for a look, which target it waits on, and what the answer was.

A target is what a send waits on: the integration entry an entity belongs to (a bridge, a board, a Zigbee network),
or the entity itself where it belongs to none. Values go out lamp by lamp, so that each lamp's answer is read.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant, SupportsResponse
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
OWN_CONTEXTS: deque[str] = deque(maxlen=256)
"""Recent Context ids created by the engine's own calls, so shadow call listeners ignore them."""


@dataclass(frozen=True)
class Answer:
    answer: str
    """SENT, REFUSED, NO_ANSWER or SHADOW."""
    why: str | None = None


def target_of(hass: HomeAssistant, entity_id: str) -> str:
    entry = er.async_get(hass).async_get(entity_id)
    return entry.config_entry_id if entry and entry.config_entry_id else entity_id


def wled_coordinator(hass: HomeAssistant, entity_id: str) -> Any | None:
    """The loaded WLED coordinator of a WLED lamp entity, or None."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None or entry.platform != "wled" or not entry.config_entry_id:
        return None
    config_entry = hass.config_entries.async_get_entry(entry.config_entry_id)
    coordinator = getattr(config_entry, "runtime_data", None)
    if (
        coordinator is None
        or getattr(coordinator, "data", None) is None
        or getattr(coordinator.data, "state", None) is None
        or getattr(coordinator, "wled", None) is None
    ):
        return None
    return coordinator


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
        if look.dynamic is not None:
            entry = er.async_get(hass).async_get(look.body)
            if (entry is not None and entry.platform == "hue") or (
                entry is None and hass.services.has_service("hue", "activate_scene")
            ):
                # Home Assistant's scene action omits Hue's dynamic flag; Hue's own action carries true or false.
                return [("hue", "activate_scene", {"dynamic": look.dynamic, **timing}, {"entity_id": look.body})]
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


def _config_entities(config: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for holder in (config, config.get("target"), config.get("data")):
        if not isinstance(holder, dict):
            continue
        raw = holder.get("entity_id")
        items = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
        for item in items:
            if isinstance(item, str) and item.startswith(("scene.", "select.")) and item not in found:
                found.append(item)
    return found


def look_entities(look: Look) -> tuple[str, ...]:
    """Every scene or select entity a look addresses statically."""
    if entity := entity_of(look):
        return (entity,)
    if look.kind != "actions":
        return ()
    entities: list[str] = []
    for config in look.body:
        for entity_id in _config_entities(config):
            if entity_id not in entities:
                entities.append(entity_id)
    return tuple(entities)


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
            for entity_id in _config_entities(config):
                state = hass.states.get(entity_id)
                if state is None:
                    return f"{entity_id} is gone"
                if (
                    entity_id.startswith("select.")
                    and (domain, action) == ("select", "select_option")
                    and state.state != STATE_UNAVAILABLE
                    and isinstance(option := (config.get("data") or {}).get("option"), str)
                    and option not in state.attributes.get("options", ())
                ):
                    return f"option {option} of {entity_id} is gone"
    return None


async def async_send(
    hass: HomeAssistant,
    calls: list[Call],
    each: bool = False,
    sent_calls: list[Call] | None = None,
) -> Answer:
    """Make the calls in order and read each one's answer: stop at the first that is not sent, or with `each` make
    every call and answer with the first that was not.

    A call that raises is refused. A call whose action gives a response is asked for it, and a `status` of 400 or more
    there is refused too: an action such as `rest_command` only logs such an answer.
    """
    failed = None
    for call in calls:
        answer = await _async_call(hass, *call)
        if answer.answer == SENT and sent_calls is not None:
            sent_calls.append(call)
        if answer.answer != SENT:
            if not each:
                return answer
            failed = failed or answer
    return failed or Answer(SENT)


async def _async_call(hass: HomeAssistant, domain: str, action: str, data: dict, target: dict | None) -> Answer:
    if (domain, action) == ("wled", "master"):
        ids = (target or {}).get("entity_id", [])
        entity_id = ids[0] if isinstance(ids, list) and ids else ids
        coord = wled_coordinator(hass, entity_id) if isinstance(entity_id, str) else None
        if coord is None:
            return Answer(REFUSED, f"wled.master: no WLED coordinator for {entity_id}")
        kwargs: dict[str, Any] = {"brightness": data["bri"]}
        if "on" in data:
            kwargs["on"] = data["on"]
        try:
            async with asyncio.timeout(LIMIT):
                await coord.wled.master(**kwargs)
        except TimeoutError:
            return Answer(NO_ANSWER, f"wled.master gave no answer within {LIMIT:g} s")
        except Exception as err:
            return Answer(REFUSED, f"wled.master: {str(err) or type(err).__name__}")
        return Answer(SENT)
    asks = (
        hass.services.has_service(domain, action)
        and hass.services.supports_response(domain, action) != SupportsResponse.NONE
    )
    context = Context()
    OWN_CONTEXTS.append(context.id)
    try:
        async with asyncio.timeout(LIMIT):
            response = await hass.services.async_call(
                domain, action, data, blocking=True, target=target, context=context, return_response=asks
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
