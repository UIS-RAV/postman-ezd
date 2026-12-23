#!/usr/bin/env python3
"""Execute local SD API cases without connecting to Kiwi."""
import argparse
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from sd_fixture import (
    DEFAULT_CONFIG, ORIGIN, prepare, prepare_delivery, prepare_folders, prepare_integrations,
    prepare_person_cases, prepare_station_document, registered_document, prepare_statements, seed,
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


from sd_fixture import REQUESTS, client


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
    if status == "BLOCKED" and result.get("caseId") == case_id:
        REQUESTS.extend(result.get("requests", []))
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


def probe(path, mode, document, cache):
    """Probe only the wire contract. Never turn this into a reference-case PASS."""
    if mode not in INTEGRATION_MODES | {"folders-all", "folders-filter", "station-documents", "delivery-confirmation"}:
        return "missing"
    if mode == "delivery-confirmation" and not document:
        return "no-document"
    config = read_config(path, False)
    get = client(config)
    today = datetime.now(ZoneInfo("Europe/Warsaw")).date().isoformat()
    if mode in INTEGRATION_MODES:
        system, kind = mode.split("-")
        if system not in cache:
            rows = get(system + "-lista-formularzy")
            if not isinstance(rows, list) or not all(isinstance(r, dict) and all(
                    isinstance(r.get(k), str) and r[k].strip() for k in ("code", "desc")) for r in rows):
                return "invalid"
            cache[system] = rows
        rows = cache[system]
        if kind == "documents":
            if not rows:
                return "no-form"
            code = rows[0]["code"]
            rows = get(system + "-lista-dokumentow", kod_formularza=code,
                       data_rejestracji_od=today, data_rejestracji_do=today)
            if not isinstance(rows, list) or not all(isinstance(r, dict) and r.get("kod_formularza") == code
                    and str(r.get("dokument_data_rejestracji", ""))[:10] == today for r in rows):
                return "invalid"
    elif mode == "station-documents":
        rows = get("lista-dokumentow-przekazanych-na-stanowisko",
                   data_utworzenia_od=today, data_utworzenia_do=today)
    elif mode == "delivery-confirmation" and document:
        rows = get("potwierdzenia-dostarczenia", **{"dokumenty[0]": document, "shipments": 1})
    elif mode in {"folders-all", "folders-filter"}:
        params = {"jrwa": config["jrwa"], "rok": today[:4]} if mode == "folders-filter" else {}
        rows = get("lista-podteczek" if params else "lista-wszystkich-podteczek", **params)
    else:
        return "missing"
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return "invalid"
    return "rows" if rows else "empty"


# These scenarios need an independent reference, or a controlled recipient.
# SMOKE never reuses a saved local ID to mutate an existing document.
SMOKE_SKIP = {
    4876: "Brak wzorca zgody OSW_1. Pusty wynik sprawdza TC-4877.",
    4878: "Potrzebne są zgoda i rezygnacja z DKP.",
    4881: "Wymagany znany odbiorca i stanowisko kierownika.",
    4882: "Brak potwierdzonego stanowiska odbiorcy.",
    4883: "Opis wymaga własnej faktury w obiegu.",
    4884: "Opłacenie wymaga własnej faktury w obiegu.",
}


def smoke_read(tc, config, sample, forms):
    """Check only the API contract for lists that can legitimately be empty."""
    get = client(config)
    today = datetime.now(ZoneInfo("Europe/Warsaw")).date().isoformat()
    params = {}
    if tc == 4865:
        endpoint = "szczegoly-dokumentu"
        data = get(endpoint, dokument_id=sample["SD_DOCUMENT_ID"],
                   czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
        valid = (isinstance(data, dict) and str(data.get("dokument_id")) == sample["SD_DOCUMENT_ID"]
                 and data.get("dokument_tytul") == sample["SD_DOCUMENT_TITLE"]
                 and isinstance(data.get("sprawy"), list) and len(data["sprawy"]) == 1
                 and str(data["sprawy"][0].get("sprawa_id")) == sample["SD_CASE_ID"])
        label = "ID i tytuł własnego pisma SD oraz ID jego sprawy"
    else:
        if tc in (4870, 4871):
            endpoint = "lista-wszystkich-podteczek" if tc == 4870 else "lista-podteczek"
            if tc == 4871:
                params = dict(jrwa=config["jrwa"], rok=today[:4])
            fields = ("sprawa_id", "symbol", "sprawa_tytul")
        elif tc == 4885:
            endpoint = "potwierdzenia-dostarczenia"
            params = {"dokumenty[0]": sample["SD_DOCUMENT_ID"], "shipments": 1}
            fields = ("id", "kod_przesylki", "numer_rkw")
        elif tc == 4890:
            endpoint = "lista-dokumentow-przekazanych-na-stanowisko"
            params = dict(data_utworzenia_od=today, data_utworzenia_do=today)
            fields = ("dokument_id", "dokument_tytul")
        else:
            system = "radix" if tc in (4886, 4887) else "arisco"
            if tc in (4886, 4888):
                endpoint = system + "-lista-formularzy"
                fields = ("code", "desc")
            else:
                endpoint = system + "-lista-dokumentow"
                if system not in forms:
                    forms[system] = get(system + "-lista-formularzy")
                if forms[system] == []:
                    return {"outcome": "SKIP", "reason": "Brak formularza " + system + " do filtrowania dokumentów."}
                code = forms[system][0]["code"]
                if not isinstance(code, str) or not code.strip():
                    raise ValueError("Brak kodu formularza")
                params = dict(kod_formularza=code, data_rejestracji_od=today, data_rejestracji_do=today)
                fields = ("dokument_id", "kod_formularza", "dokument_data_rejestracji")
        data = get(endpoint, **params)
        valid = isinstance(data, list) and all(isinstance(row, dict) and all(k in row for k in fields)
                                              for row in data)
        if valid and tc in (4886, 4888):
            valid = all(all(isinstance(row[k], str) and row[k].strip() for k in fields) for row in data)
            if valid:
                forms[system] = data
        if valid and tc in (4887, 4889):
            valid = all(row["kod_formularza"] == code and str(row["dokument_data_rejestracji"])[:10] == today
                        for row in data)
        if valid and tc == 4885:
            valid = all(str(row["id"]) == sample["SD_DOCUMENT_ID"] for row in data)
        label = ("Pusta lista – tylko kontrakt odpowiedzi, bez danych wzorcowych" if data == []
                 else "Lista i pola: " + ", ".join(fields))
    checks = [{"method": "GET", "endpoint": endpoint, "name": label, "passed": passed}
              for label, passed in (("HTTP 200", True), ("JSON, kod biznesowy 200 i pole data", True), (label, valid))]
    return dict(outcome="PASS" if valid else "FAIL", http=200, passed=2 + int(valid), total=3,
                checks=checks, empty=data == [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modes", nargs="*")
    parser.add_argument("--smoke", action="store_true")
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
    if not args.smoke and modes & FINANCE_MODES and (not args.finance_document_id or args.finance_document_id < 1
                                  or not args.finance_document_title):
        parser.error("Próba finansowa wymaga ID i tytułu faktury utworzonej w bieżącym przebiegu.")
    fixtures, blocked, cache = {}, {}, {}
    preparation_requests = {}

    def prepare_group(group, loader):
        selected = modes & group
        if not selected:
            return
        REQUESTS.clear()
        try:
            values = loader(args.config, selected)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            reason = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else type(error).__name__
            print(f"Przygotowanie {sorted(selected)}: {reason}", file=sys.stderr)
            for mode in selected:
                blocked[mode] = reason
                preparation_requests[mode] = list(REQUESTS)
        else:
            for mode in selected:
                fixtures[mode] = values

    def partial_failure(affected, reason):
        for mode in affected & modes:
            blocked[mode] = reason
        print(f"Przygotowanie {sorted(affected & modes)}: {reason}", file=sys.stderr)

    smoke_reads = {4865, 4870, 4871, 4885, 4886, 4887, 4888, 4889, 4890}
    if args.smoke:
        # Only the selected profile, new API data and the local PDF are used.
        config = read_config(args.config, False)
        prepare_group(DOCUMENT_SUITE | PERSON_MODES | {"delivery-confirmation"}, lambda p, selected:
                      seed(p, include_person=bool(selected & PERSON_MODES), required=selected, failed=partial_failure))
        prepare_group({"person-cases", "person-cases-separated"}, prepare_person_cases)
        prepare_group({"person-cases-empty"}, prepare_person_cases)
        prepare_group({"folders-empty"}, prepare_folders)

        def empty_statement(path, _):
            blank = prepare_person_cases(path, {"person-cases-empty"})
            today = datetime.now(ZoneInfo("Europe/Warsaw")).date().isoformat()
            return dict(blank, SD_STATEMENT_ABSENT_PESEL=blank["SD_PERSON_CASE_EMPTY_PESEL"],
                        SD_STATEMENT_FROM=today, SD_STATEMENT_TO=today + " 23:59:59")
        prepare_group({"statement-empty"}, empty_statement)
    else:
        prepare_group({"document"}, lambda p, _: registered_document(p))
        prepare_group((DOCUMENT_SUITE - {"document"}) | PERSON_MODES, lambda p, selected:
                      seed(p, include_person=bool(selected & PERSON_MODES),
                           required=selected | ({"document"} if "delivery-confirmation" in modes else set()),
                           failed=partial_failure))
        prepare_group({"person-cases", "person-cases-separated"}, prepare_person_cases)
        prepare_group({"person-cases-empty"}, prepare_person_cases)
        for mode in sorted(modes & FOLDER_MODES):
            prepare_group({mode}, prepare_folders)
        for mode in sorted(modes & STATEMENT_MODES):
            prepare_group({mode}, prepare_statements)
        for mode in sorted(modes & INTEGRATION_MODES):
            prepare_group({mode}, prepare_integrations)
        prepare_group({"delivery-confirmation"}, lambda p, _: prepare_delivery(p))
        prepare_group({"station-documents"}, lambda p, _: prepare_station_document(p))
        document = next((v["SD_DOCUMENT_ID"] for v in fixtures.values() if v.get("SD_DOCUMENT_ID")), None)
        if ("delivery-confirmation" in blocked and not document and not (modes & (DOCUMENT_SUITE | PERSON_MODES))):
            try:
                from sd_fixture import create_control_document
                document = create_control_document(read_config(args.config, False))
            except (OSError, ValueError) as error:
                print(f"Przygotowanie dokumentu do potwierdzeń: {error}", file=sys.stderr)
    for tc, (mode, case_id) in CASES.items():
        if mode not in modes:
            continue
        fixture = fixtures.get(mode)
        if args.smoke:
            if tc in SMOKE_SKIP:
                results[str(tc)] = {"outcome": "SKIP", "reason": SMOKE_SKIP[tc]}
                continue
            if mode in blocked:
                results[str(tc)] = {"outcome": "BLOCKED", "requests": preparation_requests.get(mode, [])}
                continue
            if tc in smoke_reads:
                REQUESTS.clear()
                started = time.monotonic()
                try:
                    record = smoke_read(tc, config, fixture, cache)
                except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                    record = {"outcome": "BLOCKED"}
                    if REQUESTS:
                        last = REQUESTS[-1]
                        print(f"TC-{tc}: {last['endpoint']} HTTP {last.get('http')} kod {last.get('code')}", file=sys.stderr)
                results[str(tc)] = dict(record, requests=list(REQUESTS), duration=round(time.monotonic() - started, 1))
                continue
        if mode in blocked:
            REQUESTS.clear()
            try:
                status = probe(args.config, mode, document, cache)
            except (OSError, ValueError, TypeError, KeyError):
                status = "invalid"
            print(f"TC-{tc}: bez pełnej próbki, kontrola odpowiedzi: {status}", file=sys.stderr)
            results[str(tc)] = {"outcome": "BLOCKED", "probe": status, "requests": list(REQUESTS)}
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
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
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
