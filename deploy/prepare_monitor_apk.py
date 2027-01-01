"""CHG0182: deterministic APK version/asset checks; no signing keys or network."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import zipfile

PACKAGE = "com.algobani.monitor"
VERSION_NAME = "2026.12.11.192"
VERSION_CODE = 2026121103
ASSETS = ("index.html", "trade-report.js", "light.css", "light.js", "vendor/xlsx.full.min.js")


def prepare(android: Path) -> None:
    gradle = android / "app/build.gradle"
    original = gradle.read_text(encoding="utf-8")
    if not 0 < VERSION_CODE < 2**31:
        raise ValueError("versionCode must fit a positive signed 32-bit integer")
    if len(re.findall(r'\bapplicationId\s+[\'"]' + re.escape(PACKAGE) + r'[\'"]', original)) != 1:
        raise ValueError("Expected unchanged com.algobani.monitor applicationId")
    updated, codes = re.subn(r'(?m)^(\s*)versionCode\s+\d+[ \t]*$',
                             lambda m: m[1] + f"versionCode {VERSION_CODE}", original)
    updated, names = re.subn(r'(?m)^(\s*)versionName\s+[\'"][^\'"\r\n]*[\'"][ \t]*$',
                             lambda m: m[1] + f'versionName "{VERSION_NAME}"', updated)
    if codes != 1 or names != 1:
        raise ValueError("Expected exactly one generated versionCode and versionName")
    # Only version lines change; package, signing config, and keystores are untouched.
    gradle.write_text(updated, encoding="utf-8")
    print(f"APK_PACKAGE={PACKAGE} VERSION_NAME={VERSION_NAME} VERSION_CODE={VERSION_CODE}")


def check_apk(apk: Path, web: Path) -> None:
    with zipfile.ZipFile(apk) as archive:
        for name in ASSETS:
            expected = (web / name).read_bytes()
            if not expected or archive.read("assets/public/" + name) != expected:
                raise ValueError(f"Missing, empty or different packaged asset: {name}")
        dex = [archive.read(n) for n in archive.namelist()
               if re.fullmatch(r"classes\d*\.dex", n)]
        for cls in ("MainActivity", "ReportSaver"):
            descriptor = f"Lcom/algobani/monitor/{cls};".encode("ascii")
            if not any(descriptor in data for data in dex):
                raise ValueError(f"Missing packaged native class: {cls}")
    print("APK_ASSETS_AND_NATIVE_CLASSES=PASS")
    print("APK_SHA256=" + hashlib.sha256(apk.read_bytes()).hexdigest())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("android", type=Path)
    check_parser = sub.add_parser("check-apk")
    check_parser.add_argument("apk", type=Path)
    check_parser.add_argument("--web-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.android)
    else:
        check_apk(args.apk, args.web_dir)


if __name__ == "__main__":
    main()
