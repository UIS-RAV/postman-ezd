#!/usr/bin/env python3
"""Run mapped, pending SD executions from one Kiwi test run."""
import argparse
import json
import math
import inspect
import shlex
import signal
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

PLAN_ID = 71
IDLE, PASSED, FAILED = 1, 4, 5
INSTANCE = os.environ.get("SD_INSTANCE", "olcom2")
if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", INSTANCE):
    raise ValueError("Niepoprawna nazwa instancji SD.")
TARGET = f"https://{INSTANCE}.dev.ezd"
CASES = {
    4862: ("list", "API-SD-LISTA-001"),
    4863: ("details", "API-SD-SZCZEGOLY-001"),
    4864: ("documents", "API-SD-DOKUMENTY-001"),
    4865: ("document", "API-SD-DOKUMENT-001"),
    4866: ("attachments", "API-SD-ZALACZNIKI-001"),
    4867: ("attachment", "API-SD-PLIK-001"),
    4868: ("people", "API-SD-INTERESANCI-001"),
    4869: ("person", "API-SD-INTERESANT-001"),
    4870: ("folders-all", "API-SD-PODTECZKI-001"),
    4871: ("folders-filter", "API-SD-PODTECZKI-002"),
    4872: ("folders-empty", "API-SD-PODTECZKI-003"),
    4873: ("person-cases", "API-SD-SPRAWY-INTERESANTA-001"),
    4874: ("person-cases-separated", "API-SD-SPRAWY-INTERESANTA-002"),
    4875: ("person-cases-empty", "API-SD-SPRAWY-INTERESANTA-003"),
    4876: ("statement", "API-SD-OSWIADCZENIA-001"),
    4877: ("statement-empty", "API-SD-OSWIADCZENIA-002"),
    4878: ("statement-types", "API-SD-OSWIADCZENIA-003"),
    4879: ("case-import", "API-SD-IMPORT-001"),
    4880: ("case-import-repeat", "API-SD-IMPORT-002"),
    4881: ("case-transfer", "API-SD-PRZEKAZANIE-001"),
    4882: ("case-transfer-invalid", "API-SD-PRZEKAZANIE-002"),
    4883: ("finance-description", "API-SD-FINANSE-001"),
    4884: ("finance-paid", "API-SD-FINANSE-002"),
    4885: ("delivery-confirmation", "API-SD-POTWIERDZENIE-001"),
    4886: ("radix-forms", "API-SD-RADIX-001"),
    4887: ("radix-documents", "API-SD-RADIX-002"),
    4888: ("arisco-forms", "API-SD-ARISCO-001"),
    4889: ("arisco-documents", "API-SD-ARISCO-002"),
    4890: ("station-documents", "API-SD-DOKUMENTY-STANOWISKA-001"),
    4891: ("case-create", "API-SD-NOWA-SPRAWA-001"),
    4892: ("document-create", "API-SD-NOWY-DOKUMENT-001"),
    4893: ("pdf-upload", "API-SD-DODAJ-ZALACZNIK-001"),
    4894: ("person-add", "API-SD-DODAJ-INTERESANTA-001"),
}
FINANCE_CASES = {4883, 4884}


