#!/usr/bin/env python3
"""Install Postman CLI scripts or the local API test package from GitHub main."""
import argparse
import fcntl
import hashlib
import os
import json
import re
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile

REPOSITORY = "https://github.com/UIS-RAV/postman-ezd.git"
FILES = ("prunner.py", "postman-sync.py")
API_FILES = (
    "automation/sd/case-read.postman_collection.json",
    "automation/sd/run-case-read.cjs",
    "automation/sd/check-assertions.cjs",
    "automation/sd/run-postman.py",
    "automation/sd/sd_fixture.py",
    "automation/sd/seed_data.py",
    "automation/sd/olcom2.example.json",
    "automation/sd/README.md",
    "automation/sd/regression-matrix.md",
    "automation/sd/package.json",
    "automation/sd/package-lock.json",
)


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args])


def release(repository, api=False):
    with tempfile.TemporaryDirectory(prefix="postman-release-") as directory:
        git(directory, "init", "--quiet")
        git(directory, "fetch", "--quiet", "--depth=1", repository, "refs/heads/main")
        commit = git(directory, "rev-parse", "FETCH_HEAD").decode().strip()
        if api:
            if not git(directory, "ls-tree", "--name-only", commit, "--", "automation/sd/seed_data.py"):
                raise SystemExit("Brak seed_data.py na main. Najpierw scal PR z API-ZASILANIE.")
            return commit, {Path(path).name: git(directory, "show", f"{commit}:{path}") for path in API_FILES}
        scripts = {name: git(directory, "show", f"{commit}:runner/{name}") for name in FILES}
    for name, content in scripts.items():
        compile(content, name, "exec")
    return commit, scripts


def digest(data):
    return hashlib.sha256(data).hexdigest()


def install(directory, commit, scripts, apply):
    originals = {}
    changed = {}
    for name, content in scripts.items():
        target = directory / name
        if target.is_symlink() or not target.is_file():
            raise SystemExit(f"Oczekiwano istniejącego zwykłego pliku: {target}")
        original = target.read_bytes()
        mode = stat.S_IMODE(target.stat().st_mode)
        originals[name] = (original, mode)
        if original != content:
            changed[name] = content
            print(f"{name}: {digest(original)[:12]} -> {digest(content)[:12]}")
    if not changed:
        print(f"Skrypty odpowiadają commitowi {commit}.")
        return
    if not apply:
        print(f"Podgląd commitu {commit}. Do wdrożenia użyj --apply --commit {commit}.")
        return

    backup = Path(tempfile.mkdtemp(prefix=".runner-backup-", dir=directory))
    try:
        for name in changed:
            shutil.copy2(directory / name, backup / name)
        (backup / "commit.txt").write_text(commit + "\n", encoding="utf-8")
    except OSError:
        print(f"Nie ukończono kopii zapasowej: {backup}")
        raise

    installed = []
    with tempfile.TemporaryDirectory(prefix=".runner-stage-", dir=directory) as staging:
        stage = Path(staging)
        for name, content in changed.items():
            (stage / name).write_bytes(content)
            (stage / name).chmod(originals[name][1])
        try:
            for name in changed:
                if (directory / name).read_bytes() != originals[name][0]:
                    raise RuntimeError(f"Plik zmienił się podczas przygotowania: {name}")
                os.replace(stage / name, directory / name)
                installed.append(name)
        except BaseException:
            for name in reversed(installed):
                shutil.copy2(backup / name, stage / name)
                os.replace(stage / name, directory / name)
            raise
    print(f"Wdrożono {commit}. Kopia poprzednich plików: {backup}")


def managed_release(path):
    if not re.fullmatch(r"[0-9a-f]{40}", path.name) or path.is_symlink() or not path.is_dir():
        return False
    manifest = path / "package.json"
    if manifest.is_symlink() or not (path / "check-assertions.cjs").is_file():
        return False
    try:
        data = json.loads(manifest.read_bytes())
        return isinstance(data, dict) and data.get("name") == "ezd-sd-tests"
    except (OSError, ValueError):
        return False


