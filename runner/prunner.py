
#!/usr/bin/env python3

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

# ============================================
# KONFIGURACJA
# ============================================

BASE_DIR = Path.home() / "postman"
COL_DIR = BASE_DIR / "collections"
ENV_DIR = BASE_DIR / "environments"

# True = dodaj -k (wylaczenie weryfikacji TLS)
INSECURE_TLS = True

# Domyslna liczba iteracji
DEFAULT_ITERATIONS = 1

UUID_PATTERN = re.compile(
    r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",
    re.IGNORECASE
)


# ============================================
# FUNKCJE POMOCNICZE
# ============================================

def is_uuid(value):
    if not isinstance(value, str):
        return False
    return UUID_PATTERN.fullmatch(value) is not None


def extract_uuid(value):
    if not isinstance(value, str):
        return None

    match = UUID_PATTERN.search(value)
    return match.group(0) if match else None


def read_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def get_collection_id(raw, data, path):
    """
    Odczytuje prawidlowy UUID kolekcji.

    Kolejnosc:
    1. ID z odpowiedzi API
    2. ID z metadanych kolekcji
    3. UUID z nazwy pliku

    Nigdy nie traktuje zwyklego tekstu jako ID.
    """

    candidates = [
        raw.get("id"),
        data.get("id"),
        data.get("info", {}).get("_postman_id"),
        data.get("info", {}).get("uid"),
        path.stem,
    ]

    for candidate in candidates:
        if is_uuid(candidate):
            return candidate

        # UID moze zawierac prefiks uzytkownika.
        if isinstance(candidate, str) and (
            candidate == path.stem
            or "-" in candidate
        ):
            found = extract_uuid(candidate)
            if found:
                return found

    return None


# ============================================
# WCZYTYWANIE KOLEKCJI
# ============================================

def load_collections():
    collections = []

    if not COL_DIR.exists():
        print(f"Brak katalogu: {COL_DIR}")
        return collections

    for path in sorted(COL_DIR.glob("*.json")):
        try:
            raw = read_json(path)
            data = raw.get("collection", raw)

            if not isinstance(data, dict):
                continue

            info = data.get("info", {})

            if not isinstance(info, dict):
                continue

            name = info.get("name")

            if not name or not isinstance(
                data.get("item"), list
            ):
                continue

            resource_id = get_collection_id(
                raw, data, path
            )

            if not resource_id:
                print(
                    f"[POMINIETO] Brak ID kolekcji: "
                    f"{path.name}"
                )
                continue

            collections.append({
                "name": name,
                "id": resource_id,
                "path": path,
                "data": data,
            })

        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError
        ) as error:
            print(
                f"[BLAD] {path.name}: {error}"
            )

    collections.sort(
        key=lambda item: item["name"].casefold()
    )

    return collections


# ============================================
# WCZYTYWANIE ENVIRONMENTOW
# ============================================

def load_environments():
    environments = []

    if not ENV_DIR.exists():
        print(f"Brak katalogu: {ENV_DIR}")
        return environments

    for path in sorted(ENV_DIR.glob("*.json")):
        try:
            raw = read_json(path)
            data = raw.get("environment", raw)

            if not isinstance(data, dict):
                continue

            name = data.get("name")

            if not name:
                continue

            if not isinstance(
                data.get("values"), list
            ):
                continue

            environments.append({
                "name": name,
                "id": data.get("id"),
                "path": path,
                "data": data,
            })

        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError
        ) as error:
            print(
                f"[BLAD] {path.name}: {error}"
            )

    environments.sort(
        key=lambda item: item["name"].casefold()
    )

    return environments


# ============================================
# MENU WYBORU
# ============================================

def choose(title, choices):
    if not choices:
        raise ValueError("Brak pozycji do wyboru")

    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)

    for index, label in enumerate(choices, 1):
        print(f"{index:3}. {label}")

    print("\n  0. Anuluj")

    while True:
        answer = input("\nWybor: ").strip()

        if answer == "0":
            raise KeyboardInterrupt

        if answer.isdigit():
            number = int(answer)

            if 1 <= number <= len(choices):
                return number - 1

        print("Nieprawidlowy numer. Sprobuj ponownie.")


# ============================================
# FOLDERY KOLEKCJI
# ============================================

def get_folders(collection):
    folders = []

    def walk(items, parent_path):
        for item in items:
            if not isinstance(item, dict):
                continue

            children = item.get("item")

            if not isinstance(children, list):
                continue

            name = str(
                item.get("name", "(bez nazwy)")
            )

            current_path = parent_path + [name]

            folders.append({
                "name": name,
                "path": " / ".join(current_path),
                "id": item.get("id"),
            })

            walk(children, current_path)

    walk(collection.get("item", []), [])

    return folders


def get_folder_argument(folder):
    """
    Preferuje ID folderu, jezeli jest poprawne.
    W przeciwnym razie uzywa jego nazwy.
    """

    folder_id = folder.get("id")

    if is_uuid(folder_id):
        return folder_id

    return folder["name"]


# ============================================
# ENVIRONMENT
# ============================================

def get_host(environment):
    for variable in environment.get("values", []):
        if not isinstance(variable, dict):
            continue

        if (
            variable.get("key") == "instancja_url"
            and variable.get("enabled", True)
        ):
            value = variable.get("value")

            if value:
                return str(value)

    return "(brak zmiennej instancja_url)"