def execute_finance(host, selected, settings=None):
    root = Path(os.environ.get("EZD_PLAYWRIGHT_ROOT", "/opt/ezd-playwright-ts"))
    with TemporaryDirectory(prefix="sd-finance-") as directory:
        result = Path(directory) / "result.json"
        env = {**os.environ, "SD_FINANCE_WORKER_HOST": host, "SD_INSTANCE": INSTANCE, "BASE_URL": TARGET,
               "SD_FINANCE_MODES": ",".join(CASES[tc][0] for tc in selected),
               "SD_FINANCE_RESULT": str(result), "SD_FINANCE_ARTIFACTS": str(Path(directory) / "artifacts")}
        if settings:
            env["SD_ROLE"] = settings["SD_ROLE"]
            # Private directory, removed after the isolated Playwright worker exits.
            profile = Path(directory) / "profile.json"
            with os.fdopen(os.open(profile, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
                json.dump(settings, stream)
            env["SD_PROFILE_PATH"] = str(profile)
        process = subprocess.run(
            ["node", str(root / "node_modules/@playwright/test/cli.js"), "test",
             "--config", str(Path(__file__).with_name("finance-playwright.config.cjs"))],
            env=env, capture_output=True, text=True, timeout=480, check=False,
        )
        if process.stdout.strip():
            print(process.stdout.strip())
        if process.returncode or not result.is_file():
            raise ValueError(f"Weryfikacja faktury przez Playwright zakończyła się kodem {process.returncode}.")
        return json.loads(result.read_text(encoding="utf-8"))


def check_samples(modes, *, dynamic=False):
    """Read-only checks executed on Postman using its installed fixture validators."""
    import json
    import sd_fixture as sd
    path = sd.DEFAULT_CONFIG
    issues = []
    groups = [
        ("statements", {"statement", "statement-types"}, sd.prepare_statements),
        ("integrations", {"radix-forms", "arisco-forms"}, sd.prepare_integrations),
        ("delivery", {"delivery-confirmation"}, lambda p, _: sd.prepare_delivery(p)),
        ("station-document", {"document", "station-documents"}, lambda p, _: sd.prepare_station_document(p)),
    ]

    def transfer(p, selected):
        sample = json.loads(p.with_name(p.stem + "-transfer.json").read_text(encoding="utf-8"))
        if not sd.nonempty_fields(sample, "recipient_station", "recipient_user_id"):
            raise ValueError
        if "case-transfer" in selected and not sd.nonempty_fields(sample, "source_manager_station"):
            raise ValueError

    groups.append(("transfer", {"case-transfer", "case-transfer-invalid"}, transfer))
    for suffix, required, validate in groups:
        selected = modes & required
        if selected:
            name = path.stem + "-" + suffix + ".json"
            if dynamic and suffix != "integrations" and not path.with_name(name).is_file():
                # No data writes during CHECK_ONLY. The UI step runs only in the full execution.
                continue
            try:
                validate(path, selected)
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                issues.append([sorted(selected), "Brak lub błędna próbka " + name])
    pdf = modes & {"attachments", "attachment", "pdf-upload"}
    if pdf:
        try:
            sd.read_pdf(path, sd.read_config(path, True))
        except (OSError, ValueError, TypeError, KeyError):
            issues.append([sorted(pdf), "Sprawdź plik PDF i jego sumę kontrolną."])
    folders = modes & {"folders-all", "folders-filter"}
    if folders:
        cfg = sd.read_config(path, False)
        try:
            rows = sd.client(cfg)("lista-podteczek")
        except (OSError, ValueError):
            rows = None
        if not isinstance(rows, list) or not rows or not all(
                sd.nonempty_fields(r, "sprawa_id", "symbol", "sprawa_tytul") for r in rows):
            issues.append([sorted(folders), "Brak poprawnej listy podteczek na stanowisku."])
        elif "folders-filter" in folders:
            try:
                sd.folder_filter(rows, cfg["jrwa"])
            except ValueError as error:
                issues.append([["folders-filter"], str(error)])
    return issues


def preflight(host, mapped, settings):
    if settings:
        print("Podgląd nie tworzy danych. Podczas wykonania sprawdzamy stanowiska, DKP, DKW, "
              "OSW_1 i dokumenty integracji zależnie od wybranych przypadków.")
    code = inspect.getsource(check_samples) + """
import json, sys, sd_fixture as sd
profile, modes = json.load(sys.stdin)
if profile:
    sd.configure_runtime(profile, sd.DEFAULT_CONFIG)
print(json.dumps(check_samples(set(modes), dynamic=bool(profile))))
"""
    command = (f'cd "$HOME/postman/api-tests/current" && exec env SD_INSTANCE={INSTANCE} '
               'python3 -B -c ' + shlex.quote(code))
    modes = [CASES[tc][0] for tc in mapped]
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10",
         "--", host, command], input=json.dumps([settings, modes]), text=True, capture_output=True, timeout=45)
    if result.returncode:
        raise ValueError("Nie udało się odczytać danych kontrolnych na Postmanie.")
    issues = json.loads(result.stdout)
    if not isinstance(issues, list):
        raise ValueError("Nieprawidłowy wynik kontroli próbek.")
    for group, message in issues:
        print(", ".join(f"TC-{tc}" for tc in mapped if CASES[tc][0] in group), message, flush=True)
    if issues:
        print("Braki lokalne dotyczą tylko wymienionych prób. Pozostałe testy mogą działać.")
    return issues