def prune_releases(releases, active, previous):
    if (releases.parent / "current").resolve() != active or not managed_release(active):
        raise SystemExit("Nie potwierdzono aktywnej wersji. Pomijam rotację.")
    older = [d for d in releases.iterdir() if d != active and managed_release(d)]
    if not older:
        return
    # First run after upgrading the installer has no previous activation record.
    keep = previous if previous in older else max(older, key=lambda d: d.stat().st_mtime_ns)
    print(f"Poprzednia wersja API: {keep.name}")
    for path in older:
        if path != keep:
            shutil.rmtree(path)
            print(f"Usunięto stare wydanie API: {path.name}")


def prepare_dependencies(active, prepared):
    if active is not None and all(
        (active / name).is_file() and (active / name).read_bytes() == (prepared / name).read_bytes()
        for name in ("package.json", "package-lock.json")
    ):
        modules = active / "node_modules"
        if modules.is_dir() and not modules.is_symlink() and (modules / "newman").is_dir():
            if subprocess.run(["npm", "ls", "--all", "--offline"], cwd=active,
                              stdout=subprocess.DEVNULL, timeout=60).returncode == 0:
                print("Zależności bez zmian. Kopiuję lokalnie node_modules bez npm ci.", flush=True)
                shutil.copytree(modules, prepared / "node_modules", symlinks=True)
                return
    print("Instaluję zależności pakietu API (npm ci).", flush=True)
    subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=prepared, check=True, timeout=300)


def install_api(directory, commit, files, apply):
    package = directory / "api-tests"
    releases = package / "releases"
    current = package / "current"
    version = releases / commit
    if package.is_symlink() or releases.is_symlink() or version.is_symlink():
        raise SystemExit("Ścieżka pakietu API nie może wskazywać poza katalog pakietu.")
    if current.exists() and not current.is_symlink():
        raise SystemExit(f"Oczekiwano dowiązania wersji: {current}")
    active = current.resolve() if current.is_symlink() else None
    if active is not None and (active.parent != releases or not managed_release(active)):
        raise SystemExit("Nieznany cel current. Sprawdź katalog aktywnego pakietu API.")
    if active == version:
        print(f"Pakiet API jest już aktywny: {commit}.")
        if apply:
            prune_releases(releases, version, None)
        return
    if not apply:
        print(f"Podgląd pakietu API {commit}. Użyj --api --apply --commit {commit}.")
        return

    releases.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".api-stage-", dir=package) as staging:
        stage = Path(staging)
        if not version.exists():
            prepared = stage / "release"
            prepared.mkdir()
            for name, content in files.items():
                (prepared / name).write_bytes(content)
            for script in prepared.glob("*.py"):
                compile(script.read_bytes(), str(script), "exec")
            prepare_dependencies(active, prepared)
            subprocess.run(["node", "check-assertions.cjs"], cwd=prepared, check=True, timeout=90)
            os.replace(prepared, version)
        elif not managed_release(version):
            raise SystemExit(f"Nieprawidłowa ścieżka wersji: {version}")

        link = stage / "current"
        link.symlink_to(version)
        os.replace(link, current)
    print(f"Pakiet API {commit} aktywny w {current}.")
    prune_releases(releases, version, active)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", action="store_true", help="wdrażaj lokalny pakiet automatów API")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--commit", help="pełny SHA z podglądu wdrożenia")
    args = parser.parse_args()
    if args.apply != bool(args.commit):
        parser.error("--apply i --commit należy podać razem")

    directory = Path.home() / "postman"
    if not directory.is_dir():
        parser.error(f"Brak katalogu {directory}")

    commit, scripts = release(REPOSITORY, api=args.api)
    if args.commit and commit != args.commit:
        parser.error("main zmienił się od podglądu. Uruchom ponownie bez --apply.")
    with (directory / ".runner-deploy.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Trwa inne wdrożenie skryptów Postmana.")
        installer = install_api if args.api else install
        installer(directory, commit, scripts, args.apply)


if __name__ == "__main__":
    main()
