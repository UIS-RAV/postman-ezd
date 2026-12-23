#!/usr/bin/env python3
"""Install as ~/deploy-api on the Playwright host."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile


REPO = "https://github.com/UIS-RAV/postman-ezd.git"
ROOT = Path.home() / "ezd-work/api-sd-jenkins"
FILES = (
    "run-kiwi.py", "sd_allure.py", "seed_job.py", "seed_profiles.py",
    "finance-playwright.config.cjs", "finance-smoke.spec.cjs",
    "seed-playwright.config.cjs", "seed-close.spec.cjs",
)
STATE = ".deploy-api.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fetch(repo):
    subprocess.run(["git", "clone", "--quiet", "--depth=1", "--no-checkout",
                    "--branch", "main", REPO, str(repo)], check=True,
                   env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=120)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], timeout=20)

    commit = git("rev-parse", "refs/remotes/origin/main").decode().strip()
    return commit, {name: git("show", f"{commit}:automation/sd/{name}") for name in FILES}


def install(root, stage, commit, files, check):
    state = root / STATE
    for name in (*FILES, STATE):
        path = root / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Nieoczekiwany typ pliku: {path}")
    previous = json.loads(state.read_bytes()) if state.exists() else {}
    print("Ostatni deploy:", previous.get("commit", "pierwsze uruchomienie"))
    print("Sprawdzam main:", commit)
    hashes = {}
    changes = []
    for name in FILES:
        target = root / name
        data = files[name]
        if not data.strip():
            raise ValueError(f"Pusty plik: {name}")
        candidate = stage / name
        candidate.write_bytes(data)
        if name.endswith(".py"):
            compile(data, name, "exec")
        else:
            subprocess.run(["node", "--check", str(candidate)], check=True, timeout=15)
        hashes[name] = digest(data)
        if target.exists():
            current = digest(target.read_bytes())
            if current == hashes[name]:
                continue
            if previous.get("files", {}).get(name) != current:
                raise ValueError(f"Lokalna różnica w {name}. Porównaj z Git przed aktualizacją.")
            candidate.chmod(stat.S_IMODE(target.stat().st_mode) & 0o777)
        changes.append(name)

    print("Do aktualizacji:", ", ".join(changes) or "brak zmian w skryptach")
    if check:
        print("[OK] Podgląd bez instalacji.")
        return
    manifest = {"commit": commit, "files": hashes}
    if previous != manifest:
        (stage / STATE).write_text(json.dumps(manifest, indent=2) + "\n")
        changes.append(STATE)
    backup = stage / "old"
    backup.mkdir()
    applied = []
    try:
        for name in changes:
            target = root / name
            if target.exists():
                os.link(target, backup / name)
            os.replace(stage / name, target)
            applied.append(name)
        if any(digest((root / name).read_bytes()) != hashes[name] for name in FILES):
            raise ValueError("Niezgodne sumy plików po instalacji.")
    except BaseException:
        for name in reversed(applied):
            if (backup / name).exists():
                os.replace(backup / name, root / name)
            else:
                (root / name).unlink()
        raise
    print(f"[OK] Playwright API: {commit}, zgodnych plików: {len(FILES)}")


def main():
    parser = argparse.ArgumentParser(description="Aktualizacja skryptów API na Playwright z main")
    parser.add_argument("--check", action="store_true", help="sprawdź bez wdrożenia")
    args = parser.parse_args()
    if os.geteuid() == 0 or ROOT.is_symlink() or not ROOT.is_dir():
        raise ValueError(f"Uruchom bez sudo na Playwright. Wymagany katalog {ROOT}.")
    os.umask(0o077)
    lock = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Trwa już deploy API.") from None
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".deploy-api-") as tmp:
            stage = Path(tmp)
            commit, files = fetch(stage / "repo")
            install(ROOT, stage, commit, files, args.check)
    finally:
        os.close(lock)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as error:
        raise SystemExit(f"STOP: {error}")
