"""Focused device acceptance; displays only public test pages and aggregate results."""
import re
import subprocess
import xml.etree.ElementTree as ET


def shell(*args):
    return subprocess.check_output(["adb", "shell", *args], text=True)


def ui():
    shell("uiautomator", "dump", "/data/local/tmp/focus-ui.xml")
    return ET.fromstring(shell("cat", "/data/local/tmp/focus-ui.xml"))


def own_text(root):
    return "\n".join(
        n.get("text", "") + " " + n.get("content-desc", "")
        for n in root.iter("node") if n.get("package") == "local.focus.links"
    )


def wait_for(fragment):
    for _ in range(8):
        root = ui()
        if fragment in own_text(root):
            return root
    raise AssertionError("Expected viewer state did not appear")


def open_url(url):
    shell("am", "start", "-W", "-a", "android.intent.action.VIEW", "-c", "android.intent.category.BROWSABLE", "-d", url)


def top_level_webviews(node, inside=False):
    hit = node.get("class") == "android.webkit.WebView"
    return int(hit and not inside) + sum(top_level_webviews(child, inside or hit) for child in node)


assert shell("cmd", "role", "get-role-holders", "android.app.role.BROWSER").strip() == "local.focus.links"
assert "package:com.android.chrome" in shell("pm", "list", "packages", "-d", "com.android.chrome")
assert "com.google.android.webview" in shell("dumpsys", "webviewupdate")
print("PASS: restricted link handling active; Chrome unavailable; independent web engine present")

open_url("https://example.com/")
root = wait_for("Learn more")
assert not [n for n in root.iter("node") if n.get("class") == "android.widget.EditText"]
assert top_level_webviews(root) == 1
print("PASS: ordinary link renders without address/search field or multiple page views")

for node in root.iter("node"):
    if node.get("content-desc") == "Learn more":
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
        shell("input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
        break
else:
    raise AssertionError("Public onward-link fixture missing")
wait_for("iana.org")
print("PASS: onward navigation to another site allowed; no task boundary")

for label, url in [
    ("YouTube", "https://www.youtube.com/"),
    ("YouTube mobile", "https://m.youtube.com/"),
    ("YouTube short links", "https://youtu.be/example"),
    ("Facebook", "https://www.facebook.com/"),
    ("Instagram", "https://www.instagram.com/"),
    ("TikTok", "https://www.tiktok.com/"),
    ("Reddit", "https://www.reddit.com/"),
    ("X", "https://x.com/"),
    ("LinkedIn", "https://www.linkedin.com/"),
    ("Adult category", "https://www.pornhub.com/"),
]:
    open_url(url)
    wait_for("This destination is blocked.")
    print("PASS: " + label + " external link blocked")

launch = subprocess.run(
    ["adb", "shell", "am", "start", "-W", "-n", "com.android.chrome/com.google.android.apps.chrome.Main", "-a", "android.intent.action.VIEW", "-d", "https://example.com/"],
    capture_output=True, text=True,
)
assert "Error type 3" in launch.stdout + launch.stderr or "does not exist" in launch.stdout + launch.stderr
print("PASS: Chrome cannot be launched directly")

for package in ["com.whatsapp", "com.discord", "com.openai.chatgpt", "com.onepassword.android", "com.twofasapp", "com.ifs.banking.fiid7416"]:
    assert "package:" + package in shell("pm", "list", "packages", "-e", package)
print("PASS: messaging, ChatGPT, password manager, authenticator, and banking apps remain enabled")

open_url("https://example.com/")
wait_for("Learn more")
print("PASS: viewer still works after blocked-link and Chrome-launch checks")
