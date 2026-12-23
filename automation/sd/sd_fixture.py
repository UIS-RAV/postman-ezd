import base64
import hashlib
import json
import os
import re
import random
import ssl
import time
import stat
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from uuid import uuid4
from zoneinfo import ZoneInfo

from seed_data import make_pdf, INVOICE_SERVICES, add_person, case_titles, check_person, person_data, person_form

# One run-postman process handles one run. Never rely on a unique title.
_used_titles = set()
_reference_cases = set()

INSTANCE = os.environ.get("SD_INSTANCE", "olcom2")
if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", INSTANCE):
    raise ValueError("Niepoprawna nazwa instancji SD.")
ORIGIN = f"https://{INSTANCE}.dev.ezd"
DEFAULT_CONFIG = Path.home() / f"postman/api-tests/config/{INSTANCE}.json"
MAX_CASES = 10
MAX_DOCUMENTS = 10
MAX_RESPONSE = 16 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# One profile per worker process. Keep fixture paths bound to the selected host.
_runtime = None


def configure_runtime(raw, path):
    from seed_data import configuration
    global _runtime
    if path != DEFAULT_CONFIG or raw["EZD_INSTANCE"] != INSTANCE:
        raise ValueError("Profil nie odpowiada docelowej instancji SD.")
    key, token = raw["SD_TOKEN_ID"], raw["PROFILE_SECRET"]
    if key == "-":
        if token:
            raise ValueError("Nieoczekiwany token dla profilu lokalnego.")
    elif not re.fullmatch(f"ezd-api-{INSTANCE}-[A-Za-z0-9_-]+", key) or not token:
        raise ValueError("Brak właściwego poświadczenia Jenkins dla profilu SD.")
    if not re.fullmatch(r"[\w.-]{1,128}", raw["SD_STATION"]) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,32}", raw["SD_JRWA"]):
        raise ValueError("Niepoprawne stanowisko lub JRWA.")
    settings = dict(TOKEN=token, STATION=raw["SD_STATION"], JRWA=raw["SD_JRWA"])
    local = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if local and local.get("base_url", "https://olcom2.dev.ezd") != ORIGIN:
        raise ValueError("Inna instancja w konfiguracji próbek.")
    cfg = configuration(settings, path, read_config)
    cfg.update(case_title_prefix=local.get("case_title_prefix", "AUTO SD"),
               attachment_name=local.get("attachment_name", "zalacznik.pdf"),
               attachment_fixture=local.get("attachment_fixture", "proba-sd.pdf"),
               attachment_mime=local.get("attachment_mime", "application/pdf"))
    cfg["ca_cert"] = cfg["ca_cert"] or ssl.get_default_verify_paths().cafile
    if not cfg["ca_cert"]:
        raise ValueError("Brak certyfikatu CA dla SD.")
    cfg["live"] = raw.get("LIVE", {})
    _runtime = cfg


def read_config(path, needs_attachment):
    if _runtime is not None and path == DEFAULT_CONFIG:
        config = _runtime.copy()
        if needs_attachment:
            fixture = Path(config["attachment_fixture"]).expanduser()
            if not (path.parent / fixture).exists() and fixture == Path("proba-sd.pdf"):
                config["generated_pdf"] = make_pdf("Pismo testowe")
            pdf = config.get("generated_pdf") or (path.parent / fixture).read_bytes()
            if not pdf.startswith(b"%PDF-"):
                raise ValueError("Niepoprawny testowy PDF.")
            config["attachment_sha256"] = hashlib.sha256(pdf).hexdigest()
        return config
    with path.open(encoding="utf-8") as file:
        config = json.load(file)
    required = ["station", "jrwa", "case_title_prefix", "ca_cert", "token_file"]
    if needs_attachment:
        required += ["attachment_name", "attachment_mime", "attachment_fixture"]
    if not isinstance(config, dict):
        raise ValueError(f"Konfiguracja {INSTANCE} musi być obiektem JSON.")
    if config.get("base_url", "https://olcom2.dev.ezd") != ORIGIN:
        raise ValueError(f"Adres profilu nie odpowiada instancji {ORIGIN}.")
    missing = [key for key in required if not isinstance(config.get(key), str) or not config[key].strip()]
    if missing:
        raise ValueError(f"Brak pól w konfiguracji {INSTANCE}: " + ", ".join(missing))
    if len(config["case_title_prefix"].strip()) < 4:
        raise ValueError("Ustaw jednoznaczny prefiks tytułu spraw testowych (co najmniej 4 znaki).")
    config = {key: config[key].strip() for key in required}

    def local_path(key):
        value = Path(config[key]).expanduser()
        return value if value.is_absolute() else path.parent / value

    token_file = local_path("token_file")
    metadata = token_file.stat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
        raise ValueError("Plik tokenu SD musi być zwykłym plikiem dostępnym tylko właścicielowi (chmod 600).")
    token = token_file.read_text(encoding="utf-8").strip()
    if not token or any(char.isspace() for char in token):
        raise ValueError("Plik tokenu SD nie zawiera poprawnej pojedynczej wartości.")
    config["token"] = token
    config["ca_cert"] = str(local_path("ca_cert"))
    if needs_attachment:
        fixture = local_path("attachment_fixture")
        digest = hashlib.sha256()
        with fixture.open("rb") as file:
            for chunk in iter(lambda: file.read(65536), b""):
                digest.update(chunk)
        config["attachment_sha256"] = digest.hexdigest()
    return config


# Per-case evidence. Keep only field names, timings and numeric response metadata.
REQUESTS = []


def trace(method, endpoint, fields):
    event = {"method": method, "endpoint": endpoint, "parameters": sorted(fields)}
    REQUESTS.append(event)
    start = time.monotonic()

    def finish(http, payload=None):
        event.update(http=http, ms=round((time.monotonic() - start) * 1000))
        if isinstance(payload, dict):
            if type(payload.get("code")) is int:
                event["code"] = payload["code"]
            if isinstance(payload.get("data"), list):
                event["count"] = len(payload["data"])
    return finish


def client(config):
    context = ssl.create_default_context(cafile=config["ca_cert"])
    opener = build_opener(NoRedirect(), HTTPSHandler(context=context))

    def get(endpoint, **filters):
        url = f"{ORIGIN}/api.php/api/sd/{endpoint}?" + urlencode(
            {"stanowisko_id": config["station"], **filters}
        )
        request = Request(url, headers={"Accept": "application/json", "ezdtoken": config["token"]})
        finish = trace("GET", endpoint, ["stanowisko_id", *filters])
        try:
            with opener.open(request, timeout=15) as response:
                if response.status != 200:
                    raise ValueError(f"Odczyt próbki: {endpoint} zwrócił HTTP {response.status}.")
                body = response.read(MAX_RESPONSE + 1)
        except URLError as error:
            status = getattr(error, "code", None)
            finish(status)
            label = f"HTTP {status}" if status is not None else "błąd połączenia lub TLS"
            raise ValueError(f"Odczyt próbki: {endpoint}, {label}.") from None
        finish(response.status)
        if len(body) > MAX_RESPONSE:
            raise ValueError(f"Odczyt próbki: odpowiedź {endpoint} przekracza dozwolony rozmiar.")
        try:
            payload = json.loads(body)
        except ValueError:
            raise ValueError(f"Odczyt próbki: {endpoint} nie zwrócił poprawnego JSON.") from None
        finish(response.status, payload)
        if not isinstance(payload, dict) or payload.get("code") != 200 or "data" not in payload:
            raise ValueError(f"Odczyt próbki: {endpoint} nie potwierdził wyniku biznesowego 200.")
        return payload["data"]

    return get


