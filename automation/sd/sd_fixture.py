import hashlib
import json
import random
import ssl
import stat
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

ORIGIN = "https://olcom2.dev.ezd"
DEFAULT_CONFIG = Path.home() / "postman/api-tests/config/olcom2.json"
MAX_CASES = 10
MAX_DOCUMENTS = 10
MAX_RESPONSE = 16 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_config(path, needs_attachment):
    with path.open(encoding="utf-8") as file:
        config = json.load(file)
    required = ["station", "jrwa", "case_title_prefix", "ca_cert", "token_file"]
    if needs_attachment:
        required += ["attachment_name", "attachment_mime", "attachment_fixture"]
    if not isinstance(config, dict):
        raise ValueError("Konfiguracja olcom2 musi być obiektem JSON.")
    missing = [key for key in required if not isinstance(config.get(key), str) or not config[key].strip()]
    if missing:
        raise ValueError("Brak pól w konfiguracji olcom2: " + ", ".join(missing))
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


def client(config):
    context = ssl.create_default_context(cafile=config["ca_cert"])
    opener = build_opener(NoRedirect(), HTTPSHandler(context=context))

    def get(endpoint, **filters):
        url = f"{ORIGIN}/api.php/api/sd/{endpoint}?" + urlencode(
            {"stanowisko_id": config["station"], **filters}
        )
        request = Request(url, headers={"Accept": "application/json", "ezdtoken": config["token"]})
        try:
            with opener.open(request, timeout=15) as response:
                if response.status != 200:
                    raise ValueError(f"Odczyt próbki: {endpoint} zwrócił HTTP {response.status}.")
                body = response.read(MAX_RESPONSE + 1)
        except URLError as error:
            status = getattr(error, "code", None)
            label = f"HTTP {status}" if status is not None else "błąd połączenia lub TLS"
            raise ValueError(f"Odczyt próbki: {endpoint}, {label}.") from None
        if len(body) > MAX_RESPONSE:
            raise ValueError(f"Odczyt próbki: odpowiedź {endpoint} przekracza dozwolony rozmiar.")
        try:
            payload = json.loads(body)
        except ValueError:
            raise ValueError(f"Odczyt próbki: {endpoint} nie zwrócił poprawnego JSON.") from None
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
            document = get("szczegoly-dokumentu", dokument_id=doc["dokument_id"],
                           czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")
            if not isinstance(document, dict) or str(document.get("dokument_id")) != str(doc["dokument_id"]):
                raise ValueError("Odczyt próbki: szczegóły zwróciły inny dokument niż wybrany.")
            attachments = document.get("zalaczniki")
            if not isinstance(attachments, list):
                continue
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
