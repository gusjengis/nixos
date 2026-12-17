"""Isolated HA startup: use deployed scripts/automation, mock only device services."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import tempfile

import yaml
from homeassistant import loader
from homeassistant.bootstrap import async_from_config_dict
from homeassistant.core import HomeAssistant

logging.basicConfig(level=logging.ERROR)


async def scenario(seconds):
    now = datetime.now(timezone.utc)
    original = json.dumps(dict(offset=3600, expires=int(now.timestamp())+seconds)) if seconds else '{}'
    scripts = yaml.safe_load(Path('/config/scripts.yaml').read_text())
    scripts = {k: v for k, v in scripts.items() if k in ('circadian_set_time', 'circadian_restore_lighting')}
    expiry = next(a for a in yaml.safe_load(Path('/config/automations.yaml').read_text())
                  if a.get('id') == 'circadian_override_expiry')
    calls = []

    async def record(call):
        calls.append((call.domain, call.service, dict(call.data)))

    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        loader.async_setup(hass)
        config = dict(
            homeassistant=dict(latitude=0, longitude=0, elevation=0, time_zone='UTC', unit_system='metric'),
            http=dict(server_host='127.0.0.1', server_port=18131),
            input_text=dict(circadian_time_override=dict(initial=original, max=255)),
            input_datetime=dict(circadian_override_expires=dict(has_date=True, has_time=True,
                                initial=(now+timedelta(seconds=seconds)).strftime('%Y-%m-%d %H:%M:%S')),
                                circadian_target_time=dict(has_date=False, has_time=True, initial='17:30:00')),
            input_number=dict(circadian_override_duration=dict(min=1, max=1440, initial=23)),
            script=scripts,
            automation=[expiry, dict(id='shared_wake_time_adaptive_lighting',
                alias='Shared Wake Time - Adaptive Lighting', triggers=[], actions=[dict(delay=0)])])
        assert await async_from_config_dict(config, hass) is not None
        for domain, services in {'switch': ('turn_on', 'turn_off'),
                'adaptive_lighting': ('set_manual_control', 'apply')}.items():
            for service in services:
                hass.services.async_register(domain, service, record)
        try:
            await hass.async_start()
            await hass.async_block_till_done()
            actual = hass.states.get('input_text.circadian_time_override').state
            assert actual == ('{}' if seconds < 0 else original), (seconds, actual)
            resets = [data for domain, service, data in calls if service == 'set_manual_control']
            assert len(resets) == (2 if seconds < 0 else 0), calls
            assert all(data['manual_control'] is False for data in resets)
            if seconds > 0:
                await hass.services.async_call('script', 'circadian_set_time',
                    dict(restore_normal=True, expired_only=True), blocking=True)
                assert hass.states.get('input_text.circadian_time_override').state == original
                assert not calls, calls
            print('PASS startup', 'expired override cleared' if seconds < 0 else
                  'active override preserved, stale expiry ignored' if seconds else 'normal mode unchanged')
            if not seconds:
                await hass.services.async_call('script', 'circadian_set_time', {}, blocking=True)
                data = json.loads(hass.states.get('input_text.circadian_time_override').state)
                real = datetime.now(timezone.utc)
                assert 1375 < data['expires']-real.timestamp() <= 1380
                virtual = real+timedelta(seconds=data['offset'])
                assert (virtual.hour, virtual.minute) == (17, 30), virtual
                print('PASS dashboard button without parameters uses selected 17:30 and 23-minute duration')
        finally:
            await hass.async_stop()


async def main():
    for seconds in (-60, 900, 0):
        await scenario(seconds)


asyncio.run(main())
