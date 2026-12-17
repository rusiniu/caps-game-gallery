#!/usr/bin/env python3
"""
build_from_firestore.py — собирает data/collections.js из дампа Firestore
(capsCollections.json). Полная перезапись, без мержа.

Запуск:
    python3 build_from_firestore.py --dry-run
    python3 build_from_firestore.py
    python3 build_from_firestore.py --input capsCollections.json --output data/collections.js
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = ROOT / "capsCollections.json"
DEFAULT_OUTPUT = ROOT / "data" / "collections.js"

TYPE_MAP = {
    "COMMON": "common",
    "COMMUNITIES": "community",
    "COMMUNITY": "community",
    "EVENT": "event",
    "SPECIAL": "special",
    "PREMIUM": "premium",
}


def _int(v):
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _unwrap(fields, key):
    raw = fields.get(key)
    if not isinstance(raw, dict):
        return None
    if "integerValue" in raw:
        return _int(raw["integerValue"])
    if "doubleValue" in raw:
        try:
            return float(raw["doubleValue"])
        except (TypeError, ValueError):
            return None
    if "stringValue" in raw:
        return raw["stringValue"]
    if "booleanValue" in raw:
        return bool(raw["booleanValue"])
    if "timestampValue" in raw:
        return raw["timestampValue"]
    return None


def load_firestore_dump(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    values = (
        data.get("fields", {})
            .get("collections", {})
            .get("arrayValue", {})
            .get("values", [])
    )
    result = []
    for item in values:
        fields = item.get("mapValue", {}).get("fields", {})
        cid = _unwrap(fields, "id")
        if not cid:
            continue
        raw_type = (_unwrap(fields, "type") or "").upper()
        result.append({
            "id": cid,
            "title": _unwrap(fields, "title") or cid,
            "type": TYPE_MAP.get(raw_type, "common"),
            "size": _int(_unwrap(fields, "size")),
            "supply": _int(_unwrap(fields, "supply")),
            "releasedAt": _unwrap(fields, "releasedAt"),
            "source": "firestore",
        })
    return result


def write_snapshot(collections, out_path, dry_run=False):
    collections.sort(key=lambda c: c["id"])
    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(collections),
        "collections": collections,
    }
    body = "window.CAPS_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n"

    if dry_run:
        print(f"[dry-run] {out_path}: {len(collections)} коллекций, {len(body)} байт")
        return

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(body, encoding="utf-8")
    print(f"[write] {out_path} ({len(body)} байт, {len(collections)} коллекций)")


def main():
    ap = argparse.ArgumentParser(description="Сборка collections.js из дампа Firestore")
    ap.add_argument("--input", default=str(DEFAULT_INPUT))
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    inp = Path(args.input)
    if not inp.exists():
        print(f"[error] нет файла: {inp}", file=sys.stderr)
        sys.exit(1)

    collections = load_firestore_dump(inp)
    if not collections:
        print("[error] в дампе не найдено ни одной коллекции", file=sys.stderr)
        sys.exit(1)

    write_snapshot(collections, Path(args.output), dry_run=args.dry_run)


if __name__ == "__main__":
    main()