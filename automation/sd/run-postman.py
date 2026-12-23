#!/usr/bin/env python3
"""Execute local SD API cases without connecting to Kiwi."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from sd_fixture import (
    DEFAULT_CONFIG, ORIGIN, prepare, prepare_delivery, prepare_folders, prepare_integrations,
    prepare_person_cases, prepare_station_document, prepare_statements, seed,
    verify_case_create, verify_case_import, verify_case_transfer, verify_document_create, verify_finance,
    read_config, verify_pdf_upload, verify_person_add,
)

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
DOCUMENT_SUITE = {"list", "details", "documents", "document", "attachments", "attachment"}
CREATE_MODES = {"case-create", "document-create", "pdf-upload", "person-add"}
PERSON_MODES = {"people", "person"}
FOLDER_MODES = {"folders-all", "folders-filter", "folders-empty"}
PERSON_CASE_MODES = {"person-cases", "person-cases-separated", "person-cases-empty"}
STATEMENT_MODES = {"statement", "statement-empty", "statement-types"}
IMPORT_MODES = {"case-import", "case-import-repeat"}
TRANSFER_MODES = {"case-transfer", "case-transfer-invalid"}
FINANCE_MODES = {"finance-description", "finance-paid"}
INTEGRATION_MODES = {"radix-forms", "radix-documents", "arisco-forms", "arisco-documents"}


from sd_fixture import REQUESTS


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
    expected = 6 if mode == "person-cases-separated" else 3
    if status == "PASS" and (http != 200 or passed != expected or total != expected):
        return None
    REQUESTS.extend(result.get("requests", []))
    return status, http, passed, total, result.get("checks", [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modes", nargs="*")
    parser.add_argument("--invoice-data", action="store_true")
    parser.add_argument("--profile-stdin", action="store_true")
    parser.add_argument("--check-config", action="store_true")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--finance-document-id", type=int)
    parser.add_argument("--finance-document-title")
    args = parser.parse_args()
    if args.invoice_data:
        from seed_data import invoice_data
        print(json.dumps(invoice_data()))
        return 0
    if args.profile_stdin:
        from sd_fixture import configure_runtime, client
        try:
            configure_runtime(json.load(sys.stdin), args.config)
            if args.check_config:
                cfg = read_config(args.config, False)
                client(cfg)("lista-spraw", jrwa=cfg["jrwa"])
        except (OSError, KeyError, TypeError, ValueError):
            parser.error("Sprawdź profil API-PROFILE, token użytkownika, stanowisko, JRWA i CA na Postmanie.")
    if args.check_config:
        read_config(args.config, False)
        print(TARGET)
        return 0
    if not args.modes or not set(args.modes) <= {mode for mode, _ in CASES.values()}:
        parser.error("Wybierz przynajmniej jeden test z mapy API SD.")
    modes = set(args.modes)
    if len(args.modes) != len(modes):
        parser.error("Każdy tryb można wykonać tylko raz.")
    results = {}
    for group, suffix in [(STATEMENT_MODES, "statements"), (TRANSFER_MODES, "transfer"),
                          (INTEGRATION_MODES, "integrations"), ({"station-documents"}, "station-document"),
                          ({"delivery-confirmation"}, "delivery")]:
        sample = args.config.with_name(args.config.stem + "-" + suffix + ".json")
        if modes & group and not sample.is_file():
            for tc, (mode, _) in CASES.items():
                if mode in modes & group:
                    print(f"TC-{tc}: brak próbki {sample.name}.", file=sys.stderr)
                    results[str(tc)] = {"outcome": "BLOCKED"}
            modes -= group
    folder_modes = modes & FOLDER_MODES
    person_case_modes = modes & PERSON_CASE_MODES
    statement_modes = modes & STATEMENT_MODES
    finance_modes = modes & FINANCE_MODES
    if finance_modes and (not args.finance_document_id or args.finance_document_id < 1
                          or not args.finance_document_title):
        parser.error("Próba finansowa wymaga ID i tytułu faktury utworzonej w bieżącym przebiegu.")
    delivery_modes = modes & {"delivery-confirmation"}
    integration_modes = modes & INTEGRATION_MODES
    station_modes = modes & {"station-documents"}
    document_modes = (modes - FOLDER_MODES - PERSON_CASE_MODES - STATEMENT_MODES - IMPORT_MODES
                      - TRANSFER_MODES - FINANCE_MODES - delivery_modes - integration_modes - station_modes
                      - CREATE_MODES)
    include_person = bool(document_modes & PERSON_MODES)
    seed_fixture = include_person or DOCUMENT_SUITE <= document_modes
    try:
        fixture = prepare_folders(args.config, folder_modes) if folder_modes else {}
        if person_case_modes:
            fixture.update(prepare_person_cases(args.config, person_case_modes))
        if statement_modes:
            fixture.update(prepare_statements(args.config, statement_modes))
        if delivery_modes:
            fixture.update(prepare_delivery(args.config))
        if integration_modes:
            fixture.update(prepare_integrations(args.config, integration_modes))
        if station_modes:
            fixture.update(prepare_station_document(args.config))
        if document_modes:
            fixture.update(seed(args.config, include_person=include_person) if seed_fixture
                           else prepare(args.config, document_modes))
    except (OSError, ValueError) as error:
        print(f"Przygotowanie próbki SD: {error}", file=sys.stderr)
        return 2
    if seed_fixture:
        print(f'Utworzona próbka SD: sprawa {fixture["SD_CASE_SYMBOL"]} (ID {fixture["SD_CASE_ID"]}), '
              f'pismo {fixture["SD_DOCUMENT_SYMBOL"]} (ID {fixture["SD_DOCUMENT_ID"]}), '
              f'PDF ID {fixture["SD_ATTACHMENT_ID"]}', file=sys.stderr)
        if include_person:
            print(f'Interesant testowy ID {fixture["SD_PERSON_ID"]}', file=sys.stderr)
    elif document_modes:
        print("Wylosowana sprawa kontrolna: " + fixture["SD_CASE_SYMBOL"], file=sys.stderr)
    if "folders-filter" in folder_modes:
        print(f'Podteczki kontrolne: JRWA {fixture["SD_JRWA"]}, rok {fixture["SD_FOLDER_YEAR"]}',
              file=sys.stderr)
    if "person-cases-separated" in person_case_modes:
        print(f'Sprawy kontrolne interesantów: ID {fixture["SD_PERSON_CASE_A_ID"]} '
              f'i {fixture["SD_PERSON_CASE_B_ID"]}', file=sys.stderr)
    for tc, (mode, case_id) in CASES.items():
        if mode not in modes:
            continue
        REQUESTS.clear()
        start_ms = time.time_ns() // 1_000_000
        started = time.monotonic()
        if mode in IMPORT_MODES | TRANSFER_MODES | FINANCE_MODES | CREATE_MODES:
            try:
                if mode == "case-create":
                    result = verify_case_create(args.config)
                elif mode == "document-create":
                    result = verify_document_create(args.config)
                elif mode == "pdf-upload":
                    result = verify_pdf_upload(args.config)
                elif mode == "person-add":
                    result = verify_person_add(args.config)
                elif mode in IMPORT_MODES:
                    result = verify_case_import(args.config, repeat=mode == "case-import-repeat")
                elif mode in TRANSFER_MODES:
                    result = verify_case_transfer(args.config, invalid=mode == "case-transfer-invalid")
                else:
                    result = verify_finance(args.config, mode, args.finance_document_id, args.finance_document_title)
            except (OSError, ValueError) as error:
                print(f"TC-{tc}: {error}", file=sys.stderr)
                result = None
        else:
            result = execute(mode, case_id, fixture)
        duration = round(time.monotonic() - started, 1)
        if result is None:
            results[str(tc)] = {"outcome": "BLOCKED"}
        else:
            outcome, http, passed, total, checks = result
            results[str(tc)] = {"outcome": outcome, "http": http, "passed": passed, "total": total,
                                "duration": duration, "checks": checks}
        results[str(tc)].update(start=start_ms, stop=time.time_ns() // 1_000_000, requests=list(REQUESTS))
    print(json.dumps(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