def nonempty_fields(row, *fields):
    return isinstance(row, dict) and all(row.get(field) is not None and str(row[field]).strip() for field in fields)


def select_fixture(config, modes, get, shuffle=random.shuffle):
    needs_document = bool({"documents", "document", "attachments", "attachment"} & modes)
    needs_attachment = bool({"attachments", "attachment"} & modes)
    rows = get("lista-spraw", jrwa=config["jrwa"])
    if not isinstance(rows, list):
        raise ValueError("Odczyt próbki: lista-spraw nie zwróciła listy.")
    cases = [row for row in rows if nonempty_fields(row, "sprawa_id", "symbol", "sprawa_tytul")
             and isinstance(row["sprawa_tytul"], str)
             and row["sprawa_tytul"].startswith(config["case_title_prefix"])]
    shuffle(cases)

    inspected_documents = 0
    for case in cases[:MAX_CASES]:
        variables = {
            "NODE_EXTRA_CA_CERTS": config["ca_cert"],
            "SD_TOKEN": config["token"],
            "SD_STATION": config["station"],
            "SD_JRWA": config["jrwa"],
            "SD_CASE_ID": str(case["sprawa_id"]),
            "SD_CASE_SYMBOL": str(case["symbol"]),
            "SD_CASE_TITLE": case["sprawa_tytul"],
        }
        if not needs_document:
            return variables
        details = get("szczegoly-sprawy", sprawa_id=case["sprawa_id"], czy_lista_dokumentow="true",
                      czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
        if not isinstance(details, dict) or str(details.get("sprawa_id")) != str(case["sprawa_id"]):
            raise ValueError("Odczyt próbki: szczegóły zwróciły inną sprawę niż wylosowana.")
        documents = details.get("lista_dokumentow")
        if not isinstance(documents, list):
            raise ValueError("Odczyt próbki: szczegóły sprawy nie zawierały listy dokumentów.")
        eligible = [doc for doc in documents if nonempty_fields(doc, "dokument_id", "symbol", "dokument_tytul")]
        shuffle(eligible)
        for doc in eligible[:MAX_DOCUMENTS - inspected_documents]:
            inspected_documents += 1
            doc_vars = {
                "SD_DOCUMENT_ID": str(doc["dokument_id"]),
                "SD_DOCUMENT_SYMBOL": str(doc["symbol"]),
                "SD_DOCUMENT_TITLE": str(doc["dokument_tytul"]),
            }
            if not needs_attachment:
                return {**variables, **doc_vars}
            attachments = get("lista-zalacznikow-w-dokumencie", dokument_id=doc["dokument_id"])
            if not isinstance(attachments, list):
                raise ValueError("Odczyt próbki: lista załączników dokumentu nie zwróciła listy.")
            matches = [f for f in attachments if nonempty_fields(f, "file_id", "file_name")
                       and f["file_name"] == config["attachment_name"]]
            if len(matches) == 1:
                return {
                    **variables, **doc_vars,
                    "SD_ATTACHMENT_ID": str(matches[0]["file_id"]),
                    "SD_ATTACHMENT_NAME": config["attachment_name"],
                    "SD_ATTACHMENT_MIME": config["attachment_mime"],
                    "SD_ATTACHMENT_SHA256": config["attachment_sha256"],
                }
        if inspected_documents >= MAX_DOCUMENTS:
            break
    raise ValueError("Brak pasującej próbki w sprawach z ustawionym prefiksem, klasą JRWA i wymaganym plikiem.")


def prepare(path, modes):
    needs_attachment = bool({"attachments", "attachment"} & modes)
    config = read_config(path, needs_attachment)
    return select_fixture(config, modes, client(config))


def coordinates(row):
    parts = row["symbol"].split(".")
    return (parts[1], parts[-1]) if len(parts) >= 4 else (None, None)


def folder_filter(rows, preferred):
    years = {}
    for code, year in map(coordinates, rows):
        if code and re.fullmatch(r"[0-9]{4}", year):
            years.setdefault(code, set()).add(year)
    for code in sorted(years, key=lambda k: (k != preferred, k)):
        if len(years[code]) >= 2:
            shared = years[code].intersection(y for k in years if k != code for y in years[k])
            if shared:
                return code, max(shared)
    raise ValueError("Podteczki: wymagane dwa lata i inna klasa w wybranym roku.")


def prepare_folders(path, modes):
    config = read_config(path, False)
    variables = {
        "NODE_EXTRA_CA_CERTS": config["ca_cert"],
        "SD_TOKEN": config["token"],
        "SD_STATION": config["station"],
        "SD_FOLDER_MISSING": "AUTO-SD-" + uuid4().hex,
    }
    if modes == {"folders-empty"}:
        return variables

    # Use the unfiltered station list as the reference for local filtering.
    rows = client(config)("lista-podteczek")
    if not isinstance(rows, list) or not rows or not all(
        nonempty_fields(row, "sprawa_id", "symbol", "sprawa_tytul") for row in rows
    ):
        raise ValueError("Brak poprawnej listy referencyjnej podteczek stanowiska.")
    if "folders-filter" in modes:
        jrwa, year = folder_filter(rows, config["jrwa"])
        expected = [[str(row["sprawa_id"]), row["symbol"]] for row in rows
                    if coordinates(row) == (jrwa, year)]
        variables.update(SD_JRWA=jrwa, SD_FOLDER_YEAR=year, SD_FOLDER_EXPECTED=json.dumps(expected))
        anchor = next(row for row in rows if coordinates(row) == (jrwa, year))
    else:
        anchor = rows[0]
    return {
        **variables,
        "SD_FOLDER_ID": str(anchor["sprawa_id"]),
        "SD_FOLDER_SYMBOL": anchor["symbol"],
        "SD_FOLDER_TITLE": anchor["sprawa_tytul"],
    }


def read_pdf(path, config):
    fixture = Path(config["attachment_fixture"]).expanduser()
    pdf = config.get("generated_pdf") or (fixture if fixture.is_absolute() else path.parent / fixture).read_bytes()
    if not pdf.startswith(b"%PDF-") or hashlib.sha256(pdf).hexdigest() != config["attachment_sha256"]:
        raise ValueError("Przygotowanie danych: nieprawidłowy lub zmieniony PDF.")
    return pdf


def writer(config):
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=config["ca_cert"])))

    def post(service, endpoint, *, returns_data=True, **fields):
        fields = {"stanowisko_id": config["station"], **fields}
        content_type = "application/x-www-form-urlencoded"
        data = urlencode(fields).encode()
        if service == "geoinfo":
            boundary = uuid4().hex
            content_type = f"multipart/form-data; boundary={boundary}"
            data = ("".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
                            for key, value in fields.items()) + f"--{boundary}--\r\n").encode()
        request = Request(f"{ORIGIN}/api.php/api/{service}/{endpoint}", data=data,
                          headers={"Accept": "application/json", "Content-Type": content_type,
                                   "ezdtoken": config["token"]})
        try:
            with opener.open(request, timeout=35) as response:
                body = json.loads(response.read(MAX_RESPONSE + 1))
        except (URLError, TimeoutError, ValueError) as error:
            status = getattr(error, "code", "brak potwierdzenia")
            raise ValueError(f"{endpoint}: {status}. Sprawdź zapis przed ponowieniem.") from None
        if not isinstance(body, dict) or body.get("code") != 200:
            raise ValueError(f"{endpoint}: brak potwierdzenia zapisu przez API.")
        if returns_data and not isinstance(body.get("data"), dict):
            raise ValueError(f"{endpoint}: brak danych zapisanego obiektu.")
        return body.get("data")

    return post