def integration_case(system, code):
    """Create only for an active dictionary entry with three empty years."""
    import sd_fixture as sd
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    path = sd.DEFAULT_CONFIG
    if path.with_name(path.stem + "-integrations.json").exists():
        return None
    cfg = sd.read_config(path, False)
    get = sd.client(cfg)
    forms = get(system + "-lista-formularzy")
    if not isinstance(forms, list) or [f.get("desc") for f in forms if f.get("code") == code] != [
            "Deklaracja wysokości opłaty za gospodarowanie odpadami komunalnymi"]:
        return None
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    # Never compensate for HTTP errors, malformed replies or partially configured documents by writing.
    for year in range(now.year, now.year - 3, -1):
        rows = get(system + "-lista-dokumentow", kod_formularza=code, data_rejestracji_od=f"{year}-01-01",
                   data_rejestracji_do=min(f"{year}-12-31", now.date().isoformat()))
        if rows != []:
            return None
    title, _ = sd.case_titles(cfg["jrwa"], [], set())
    deadline = (now + timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S")
    http, body = sd.post_new_case(cfg, title, deadline)
    case = body.get("data")
    if http != 200 or body.get("code") != 200 or not sd.nonempty_fields(case, "id", "symbol"):
        raise ValueError("Brak potwierdzenia utworzenia sprawy integracji.")
    cid = str(case["id"])
    if not cid.isdecimal() or int(cid) < 1:
        raise ValueError("Brak ID sprawy integracji.")
    saved = get("szczegoly-sprawy", sprawa_id=cid, czy_lista_dokumentow="false",
                czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
    expected = dict(sprawa_id=cid, symbol=case["symbol"], stanowisko_id=cfg["station"],
                    jrwa_symbol=cfg["jrwa"], tytul_sprawy=title)
    if not all(str(saved.get(k)) == v for k, v in expected.items()):
        raise ValueError("Niezgodna sprawa lub stanowisko integracji.")
    return {"id": cid, "symbol": case["symbol"]}


def verify_integration(system, code, case, document):
    import sd_fixture as sd
    from datetime import datetime
    from zoneinfo import ZoneInfo
    get = sd.client(sd.read_config(sd.DEFAULT_CONFIG, False))

    def own(endpoint, **filters):
        rows = get(endpoint, **filters)
        if endpoint != system + "-lista-dokumentow":
            return rows
        return [r for r in rows if str(r["dokument_id"]) == str(document["id"])]

    sample = sd.find_integration_document(own, system, code, datetime.now(ZoneInfo("Europe/Warsaw")).date())
    return (sample["document_symbol"] == document["symbol"] and str(sample["case_id"]) == case["id"]
            and sample["case_symbol"] == case["symbol"])


def integration_remote(host, settings, operation, *args):
    code = inspect.getsource(operation) + """
import json, sys, sd_fixture as sd
settings, args = json.load(sys.stdin)
sd.configure_runtime(settings, sd.DEFAULT_CONFIG)
print(json.dumps(""" + operation.__name__ + """(*args)))
"""
    command = (f'cd "$HOME/postman/api-tests/current" && exec env SD_INSTANCE={INSTANCE} '
               'python3 -B -c ' + shlex.quote(code))
    process = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "--", host, command],
        input=json.dumps([settings, args]), capture_output=True, text=True, timeout=100, check=True)
    return json.loads(process.stdout)


