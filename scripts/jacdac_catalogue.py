"""Pin the part of the Jacdac catalogue that the drivers of lib/jacdac use.

The catalogue is published by https://github.com/microsoft/jacdac in dist/:
services.json (the services, with their registers, commands and events) and
devices.json (the modules, with their product identifiers and services). This
script keeps the services that a driver or scripts/jacdac_modules.json names, the
control service, and the devices whose product identifier is in that table, and
writes them to
tests/golden/jacdac_catalogue.json, which tests/test_jacdac_catalogue_mock.py
reads. The excerpt is never edited by hand.

    python scripts/jacdac_catalogue.py --commit <sha of microsoft/jacdac>

downloads the two files at that commit. With --services and --devices, it reads
local copies of them instead (the commit is still recorded).
"""

import argparse
import hashlib
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "lib" / "jacdac"
EXCERPT = ROOT / "tests" / "golden" / "jacdac_catalogue.json"
REPOSITORY = "https://github.com/microsoft/jacdac"
TABLE = ROOT / "scripts" / "jacdac_modules.json"
RAW = "https://raw.githubusercontent.com/microsoft/jacdac/{commit}/dist/{name}"
CONTROL = 0

_CLASS = re.compile(r"^\s+CLASS = (0x[0-9A-Fa-f]+)", re.MULTILINE)
_PACKET_KEYS = ("kind", "name", "identifier", "packFormat", "derived")
_FIELD_KEYS = ("name", "type", "unit", "shift", "storage")


def service_classes(lib=LIB):
    """The service classes the drivers name, and the control service."""
    classes = {CONTROL}
    for source in sorted(lib.glob("jacdac*.py")):
        classes.update(int(value, 16) for value in _CLASS.findall(source.read_text()))
    return classes


def product_identifiers(table=TABLE):
    """The products that jacdac_modules.json names."""
    return {int(product) for product in json.loads(table.read_text())["products"]}


def service_names(table=TABLE):
    """The services whose reading jacdac_modules.json asks to generate."""
    return {reading["service"] for reading in json.loads(table.read_text())["readings"]}


def _kept(mapping, keys):
    return {key: mapping[key] for key in keys if key in mapping}


def excerpt(services, devices, classes, products, source, names=()):
    """The pinned file, as a dict: only what the test compares."""
    kept_services = []
    for service in services:
        if service["classIdentifier"] not in classes and service["shortId"] not in names:
            continue
        packets = [
            {**_kept(p, _PACKET_KEYS), "fields": [_kept(f, _FIELD_KEYS) for f in p["fields"]]}
            for p in service["packets"]
        ]
        kept = _kept(service, ("name", "shortId", "classIdentifier", "status", "extends", "enums"))
        kept_services.append({**kept, "packets": packets})
    kept_devices = [
        _kept(device, ("id", "name", "company", "productIdentifiers", "services"))
        for device in devices
        if products.intersection(device.get("productIdentifiers", ()))
    ]
    return {
        "source": source,
        "services": sorted(kept_services, key=lambda s: s["classIdentifier"]),
        "devices": sorted(kept_devices, key=lambda d: d["id"]),
    }


def download(commit):
    """The bytes of services.json and devices.json at this commit."""
    files = []
    for name in ("services.json", "devices.json"):
        with urllib.request.urlopen(RAW.format(commit=commit, name=name)) as reply:
            files.append(reply.read())
    return files


def pin(commit, services, devices, output=EXCERPT):
    """Write the excerpt of the two files (bytes)."""
    source = {
        "repository": REPOSITORY,
        "commit": commit,
        "license": "CC-BY-4.0",
        "sha256": {
            "dist/services.json": hashlib.sha256(services).hexdigest(),
            "dist/devices.json": hashlib.sha256(devices).hexdigest(),
        },
    }
    pinned = excerpt(
        json.loads(services),
        json.loads(devices),
        service_classes(),
        product_identifiers(),
        source,
        service_names(),
    )
    output.write_text(json.dumps(pinned, indent=1, ensure_ascii=False) + "\n")
    print(
        "{}: {} services, {} devices".format(
            output, len(pinned["services"]), len(pinned["devices"])
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--commit", required=True, help="commit of microsoft/jacdac to pin")
    parser.add_argument("--services", help="local copy of dist/services.json")
    parser.add_argument("--devices", help="local copy of dist/devices.json")
    parser.add_argument("--output", default=EXCERPT, type=Path)
    args = parser.parse_args()
    if bool(args.services) != bool(args.devices):
        parser.error("--services and --devices go together")
    if args.services:
        files = [Path(args.services).read_bytes(), Path(args.devices).read_bytes()]
    else:
        files = download(args.commit)
    pin(args.commit, *files, output=args.output)


if __name__ == "__main__":
    main()
