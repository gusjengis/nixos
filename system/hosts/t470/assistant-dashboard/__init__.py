"""Read-only, admin-only live assistant telemetry."""
from pathlib import Path

from homeassistant.components import websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.conversation.chat_log import async_subscribe_chat_logs
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .model import Activity

DOMAIN = 'assistant_dashboard'
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass, config):
    activity = Activity()
    listeners = set()
    dirty = {}
    timer = None

    @callback
    def flush():
        nonlocal timer
        timer = None
        updates = list(dirty.values())
        dirty.clear()
        for listener in tuple(listeners):
            listener({'records': updates})

    @callback
    def changed(item):
        nonlocal timer
        if item is None:
            return
        dirty[item['id']] = item
        if timer is None:
            timer = hass.loop.call_later(0.10, flush)

    @callback
    def chat(key, event, data):
        changed(activity.chat(key, event, data))

    @callback
    def pipeline(run, satellite, event):
        changed(activity.pipeline(run, satellite, event.type, event.data or {}))

    async_subscribe_chat_logs(hass, chat)
    async_dispatcher_connect(hass, 'assistant_dashboard_pipeline', pipeline)

    @websocket_api.websocket_command({'type': 'assistant_dashboard/subscribe'})
    @websocket_api.require_admin
    @callback
    def subscribe(hass, connection, msg):
        def send(data):
            connection.send_event(msg['id'], data)
        listeners.add(send)
        connection.subscriptions[msg['id']] = lambda: listeners.discard(send)
        connection.send_result(msg['id'])
        send({'initial': True, 'records': list(activity.records.values())})

    websocket_api.async_register_command(hass, subscribe)
    await hass.http.async_register_static_paths([
        StaticPathConfig('/assistant-dashboard/card.js',
                         str(Path(__file__).parent / 'card.js'), False)
    ])
    hass.data[DOMAIN] = activity
    return True
