"""Isolated real HA Jinja + installed Adaptive Lighting vs dashboard curves.

Usage inside HA: python test_circadian_ramp.py /tmp/circadian-ramp-fixtures.json
Never changes live HA, lights, schedules, or clocks.
"""
import asyncio
from datetime import datetime, timedelta
import json
import sys
import tempfile
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, '/config')
from astral import Observer
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from custom_components.adaptive_lighting.color_and_brightness import SunLightSettings


async def main():
    data = json.load(open(sys.argv[1]))
    zone = ZoneInfo('America/Los_Angeles')
    count = 0
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        await hass.config.async_set_time_zone('America/Los_Angeles')
        render = lambda text, variables=None: Template(text, hass).async_render(variables)
        for entity_id in data['automation']['triggers'][0]['entity_id']:
            if entity_id.startswith('input_number.'):
                hass.states.async_set(entity_id, 30)
        for fixture in data['fixtures']:
            p, lamps = fixture['p'], fixture['lamps']
            for key, value in p.items():
                if key in ('wake', 'sleep'):
                    value = f'{value//3600:02}:{value//60%60:02}:{value%60:02}'
                    hass.states.async_set(f'input_datetime.{key}_time', value,
                                          {'timestamp': p[key]})
                else:
                    hass.states.async_set(f'input_number.circadian_{key}', value)
            hass.states.async_set('input_text.circadian_time_override', '{}')
            assert render(data['valid']) is True, (p, render(data['valid']))
            settings = data['automation']['actions'][1 + int(lamps)]['data']
            for sample in fixture['samples']:
                virtual = datetime(2026, 12, 19, tzinfo=zone) + timedelta(seconds=sample['seconds'])
                # Include offsets crossing midnight, while keeping timestamps away from DST.
                for offset in (0, 39600, -32400):
                    real = virtual - timedelta(seconds=offset)
                    hass.states.async_set('input_text.circadian_time_override',
                        json.dumps(dict(offset=offset, expires=int(real.timestamp())+3600)))
                    with patch('homeassistant.util.dt.now', return_value=real):
                        morning = render(data['phase'])
                        actual = {k: render(v, {'morning': morning}) if isinstance(v, str) and '{{' in v else v
                                  for k, v in settings.items()}
                        light = SunLightSettings(
                            name='test', astral_observer=Observer(47, -122),
                            adapt_until_sleep=False,
                            min_brightness=actual['min_brightness'], max_brightness=actual['max_brightness'],
                            min_color_temp=actual['min_color_temp'], max_color_temp=actual['max_color_temp'],
                            sleep_brightness=1, sleep_color_temp=1000, sleep_rgb_color=(255,56,0),
                            sleep_rgb_or_color_temp='color_temp',
                            sunrise_time=datetime.strptime(actual['sunrise_time'], '%H:%M:%S').time(),
                            max_sunrise_time=datetime.strptime(actual['max_sunrise_time'], '%H:%M:%S').time(),
                            min_sunrise_time=None,
                            sunset_time=datetime.strptime(actual['sunset_time'], '%H:%M:%S').time(),
                            min_sunset_time=datetime.strptime(actual['min_sunset_time'], '%H:%M:%S').time(),
                            max_sunset_time=None, brightness_mode='linear',
                            brightness_mode_time_dark=timedelta(seconds=actual['brightness_mode_time_dark']),
                            brightness_mode_time_light=timedelta(seconds=actual['brightness_mode_time_light']),
                            timezone=zone)
                        result = light.brightness_and_color(real, False)
                        assert abs(result['brightness_pct']-sample['brightness']) < 1e-6, (p, sample, result, actual)
                        assert result['color_temp_kelvin'] == sample['kelvin'], (p, sample, result, actual)
                        count += 1
            # Physical ramp trigger follows real schedule, not simulated light time.
            start = (p['wake'] - 60*p['morning_ramp']) % 86400
            for delta, expected in [(-60, False), (0, True), (60, False)]:
                real = datetime(2026, 12, 19, tzinfo=zone) + timedelta(seconds=(start+delta)%86400)
                with patch('homeassistant.util.dt.now', return_value=real):
                    assert render(data['rampWindow']) is expected
        print(f'PASS {count} real HA Jinja + installed AL comparisons; graphs, midnight wrap, '
              'zero ramp, virtual time offsets, physical ramp trigger')


asyncio.run(main())
