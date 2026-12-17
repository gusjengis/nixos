"""Run inside HA: prove schedule shifting preserves installed Adaptive Lighting curves."""
from dataclasses import replace
from datetime import datetime, time, timedelta
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, '/config')
from astral import Observer
from custom_components.adaptive_lighting.color_and_brightness import SunLightSettings

zone = ZoneInfo('America/Los_Angeles')
base = SunLightSettings(
    name='test', astral_observer=Observer(47, -122), adapt_until_sleep=False,
    min_brightness=1, max_brightness=100, min_color_temp=2000, max_color_temp=5500,
    sleep_brightness=1, sleep_color_temp=1000, sleep_rgb_color=(255, 56, 0),
    sleep_rgb_or_color_temp='color_temp', sunrise_time=time(7, 45),
    min_sunrise_time=None, max_sunrise_time=time(7, 45), sunset_time=time(20, 15),
    min_sunset_time=time(20, 15), max_sunset_time=None, brightness_mode='linear',
    brightness_mode_time_dark=timedelta(), brightness_mode_time_light=timedelta(hours=1),
    timezone=zone)
count = 0
for real_hour in range(24):
    real = datetime(2026, 12, 17, real_hour, 7, 13, tzinfo=zone)
    for virtual_minute in range(0, 1440, 15):
        virtual = real.replace(hour=virtual_minute//60, minute=virtual_minute % 60)
        offset = virtual-real
        rise = (real.replace(hour=7, minute=45, second=0)-offset).time()
        sunset = (real.replace(hour=20, minute=15, second=0)-offset).time()
        shifted = replace(base, sunrise_time=rise, max_sunrise_time=rise,
                          sunset_time=sunset, min_sunset_time=sunset)
        for lamp in (False, True):
            a = replace(base, min_brightness=65, max_brightness=65) if lamp else base
            b = replace(shifted, min_brightness=65, max_brightness=65) if lamp else shifted
            expected = a.brightness_and_color(virtual, False)
            actual = b.brightness_and_color(real, False)
            assert abs(expected['brightness_pct']-actual['brightness_pct']) < 1e-7
            assert expected['color_temp_kelvin'] == actual['color_temp_kelvin'], (real, virtual)
            count += 1
print(f'PASS {count} installed Adaptive Lighting comparisons, including midnight wrapping')
