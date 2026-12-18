#!/usr/bin/env python3
"""Run mapped, pending SD executions from one Kiwi test run."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from sd_fixture import DEFAULT_CONFIG, ORIGIN, prepare

PLAN_ID = 71
IDLE, PASSED, FAILED = 1, 4, 5
TARGET = ORIGIN
RUNNER = Path(__file__).with_name("run-case-read.cjs")
SYSTEM_CA = Path("/etc/ssl/certs/ca-certificates.crt")
CASES = {
    4862: ("list", "API-SD-LISTA-001"),
    4863: ("details", "API-SD-SZCZEGOLY-001"),
    4864: ("documents", "API-SD-DOKUMENTY-001"),
    4865: ("document", "API-SD-DOKUMENT-001"),
    4866: ("attachments", "API-SD-ZALACZNIKI-001"),
    4867: ("attachment", "API-SD-PLIK-001"),
}


def execute(mode, case_id, fixture=None):
    env = {**os.environ, **(fixture or {}), "EZD_BASE_URL": TARGET}
    if SYSTEM_CA.is_file():
        env.setdefault("NODE_EXTRA_CA_CERTS", str(SYSTEM_CA))
    try:
        process = subprocess.run(
            ["node", str(RUNNER), mode, "--json"],
            env=env,
            capture_output=True, text=True, timeout=60, check=False,
        )
        result = json.loads(process.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    status = result.get("outcome") if isinstance(result, dict) else None
    if status not in {"PASS", "FAIL"} or result.get("caseId") != case_id:
        return None
    if process.returncode != (0 if status == "PASS" else 1):
        return None
    total, passed, http = (result.get(key) for key in ("totalAssertions", "passedAssertions", "httpStatus"))
    if not all(type(value) is int for value in (total, passed, http)):
        return None
    if not 100 <= http <= 599 or not 0 <= passed <= total:
        return None
    if status == "PASS" and (http != 200 or passed != 3 or total != 3):
        return None
    return status, http, passed, total


def run(rpc, run_id, publish, config=None):
    test_runs = rpc.TestRun.filter({"id": run_id})
    if len(test_runs) != 1 or test_runs[0]["plan"] != PLAN_ID:
        raise ValueError(f"TR-{run_id} musi należeć do planu API-EZD #{PLAN_ID}.")

    executions = rpc.TestExecution.filter({"run": run_id})
    if not executions:
        print(f"TR-{run_id} nie zawiera wykonań.")
        return 2
    selected = [execution for execution in executions if execution["status"] == IDLE]
    mapped = [execution["case"] for execution in selected if execution["case"] in CASES]
    if len(mapped) != len(set(mapped)):
        raise ValueError("Wybrany TR zawiera powtórzone wykonania tego samego przypadku API SD.")

    fixture = None
    if config is not None and mapped:
        fixture = prepare(config, {CASES[tc][0] for tc in mapped})
        print("Wylosowana sprawa kontrolna: " + fixture["SD_CASE_SYMBOL"])
    exit_code = 0 if mapped else 2
    for execution in selected:
        tc = execution["case"]
        if tc not in CASES:
            print(f"TC-{tc}: brak mapowania API SD.")
            exit_code = max(exit_code, 2)
            continue
        execution_id = execution["id"]
        mode, case_id = CASES[tc]
        result = execute(mode, case_id, fixture)
        if result is None:
            print(f"TC-{tc}: zablokowany — sprawdź konfigurację, połączenie i dostęp API.")
            exit_code = max(exit_code, 2)
            continue
        outcome, http, passed, total = result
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
            rpc.TestExecution.add_comment(execution_id, f"{case_id} | {TARGET} | {outcome} | HTTP {http} | {passed}/{total} asercji.")
        except Exception:
            print(f"TC-{tc}: błąd zapisu wyniku. Sprawdź TE-{execution_id} przed ponowieniem.")
            return 2
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=int)
    parser.add_argument("--publish", action="store_true", help="zapisuj wyniki wyłącznie do wykonań IDLE")
    parser.add_argument("--config", type=Path, help="lokalna konfiguracja olcom2")
    args = parser.parse_args()
    if args.run_id < 1:
        parser.error("Numer TR musi być dodatni.")
    config = args.config or (DEFAULT_CONFIG if DEFAULT_CONFIG.is_file() else None)
    try:
        from tcms_api import TCMS

        return run(TCMS().exec, args.run_id, args.publish, config)
    except ValueError as error:
        print(error)
    except Exception as error:
        print(f"Błąd połączenia lub odczytu Kiwi ({type(error).__name__}).")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
