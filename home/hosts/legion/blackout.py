"""Relay a retained HA switch to the running QuickShell instance."""
import json
import os
import sys
from paho.mqtt import client as mqtt

BASE = 'legion/kitchen/blackout/'
CONFIG = {
    'name': 'Kitchen display blackout', 'unique_id': 'legion_kitchen_blackout',
    'command_topic': BASE+'set', 'state_topic': BASE+'state',
    'availability_topic': BASE+'availability', 'retain': True, 'qos': 1,
    'icon': 'mdi:monitor-off',
}

def connected(client, userdata, flags, reason, properties):
    client.publish('homeassistant/switch/legion_kitchen_blackout/config', json.dumps(CONFIG), qos=1, retain=True)
    client.subscribe(BASE+'set', qos=1)
    print('SYNC')

def command(client, userdata, message):
    if message.payload in (b'ON', b'OFF'):
        print(message.payload.decode())

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='legion-kitchen-quick', transport='unix')
client.on_connect = connected
client.on_message = command
client.will_set(BASE+'availability', 'offline', qos=1, retain=True)
client.reconnect_delay_set(1, 10)
client.connect_async(os.environ['XDG_RUNTIME_DIR']+'/kitchen-mqtt.sock', keepalive=15)
client.loop_start()
for line in sys.stdin:
    state = line.strip()
    if state in ('ON', 'OFF') and client.is_connected():
        client.publish(BASE+'state', state, qos=1, retain=True)
        client.publish(BASE+'availability', 'online', qos=1, retain=True)
