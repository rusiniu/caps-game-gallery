#!/usr/bin/env python3
"""
sync.py — аддитивный мерж коллекций из API CapsTradeBot в data/collections.js.

Правила:
  - записи с source="firestore" не трогаются вообще;
  - записи с source="api" обновляются только по пустым полям;
  - отсутствующие в collections.js записи создаются с source="api",
    size при необходимости добивается через probe;
  - записи, которых нет в API, не удаляются.

Запуск:
    python3 sync.py --dry-run
    python3 sync.py --no-push
    python3 sync.py
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
SNAPSHOT_PATH = ROOT / "data" / "collections.js"
ENV_PATH = ROOT / ".env"

STORAGE_BASE = "https://firebasestorage.googleapis.com/v0/b/capsgame-prod.appspot.com/o/"
SIZE_CANDIDATES = [3, 6, 9, 12, 15, 18, 21, 24, 27, 30]
PROBE_DELAY_MS = 150

TYPE_MAP = {
    "COMMON": "common",
    "COMMUNITIES": "community",
    "COMMUNITY": "community",
    "EVENT": "event",
    "SPECIAL": "special",
    "PREMIUM": "premium",
}


def load_env():
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        print(f"[error] Не задана переменная окружения: {name}", file=sys.stderr)
        sys.exit(1)
    return value


def fetch_collections():
    url = env("CAPSTRADE_URL", "https://capstrade.rashidmingazov.ru/api/public/collection")
    token = env("CAPSTRADE_TOKEN", required=True)
    print(f"[api] GET {url}")
    resp = requests.get(url, headers={
        "Accept": "*/*",
        "Authorization": f"Bearer {token}",
    }, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise ValueError(f"Ожидался список, получено: {type(data).__name__}")

    items = []
    for item in data:
        cid = item.get("collection_id")
        if not cid:
            continue
        raw_type = (item.get("type") or "").upper()
        items.append({
            "id": cid,
            "title": item.get("name") or cid,
            "type": TYPE_MAP.get(raw_type, "common"),
        })
    print(f"[api] Получено коллекций: {len(items)}")
    return items


def probe_size(collection_id):
    last_ok = None
    for n in SIZE_CANDIDATES:
        path = f"collections/{collection_id}/{n}.png"
        url = f"{STORAGE_BASE}{requests.utils.quote(path, safe='')}?alt=media"
        try:
            r = requests.get(url, headers={"Range": "bytes=0-0"}, timeout=15, stream=True)
            r.close()
            if r.status_code in (200, 206):
                last_ok = n
            elif r.status_code == 404:
                return last_ok
            else:
                print(f"    [probe] {collection_id} #{n}: HTTP {r.status_code}, стоп")
                return last_ok
        except requests.RequestException as e:
            print(f"    [probe] {collection_id} #{n}: {e}, стоп")
            return last_ok
        finally:
            time.sleep(PROBE_DELAY_MS / 1000)
    return last_ok


def load_snapshot():
    if not SNAPSHOT_PATH.exists():
        return {"generatedAt": None, "count": 0, "collections": []}
    text = SNAPSHOT_PATH.read_text(encoding="utf-8")
    m = re.search(r"window\.CAPS_DATA\s*=\s*(\{.*\});?\s*$", text, re.DOTALL)
    if not m:
        print("[warn] Не удалось распарсить collections.js, считаю пустым.", file=sys.stderr)
        return {"generatedAt": None, "count": 0, "collections": []}
    return json.loads(m.group(1))


def merge(api_items, snapshot):
    by_id = {c["id"]: c for c in snapshot.get("collections", [])}
    created = updated = skipped_fs = 0
    changed = False

    for item in api_items:
        cid = item["id"]
        existing = by_id.get(cid)

        if existing and existing.get("source") == "firestore":
            skipped_fs += 1
            continue

        if existing is None:
            size = probe_size(cid)
            by_id[cid] = {
                "id": cid,
                "title": item["title"],
                "type": item["type"],
                "size": size,
                "supply": None,
                "releasedAt": None,
                "source": "api",
            }
            created += 1
            changed = True
            print(f"  [create] {cid} ({item['title']}) size={size}")
        else:
            touched = False
            for field in ("title", "type"):
                if not existing.get(field):
                    existing[field] = item[field]
                    touched = True
            if existing.get("size") is None:
                existing["size"] = probe_size(cid)
                touched = True
            if touched:
                updated += 1
                changed = True
                print(f"  [update] {cid}")

    print(f"[merge] создано: {created}, обновлено: {updated}, "
          f"пропущено firestore: {skipped_fs}")

    result = list(by_id.values())
    result.sort(key=lambda c: c["id"])
    return result, changed


def write_snapshot(collections, dry_run=False):
    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(collections),
        "collections": collections,
    }
    body = "window.CAPS_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n"
    if dry_run:
        print(f"[dry-run] collections.js: {len(collections)} коллекций, {len(body)} байт")
        return
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(body, encoding="utf-8")
    print(f"[write] {SNAPSHOT_PATH} ({len(body)} байт)")


def notify_ntfy(title, message, dry_run=False):
    url = os.environ.get("NTFY_URL")
    token = os.environ.get("NTFY_TOKEN")
    if not url:
        return
    if dry_run:
        print(f"[dry-run][ntfy] {title}: {message}")
        return
    headers = {"Title": title, "Tags": "sparkles"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.post(url, data=message.encode("utf-8"), headers=headers, timeout=15)
        r.raise_for_status()
        print(f"[ntfy] отправлено: {title}")
    except requests.RequestException as e:
        print(f"[warn] ntfy не отправлен: {e}", file=sys.stderr)


def git_commit_and_push(dry_run=False, no_push=False):
    if dry_run or no_push:
        print("[git] пропущено (dry-run / no-push)")
        return
    def run(*args, check=True):
        return subprocess.run(args, cwd=ROOT, check=check, capture_output=True, text=True)
    run("git", "add", "data/collections.js")
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
    if diff.returncode == 0:
        print("[git] изменений нет, коммит не нужен")
        return
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run("git", "commit", "-m", f"data: sync {ts}")
    branch = env("GIT_BRANCH", "main")
    remote = env("GIT_REMOTE", "origin")
    run("git", "push", remote, branch)
    print(f"[git] push {remote} {branch} выполнен")


def main():
    ap = argparse.ArgumentParser(description="Caps Gallery sync (API → collections.js)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    load_env()
    try:
        api_items = fetch_collections()
    except Exception as e:
        msg = f"Не удалось получить данные из API: {e}"
        print(f"[error] {msg}", file=sys.stderr)
        notify_ntfy("Caps Gallery: sync failed", msg, dry_run=args.dry_run)
        sys.exit(1)

    if not api_items:
        msg = "API вернул 0 коллекций, снапшот не обновлён"
        print(f"[error] {msg}", file=sys.stderr)
        notify_ntfy("Caps Gallery: empty response", msg, dry_run=args.dry_run)
        sys.exit(1)

    snapshot = load_snapshot()
    new_ids = [i["id"] for i in api_items if i["id"] not in {c["id"] for c in snapshot.get("collections", [])}]
    if new_ids:
        names = [i["title"] for i in api_items if i["id"] in new_ids]
        notify_ntfy("Caps Gallery: new collections",
                    f"Новые коллекции ({len(new_ids)}): {', '.join(names)}",
                    dry_run=args.dry_run)
    else:
        print("[diff] Новых коллекций нет")

    merged, changed = merge(api_items, snapshot)
    if not changed:
        print("[done] изменений нет, файл и git не трогаю")
        return
    write_snapshot(merged, dry_run=args.dry_run)
    git_commit_and_push(dry_run=args.dry_run, no_push=args.no_push)
    print("[done]")


if __name__ == "__main__":
    main()