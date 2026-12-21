"""Opt-in live test. Briefly blanks HDMI-A-1; always restores input/context.

Run with controller's Python (paho-mqtt) and grim, magick, wlrctl on PATH.
Captures only the black test frames; never reads or prints desktop content.
"""
import json
import os
from pathlib import Path
import queue
import select
import subprocess
import sys
import tempfile
import time

from paho.mqtt import client as mqtt

BASE = "pc/office/display/"
states = queue.Queue()
contexts = queue.Queue()
latest = {}
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, transport="unix")


def connected(client, userdata, flags, reason, properties):
    client.subscribe([(BASE + "state", 1), (BASE + "context", 1)])


def received(client, userdata, message):
    global latest
    target = contexts if message.topic.endswith("context") else states
    value = json.loads(message.payload)
    if target is states:
        latest = value
    target.put(value)


def wait_state(blank, latched, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = states.get(timeout=max(0.01, deadline - time.monotonic()))
        if state["ready"] and state["blank"] == blank and state["latched"] == latched:
            return state
    raise AssertionError("expected controller state did not arrive")


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def context(value):
    client.publish(BASE + "context", json.dumps(value), qos=1, retain=True).wait_for_publish(3)


def assert_black(directory, name):
    path = str(directory / (name + ".png"))
    run("grim", "-c", "-o", "HDMI-A-1", path)
    maximum = float(run("magick", path, "-alpha", "off", "-format", "%[fx:maxima]", "info:"))
    assert maximum == 0, (name, maximum, latest)
    print("PASS all RGB pixels black, cursor included:", name)


client.on_connect = connected
client.on_message = received
client.connect(os.environ["XDG_RUNTIME_DIR"] + "/office-mqtt.sock")
client.loop_start()
original = contexts.get(timeout=10)
assert original["night"] is False, "Run daytime: test must not power-cycle TV."
try:
    # Isolate pixel/notification assertions from real mouse movement during test.
    # Restart below before exercising the actual input-resume path.
    run("systemctl", "--user", "stop", "office-hypridle.service")
    run("office-display", "idle")
    wait_state(True, True)
    cursor = json.loads(run("hyprctl", "-j", "getoption", "cursor:invisible"))
    assert cursor["bool"] is True
    with tempfile.TemporaryDirectory(prefix="office-blackout-", dir="/tmp/opencode") as tmp:
        assert_black(Path(tmp), "idle")
        run("notify-send", "-t", "2000", "OLED blackout verification")
        # Allow notification surface to map before capture.
        time.sleep(0.5)
        assert_black(Path(tmp), "notification")
    for _ in range(3):
        for presence in ("off", "on"):
            context({"presence": presence, "night": False})
            wait_state(True, True)
    print("PASS repeated presence cannot clear idle latch")
    while not states.empty():
        states.get_nowait()
    run("systemctl", "--user", "restart", "office-display.service")
    wait_state(True, True)
    print("PASS service restart preserves idle latch")
    run("systemctl", "--user", "start", "office-hypridle.service")
    time.sleep(1.5)
    # This generates actual Wayland seat input, not a direct controller command.
    run("wlrctl", "pointer", "move", "1", "0")
    wait_state(False, False)
    cursor = json.loads(run("hyprctl", "-j", "getoption", "cursor:invisible"))
    assert cursor["bool"] is False
    print("PASS input-only hypridle listener unblanks and restores cursor")
    run("hyprctl", "dispatch", "hl.dsp.force_idle(181)")
    wait_state(True, True)
    print("PASS real 180-second hypridle rule fires on compositor idle notification")
    inhibitor = subprocess.Popen([
        "systemd-inhibit", "--what=idle", "--mode=block", "--who=office-display-test",
        "--why=OLED-test", sys.executable, "-u", "-c",
        "print('ready', flush=True); input()"
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert select.select([inhibitor.stdout], [], [], 5)[0], "inhibitor startup timeout"
        assert inhibitor.stdout.readline().strip() == "ready", "inhibitor unavailable"
        time.sleep(0.3)
        assert latest["latched"] and latest["blank"], latest
        print("PASS starting an inhibitor cannot wake already-idle display")
        run("wlrctl", "pointer", "move", "1", "0")
        wait_state(False, False)
        run("hyprctl", "dispatch", "hl.dsp.force_idle(181)")
        time.sleep(0.4)
        assert not latest["blank"], latest
        print("PASS normal idle inhibition prevents blanking")
    finally:
        inhibitor.communicate("\n", timeout=5)
    time.sleep(0.3)
    run("hyprctl", "dispatch", "hl.dsp.force_idle(181)")
    wait_state(True, True)
    run("wlrctl", "pointer", "move", "1", "0")
    wait_state(False, False)
    print("PASS timeout re-arms after inhibitor release; input restores display")
finally:
    context(original)
    run("office-display", "input")
    run("systemctl", "--user", "start", "office-hypridle.service")
    client.disconnect()
    client.loop_stop()