def seed(path, *, include_person=False, person_pesel=None, required=None, failed=None):
    config = read_config(path, False)
    need_pdf = required is None or bool(required & {"attachments", "attachment"})
    post = writer(config)
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    title, (document_title,) = case_titles(config["jrwa"], [("OUT", "pismo")], _used_titles)
    case = post("sd", "nowa-sprawa", tytul_sprawy=title, symbol_jrwa=config["jrwa"],
                termin_sprawy=(now + timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S"))
    if not nonempty_fields(case, "id", "symbol"):
        raise ValueError("nowa-sprawa: brak ID lub znaku utworzonej sprawy.")
    case_id = str(case["id"])
    _reference_cases.add((config["station"], case_id, str(case["symbol"])))
    print(f"Sprawa SD: {case['symbol']} (ID {case_id})", file=sys.stderr)
    values = dict(NODE_EXTRA_CA_CERTS=config["ca_cert"], SD_TOKEN=config["token"],
                  SD_STATION=config["station"], SD_JRWA=config["jrwa"], SD_CASE_ID=case_id,
                  SD_CASE_SYMBOL=str(case["symbol"]), SD_CASE_TITLE=title)
    if required is not None and required <= {"list", "details"}:
        return values
    try:
        document = post("sd", "nowy-dokument-w-sprawie", sprawa_id=case_id,
                        dokument_tytul=document_title, typ_dokumentu="pismo")
        if (not nonempty_fields(document, "dokument_id", "symbol_dokumentu")
                or str(document.get("sprawa_id")) != case_id
                or not str(document["dokument_id"]).isdecimal() or int(document["dokument_id"]) <= 0):
            raise ValueError(f"Sprawa {case_id}: brak potwierdzonego powiązania dokumentu SD.")
        document_id = str(document["dokument_id"])
    except (OSError, ValueError) as error:
        if failed is None:
            raise
        failed(required - {"list", "details"}, str(error))
        return values
    values.update(SD_DOCUMENT_ID=document_id, SD_DOCUMENT_SYMBOL=str(document["symbol_dokumentu"]),
                  SD_DOCUMENT_TITLE=document_title)
    if need_pdf:
        try:
            config = read_config(path, True)
            pdf = read_pdf(path, config)
            attachment = post("sd", "dodaj-zalacznik-do-dokumentu", dokument_id=document_id,
                              file_name=config["attachment_name"], file_mime=config["attachment_mime"],
                              file_content=base64.b64encode(pdf).decode("ascii"))
            if not nonempty_fields(attachment, "file_id", "dokument_id") or str(attachment["dokument_id"]) != document_id:
                raise ValueError(f"Dokument {document_id}: brak potwierdzenia ID i przypisania PDF.")
            values.update(SD_ATTACHMENT_ID=str(attachment["file_id"]), SD_ATTACHMENT_NAME=config["attachment_name"],
                          SD_ATTACHMENT_MIME=config["attachment_mime"], SD_ATTACHMENT_SHA256=config["attachment_sha256"])
        except (OSError, ValueError) as error:
            if failed is None:
                raise
            failed({"attachments", "attachment"}, str(error))
    if include_person:
        try:
            fields = person_data(person_pesel)
            person_id = add_person(post, client(config), document_id, fields)
            values.update(SD_PERSON_ID=person_id, SD_PERSON_FIRST_NAME=fields["imie"],
                          SD_PERSON_LAST_NAME=fields["nazwisko"], SD_PERSON_NAME=fields["nazwa"])
        except (OSError, ValueError) as error:
            if failed is None:
                raise
            failed({"people", "person"}, str(error))
    return values


def prepare_person_cases(path, modes):
    config = read_config(path, False)
    get = client(config)
    used = set()

    def unused_pesel(*, check_cases=True):
        # A future birth date keeps the generated value outside current personal data.
        for _ in range(10):
            date = datetime(2090, 1, 1) + timedelta(days=random.randrange(365))
            digits = f"{date.year % 100:02d}{date.month + 20:02d}{date.day:02d}{random.randrange(10000):04d}"
            checksum = -sum(int(digit) * weight for digit, weight in zip(digits, (1, 3, 7, 9, 1, 3, 7, 9, 1, 3))) % 10
            value = digits + str(checksum)
            if value not in used and (not check_cases or get("lista-spraw-interesanta", pesel=value) == ""):
                used.add(value)
                return value
        raise ValueError("Nie udało się potwierdzić wolnego syntetycznego identyfikatora interesanta.")

    variables = {"NODE_EXTRA_CA_CERTS": config["ca_cert"], "SD_TOKEN": config["token"],
                 "SD_STATION": config["station"]}
    if "person-cases-empty" in modes:
        # Independent value. The actual test checks the response for this identifier.
        variables["SD_PERSON_CASE_EMPTY_PESEL"] = unused_pesel(check_cases=False)
    if modes & {"person-cases", "person-cases-separated"}:
        for label in ("A", "B") if "person-cases-separated" in modes else ("A",):
            pesel = unused_pesel()
            sample = seed(path, include_person=True, person_pesel=pesel, required={"person"})
            variables.update({
                f"SD_PERSON_CASE_{label}_PESEL": pesel,
                f"SD_PERSON_CASE_{label}_ID": sample["SD_CASE_ID"],
                f"SD_PERSON_CASE_{label}_TITLE": sample["SD_CASE_TITLE"],
            })
    return variables


def prepare_statements(path, modes):
    config = read_config(path, False)
    sample_path = path.with_name(path.stem + "-statements.json")
    if modes == {"statement-empty"} and not sample_path.is_file():
        now = datetime.now(ZoneInfo("Europe/Warsaw"))
        blank = prepare_person_cases(path, {"person-cases-empty"})
        return {**blank, "SD_STATEMENT_ABSENT_PESEL": blank["SD_PERSON_CASE_EMPTY_PESEL"],
                "SD_STATEMENT_FROM": now.date().isoformat(),
                "SD_STATEMENT_TO": now.strftime("%Y-%m-%d 23:59:59")}
    if sample_path.is_file():
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
    else:
        entries = config.get("live", {}).get("statements", {})
        sample = {}
        days = []
        for kind in ("consent", "withdrawal"):
            if kind not in entries:
                continue
            record = entries[kind]
            day = datetime.fromtimestamp(record["date"], ZoneInfo("Europe/Warsaw")).date().isoformat()
            days.append(day)
            sample.update({kind + "_pesel": record["pesel"], kind + "_date": day,
                           kind + "_document": record["document"]})
        if not days:
            raise ValueError("Brak zarejestrowanych oświadczeń OSW_1 z DKP.")
        sample.update({"from": min(days), "to": max(days) + " 23:59:59"})
    keys = {"from", "to"}
    if modes & {"statement", "statement-types"}:
        keys.update(("consent_pesel", "consent_date", "consent_document"))
    if "statement-types" in modes:
        keys.update(("withdrawal_pesel", "withdrawal_date"))
    if "statement-empty" in modes:
        keys.add("absent_pesel")
    if not nonempty_fields(sample, *keys):
        raise ValueError("Próbka oświadczeń nie zawiera danych wymaganych przez wybrane przypadki.")
    if any(not str(sample[key]).isdigit() or len(str(sample[key])) != 11
           for key in keys if key.endswith("_pesel")):
        raise ValueError("Próbka oświadczeń zawiera niepoprawny identyfikator testowy.")
    if len({str(sample[key]) for key in keys if key.endswith("_pesel")}) != sum(
        key.endswith("_pesel") for key in keys
    ):
        raise ValueError("Przypadki oświadczeń wymagają odrębnych osób testowych.")
    return {
        "NODE_EXTRA_CA_CERTS": config["ca_cert"],
        "SD_TOKEN": config["token"],
        "SD_STATION": config["station"],
        **{f"SD_STATEMENT_{key.upper()}": str(sample[key]) for key in keys},
    }


def prepare_delivery(path):
    config = read_config(path, False)
    sample_path = path.with_name(path.stem + "-delivery.json")
    if sample_path.is_file():
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
    elif config.get("live", {}).get("delivery"):
        sample = config["live"]["delivery"].copy()
        sample["confirmed_at"] = datetime.fromtimestamp(
            sample.pop("received"), ZoneInfo("Europe/Warsaw")).strftime("%Y-%m-%d %H:%M:%S")
    else:
        raise ValueError("Brak niezależnie potwierdzonej zwrotki w DKW.")
    keys = ("document_id", "shipment_id", "rkw", "confirmed_at")
    if not nonempty_fields(sample, *keys):
        raise ValueError("Zwrotka testowa wymaga ID dokumentu, ID przesyłki, RKW i daty doręczenia.")
    if not all(str(sample[key]).isdecimal() and int(sample[key]) > 0 for key in ("document_id", "shipment_id")):
        raise ValueError("Identyfikatory dokumentu i przesyłki muszą być dodatnimi liczbami.")
    timestamp = str(sample["confirmed_at"])
    if datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S") != timestamp:
        raise ValueError("Data doręczenia próbki musi mieć format YYYY-MM-DD HH:MM:SS.")
    return {
        "NODE_EXTRA_CA_CERTS": config["ca_cert"],
        "SD_TOKEN": config["token"],
        "SD_STATION": config["station"],
        **{f"SD_DELIVERY_{key.upper()}": str(sample[key]).strip() for key in keys},
    }


def prepare_station_document(path):
    config = read_config(path, False)
    sample = config.get("live", {}).get("document")
    if not sample:
        sample_path = path.with_name(path.stem + "-station-document.json")
        if not sample_path.is_file():
            raise ValueError("Brak pisma z DKP ze znakiem i datą wpływu.")
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
    keys = ("document_id", "symbol", "title", "received_at")
    if not nonempty_fields(sample, *keys) or not str(sample["document_id"]).isdecimal():
        raise ValueError("Brak poprawnego ID, znaku, tytułu lub daty wpływu dokumentu kontrolnego.")
    if datetime.fromisoformat(sample["received_at"]).tzinfo is None:
        raise ValueError("Data wpływu dokumentu kontrolnego wymaga wskazania strefy czasowej.")
    return {
        "NODE_EXTRA_CA_CERTS": config["ca_cert"],
        "SD_TOKEN": config["token"],
        "SD_STATION": config["station"],
        **{f"SD_STATION_DOC_{key.upper()}": str(sample[key]) for key in keys},
    }


def registered_document(path):
    sample = prepare_station_document(path)
    return {**sample, **{"SD_DOCUMENT_" + key: sample["SD_STATION_DOC_" + field]
                         for key, field in (("ID", "DOCUMENT_ID"), ("SYMBOL", "SYMBOL"), ("TITLE", "TITLE"))}}


def find_integration_document(get, system, code, today):
    # Discover an ID, then take all control fields from document details.
    for year in range(today.year, today.year - 3, -1):
        rows = get(system + "-lista-dokumentow", kod_formularza=code,
                   data_rejestracji_od=f"{year}-01-01",
                   data_rejestracji_do=min(f"{year}-12-31", today.isoformat()))
        if not isinstance(rows, list):
            raise ValueError("Niepoprawna lista dokumentów integracji.")
        for row in rows[:3]:
            if not isinstance(row, dict) or row.get("kod_formularza") != code:
                continue
            doc_id = str(row.get("dokument_id"))
            if not doc_id.isdecimal() or int(doc_id) <= 0:
                continue
            doc = get("szczegoly-dokumentu", dokument_id=doc_id,
                      czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
            if not nonempty_fields(doc, "symbol", "data_rejestracji", "sprawy") or str(doc.get("dokument_id")) != doc_id:
                continue
            cases = [c for c in doc["sprawy"] if nonempty_fields(c, "symbol", "sprawa_id")]
            if len(cases) != 1:
                continue
            registered = datetime.fromisoformat(doc["data_rejestracji"])
            if registered.tzinfo is None:
                registered = registered.replace(tzinfo=ZoneInfo("Europe/Warsaw"))
            if registered.year == year:
                return dict(code=code, day=registered.date().isoformat(), registered_at=registered.isoformat(),
                            description="Deklaracja wysokości opłaty za gospodarowanie odpadami komunalnymi",
                            case_id=cases[0]["sprawa_id"], case_symbol=cases[0]["symbol"],
                            document_id=doc_id, document_symbol=doc["symbol"])
    raise ValueError(f"{system}: brak dokumentu {code} z potwierdzoną sprawą z ostatnich trzech roczników.")


def prepare_integrations(path, modes):
    config = read_config(path, False)
    sample_path = path.with_name(path.stem + "-integrations.json")
    # Stable dictionary contracts from TC-4886 / TC-4888. Never reuse IDs across instances.
    samples = json.loads(sample_path.read_text(encoding="utf-8")) if sample_path.is_file() else {}
    if not isinstance(samples, dict):
        raise ValueError("Niepoprawna konfiguracja formularzy integracji.")
    for system, code in (("radix", "GKEP"), ("arisco", "DEK_ODP")):
        if system + "-documents" in modes and system not in samples:
            samples[system] = find_integration_document(
                client(config), system, code, datetime.now(ZoneInfo("Europe/Warsaw")).date())
        if system + "-forms" in modes:
            samples.setdefault(system, {"code": code, "description":
                "Deklaracja wysokości opłaty za gospodarowanie odpadami komunalnymi"})
    variables = {"NODE_EXTRA_CA_CERTS": config["ca_cert"], "SD_TOKEN": config["token"],
                 "SD_STATION": config["station"]}
    for mode in sorted(modes):
        integration, kind = mode.split("-")
        sample = samples.get(integration) if isinstance(samples, dict) else None
        keys = ("code", "description") if kind == "forms" else (
            "code", "day", "document_id", "document_symbol", "case_id", "case_symbol", "registered_at",
        )
        if not nonempty_fields(sample, *keys):
            raise ValueError(f"Niekompletna próbka testowa integracji {integration}.")
        if kind == "documents":
            registered = datetime.fromisoformat(sample["registered_at"])
            if registered.tzinfo is None or registered.date().isoformat() != sample["day"]:
                raise ValueError(f"Data rejestracji próbki {integration} nie odpowiada zakresowi testu.")
        variables.update({f"SD_{integration.upper()}_{key.upper()}": str(sample[key]) for key in keys})
    return variables


def post_form(config, endpoint, fields):
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=config["ca_cert"])))
    request = Request(f"{ORIGIN}/api.php/api/sd/{endpoint}", data=urlencode(fields).encode(),
                      headers={"Accept": "application/json", "ezdtoken": config["token"]})
    finish = trace("POST", endpoint, fields)
    try:
        response = opener.open(request, timeout=35)
    except HTTPError as error:
        response = error
    except (URLError, TimeoutError):
        raise ValueError(f"{endpoint}: brak odpowiedzi. Sprawdź stan sprawy przed ponowieniem.") from None
    with response:
        try:
            body = json.loads(response.read(MAX_RESPONSE + 1))
        except ValueError:
            body = None
        finish(response.code, body)
        return response.code, body if isinstance(body, dict) else {}


