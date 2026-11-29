"""Regression for a bad embedded certificate destroying a valid article."""
import subprocess
import time
import xml.etree.ElementTree as ET

ARTICLE = "https://www.manilatimes.net/2026/11/15/news/albanese-tries-jollibee-branches-to-open-in-australia-soon/2470237/amp"


def shell(*args):
    return subprocess.check_output(["adb", "shell", *args], text=True)


def open_url(url):
    shell("am", "start", "-W", "-a", "android.intent.action.VIEW", "-c", "android.intent.category.BROWSABLE", "-d", url)


def snapshot():
    result = subprocess.run(
        ["adb", "shell", "uiautomator", "dump", "--compressed", "/data/local/tmp/focus-tls-ui.xml"],
        capture_output=True, text=True,
    )
    if result.returncode or "ERROR" in result.stdout + result.stderr:
        return None, ""
    root = ET.fromstring(shell("cat", "/data/local/tmp/focus-tls-ui.xml"))
    own = [n for n in root.iter("node") if n.get("package") == "local.focus.links"]
    text = " ".join(n.get("text", "") + " " + n.get("content-desc", "") for n in own)
    return root, text


open_url("https://expired.badssl.com/")
first_blank = None
for _ in range(8):
    root, text = snapshot()
    if "Secure connection unavailable." in text or "Page unavailable." in text:
        print("PASS: invalid certificate on main document still rejected")
        break
    if root is not None and "expired.badssl.com" in text and "Checking link" not in text:
        views = [n for n in root.iter("node") if n.get("class") == "android.webkit.WebView"]
        assert views, "Unsafe-page check lost its rendering surface"
        body = " ".join(n.get("text", "") + n.get("content-desc", "") for view in views for n in view.iter("node")).strip()
        assert not body, "Invalid-certificate fixture rendered content"
        if first_blank is None:
            first_blank = time.monotonic()
        if time.monotonic() - first_blank >= 6:
            print("PASS: invalid-certificate fixture content stays unavailable")
            break
else:
    raise AssertionError("Main-document TLS rejection not observed")

open_url(ARTICLE)
first_content = None
observations = 0
for _ in range(14):
    root, text = snapshot()
    assert "Secure connection unavailable." not in text, "Embedded certificate error replaced article"
    assert "Page unavailable." not in text, "Article load failed"
    if "albanese" in text.lower() and "jollibee" in text.lower():
        assert any(n.get("class") == "android.webkit.WebView" for n in root.iter("node"))
        observations += 1
        if first_content is None:
            first_content = time.monotonic()
        if observations >= 3 and time.monotonic() - first_content >= 12:
            print("PASS: exact AMP article remains visible across delayed embedded loads")
            break
else:
    raise AssertionError("Exact article did not remain verifiably visible")

for label, url in [("YouTube", "https://www.youtube.com/"), ("adult category", "https://www.pornhub.com/")]:
    open_url(url)
    for _ in range(5):
        _, text = snapshot()
        if "This destination is blocked." in text:
            print("PASS: " + label + " remains blocked")
            break
    else:
        raise AssertionError("Content restriction regression")

assert "package:com.android.chrome" in shell("pm", "list", "packages", "-d", "com.android.chrome")
print("PASS: Chrome remains unavailable")
open_url(ARTICLE)