# ============================================
# ITERACJE
# ============================================

def get_iterations():
    while True:
        answer = input(
            f"\nLiczba iteracji "
            f"[{DEFAULT_ITERATIONS}]: "
        ).strip()

        if not answer:
            return DEFAULT_ITERATIONS

        if answer.isdigit():
            iterations = int(answer)

            if iterations > 0:
                return iterations

        print(
            "Podaj liczbe calkowita "
            "wieksza od zera."
        )


# ============================================
# BUDOWANIE POLECENIA
# ============================================

def build_command(
    collection,
    folder,
    environment,
    iterations
):
    command = [
        "postman",
        "collection",
        "run",
        collection["id"],
    ]

    if folder:
        folder_arg = get_folder_argument(folder)

        command.extend([
            "-i",
            folder_arg,
        ])

    command.extend([
        "-e",
        str(environment["path"]),
        "-n",
        str(iterations),
    ])

    if INSECURE_TLS:
        command.append("-k")

    return command


# ============================================
# GLOWNA FUNKCJA
# ============================================

def main():
    print("\n" + "=" * 65)
    print("                POSTMAN CLI RUNNER")
    print("                   e-Instytucja")
    print("=" * 65)

    collections = load_collections()
    environments = load_environments()

    if not collections:
        print("\nBrak poprawnych kolekcji.")
        print(f"Katalog: {COL_DIR}")
        return 1

    if not environments:
        print("\nBrak environmentow.")
        print(f"Katalog: {ENV_DIR}")
        return 1

    print(
        f"\nZnaleziono kolekcji: "
        f"{len(collections)}"
    )

    print(
        f"Znaleziono environmentow: "
        f"{len(environments)}"
    )

    # ========================================
    # 1. WYBOR KOLEKCJI
    # ========================================

    index = choose(
        "1. WYBIERZ KOLEKCJE",
        [item["name"] for item in collections]
    )

    collection = collections[index]

    # ========================================
    # 2. WYBOR FOLDERU
    # ========================================

    folders = get_folders(
        collection["data"]
    )

    folder_choices = [
        "[CALA KOLEKCJA]"
    ]

    folder_choices.extend(
        folder["path"] for folder in folders
    )

    index = choose(
        "2. WYBIERZ ZAKRES",
        folder_choices
    )

    selected_folder = None

    if index > 0:
        selected_folder = folders[index - 1]

    # ========================================
    # 3. WYBOR ENVIRONMENTU
    # ========================================

    index = choose(
        "3. WYBIERZ ENVIRONMENT",
        [
            item["name"]
            for item in environments
        ]
    )

    environment = environments[index]

    # ========================================
    # 4. LICZBA ITERACJI
    # ========================================

    iterations = get_iterations()

    # ========================================
    # 5. BUDOWANIE POLECENIA
    # ========================================

    command = build_command(
        collection,
        selected_folder,
        environment,
        iterations
    )

    # Dodatkowa kontrola ID kolekcji
    if not is_uuid(collection["id"]):
        print("\nBLAD: Niepoprawne ID kolekcji.")
        return 1

    # ========================================
    # 6. PODSUMOWANIE
    # ========================================

    print("\n" + "=" * 65)
    print("PODSUMOWANIE URUCHOMIENIA")
    print("=" * 65)

    print(
        "Kolekcja:     ",
        collection["name"]
    )

    print(
        "Collection ID:",
        collection["id"]
    )

    print(
        "Zakres:       ",
        selected_folder["path"]
        if selected_folder
        else "CALA KOLEKCJA"
    )

    print(
        "Environment:  ",
        environment["name"]
    )

    print(
        "Serwer:       ",
        get_host(environment["data"])
    )

    print(
        "Iteracje:     ",
        iterations
    )

    print(
        "TLS:          ",
        "bez weryfikacji (-k)"
        if INSECURE_TLS
        else "weryfikacja certyfikatu"
    )

    print("\nPolecenie:")
    print(shlex.join(command))

    print("\nUWAGA:")
    print(
        "Requesty moga tworzyc, "
        "modyfikowac lub usuwac dane."
    )

    confirmation = input(
        "\nUruchomic? [t/N]: "
    ).strip().lower()

    if confirmation not in ("t", "tak"):
        print("\nAnulowano.")
        return 0

    # ========================================
    # 7. WYKONANIE
    # ========================================

    print("\nUruchamiam Postman CLI...\n")

    try:
        result = subprocess.run(
            command,
            check=False
        )

    except FileNotFoundError:
        print(
            "\nBLAD: Nie znaleziono "
            "polecenia postman."
        )
        return 1

    print("\n" + "=" * 65)
    print("KONIEC URUCHOMIENIA")
    print("=" * 65)

    print(
        "Kod zakonczenia:",
        result.returncode
    )

    if result.returncode == 0:
        print("Wykonanie zakonczone bez bledow CLI.")
    else:
        print("Wykonanie zakonczone bledem.")

    return result.returncode


# ============================================
# START
# ============================================

if __name__ == "__main__":
    try:
        sys.exit(main())

    except (KeyboardInterrupt, EOFError):
        print("\nAnulowano.")
        sys.exit(130)

    except Exception as error:
        print(f"\nBLAD: {error}")
        sys.exit(1)