INTEGRATIONS = {4887: ("radix", "GKEP"), 4889: ("arisco", "DEK_ODP")}


def prepare_integration(host, settings, tc):
    system, code = INTEGRATIONS[tc]
    case = integration_remote(host, settings, integration_case, system, code)
    if not case:
        return
    print(system, "— własna sprawa", case["symbol"], "ID", case["id"], flush=True)
    doc = live_samples(host, [tc], settings, integration=dict(case, system=system, code=code)).get("integration")
    if not doc:
        raise ValueError("Nie potwierdzono przypisania formularza do sprawy.")
    print(system, "— dołączono", doc["symbol"], "ID", doc["id"], flush=True)
    if integration_remote(host, settings, verify_integration, system, code, case, doc) is not True:
        raise ValueError("API nie potwierdziło powiązania dokumentu.")


def live_samples(host, selected, settings, *, integration=None, check_forms=False):
    wanted = set(selected) & {4865, 4890, 4881, 4882, 4885, 4876, 4878}
    if integration or check_forms:
        wanted = set(selected) & INTEGRATIONS.keys()
    if not wanted or not settings:
        return {}
    # Do not create additional synthetic people or query DKW when explicit data exists.
    for suffix, cases in (("statements", {4876, 4878}), ("delivery", {4885})):
        if not wanted.intersection(cases):
            continue
        try:
            check = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "--", host,
                 f'test -f "$HOME/postman/api-tests/config/{INSTANCE}-{suffix}.json"'],
                capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return {}
        if check.returncode == 0:
            wanted -= cases
    if not wanted:
        return {}
    root = Path(os.environ.get("EZD_PLAYWRIGHT_ROOT", "/opt/ezd-playwright-ts"))
    with TemporaryDirectory(prefix="sd-check-") as directory:
        result = Path(directory) / "samples.json"
        env = {**os.environ, "SD_INSTANCE": INSTANCE, "BASE_URL": TARGET,
               "SD_LIVE_FILE": str(result), "SD_ROLE": settings["SD_ROLE"],
               "SD_STATION": settings["SD_STATION"], "SD_JRWA": settings["SD_JRWA"],
               "SD_LIVE_CASES": ",".join(map(str, sorted(wanted))),
               "SD_FINANCE_ARTIFACTS": str(Path(directory) / "artifacts")}
        env["SD_CHECK_FORMS"] = "1" if check_forms else "0"
        if integration:
            env["SD_INTEGRATION_CASE"] = json.dumps(integration)
        try:
            # Stop the Playwright worker as well as the CLI before removing its private directory.
            cmd = ["node", str(root / "node_modules/@playwright/test/cli.js"), "test",
                   "--config", str(Path(__file__).with_name("finance-playwright.config.cjs"))]
            with subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  start_new_session=True) as process:
                try:
                    process.wait(timeout=160)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    print("Limit przygotowania", sorted(wanted), "— zachowuję tylko potwierdzone próbki.", flush=True)
            data = json.loads(result.read_text(encoding="utf-8"))
            line = data.pop("failureLine", None)
            if type(line) is int:
                print(f"Przygotowanie {sorted(wanted)}: finance-smoke.spec.cjs:{line}", flush=True)
            for stage in data.pop("issues", []):
                if stage in ("kancelaria", "DKP", "OSW_1", "przekazanie", "integracja"):
                    print(f"Przygotowanie eZD — nieudany etap: {stage}", flush=True)
            issue = data.pop("deliveryIssue", None)
            if issue:
                print("TC-4885:", issue, flush=True)
            print("Dane z eZD:", sorted(data))
            return data
        except (OSError, ValueError, subprocess.SubprocessError):
            print("Nie udało się przygotować danych w eZD. Sprawdzam dostępne próbki.")
            return {}


