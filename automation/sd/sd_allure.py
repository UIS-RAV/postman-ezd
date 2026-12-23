"""Jenkins stages for API SD on the Playwright host."""
import argparse
import json
import os
import re
import runpy
import shutil
import subprocess
import time
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

HOME = Path(__file__).resolve().parent
RUNNER = runpy.run_path(str(HOME / "run-kiwi.py"))
INSTANCE = RUNNER["INSTANCE"]
TARGET = RUNNER["TARGET"]
PUBLISHER = Path("/opt/ezd-playwright-ts/scripts/publish_allure_hosty.py")
ROOT = Path("/opt/allure-reports")


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def metadata(request):
    """Only static API names and numeric metrics may leave the worker."""
    endpoint = request.get("endpoint", "")
    if not re.fullmatch(r"[a-z0-9-]{1,80}", endpoint) or request.get("method") not in ("GET", "POST"):
        raise ValueError("Niepoprawna metoda w metrykach.")
    return {
        "method": request["method"], "endpoint": endpoint,
        "parameters": [key for key in request.get("parameters", [])
                       if re.fullmatch(r"[a-zA-Z0-9_]{1,80}", key)
                       and not re.search("token|pass|secret|auth", key, re.I)],
        **{key: request[key] for key in ("http", "code", "count", "ms")
           if type(request.get(key)) in (int, float)},
    }