def post_new_case(config, title, deadline):
    print(f"Tytuł kontrolny przed zapisem: {title}", file=sys.stderr)
    return post_form(config, "nowa-sprawa", {
        "stanowisko_id": config["station"], "symbol_jrwa": config["jrwa"],
        "tytul_sprawy": title, "termin_sprawy": deadline,
    })


def verify_case_create(path):
    config = read_config(path, False)
    jrwa = config["jrwa"]
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    title, _ = case_titles(config["jrwa"], [], _used_titles)
    deadline = (now + timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S")
    endpoint = "nowa-sprawa"
    http, body = post_new_case(config, title, deadline)
    created = body.get("data")
    checks = []

    def check(method, api, name, passed):
        checks.append({"method": method, "endpoint": api, "name": name, "passed": passed})
        return passed

    case_id = str(created.get("id", "")) if isinstance(created, dict) else ""
    symbol = str(created.get("symbol", "")) if isinstance(created, dict) else ""
    parts = symbol.split(".")
    if check("POST", endpoint, "HTTP i kod 200, dodatnie ID, znak z podaną JRWA i bieżącym rokiem",
             http == 200 and body.get("code") == 200 and case_id.isdecimal() and int(case_id) > 0
             and len(parts) >= 4 and bool(parts[0]) and parts[1] == jrwa
             and parts[2].isdecimal() and int(parts[2]) > 0 and parts[3] == str(now.year)):
        print(f"Utworzona sprawa: {symbol}, ID {case_id}", file=sys.stderr)
        get = client(config)
        details = get("szczegoly-sprawy", sprawa_id=case_id, czy_lista_dokumentow="false",
                      czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
        expected = {"sprawa_id": case_id, "symbol": symbol, "tytul_sprawy": title,
                    "jrwa_symbol": jrwa, "termin_sprawy": deadline, "stanowisko_id": config["station"]}
        check("GET", "szczegoly-sprawy", "Zgodne ID, znak, tytuł, JRWA, termin i stanowisko",
              isinstance(details, dict) and all(str(details.get(key)) == value for key, value in expected.items()))
        rows = get("lista-spraw", symbol_sprawy=symbol)
        matches = [row for row in rows if isinstance(row, dict) and row.get("symbol") == symbol] \
            if isinstance(rows, list) else []
        check("GET", "lista-spraw", "Dokładnie jeden rekord o nadanym znaku, ID i tytule",
              len(matches) == 1 and str(matches[0].get("sprawa_id")) == case_id
              and matches[0].get("sprawa_tytul") == title)
    passed = sum(item["passed"] for item in checks)
    return ("PASS" if passed == len(checks) == 3 else "FAIL", http, passed, len(checks), checks)


def create_document_in_new_case(config):
    case_title, (title,) = case_titles(config["jrwa"], [("OUT", "pismo")], _used_titles)
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    deadline = (now + timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S")
    http, body = post_new_case(config, case_title, deadline)
    case = body.get("data")
    if (http != 200 or body.get("code") != 200 or not nonempty_fields(case, "id", "symbol")
            or not str(case["id"]).isdecimal() or int(case["id"]) <= 0):
        raise ValueError("nowa-sprawa: brak potwierdzenia utworzenia własnej sprawy kontrolnej.")
    case_id, case_symbol = str(case["id"]), case["symbol"]
    print(f"Sprawa kontrolna dokumentu: {case_symbol}, ID {case_id}", file=sys.stderr)

    endpoint = "nowy-dokument-w-sprawie"
    http, body = post_form(config, endpoint, {
        "stanowisko_id": config["station"], "sprawa_id": case_id,
        "dokument_tytul": title, "typ_dokumentu": "pismo",
    })
    return case_id, case_symbol, title, http, body.get("code"), body.get("data")


def verify_document_create(path):
    config = read_config(path, False)
    case_id, case_symbol, title, http, code, document = create_document_in_new_case(config)
    endpoint = "nowy-dokument-w-sprawie"
    checks = []

    def check(method, api, name, passed):
        checks.append({"method": method, "endpoint": api, "name": name, "passed": passed})
        return passed

    doc_id = str(document.get("dokument_id", "")) if isinstance(document, dict) else ""
    if check("POST", endpoint, "HTTP i kod 200, nadane ID i symbol dokumentu oraz zgodne ID sprawy",
             http == 200 and code == 200 and doc_id.isdecimal() and int(doc_id) > 0
             and nonempty_fields(document, "symbol_dokumentu") and str(document.get("sprawa_id")) == case_id):
        print(f'Utworzony dokument: {document["symbol_dokumentu"]}, ID {doc_id}', file=sys.stderr)
        get = client(config)
        flags = {"czy_szczegoly_interesantow": "false", "czy_tresc_zalacznikow": "false"}
        rows = get("lista-dokumentow-w-sprawie", sprawa_id=case_id, **flags)
        matches = [row for row in rows if isinstance(row, dict) and str(row.get("dokument_id")) == doc_id] \
            if isinstance(rows, list) else []
        check("GET", "lista-dokumentow-w-sprawie", "Dokładnie jeden wpis o nadanym ID i zgodnym tytule w sprawie",
              len(matches) == 1 and matches[0].get("dokument_tytul") == title)
        details = get("szczegoly-dokumentu", dokument_id=doc_id, **flags)
        links = details.get("sprawy") if isinstance(details, dict) else None
        check("GET", "szczegoly-dokumentu", "Zgodne ID i tytuł dokumentu oraz wyłącznie powiązanie z własną sprawą",
              isinstance(links, list) and len(links) == 1 and isinstance(links[0], dict)
              and str(links[0].get("sprawa_id")) == case_id and links[0].get("symbol") == case_symbol
              and str(details.get("dokument_id")) == doc_id and details.get("dokument_tytul") == title)
    passed = sum(item["passed"] for item in checks)
    return ("PASS" if passed == len(checks) == 3 else "FAIL", http, passed, len(checks), checks)


def create_control_document(config):
    case_id, _, _, http, code, document = create_document_in_new_case(config)
    if (http != 200 or code != 200 or not nonempty_fields(document, "dokument_id", "symbol_dokumentu")
            or str(document.get("sprawa_id")) != case_id or not str(document["dokument_id"]).isdecimal()
            or int(document["dokument_id"]) <= 0):
        raise ValueError("nowy-dokument-w-sprawie: brak potwierdzenia zapisu pisma we własnej sprawie.")
    doc_id = str(document["dokument_id"])
    print(f'Pismo kontrolne: {document["symbol_dokumentu"]}, ID {doc_id}', file=sys.stderr)
    return doc_id


def verify_person_add(path):
    config = read_config(path, False)
    doc_id = create_control_document(config)
    fields = person_data()
    name = fields["nazwa"]
    endpoint = "dodaj-interesanta-do-dokumentu"
    http, body = post_form(config, endpoint, {
        "stanowisko_id": config["station"], "dokument_id": doc_id, **person_form(fields),
    })
    saved = body.get("data")
    person_id = str(saved.get("interesant_id", "")) if isinstance(saved, dict) else ""
    checks = []

    def check(method, api, label, passed):
        checks.append({"method": method, "endpoint": api, "name": label, "passed": passed})
        return passed

    if check("POST", endpoint, "HTTP i kod 200, dodatnie ID interesanta oraz zgodne ID pisma",
             http == 200 and body.get("code") == 200 and person_id.isdecimal() and int(person_id) > 0
             and str(saved.get("dokument_id")) == doc_id):
        print(f"Interesant testowy ID {person_id}", file=sys.stderr)
        get = client(config)
        rows = get("lista-interesantow-w-dokumencie", dokument_id=doc_id)
        check("GET", "lista-interesantow-w-dokumencie", "Jedyny interesant pisma ma zwrócone ID i podaną nazwę",
              isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
              and str(rows[0].get("id")) == person_id and rows[0].get("nazwa") == name)
        people = get("wez-interesanta", interesant_id=person_id)
        person = people[0] if isinstance(people, list) and len(people) == 1 else None
        try:
            check_person(people, person_id, fields)
            correct = True
        except ValueError as error:
            print(str(error), file=sys.stderr)
            correct = False
        check("GET", "wez-interesanta", "Zgodne ID, typ, imię, nazwisko, nazwa i pełny adres, bez PESEL i NIP",
              correct and all(key in person and person[key] in (None, "") for key in ("interesant_pesel", "interesant_nip")))
    passed = sum(item["passed"] for item in checks)
    return ("PASS" if passed == len(checks) == 3 else "FAIL", http, passed, len(checks), checks)


def verify_pdf_upload(path):
    config = read_config(path, True)
    pdf = read_pdf(path, config)
    if config["attachment_mime"] != "application/pdf":
        raise ValueError("Próba PDF wymaga typu application/pdf.")
    doc_id = create_control_document(config)
    name = config["attachment_name"]
    endpoint = "dodaj-zalacznik-do-dokumentu"
    http, body = post_form(config, endpoint, {
        "stanowisko_id": config["station"], "dokument_id": doc_id,
        "file_name": name, "file_mime": config["attachment_mime"],
        "file_content": base64.b64encode(pdf).decode("ascii"),
    })
    saved = body.get("data")
    file_id = str(saved.get("file_id", "")) if isinstance(saved, dict) else ""
    checks = []

    def check(method, api, label, passed):
        checks.append({"method": method, "endpoint": api, "name": label, "passed": passed})
        return passed

    if check("POST", endpoint, "HTTP i kod 200, dodatnie ID pliku i zgodne ID pisma",
             http == 200 and body.get("code") == 200 and file_id.isdecimal() and int(file_id) > 0
             and str(saved.get("dokument_id")) == doc_id):
        print(f"PDF kontrolny: ID {file_id}, rozmiar {len(pdf)} B", file=sys.stderr)
        get = client(config)
        rows = get("lista-zalacznikow-w-dokumencie", dokument_id=doc_id)
        matches = [row for row in rows if isinstance(row, dict) and str(row.get("file_id")) == file_id] \
            if isinstance(rows, list) else []
        if len(matches) != 1:
            print(f"PDF: liczba wpisów o nadanym ID: {len(matches)}", file=sys.stderr)
        elif matches[0].get("file_name") != name:
            print("PDF: nazwa na liście różni się od wysłanej.", file=sys.stderr)
        check("GET", "lista-zalacznikow-w-dokumencie", "Jeden wpis z nadanym ID i nazwą PDF na liście pisma",
              len(matches) == 1 and matches[0].get("file_name") == name)
        received = get("wez-zalacznik", zalacznik_id=file_id)
        content = received.get("file_content") if isinstance(received, dict) else None
        try:
            decoded = base64.b64decode(content, validate=True) if isinstance(content, str) else None
        except ValueError:
            decoded = None
        metadata = received if isinstance(received, dict) else {}
        fields = {"file_id": str(metadata.get("file_id")) == file_id,
                  "file_name": metadata.get("file_name") == name,
                  "file_mime": metadata.get("file_mime") == config["attachment_mime"],
                  "file_size": str(metadata.get("file_size")) == str(len(pdf)),
                  "file_content": decoded == pdf}
        differences = [key for key, same in fields.items() if not same]
        if differences:
            print("PDF: różnice przy pobraniu: " + ", ".join(differences), file=sys.stderr)
        check("GET", "wez-zalacznik", "Zgodne ID, nazwa, MIME, rozmiar i wszystkie bajty oryginalnego PDF",
              not differences)
    passed = sum(item["passed"] for item in checks)
    return ("PASS" if passed == len(checks) == 3 else "FAIL", http, passed, len(checks), checks)


def verify_case_import(path, repeat):
    config = read_config(path, False)
    get = client(config)
    jrwa = config["jrwa"]
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    # Stay out of current numbering. Never infer ownership from another user's title.
    year = now.year - 1
    if not any(station == config["station"] and f".{jrwa}." in symbol
               for station, _, symbol in _reference_cases):
        seed(path, required={"list"})
    own_cases = get("lista-spraw", jrwa=jrwa)
    if not isinstance(own_cases, list):
        raise ValueError("Nie można odczytać znaku referencyjnej sprawy testowej.")
    patterns = set()
    for row in own_cases:
        parts = str(row.get("symbol", "")).split(".")
        reference_key = (config["station"], str(row.get("sprawa_id")), str(row.get("symbol")))
        if (reference_key in _reference_cases
                and len(parts) in (4, 5) and parts[1] == jrwa and parts[3] == str(now.year)):
            patterns.add((parts[0], tuple(parts[4:])))
    if len(patterns) != 1:
        raise ValueError("Brak jednoznacznego wzoru znaku bieżącej sprawy testowej.")
    unit, initials = patterns.pop()
    number = random.randrange(10_000, 100_000)
    base_symbol = f"{unit}.{jrwa}.{number}.{year}"
    symbol = ".".join((base_symbol, *initials))
    title, _ = case_titles(config["jrwa"], [], _used_titles)
    deadline = datetime(year, 12, 31, 12).strftime("%Y-%m-%d %H:%M:%S")
    title_field = "tytul_sprawy"

    def matching():
        rows = get("lista-spraw", symbol_sprawy=base_symbol, ignoruj_status_sprawy=1)
        if not isinstance(rows, list):
            raise ValueError(f"lista-spraw: nie zwrócono listy dla znaku {symbol}.")
        return [row for row in rows if isinstance(row, dict)
                and (row.get("symbol") == base_symbol
                     or str(row.get("symbol", "")).startswith(base_symbol + "."))]

    if matching():
        raise ValueError(f"Próba importu: znak {symbol} jest już zajęty. Pominięto zapis.")

    request_data = {"stanowisko_id": config["station"], title_field: title,
                    "symbol_jrwa": jrwa, "termin_sprawy": deadline,
                    "numer_sprawy": number, "symbol_sprawy": symbol, "rok": year}

    def submit():
        return post_form(config, "importuj-sprawe", request_data)

    checks = []

    def check(method, endpoint, name, passed):
        checks.append({"method": method, "endpoint": endpoint, "name": name, "passed": passed})
        return passed

    def result(http):
        passed = sum(item["passed"] for item in checks)
        return ("PASS" if passed == len(checks) == 3 else "FAIL", http, passed, len(checks), checks)

    http, body = submit()
    created = body.get("data")
    if not check("POST", "importuj-sprawe", "Pierwszy import: HTTP i kod biznesowy 200, zgodny znak i nadane ID",
                 http == 200 and body.get("code") == 200 and nonempty_fields(created, "id", "symbol")
                 and str(created["id"]).isdigit() and created["symbol"] == symbol):
        return result(http)
    case_id = str(created["id"])
    print(f"Sprawa utworzona przez import: {symbol}, ID {case_id}", file=sys.stderr)

    def details_match():
        row = get("szczegoly-sprawy", sprawa_id=case_id, czy_lista_dokumentow="false",
                  czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
        expected = {"sprawa_id": case_id, "symbol": symbol, title_field: title, "jrwa_symbol": jrwa,
                    "numer": str(number), "rok": str(year), "stanowisko_id": config["station"],
                    "termin_sprawy": deadline}
        return isinstance(row, dict) and all(str(row.get(key)) == value for key, value in expected.items())

    if repeat:
        if not details_match():
            check("GET", "szczegoly-sprawy", "Dane pierwszego importu zgodne przed ponowieniem", False)
            return result(http)
        duplicate_http, duplicate = submit()
        check("POST", "importuj-sprawe", "Ponowienie: HTTP i kod 500 oraz komunikat o istniejącym znaku",
              duplicate_http == 500 and duplicate.get("code") == 500
              and duplicate.get("message") == "Sprawa o danym symbolu już istnieje")
    else:
        check("GET", "szczegoly-sprawy", "Zgodne ID, znak, tytuł, JRWA, numer, rok, termin i stanowisko",
              details_match())

    rows = matching()
    unique = (len(rows) == 1 and str(rows[0].get("sprawa_id")) == case_id
              and rows[0]["symbol"] == symbol and rows[0].get("sprawa_tytul") == title)
    if repeat:
        unique = unique and details_match()
    check("GET", "lista-spraw", "Dokładnie jeden rekord, pierwotne ID i dane sprawy" if repeat
          else "Dokładnie jeden rekord o nadanym ID, znaku i tytule", unique)
    return result(http)


def verify_case_transfer(path, invalid):
    config = read_config(path, False)
    receiver = config.get("live", {}).get("transfer") or json.loads(path.with_name(path.stem + "-transfer.json").read_text(encoding="utf-8"))
    if not nonempty_fields(receiver, "recipient_station", "recipient_user_id"):
        raise ValueError("Brak odbiorcy przekazania w tej samej komórce.")
    if not invalid and not nonempty_fields(receiver, "source_manager_station"):
        raise ValueError("Brak jednoznacznego stanowiska kierownika w komórce nadawcy.")
    source = config["station"] if invalid else receiver["source_manager_station"]
    target = receiver["recipient_station"]
    target_user = receiver["recipient_user_id"]
    if (not isinstance(source, str) or not isinstance(target, str) or source == target
            or type(target_user) is not int or target_user <= 0):
        raise ValueError("Przekazanie wymaga odrębnego stanowiska i poprawnego ID odbiorcy testowego.")
    get = client(config)
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    title, _ = case_titles(config["jrwa"], [], _used_titles)
    http, created = post_form(config, "nowa-sprawa", {
        "stanowisko_id": source, "tytul_sprawy": title, "symbol_jrwa": config["jrwa"],
        "termin_sprawy": (now + timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S"),
    })
    case = created.get("data")
    if http != 200 or created.get("code") != 200 or not nonempty_fields(case, "id", "symbol"):
        raise ValueError("nowa-sprawa: brak potwierdzenia zapisu sprawy do przekazania.")
    case_id, symbol = str(case["id"]), case["symbol"]
    print(f"Sprawa kontrolna przekazania: {symbol}, ID {case_id}", file=sys.stderr)

    def details(station, identifier):
        return get("szczegoly-sprawy", stanowisko_id=station, sprawa_id=identifier,
                   czy_lista_dokumentow="false", czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")

    def visible(station, sign):
        rows = get("lista-spraw", stanowisko_id=station, symbol_sprawy=sign, ignoruj_status_sprawy=1)
        if not isinstance(rows, list):
            raise ValueError("lista-spraw: odpowiedź nie zawiera listy spraw stanowiska.")
        return [row for row in rows if isinstance(row, dict) and
                (str(row.get("sprawa_id")) == case_id or row.get("symbol") == sign or
                 str(row.get("symbol", "")).startswith(sign + "."))]

    def exact_row(rows, identifier, sign):
        return len(rows) == 1 and str(rows[0].get("sprawa_id")) == identifier and rows[0].get("symbol") == sign and rows[0].get("sprawa_tytul") == title

    before = details(source, case_id)
    original_rows = visible(source, symbol)
    base_symbol = ".".join(symbol.split(".")[:4])
    if (not isinstance(before, dict) or before.get("stanowisko_id") != source
            or not exact_row(original_rows, case_id, symbol) or visible(target, base_symbol)):
        raise ValueError(f"Sprawa {case_id}: nie potwierdzono widoczności wyłącznie u nadawcy przed przekazaniem.")

    endpoint = "przekaz-sprawe-innemu-pracownikowi"
    http, response = post_form(config, endpoint, {
        "sprawa_id": case_id, "stanowisko_przekazujace_id": source,
        "przekazano_do_stanowisko_id": target,
        "przekazano_do_user_id": 2147483647 if invalid else target_user,
        "komentarz": "Przekazuję sprawę do dalszego prowadzenia.",
    })
    checks = []

    def check(method, name, passed, api=endpoint):
        checks.append({"method": method, "endpoint": api, "name": name, "passed": passed})
        return passed

    if invalid:
        check("POST", "HTTP i kod 500 z komunikatem o nieprawidłowym użytkowniku",
              http == 500 and response.get("code") == 500 and response.get("message") ==
              "Użytkownik podany w przekazano_do_user_id nie jest prawidłowy lub nie jest aktywny!")
        after = details(source, case_id)
        keys = ("sprawa_id", "symbol", "stanowisko_id", "tworca_id", "status", "tytul_sprawy")
        check("GET", "Sprawa nadal ma ten sam ID, znak, prowadzącego, status i tytuł",
              isinstance(after, dict) and all(after.get(key) == before.get(key) for key in keys),
              "szczegoly-sprawy")
        check("GET", "Sprawa widoczna u nadawcy, brak sprawy na stanowisku odbiorcy",
              exact_row(visible(source, symbol), case_id, symbol) and not visible(target, base_symbol),
              "lista-spraw")
    else:
        transferred = response.get("data")
        if isinstance(transferred, dict) and transferred.get("success") is True:
            transferred = transferred.get("resData")
        if check("POST", "HTTP i kod 200 oraz potwierdzony znak i ID na stanowisku odbiorcy",
                 http == 200 and response.get("code") == 200
                 and nonempty_fields(transferred, "sprawa_id", "symbol", "stanowisko_id")
                 and transferred["stanowisko_id"] == target):
            taken_id, taken_symbol = str(transferred["sprawa_id"]), transferred["symbol"]
            after = details(target, taken_id)
            check("GET", "Zgodność odbiorcy, ID, znaku, tytułu i klasy JRWA po przejęciu",
                  isinstance(after, dict) and str(after.get("sprawa_id")) == taken_id
                  and after.get("symbol") == taken_symbol and after.get("stanowisko_id") == target
                  and str(after.get("tworca_id")) == str(target_user) and after.get("tytul_sprawy") == title
                  and after.get("jrwa_symbol") == config["jrwa"], "szczegoly-sprawy")
            check("GET", "Dokładnie jeden wpis pod zwróconym ID i znakiem na liście stanowiska odbiorcy",
                  exact_row(visible(target, taken_symbol), taken_id, taken_symbol), "lista-spraw")
            print(f"Sprawa po przekazaniu: {taken_symbol}, ID {taken_id}", file=sys.stderr)
    passed = sum(item["passed"] for item in checks)
    # A rejected invalid recipient is the expected HTTP result of the negative case.
    return ("PASS" if passed == len(checks) == 3 else "FAIL", http, passed, len(checks), checks)


def verify_finance(path, mode, document_id, title):
    config = read_config(path, False)
    get = client(config)
    document = get("szczegoly-dokumentu", dokument_id=document_id,
                   czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
    subject, _, number = title.partition(" – ")
    if (not isinstance(document, dict) or str(document.get("dokument_id")) != str(document_id)
            or document.get("dokument_tytul") != title
            or subject not in {"Faktura za " + service for service in INVOICE_SERVICES}
            or not re.fullmatch(r"FV/[0-9]{5}/[0-9]{2}/[0-9]{4}", number)):
        raise ValueError(f"Dokument {document_id}: nie potwierdzono tożsamości własnej faktury testowej.")

    read_endpoint = "opisy-dokumentu-finansowego"

    def stages():
        data = get(read_endpoint, dokument_id=document_id)
        if (not isinstance(data, dict) or str(data.get("dokument_id")) != str(document_id)
                or not isinstance(data.get("obieg_faktury"), list)):
            raise ValueError(f"{read_endpoint}: brak obiegu własnej faktury {document_id}.")
        return data["obieg_faktury"]

    def paid(rows):
        return [row for row in rows if str(row.get("rodzaj_akceptacji_id")) == "4"]

    checks = []

    def check(method, endpoint, name, passed):
        checks.append({"method": method, "endpoint": endpoint, "name": name, "passed": passed})

    before = stages()
    if mode == "finance-description":
        endpoint = "ustaw-opis-dokumentu-finansowego"
        check("GET", read_endpoint, "Odczyt obiegu zwraca ID właściwej faktury", True)
        http, response = post_form(config, endpoint, {
            "dokument_id": document_id, "opis": f"Potwierdzono zgodność z zamówieniem. {title}",
        })
    else:
        endpoint = "ustaw-dokument-finansowy-status-oplacony"
        check("GET", read_endpoint, "Przed zapisem brak etapu opłacenia w obiegu faktury", not paid(before))
        if paid(before):
            return "FAIL", 200, 0, 1, checks
        http, response = post_form(config, endpoint, {
            "dokument_id": document_id, "komentarz": "Należność uregulowano przelewem.",
        })

    check("POST", endpoint, "Zapis potwierdzony przez HTTP i kod biznesowy 200",
          http == 200 and response.get("code") == 200)
    if mode == "finance-paid" and checks[-1]["passed"]:
        entries = paid(stages())
        check("GET", read_endpoint, "Po zapisie istnieje dokładnie jeden zaakceptowany etap opłacenia",
              len(entries) == 1 and str(entries[0].get("status_akceptacji")) == "1")
    # The description is independently checked in the authenticated eZD detail view.
    passed = sum(item["passed"] for item in checks)
    return ("PASS" if passed == len(checks) else "FAIL", http, passed, len(checks), checks)
