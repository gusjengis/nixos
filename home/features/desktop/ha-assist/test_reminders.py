"""Run relative reminder sentences through HA's real conversation/script engine."""
import asyncio
import logging
from pathlib import Path
import tempfile
from types import MappingProxyType
from unittest.mock import patch

import yaml
from homeassistant import loader
from homeassistant.bootstrap import async_from_config_dict
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.components.conversation import async_converse


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        loader.async_setup(hass)
        automations = yaml.safe_load(Path(__file__).with_name('ha-reminders.yaml').read_text())
        assert await async_from_config_dict({
            'homeassistant': {'latitude': 0, 'longitude': 0, 'elevation': 0,
                              'time_zone': 'UTC', 'unit_system': 'metric'},
            'http': {'server_host': '127.0.0.1', 'server_port': 18130},
            'conversation': {}, 'automation': automations,
        }, hass)
        entry = ConfigEntry(domain='test', title='Test', data={}, options={},
                            source='user', version=1, minor_version=1, unique_id=None,
                            discovery_keys=MappingProxyType({}), subentries_data=None)
        devices = dr.async_get(hass)
        with patch.object(hass.config_entries, 'async_get_entry', return_value=entry):
            device = devices.async_get_or_create(config_entry_id=entry.entry_id,
                identifiers={('test', 'satellite')}, name='Test satellite')
        timer = er.async_get(hass).async_get_or_create('timer_list', 'test', 'reminders',
            suggested_object_id='reminders', device_id=device.id)
        hass.states.async_set(timer.entity_id, '0')
        calls = []

        async def create_timer(call):
            calls.append(dict(call.data))

        hass.services.async_register('timer_list', 'create_timer', create_timer)
        await hass.async_start()
        await hass.async_block_till_done()
        cases = [
            ('8 seconds', 8), ('eight seconds', 8), ('a minute', 60),
            ('twenty five minutes', 1500), ('1.5 hours', 5400), ('2 hours', 7200),
            ('0 seconds', None), ('-1 minutes', None), ('tomorrow', None),
            ('8 days', None), ('200 hours', None),
        ]
        for duration, expected in cases:
            calls.clear()
            result = await async_converse(hass, text=f'remind me in {duration} to test reminders',
                conversation_id=None, context=Context(), language='en', device_id=device.id)
            if expected is None:
                assert not calls, (duration, calls)
                assert 'Use this reminder' in result.as_dict()['response']['speech']['plain']['speech']
            else:
                assert calls == [{'entity_id': [timer.entity_id], 'name': 'Reminder: test reminders',
                                  'duration': expected}], (duration, calls)
            print('PASS', duration, expected)
        calls.clear()
        await async_converse(hass, text='remind me in five minutes to turn off lights and unlock the door',
            conversation_id=None, context=Context(), language='en', device_id=device.id)
        assert calls[0]['name'] == 'Reminder: turn off lights and unlock the door', calls
        print('PASS reminder text remains data, not a command')
        calls.clear()
        await async_converse(hass, text='remind me in five minutes to test reminders',
            conversation_id=None, context=Context(), language='en')
        assert not calls
        print('PASS missing satellite does not schedule on another device')
        await hass.async_stop()


if __name__ == '__main__':
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main())