def execute_remote(host, selected, evidence=None, settings=None, *, smoke=False):
    command = f'exec env SD_INSTANCE={INSTANCE} python3 "$HOME/postman/api-tests/current/run-postman.py"'
    if settings:
        command += " --profile-stdin"
    if smoke:
        command += " --smoke"
    remaining = [tc for tc in selected if smoke or tc not in FINANCE_CASES]
    finance = [tc for tc in selected if not smoke and tc in FINANCE_CASES]
    command += " " + " ".join(CASES[tc][0] for tc in remaining)
    try:
        records = {}
        if remaining:
            unconfirmed = set()
            needed = set() if smoke else set(remaining) & INTEGRATIONS.keys()
            forms = live_samples(host, needed, settings, check_forms=True).get("forms", {}) if needed and settings else {}
            if forms:
                print("Aktywne formularze:", forms["active"], "włączone teraz:", forms["changed"], flush=True)
            live = {}
            for group in ({4876, 4878}, {4885, 4881, 4882}, {4865, 4890}):
                requested = set() if smoke else group.intersection(remaining)
                if requested:
                    live.update(live_samples(host, requested, settings))
            for tc, (_, code) in INTEGRATIONS.items():
                if settings and tc in needed:
                    if INTEGRATIONS[tc][0] + "_forms" not in forms.get("active", []):
                        print(f"TC-{tc}: nie potwierdzono ustawień {code}. Sprawdzam istniejące dane.")
                        continue
                    try:
                        prepare_integration(host, settings, tc)
                    except (OSError, ValueError, subprocess.SubprocessError):
                        unconfirmed.add(str(tc))
                        print(f"TC-{tc}: brak potwierdzenia przygotowania lub powiązania {code}.")
            process = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                 "-o", "ConnectTimeout=10", "--", host, command],
                input=json.dumps(dict(settings, LIVE=live)) if settings else "", capture_output=True, text=True, timeout=600, check=False,
            )
            if process.stderr.strip():
                print(process.stderr.strip())
            if process.returncode:
                raise ValueError(f"Wykonanie API na Postmanie zakończyło się kodem {process.returncode}.")
            records = json.loads(process.stdout)
            for key in unconfirmed:
                if records.get(key, {}).get("outcome") == "PASS":
                    records[key] = {"outcome": "BLOCKED"}
        if finance and isinstance(records, dict):
            try:
                records.update(execute_finance(host, finance, settings))
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                print(f"Finanse: {error}. Zachowano wyniki pozostałych metod.")
                records.update({str(tc): {"outcome": "BLOCKED"} for tc in finance})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"Nie udało się wykonać pakietu na Postmanie ({type(error).__name__}).") from None
    if not isinstance(records, dict) or set(records) != {str(tc) for tc in selected}:
        raise ValueError("Odpowiedź Postmana nie odpowiada zakresowi TR.")
    results = {}
    for tc, record in records.items():
        if not isinstance(record, dict):
            raise ValueError("Nieprawidłowy format wyniku z Postmana.")
        outcome = record.get("outcome")
        if (smoke and outcome == "SKIP" and int(tc) in {4876, 4878, 4881, 4882, 4883, 4884, 4887, 4889}
                and isinstance(record.get("reason"), str) and record["reason"].strip()):
            results[int(tc)] = None
            continue
        if outcome == "BLOCKED":
            results[int(tc)] = None
            continue
        http, passed, total = (record.get(field) for field in ("http", "passed", "total"))
        expected = 6 if CASES[int(tc)][0] == "person-cases-separated" else 3
        expected_http = 500 if CASES[int(tc)][0] == "case-transfer-invalid" else 200
        if (outcome not in {"PASS", "FAIL"} or
                not all(type(value) is int for value in (http, passed, total)) or
                not 100 <= http <= 599 or not 0 <= passed <= total or
                (outcome == "PASS" and (http, passed, total) != (expected_http, expected, expected))):
            raise ValueError("Nieprawidłowy wynik z Postmana.")
        duration = record.get("duration")
        if duration is not None and (type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0):
            raise ValueError("Nieprawidłowy czas wykonania z Postmana.")
        checks = record.get("checks", [])
        if not isinstance(checks, list) or len(checks) > total or not all(
            isinstance(check, dict) and isinstance(check.get("endpoint"), str)
            and re.fullmatch(r"[a-z0-9-]{1,80}", check["endpoint"])
            and check.get("method", "GET") in {"GET", "POST"}
            and check.get("namespace", "api/sd") in {"api/sd", "dokument"}
            and isinstance(check.get("name"), str) and 0 < len(check["name"]) <= 200
            and check["name"].isprintable() and type(check.get("passed")) is bool
            for check in checks
        ):
            raise ValueError("Nieprawidłowy opis asercji z Postmana.")
        if smoke and outcome == "PASS" and (len(checks) != total or not all(c["passed"] for c in checks)):
            raise ValueError("Brak pełnego potwierdzenia asercji SMOKE.")
        results[int(tc)] = (outcome, http, passed, total, duration, checks)
    if evidence is not None:
        evidence.update(records)
    return results


