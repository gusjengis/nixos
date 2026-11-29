#!/usr/bin/env python3
"""Build with an explicit Android SDK. No phone changes or installations."""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
import urllib.request
import zipfile

parser = argparse.ArgumentParser()
parser.add_argument("sdk", type=Path)
parser.add_argument("--output", type=Path, default=Path("/tmp/opencode/phone-focus-build"))
args = parser.parse_args()
root = Path(__file__).resolve().parent
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
assets = out / "assets"
assets.mkdir(exist_ok=True)
sources = {
    "adult.txt": "https://raw.githubusercontent.com/blocklistproject/Lists/master/alt-version/porn-nl.txt",
}
for name, url in sources.items():
    target = assets / name
    if not target.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        if len(data) < 10000:
            raise RuntimeError("Incomplete policy data")
        target.write_bytes(data)

sdk = args.sdk / "libexec/android-sdk"
tools = sdk / "build-tools/35.0.0"
android = sdk / "platforms/android-35/android.jar"
classes = out / "classes"
classes.mkdir(exist_ok=True)
tests = out / "tests"
tests.mkdir(exist_ok=True)
subprocess.run(["javac", "-d", str(tests), str(root / "src/local/focus/links/Policy.java"), str(root / "src/local/focus/links/DocumentErrors.java"), str(root / "tests/PolicyTest.java"), str(root / "tests/DocumentErrorsTest.java")], check=True)
for test in ["PolicyTest", "DocumentErrorsTest"]:
    subprocess.run(["java", "-cp", str(tests), test], check=True)
subprocess.run([str(tools / "aapt"), "package", "-f", "-M", str(root / "AndroidManifest.xml"), "-S", str(root / "res"), "-A", str(assets), "-I", str(android), "-F", str(out / "unsigned.apk")], check=True)
java = sorted(str(p) for p in (root / "src").rglob("*.java"))
subprocess.run(["javac", "--release", "8", "-classpath", str(android), "-d", str(classes), *java], check=True)
subprocess.run([str(tools / "d8"), "--lib", str(android), "--min-api", "28", "--output", str(out), *sorted(str(p) for p in classes.rglob("*.class"))], check=True)
with zipfile.ZipFile(out / "unsigned.apk", "a") as apk:
    apk.write(out / "classes.dex", "classes.dex")
subprocess.run([str(tools / "zipalign"), "-f", "4", str(out / "unsigned.apk"), str(out / "aligned.apk")], check=True)
private = Path.home() / ".local/share/phone-focus"
private.mkdir(parents=True, exist_ok=True, mode=0o700)
key = private / "release.jks"
password = private / "signing-password"
if not key.exists():
    password.write_text(secrets.token_urlsafe(40))
    password.chmod(0o600)
    subprocess.run(["keytool", "-genkeypair", "-keystore", str(key), "-storepass:file", str(password), "-alias", "release", "-keyalg", "RSA", "-keysize", "3072", "-validity", "10000", "-dname", "CN=Task Links"], check=True)
    key.chmod(0o600)
subprocess.run([str(tools / "apksigner"), "sign", "--ks", str(key), "--ks-pass", "file:" + str(password), "--out", str(out / "task-links.apk"), str(out / "aligned.apk")], check=True)
subprocess.run([str(tools / "apksigner"), "verify", str(out / "task-links.apk")], check=True)
print("Build and signature verification passed")
