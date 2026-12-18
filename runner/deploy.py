#!/usr/bin/env python3
"""Install the Postman CLI scripts from GitHub main into an existing ~/postman."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile

REPOSITORY = "https://github.com/UIS-RAV/postman-ezd.git"
FILES = ("prunner.py", "postman-sync.py")


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args])


def release(repository):
    with tempfile.TemporaryDirectory(prefix="postman-release-") as directory:
        git(directory, "init", "--quiet")
        git(directory, "fetch", "--quiet", "--depth=1", repository, "refs/heads/main")
        commit = git(directory, "rev-parse", "FETCH_HEAD").decode().strip()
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--commit", help="pełny SHA z podglądu wdrożenia")
    args = parser.parse_args()
    if args.apply != bool(args.commit):
        parser.error("--apply i --commit należy podać razem")

    directory = Path.home() / "postman"
    if not directory.is_dir():
        parser.error(f"Brak katalogu {directory}")

    commit, scripts = release(REPOSITORY)
    if args.commit and commit != args.commit:
        parser.error("main zmienił się od podglądu. Uruchom ponownie bez --apply.")
    with (directory / ".runner-deploy.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Trwa inne wdrożenie skryptów Postmana.")
        install(directory, commit, scripts, args.apply)


if __name__ == "__main__":
    main()
