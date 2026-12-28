#!/usr/bin/env python3
#
# Copyright (C) 2026 Project Scalar
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

"""Publish an official Scalar build, or check the data that the Updater reads."""

import argparse
import base64
import datetime
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = "prjkt-scalar/ota"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
MAX_SIZE = 2 * 1024**3  # GitHub limit for a release file
TESTKEY_SHA256 = "a40da80a59d170caa950cf15c18c454d47a39b26989d8b640ecd745ba71bf5dc"
LINKS = {"github": "https://github.com/", "telegram": "https://t.me/"}
TABLE = re.compile(r"(?<=<!-- devices -->\n).*?(?=<!-- /devices -->)", re.S)
ZIP_NAME = re.compile(r"Scalar-(\w+)-(\d{8}(?:_\d{6})?)-OFFICIAL-(\w+)\.zip")


def read_package(path):
    match = ZIP_NAME.fullmatch(path.name)
    if not match:
        sys.exit(f"{path.name} is not named like an official build")
    codename, _, device = match.groups()
    if not (ROOT / "devices" / f"{device}.json").is_file():
        sys.exit(f"{device} is not in devices/")
    size = path.stat().st_size
    if size >= MAX_SIZE:
        sys.exit("GitHub does not accept files of 2 GiB or more")

    with zipfile.ZipFile(path) as package:
        lines = package.read("META-INF/com/android/metadata").decode().splitlines()
        cert = package.read("META-INF/com/android/otacert").decode()
    metadata = dict(line.split("=", 1) for line in lines if "=" in line)
    info = json.loads((ROOT / "devices" / f"{device}.json").read_text())
    if info.get("device", device) not in re.split("[|:,]", metadata["pre-device"]):
        sys.exit(f"{path.name} is built for {metadata['pre-device']}")
    der = base64.b64decode("".join(re.findall(r"^[A-Za-z0-9+/=]+$", cert, re.M)))
    if hashlib.sha256(der).hexdigest() == TESTKEY_SHA256:
        sys.exit("The build is signed with the public test key, sign it with your own")

    digest = hashlib.sha256()
    with path.open("rb") as package:
        while chunk := package.read(1024 * 1024):
            digest.update(chunk)
    tag = f"{device}_{codename.upper()}"
    file = {
        "filename": path.name,
        "os_patch_level": metadata["post-security-patch-level"],
        "os_sdk_level": int(metadata["post-sdk-level"]),
        "sha256": digest.hexdigest(),
        "size": size,
        "url": f"{DOWNLOADS}{tag}/{path.name}",
    }
    if "ota-property-files" in metadata:
        file["ota_property_files"] = metadata["ota-property-files"].strip()
    build = {
        "datetime": int(metadata["post-timestamp"]),
        "files": [file],
        "type": "official",
        "version": codename,
    }
    return device, tag, build


def build_date(build):
    return datetime.datetime.fromtimestamp(build["datetime"], datetime.timezone.utc).date()


def update_table():
    rows = ["| Device | Codename | Maintainer | Last build |", "|---|---|---|---|"]
    for path in sorted(ROOT.glob("devices/*.json")):
        info = json.loads(path.read_text())
        builds = json.loads((ROOT / "builds" / path.name).read_text())
        date = "-"
        if builds:
            date = f"[{build_date(builds[0])}](changelogs/{path.stem}.md)"
        maintainer = f"[{info['maintainer']}]({info['github']})"
        rows.append(f"| {info['name']} | {path.stem} | {maintainer} | {date} |")
    readme = ROOT / "README.md"
    table = "\n".join(rows) + "\n"
    readme.write_text(TABLE.sub(lambda _: table, readme.read_text()))


def check():
    errors = []
    devices = {path.stem for path in ROOT.glob("devices/*.json")}
    builds = {path.stem for path in ROOT.glob("builds/*.json")}
    for device in sorted(devices ^ builds):
        errors.append(f"{device}: needs a file in both devices/ and builds/")
    for device in sorted(devices):
        info = json.loads((ROOT / "devices" / f"{device}.json").read_text())
        required = ("name", "maintainer", "github")
        errors += [f"{device}: no {key}" for key in required if not info.get(key)]
        for key, prefix in LINKS.items():
            if not info.get(key, prefix).startswith(prefix):
                errors.append(f"{device}: {key} must start with {prefix}")
    for device in sorted(builds):
        if json.loads((ROOT / "builds" / f"{device}.json").read_text()):
            if not (ROOT / "changelogs" / f"{device}.md").is_file():
                errors.append(f"{device}: no changelog")
        for build in json.loads((ROOT / "builds" / f"{device}.json").read_text()):
            file = build["files"][0]
            valid = {
                "datetime": isinstance(build["datetime"], int),
                "type": build["type"] == "official",
                "version": isinstance(build["version"], str),
                "filename": file["filename"].endswith(f"-OFFICIAL-{device}.zip"),
                "os_sdk_level": isinstance(file.get("os_sdk_level"), int),
                "sha256": re.fullmatch(r"[0-9a-f]{64}", file["sha256"]),
                "size": 0 < file["size"] < MAX_SIZE,
                "url": file["url"].startswith(f"{DOWNLOADS}{device}_")
                and file["url"].endswith("/" + file["filename"]),
            }
            errors += [f"{device}: wrong {key}" for key, ok in valid.items() if not ok]
    if errors:
        sys.exit("\n".join(errors))
    print(f"{len(devices)} device(s) checked")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", nargs="?", type=Path, help="official build to publish")
    parser.add_argument("-c", "--changelog", type=Path, help="text file with the changes")
    parser.add_argument("-n", "--no-upload", action="store_true", help="do not create the release")
    args = parser.parse_args()
    if not args.zip:
        check()
        update_table()
        return
    if not args.changelog:
        parser.error("a build needs --changelog")

    device, tag, build = read_package(args.zip)
    if not args.no_upload:
        # Every build of a codename goes to the same release.
        repo = ["--repo", REPO]
        notes = ["--notes", f"Changelog: https://prjkt-scalar.github.io/devices/#{device}"]
        if subprocess.run(["gh", "release", "view", tag, *repo], capture_output=True).returncode:
            subprocess.run(["gh", "release", "create", tag, str(args.zip), "--title", tag, *notes, *repo], check=True)
        else:
            subprocess.run(["gh", "release", "upload", tag, str(args.zip), *repo], check=True)
    output = ROOT / "builds" / f"{device}.json"
    output.write_text(json.dumps([build], indent=2) + "\n")
    changelog = ROOT / "changelogs" / f"{device}.md"
    older = changelog.read_text() if changelog.is_file() else ""
    changes = args.changelog.read_text().strip()
    changelog.write_text(f"{build_date(build)}\n----------\n\n{changes}\n\n{older}".rstrip() + "\n")
    check()
    update_table()
    print(f"Commit the changes to offer {tag} to users")


if __name__ == "__main__":
    main()
