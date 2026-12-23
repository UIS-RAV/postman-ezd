"""Jenkins → Playwright → Postman. Credentials travel only on stdin."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HOME = Path(__file__).resolve().parent
ROOT = Path("/opt/ezd-playwright-ts")


def postman(settings):
    command = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "postman-api",
               "exec python3 -B -u ~/postman/api-tests/current/seed_data.py"]
    rows = []
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        proc.stdin.write(json.dumps(settings))
        proc.stdin.close()
        for line in proc.stdout:
            rows.append(json.loads(line))
            print(line, end="", flush=True)
        if proc.wait():
            raise SystemExit("Błąd Postmana. Sprawdź raport częściowy przed ponowieniem.")
    return rows


def browser(instance, station, role, cases, check_jrwa=None):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", instance) or not re.fullmatch(r"[a-z0-9_]+", role):
        raise SystemExit("Niepoprawna instancja lub profil Playwright.")
    with tempfile.TemporaryDirectory(prefix="seed-close-") as tmp:
        manifest = Path(tmp) / "manifest.json"
        result = Path(tmp) / "station.txt"
        manifest.write_text(json.dumps(dict(station=station, role=role, cases=cases, check_jrwa=check_jrwa,
                                            station_result=str(result) if check_jrwa and not station else None)))
        env = dict(os.environ, SD_INSTANCE=instance, BASE_URL=f"https://{instance}.dev.ezd",
                   SEED_MANIFEST=str(manifest), SEED_ARTIFACTS=tmp + "/output")
        proc = subprocess.run(["node", str(ROOT / "node_modules/@playwright/test/cli.js"), "test",
                               "--config", str(HOME / "seed-playwright.config.cjs")],
                              cwd=ROOT, env=env, stdout=sys.stderr)
        if proc.returncode:
            raise SystemExit("Sprawdź profil, stanowisko i komunikat Playwright. Nie ponawiaj zapisu w ciemno.")

        if check_jrwa and not station:
            return result.read_text(encoding="utf-8")


def run(settings):
    rows = postman(settings)
    apply = settings["APPLY"] == "true"
    if not rows or rows[-1].get("result") != ("OK" if apply else "PREVIEW"):
        raise SystemExit("Niepełny wynik z Postmana.")
    if settings["CLOSE"] != "true":
        return
    station = rows[0]["station"]
    instance = settings["EZD_INSTANCE"].removesuffix(".dev.ezd")
    selected = [r for r in rows if r.get("close")]
    expected = (int(settings["CASES"]) * int(settings["PERCENT"]) + 99) // 100
    if len(selected) != expected:
        raise SystemExit("Niezgodna liczba spraw do zamknięcia.")
    cases = []
    if apply:
        batch = rows[1].get("batch", "")
        created = {r["id"]: r for r in rows if r.get("created") == "case"}
        if (not re.fullmatch(r"[a-f0-9]{12}", batch) or len(created) != int(settings["CASES"])
                or len({r.get("case_id") for r in selected}) != expected):
            raise SystemExit("Niezgodna partia lub liczba unikalnych spraw.")
        for row in selected:
            case = created.get(row.get("case_id"))
            if (not case or case.get("batch") != batch or row.get("batch") != batch
                    or case["symbol"] != row["verified"] or not case.get("title")
                    or case["title"] != row.get("title") or case["jrwa"] != row.get("jrwa")):
                raise SystemExit("Niezgodność sprawy z bieżącą partią.")
            cases.append(dict(case, close=row["close"]))
    browser(instance, station, settings["ROLE"], cases)
    if cases:
        verified = postman(dict(settings, verify_closed=cases))
        if [r.get("closed") for r in verified] != [c["id"] for c in cases]:
            raise SystemExit("Nie potwierdzono wszystkich zamknięć w API SD.")


if __name__ == "__main__":
    run(json.load(sys.stdin))
