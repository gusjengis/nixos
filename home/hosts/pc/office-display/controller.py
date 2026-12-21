"""Arbitrate one office OLED; hypridle alone decides when input is idle.

No TV credentials here. HA supplies presence/night context and owns TV power.
The black overlay and physical-input latch remain local if HA goes offline.
"""
import json
import os
from pathlib import Path
import queue
import selectors
import socket
import subprocess
import sys
import time
from dataclasses import dataclass

BASE = "pc/office/display/"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000"))
SOCKET = RUNTIME / "office-display.sock"
LATCH = RUNTIME / "office-display-idle.json"


@dataclass
class Policy:
    latched: bool = False
    presence: str = "unknown"
    night: bool = False
    input_override: bool = False
    context_received: bool = False

    def event(self, event, value=None):
        if event == "idle":
            self.latched = True
            self.input_override = False
        elif event == "input":
            self.latched = False
            self.input_override = True
        elif event == "context":
            presence = value["presence"]
            if presence not in ("on", "off", "unknown", "unavailable"):
                raise ValueError("invalid presence")
            if type(value["night"]) is not bool:
                raise ValueError("invalid night")
            # Duplicate context updates (time/source/reconnection) are not exits.
            if presence == "off" and self.presence != "off":
                self.input_override = False
            self.presence = presence
            self.night = value["night"]
            self.context_received = True
        else:
            raise ValueError("unknown event")

    def state(self):
        blank = self.latched or not (self.presence == "on" or self.input_override)
        return {
            "blank": blank,
            "latched": self.latched,
            "presence": self.presence,
            "night": self.night,
            "power": "off" if self.night and blank else "on",
        }


def cursor(blank):
    subprocess.run(
        ["hyprctl", "eval", "hl.config({cursor={invisible=" + str(blank).lower() + "}})"],
        check=True, timeout=5, stdout=subprocess.DEVNULL,
    )


def send(event):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.sendto(event.encode(), str(SOCKET))


def bridge():
    from paho.mqtt import client as mqtt

    policy = Policy()
    try:
        policy.latched = json.loads(LATCH.read_text())["latched"] is True
    except (FileNotFoundError, ValueError, KeyError):
        pass
    events = queue.Queue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id="pc-office-display", transport="unix")
    client.will_set(BASE + "availability", "offline", qos=1, retain=True)
    client.reconnect_delay_set(1, 10)

    def connected(client, userdata, flags, reason, properties):
        if reason.is_failure:
            return
        config = {
            "name": "Office display control", "unique_id": "pc_office_display_control",
            "state_topic": BASE + "state", "value_template": "{{ value_json.power }}",
            "json_attributes_topic": BASE + "state",
            "availability_topic": BASE + "availability", "icon": "mdi:monitor",
        }
        client.publish("homeassistant/sensor/pc_office_display_control/config",
                       json.dumps(config), qos=1, retain=True)
        client.subscribe(BASE + "context", qos=1)
        client.subscribe("homeassistant/status", qos=1)
        events.put(("connected", None))

    def message(client, userdata, message):
        if message.topic == "homeassistant/status":
            if message.payload == b"online":
                events.put(("connected", None))
            return
        try:
            context = json.loads(message.payload)
            events.put(("context", context))
        except (ValueError, UnicodeDecodeError):
            pass

    def disconnected(client, userdata, flags, reason, properties):
        events.put(("disconnected", None))

    client.on_connect = connected
    client.on_message = message
    client.on_disconnect = disconnected
    client.connect_async(str(RUNTIME / "office-mqtt.sock"), keepalive=15)
    client.loop_start()
    SOCKET.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server.bind(str(SOCKET))
    os.chmod(SOCKET, 0o600)
    selector = selectors.DefaultSelector()
    selector.register(server, selectors.EVENT_READ, "input")
    selector.register(sys.stdin, selectors.EVENT_READ, "ack")
    previous = None
    revision = 0
    acknowledged = False
    connected_to_ha = False
    last_cursor = 0
    emitted_at = time.monotonic()

    try:
        while True:
            for key, _ in selector.select(timeout=0.2):
                if key.data == "input":
                    events.put((server.recv(64).decode(), None))
                else:
                    line = sys.stdin.readline()
                    if not line:
                        return
                    try:
                        ack = json.loads(line)
                        if ack.get("ack") == revision and ack.get("blank") == policy.state()["blank"]:
                            acknowledged = ack.get("available") is True
                            events.put(("publish", None))
                    except ValueError:
                        pass
            force = False
            while not events.empty():
                event, value = events.get()
                if event == "connected":
                    connected_to_ha = True
                    # QML must re-ack after reconnect, not trust retained readiness.
                    previous = None
                elif event == "disconnected":
                    connected_to_ha = False
                elif event == "publish":
                    force = True
                else:
                    try:
                        policy.event(event, value)
                    except (ValueError, KeyError, TypeError):
                        continue
                    LATCH.write_text(json.dumps({"latched": policy.latched}))
            state = policy.state()
            if state != previous:
                cursor(state["blank"])
                last_cursor = time.monotonic()
                revision += 1
                acknowledged = False
                emitted_at = time.monotonic()
                print(json.dumps({"blank": state["blank"], "revision": revision}), flush=True)
                previous = state
                force = True
            # Reloading Hyprland restores cursor config; enforce while black.
            if state["blank"] and time.monotonic() - last_cursor >= 2:
                cursor(True)
                last_cursor = time.monotonic()
            if not acknowledged and time.monotonic() - emitted_at > 5:
                # A missing output/QML acknowledgment must not leave stale "on".
                client.publish(BASE + "availability", "offline", qos=1, retain=True)
            if force and connected_to_ha:
                client.publish(BASE + "state", json.dumps({**state, "ready": acknowledged}),
                               qos=1, retain=True)
                if acknowledged and policy.context_received:
                    client.publish(BASE + "availability", "online", qos=1, retain=True)
    finally:
        client.publish(BASE + "availability", "offline", qos=1, retain=True).wait_for_publish(timeout=2)
        client.disconnect()
        client.loop_stop()
        server.close()
        SOCKET.unlink(missing_ok=True)
        cursor(False)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("bridge", "idle", "input"):
        raise SystemExit("usage: office-display bridge|idle|input")
    if sys.argv[1] == "bridge":
        bridge()
    else:
        send(sys.argv[1])
