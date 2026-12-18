
#!/usr/bin/env python3

import getpass
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode

# ============================================
# KONFIGURACJA
# ============================================

WORKSPACE_ID = "0317544a-06ee-4bc1-842b-c5d2bfa385bc"
WORKSPACE_NAME = "e-Instytucja"

API_URL = "https://api.postman.com"
BASE_DIR = Path.home() / "postman"

COLLECTIONS_DIR = BASE_DIR / "collections"
ENVIRONMENTS_DIR = BASE_DIR / "environments"

PAGE_SIZE = 50
REQUEST_DELAY = 1.3

os.umask(0o077)

# ============================================
# AUTORYZACJA
# ============================================

API_KEY = getpass.getpass("Postman API Key: ").strip()

if not re.fullmatch(r"[A-Za-z0-9_-]+", API_KEY):
    raise SystemExit("Nieprawidlowy format API Key")

last_request = 0.0

# ============================================
# KOMUNIKACJA Z API
# ============================================

def api_get(endpoint, params=None):
    global last_request

    elapsed = time.monotonic() - last_request
    if elapsed < REQUEST_DELAY:
        time.sleep(REQUEST_DELAY - elapsed)

    url = API_URL + endpoint

    if params:
        url += "?" + urlencode(params)

    # Klucz przekazywany przez stdin, nie przez
    # argumenty procesu widoczne w ps.
    curl_config = (
        'header = "X-Api-Key: ' + API_KEY + '"\n'
        'header = "Accept: application/json"\n'
    )

    for attempt in range(4):
        if attempt:
            time.sleep(10)

        result = subprocess.run(
            [
                "curl",
                "-sS",
                "--max-time", "60",
                "--config", "-",
                "-w", "\n%{http_code}",
                url
            ],
            input=curl_config,
            text=True,
            capture_output=True
        )

        last_request = time.monotonic()

        if result.returncode != 0:
            if attempt < 3:
                continue
            raise RuntimeError(result.stderr.strip())

        try:
            body, status = result.stdout.rsplit("\n", 1)
            status = int(status.strip())
        except ValueError:
            raise RuntimeError("Niepoprawna odpowiedz curl")

        if status == 429 and attempt < 3:
            print("  Limit API, ponawiam za 10 sekund...")
            continue

        if status != 200:
            raise RuntimeError(
                f"HTTP {status}: {body[:500]}"
            )

        return json.loads(body)

    raise RuntimeError("Przekroczono liczbe prob")

# ============================================
# ZAPIS PLIKOW
# ============================================

def safe_filename(name):
    name = re.sub(
        r'[^\w.-]+', '_', name, flags=re.UNICODE
    )
    return name.strip("._")[:100] or "bez_nazwy"


def save_json(directory, name, resource_id, data, suffix):
    directory.mkdir(
        parents=True, exist_ok=True, mode=0o700
    )

    filename = (
        f"{safe_filename(name)}_"
        f"{resource_id}.{suffix}.json"
    )

    target = directory / filename
    temporary = directory / (filename + ".tmp")

    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(
            data, f, ensure_ascii=False, indent=2
        )
        f.write("\n")

    os.chmod(temporary, 0o600)
    temporary.replace(target)

    print(f"  OK: {name}")

# ============================================
# LISTA KOLEKCJI
# ============================================

def get_collections():
    collections = []
    offset = 0

    while True:
        response = api_get(
            "/collections",
            {
                "workspace": WORKSPACE_ID,
                "limit": PAGE_SIZE,
                "offset": offset
            }
        )

        batch = response.get("collections", [])
        collections.extend(batch)

        total = response.get("meta", {}).get("total")

        if not batch:
            break

        offset += len(batch)

        if total is not None and offset >= total:
            break

        if len(batch) < PAGE_SIZE:
            break

    return collections

# ============================================
# SYNCHRONIZACJA KOLEKCJI
# ============================================

def sync_collections():
    print("\n=== KOLEKCJE ===")

    collections = get_collections()
    success = 0
    errors = 0

    print(f"Znaleziono: {len(collections)}")

    for item in collections:
        name = item["name"]
        resource_id = item["id"]

        try:
            data = api_get(
                f"/collections/{resource_id}"
            )

            save_json(
                COLLECTIONS_DIR,
                name,
                resource_id,
                data,
                "collection"
            )

            success += 1

        except Exception as error:
            errors += 1
            print(f"  BLAD: {name}: {error}")

    return success, errors

# ============================================
# SYNCHRONIZACJA ENVIRONMENTOW
# ============================================

def sync_environments():
    print("\n=== ENVIRONMENTY ===")

    response = api_get(
        "/environments",
        {"workspace": WORKSPACE_ID}
    )

    environments = response.get("environments", [])

    success = 0
    errors = 0

    print(f"Znaleziono: {len(environments)}")

    for item in environments:
        name = item["name"]
        resource_id = item["id"]

        try:
            data = api_get(
                f"/environments/{resource_id}"
            )

            save_json(
                ENVIRONMENTS_DIR,
                name,
                resource_id,
                data,
                "environment"
            )

            success += 1

        except Exception as error:
            errors += 1
            print(f"  BLAD: {name}: {error}")

    return success, errors

# ============================================
# MAIN
# ============================================

def main():
    COLLECTIONS_DIR.mkdir(
        parents=True, exist_ok=True, mode=0o700
    )
    ENVIRONMENTS_DIR.mkdir(
        parents=True, exist_ok=True, mode=0o700
    )

    print("\n==================================")
    print(" POSTMAN CLOUD -> LOCAL")
    print(" Workspace:", WORKSPACE_NAME)
    print("==================================")

    try:
        col_ok, col_err = sync_collections()
    except Exception as error:
        print(f"Blad listy kolekcji: {error}")
        col_ok, col_err = 0, 1

    try:
        env_ok, env_err = sync_environments()
    except Exception as error:
        print(f"Blad listy environmentow: {error}")
        env_ok, env_err = 0, 1

    print("\n========== PODSUMOWANIE ==========")
    print("Workspace:", WORKSPACE_NAME)
    print("Kolekcje pobrane:", col_ok)
    print("Environmenty pobrane:", env_ok)
    print("Bledy:", col_err + env_err)
    print("Katalog:", BASE_DIR)
    print("==================================")

    return 1 if col_err + env_err else 0


if __name__ == "__main__":
    raise SystemExit(main())
