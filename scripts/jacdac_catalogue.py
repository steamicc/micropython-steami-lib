"""Pin the part of the Jacdac catalogue that the drivers of lib/jacdac use.

The catalogue is published by https://github.com/microsoft/jacdac in dist/:
services.json (the services, with their registers, commands and events) and
devices.json (the modules, with their product identifiers and services). This
script keeps the services whose class a driver names, the control service, and
the devices whose product identifier jacdac_devices.py names, and writes them to
tests/golden/jacdac_catalogue.json, which tests/test_jacdac_catalogue_mock.py
reads. The excerpt is never edited by hand.

    python scripts/jacdac_catalogue.py --commit <sha of microsoft/jacdac>

downloads the two files at that commit. With --services and --devices, it reads
local copies of them instead (the commit is still recorded).
"""

import argparse
import ast
import hashlib
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "lib" / "jacdac"
EXCERPT = ROOT / "tests" / "golden" / "jacdac_catalogue.json"
REPOSITORY = "https://github.com/microsoft/jacdac"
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


def product_identifiers(lib=LIB):
    """The keys of _NAMES in jacdac_devices.py."""
    tree = ast.parse((lib / "jacdac_devices.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "_NAMES":
            return set(ast.literal_eval(node.value))
    raise ValueError("no _NAMES in jacdac_devices.py")


def _kept(mapping, keys):
    return {key: mapping[key] for key in keys if key in mapping}


def excerpt(services, devices, classes, products, source):
    """The pinned file, as a dict: only what the test compares."""
    kept_services = []
    for service in services:
        if service["classIdentifier"] not in classes:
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


def _read(path, commit, name):
    if path is not None:
        return Path(path).read_bytes()
    with urllib.request.urlopen(RAW.format(commit=commit, name=name)) as reply:
        return reply.read()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--commit", required=True, help="commit of microsoft/jacdac to pin")
    parser.add_argument("--services", help="local copy of dist/services.json")
    parser.add_argument("--devices", help="local copy of dist/devices.json")
    parser.add_argument("--output", default=EXCERPT, type=Path)
    args = parser.parse_args()
    services = _read(args.services, args.commit, "services.json")
    devices = _read(args.devices, args.commit, "devices.json")
    source = {
        "repository": REPOSITORY,
        "commit": args.commit,
        "license": "CC-BY-4.0",
        "sha256": {
            "dist/services.json": hashlib.sha256(services).hexdigest(),
            "dist/devices.json": hashlib.sha256(devices).hexdigest(),
        },
    }
    pinned = excerpt(
        json.loads(services), json.loads(devices), service_classes(), product_identifiers(), source
    )
    args.output.write_text(json.dumps(pinned, indent=1, ensure_ascii=False) + "\n")
    print(
        "{}: {} services, {} devices".format(
            args.output, len(pinned["services"]), len(pinned["devices"])
        )
    )


if __name__ == "__main__":
    main()