def write_results(directory, run_id, executions, records, smoke=False):
    prefix = "SMOKE " if smoke else ""
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "environment.properties").write_text(
        f"Mode={prefix.strip() or 'FULL'}\nInstance={TARGET}\nKiwi=TR-{run_id}\nBatch={directory.name}\n", encoding="utf-8")
    totals = {"passed": 0, "failed": 0, "broken": 0}
    if smoke:
        totals["skipped"] = 0
    for execution in executions:
        tc = execution["case"]
        record = records.get(str(tc), {})
        uid = str(uuid4())
        status = {"PASS": "passed", "FAIL": "failed"}.get(record.get("outcome"), "broken")
        if smoke and record.get("outcome") == "SKIP":
            status = "skipped"
        totals[status] += 1
        start = record.get("start", time.time_ns() // 1_000_000)
        steps = []
        for check in record.get("checks", []):
            path = f"/api.php/{check.get('namespace', 'api/sd')}/{check['endpoint']}"
            name = f"{check.get('method', 'GET')} {path} — {check['name']}"
            steps.append({"name": name, "status": "passed" if check["passed"] else "failed",
                          "stage": "finished"})
        metrics = [metadata(req) for req in record.get("requests", [])]
        attachment = f"{uid}-attachment.json"
        save(directory / attachment, metrics)
        expected = 500 if RUNNER["CASES"].get(tc, (None,))[0] == "case-transfer-invalid" else 200
        details = (f"HTTP oczekiwany {expected}, otrzymany {record.get('http', 'brak')}. "
                   f"Asercje {record.get('passed', 0)}/{record.get('total', 0)}.")
        if status == "skipped":
            details = record["reason"]
        if status == "broken":
            details = ("Brak mapowania API SD." if tc not in RUNNER["CASES"] else
                       "Brak wyniku. Sprawdź przygotowanie danych i połączenia w konsoli Jenkinsa.")
            probe = record.get("probe")
            if probe:
                details = {
                    "rows": "Metoda zwróciła listę rekordów. Brak niezależnego wzorca do pełnej asercji.",
                    "empty": "Metoda zwróciła pustą listę z kodem 200. Nie potwierdzono oczekiwanego rekordu.",
                    "invalid": "Błąd odczytu lub niezgodna struktura odpowiedzi. Sprawdź metryki.",
                    "no-form": "Brak kodu formularza do pobrania dokumentów.",
                    "no-document": "Brak własnego dokumentu do sprawdzenia potwierdzeń.",
                }.get(probe, "Brak danych kontrolnych. Szczegóły w konsoli Jenkinsa.")
        if status != "passed":
            hint = {
                4865: "Wymagane pismo z DKP ze znakiem dziennika, tytułem i ID.",
                4876: "Sprawdź rejestrację OSW_1 i zgodę podatkową osoby testowej ze skrytką ePUAP.",
                4878: "Sprawdź dwie osoby OSW_1, zgodę i rezygnację oraz ich daty.",
                4885: "Sprawdź doręczenie w DKW, numer RKW i czas zwrotki.",
                4886: "Sprawdź radix_forms_enabled oraz kod i opis GKEP.",
                4887: "Sprawdź radix_forms_enabled i dokument GKEP z przypisaną sprawą.",
                4888: "Sprawdź arisco_forms_enabled oraz kod i opis DEK_ODP.",
                4889: "Sprawdź arisco_forms_enabled i dokument DEK_ODP z przypisaną sprawą.",
                4890: "Sprawdź dekretację pisma DKP na stanowisko profilu i datę wpływu.",
            }.get(tc)
            if hint:
                details += " " + hint
        if smoke and status == "broken":
            details = RUNNER["blocked_reason"](record)
        failed = [step["name"] for step in steps if step["status"] == "failed"]
        timings = [f"{m['method']} {m['endpoint']} — HTTP {m.get('http', '?')}, {m.get('ms', '?')} ms"
                   for m in metrics]
        result = {
            "uuid": uid, "historyId": f"{prefix}api-sd-{INSTANCE}-{tc}", "testCaseId": f"api-sd-{tc}",
            "name": f"{prefix}TC-{tc} | {execution['case__summary']}", "fullName": f"API SD.TC-{tc}",
            "status": status, "stage": "finished", "start": start, "stop": record.get("stop", start),
            "description": "\n\n".join([details, *timings]),
            "labels": [{"name": "suite", "value": "API SD"}, {"name": "framework", "value": "Postman"}],
            "steps": steps,
            "attachments": [{"name": "Parametry i metryki odpowiedzi", "type": "application/json",
                             "source": attachment}],
        }
        if status != "passed":
            result["statusDetails"] = {"message": "\n".join([details, *failed])}
        save(directory / f"{uid}-result.json", result)
    save(directory.parent / (directory.name + ".json"), totals)
    print("Allure:", totals, flush=True)


def generate(directory, run_id, smoke=False):
    batch = directory.name
    parent = ROOT / f"TR-{run_id}"
    target = parent / batch
    marker = directory.parent / (("smoke-" if smoke else "") + f"{INSTANCE}-TR-{run_id}.last")
    counts = directory.parent / (batch + ".json")
    totals = json.loads(counts.read_text())
    parent.mkdir(exist_ok=True)
    if marker.is_file():
        last = marker.read_text()
        if re.fullmatch(BATCH, last) and (parent / last / "history").is_dir():
            shutil.copytree(parent / last / "history", directory / "history", dirs_exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        report = Path(tmp) / "report"
        subprocess.run(["allure", "generate", str(directory), "-o", str(report)], check=True)
        stats = json.loads((report / "widgets/summary.json").read_text())["statistic"]
        if stats["total"] != sum(totals.values()) or any(stats[k] != v for k, v in totals.items()):
            raise ValueError("Liczby wyników Allure nie odpowiadają wykonaniom.")
        report.rename(target)
    marker.write_text(batch)
    shutil.rmtree(directory)
    counts.unlink()
    publish_local(target)


def publish_local(target):
    """Use the same Nginx transfer and URL as Playwright's Kiwi jobs."""
    sys.path.insert(0, str(PUBLISHER.parents[1]))
    try:
        from kiwi_run_and_sync import publish_allure_report
    finally:
        sys.path.pop(0)
    url = publish_allure_report(target)
    if not url:
        raise ValueError(f"Nie udało się opublikować raportu Allure. Kopia na Playwright: {target}")
    print(f"ALLURE_URL={url}", flush=True)


BATCH = r"BATCH-\d{8}-\d{6}-\d+"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "run", "generate", "publish"])
    parser.add_argument("run_id", type=int)
    parser.add_argument("batch")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--profile-stdin", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.smoke and args.write:
        parser.error("SMOKE nie zapisuje wyników do Kiwi.")
    if args.smoke:
        args.replay = True
    if args.check_only and args.action != "check":
        parser.error("Podgląd nie pozwala na wykonanie ani publikację.")
    settings = None
    if args.profile_stdin:
        settings = json.load(sys.stdin)
        if settings["EZD_INSTANCE"] != INSTANCE or not re.fullmatch("[a-z0-9_]+", settings["SD_ROLE"]):
            raise SystemExit("Niezgodny profil API SD.")
        if args.action in ("check", "run") and (settings["SD_TOKEN_ID"] == "-") == bool(settings["PROFILE_SECRET"]):
            raise SystemExit("Brak zgodnego poświadczenia Jenkins.")
    if args.run_id <= 0 or not re.fullmatch(BATCH, args.batch) or (args.write and args.replay):
        parser.error("Sprawdź numer TR, identyfikator partii i tryb zapisu.")
    directory = HOME / "results" / args.batch
    if args.action == "check":
        if not shutil.which("allure") or not os.access(ROOT, os.W_OK):
            raise SystemExit("Sprawdź Allure i katalog raportów na Playwright.")
        profile = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "postman-api",
             f'exec env SD_INSTANCE={INSTANCE} python3 "$HOME/postman/api-tests/current/run-postman.py" --check-config'
             + (" --profile-stdin" if settings else "")],
            input=json.dumps(settings) if settings else "", capture_output=True, text=True, timeout=20)
        if profile.returncode or profile.stdout.strip() != TARGET:
            raise SystemExit(f"Postman nie potwierdził profilu {INSTANCE}. Sprawdź konfigurację i token.")
        from tcms_api import TCMS
        selected, mapped = RUNNER["selection"](TCMS().exec, args.run_id, args.write, args.replay)
        if not mapped or len(selected) != len(mapped):
            raise SystemExit("Sprawdź zakres i mapowania TR przed wykonaniem.")
        issues = [] if args.smoke else RUNNER["preflight"]("postman-api", mapped, settings)
        if issues and args.check_only:
            raise SystemExit("Podgląd wykazał braki próbek. Bez zapisów w eZD i Kiwi.")
        print("SMOKE: dostęp API potwierdzony, bez logowania do interfejsu." if args.smoke else "Dostęp potwierdzony. Kontrola danych zakończona.")
    elif args.action == "run":
        from tcms_api import TCMS
        return RUNNER["run"](TCMS().exec, args.run_id, args.write, "postman-api", replay=args.replay, settings=settings,
                             smoke=args.smoke, report=lambda rows, records: write_results(directory, args.run_id, rows, records, args.smoke))
    elif args.action == "generate":
        if not directory.is_dir():
            raise SystemExit("Brak wyników dla tej partii. Sprawdź etap wykonania.")
        generate(directory, args.run_id, args.smoke)
    else:
        subprocess.run(["python3", str(PUBLISHER), "--run-id", str(args.run_id), "--batch", args.batch,
                        "--manual", "--apply"], check=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as error:
        raise SystemExit(str(error))