def build_comment(run_id, tc, execution_id, case_id, outcome, http, passed, total, duration, checks=()):
    lines = [
        "[RAV / Postman SD]",
        f"Test Run ID: {run_id}",
        f"Test Case ID: {tc}",
        f"TestExecution ID: {execution_id}",
        f"Przypadek API: {case_id}",
        f"Instancja: {TARGET}",
        f"Wynik automatyczny: {outcome}",
    ]
    if outcome == "FAIL":
        step = "Odpowiedź HTTP" if http != 200 else "Asercje odpowiedzi"
        lines.append(f"Nieudany krok: {step}")
    lines.append(f"HTTP {http}, asercje {passed}/{total}.")
    if duration is not None:
        lines.append(f"Czas wykonania: {duration:.1f} s")
    if checks:
        lines += ["Sprawdzenia API"]
        lines.extend(f'- {"PASS" if check["passed"] else "FAIL"} | {check.get("method", "GET")} '
                     f'/api.php/{check.get("namespace", "api/sd")}/{check["endpoint"]} | {check["name"]}'
                     for check in checks)
    if outcome == "PASS":
        lines.append("Test zakończony pomyślnie.")
    elif not any(not check["passed"] for check in checks):
        lines.append("Przyczyna: nieustalona automatycznie.")
    return "\n".join(lines)


def selection(rpc, run_id, publish, replay):
    if publish and replay:
        raise ValueError("Powtórzenie całego TR wymaga wyłączenia zapisu do Kiwi.")
    test_runs = rpc.TestRun.filter({"id": run_id})
    if len(test_runs) != 1 or test_runs[0]["plan"] != PLAN_ID:
        raise ValueError(f"TR-{run_id} musi należeć do planu API-EZD #{PLAN_ID}.")

    executions = rpc.TestExecution.filter({"run": run_id})
    if not executions:
        print(f"TR-{run_id} nie zawiera wykonań.")
        return [], []
    selected = [execution for execution in executions if replay or execution["status"] == IDLE]
    mapped = [execution["case"] for execution in selected if execution["case"] in CASES]
    print(f"TR-{run_id}, {TARGET}, zapis do Kiwi: {publish}, wybrano {len(mapped)} z {len(executions)}.", flush=True)
    if not mapped:
        print("Brak zmapowanych wykonań IDLE. Sprawdź skład TR i statusy w Kiwi.")
        return [], []
    if len(mapped) != len(set(mapped)):
        raise ValueError("Wybrany TR zawiera powtórzone wykonania tego samego przypadku API SD.")

    return selected, mapped


def blocked_reason(record):
    for request in reversed(record.get("requests", [])):
        method, endpoint, http = (request.get(k) for k in ("method", "endpoint", "http"))
        if (method in ("GET", "POST") and isinstance(endpoint, str)
                and re.fullmatch(r"[a-z0-9-]{1,80}", endpoint) and type(http) is int and http != 200):
            return f"{method} /api.php/api/sd/{endpoint} — HTTP {http}"
    return "Sprawdź dane, połączenie i dostęp API."


def run(rpc, run_id, publish, host, *, report=None, replay=False, settings=None, smoke=False):
    if smoke:
        replay = True
    selected, mapped = selection(rpc, run_id, publish, replay)
    if not mapped:
        return 2
    if smoke:
        evidence = {}
        results = execute_remote(host, mapped, evidence, settings, smoke=True)
        if report:
            report(selected, evidence)
        methods = {(check.get("method", "GET"), check["endpoint"])
                   for row in evidence.values() if row["outcome"] == "PASS"
                   for check in row["checks"] if check.get("namespace", "api/sd") == "api/sd"}
        print(f"SMOKE: {len(methods)} unikalnych metod SD z zaliczonymi asercjami.")
        for verb, name in sorted(methods):
            print("SMOKE PASS", verb, name)
    elif report is None:
        results = execute_remote(host, mapped, settings=settings)
    else:
        evidence = {}
        try:
            results = execute_remote(host, mapped, evidence, settings)
        finally:
            report(selected, evidence)
    exit_code = 0 if mapped else 2
    for execution in selected:
        tc = execution["case"]
        if tc not in CASES:
            print(f"TC-{tc}: brak mapowania API SD.")
            exit_code = max(exit_code, 2)
            continue
        execution_id = execution["id"]
        _, case_id = CASES[tc]
        result = results[tc]
        if smoke and evidence[str(tc)]["outcome"] == "SKIP":
            print(f"TC-{tc}: POMINIĘTY — {evidence[str(tc)]['reason']}")
            continue
        if smoke and evidence[str(tc)].get("empty"):
            print(f"TC-{tc}: pusta lista, sprawdzono kontrakt odpowiedzi.")
        if result is None:
            reason = blocked_reason(evidence[str(tc)]) if smoke else "Sprawdź konfigurację, połączenie i dostęp API."
            print(f"TC-{tc}: zablokowany — {reason}")
            exit_code = max(exit_code, 2)
            continue
        outcome, http, passed, total, duration, checks = result
        print(f"TC-{tc}: {outcome}, HTTP {http}, asercje {passed}/{total}.")
        if outcome == "FAIL":
            exit_code = max(exit_code, 1)
        if not publish:
            continue

        fresh = rpc.TestExecution.filter({"id": execution_id})
        if len(fresh) != 1 or any(fresh[0][field] != expected for field, expected in (
            ("run", run_id), ("case", tc), ("status", IDLE),
        )):
            print(f"TC-{tc}: zapis pominięty, wykonanie zmieniło się od odczytu.")
            exit_code = max(exit_code, 2)
            continue
        try:
            rpc.TestExecution.update(execution_id, {"status": PASSED if outcome == "PASS" else FAILED})
            rpc.TestExecution.add_comment(
                execution_id, build_comment(run_id, tc, execution_id, case_id, outcome, http, passed, total, duration,
                                            checks),
            )
        except Exception:
            print(f"TC-{tc}: błąd zapisu wyniku. Sprawdź TE-{execution_id} przed ponowieniem.")
            return 2
    if smoke and not methods:
        return 2
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=int)
    parser.add_argument("--publish", action="store_true", help="zapisuj wyniki wyłącznie do wykonań IDLE")
    parser.add_argument("--postman-host", default="postman", help="zaufany alias SSH serwera Postmana")
    args = parser.parse_args()
    if args.run_id < 1:
        parser.error("Numer TR musi być dodatni.")
    try:
        from tcms_api import TCMS

        return run(TCMS().exec, args.run_id, args.publish, args.postman_host)
    except ValueError as error:
        print(error)
    except Exception as error:
        print(f"Błąd połączenia lub odczytu Kiwi ({type(error).__name__}).")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
