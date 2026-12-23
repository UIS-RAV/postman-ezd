"""Non-secret seed profiles on the Playwright host. Only validated fields reach disk."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import seed_job

DIRECTORY = Path.home() / ".config" / "rav-playwright" / "seed-profiles"


def profile(raw):
    name = raw["PROFILE_NAME"].strip()
    host = raw["EZD_INSTANCE"].strip().removesuffix(".dev.ezd")
    station = raw["STATION"].strip()
    role = raw["STANDARD_ROLE"].strip()
    code = raw["JRWA"].strip()
    key = raw["TOKEN_ID"].strip()
    for value, pattern, field in (
        (name, r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", "PROFILE_NAME"),
        (host, r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", "EZD_INSTANCE"),
        (station, r"[\w.-]{1,128}", "STATION"),
        (role, r"[a-z0-9_]+", "STANDARD_ROLE"),
        (code, r"[a-zA-Z0-9_-]{1,32}", "JRWA"),
    ):
        if not re.fullmatch(pattern, value):
            raise ValueError(f"Niepoprawne pole {field}.")
    if key and not re.fullmatch(f"ezd-api-{host}-[A-Za-z0-9_-]+", key):
        raise ValueError(f"TOKEN_ID musi mieć prefiks ezd-api-{host}-.")
    return dict(PROFILE_NAME=name, EZD_INSTANCE=host, STATION=station,
                STANDARD_ROLE=role, JRWA=code, TOKEN_ID=key)


def catalogue():
    for path in sorted(DIRECTORY.glob("*.json")):
        row = profile(json.loads(path.read_text(encoding="utf-8")))
        if path.stem != row["PROFILE_NAME"]:
            raise ValueError("Niezgodna nazwa pliku profilu.")
        # The dropdown label changes when the target changes.
        label = f"{path.stem} | {row['EZD_INSTANCE']} | {row['STATION']} | {row['JRWA']}"
        print(";".join([label, row["EZD_INSTANCE"], row["STATION"], row["JRWA"],
                        row["STANDARD_ROLE"], row["TOKEN_ID"] or "-"]))


def validate(raw):
    discover = not raw["STATION"].strip()
    if not raw["PROFILE_NAME"].strip():
        host = raw["EZD_INSTANCE"].removesuffix(".dev.ezd")
        raw = dict(raw, PROFILE_NAME=host + "-" + raw["STANDARD_ROLE"])
    row = profile(dict(raw, STATION="auto") if discover else raw)
    if bool(row["TOKEN_ID"]) != bool(raw.get("TOKEN")):
        raise ValueError("Brak zgodnego poświadczenia Jenkins.")
    if discover:
        station = seed_job.browser(row["EZD_INSTANCE"], "", row["STANDARD_ROLE"], [], check_jrwa=row["JRWA"])
        row = profile(dict(row, STATION=station))
        print("Aktywne stanowisko: " + row["STATION"])
    request = dict(row, TOKEN=raw.get("TOKEN", ""), CASES="1", DKP="0", OUTGOING="0",
                   YEARS="", TYPES="pismo", APPLY="false", CLOSE="false")
    rows = seed_job.postman(request)
    if (len(rows) != 4 or rows[0].get("station") != row["STATION"]
            or rows[1].get("instance") != f"https://{row['EZD_INSTANCE']}.dev.ezd"
            or rows[1].get("apply") is not False or rows[2].get("jrwa") != row["JRWA"]
            or rows[-1].get("result") != "PREVIEW"):
        raise ValueError("Podgląd API nie potwierdził instancji, stanowiska i JRWA.")
    if not discover:
        seed_job.browser(row["EZD_INSTANCE"], row["STATION"], row["STANDARD_ROLE"], [],
                         check_jrwa=row["JRWA"])
    print("OK: odczyt API, profil Playwright, stanowisko i klasa JRWA.")
    return row


def save(row, replace):
    DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = DIRECTORY / (row["PROFILE_NAME"] + ".json")
    with tempfile.NamedTemporaryFile(dir=DIRECTORY, mode="w", encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        json.dump(profile(row), f, ensure_ascii=False)
    try:
        if replace:
            os.replace(tmp, path)
        else:
            try:
                os.link(tmp, path)
            except FileExistsError:
                raise ValueError("Profil istnieje. Aby zmienić ustawienia, zaznacz REPLACE.") from None
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["list"]:
            catalogue()
        else:
            data = json.load(sys.stdin)
            record = validate(data)
            if data["ACTION"] == "Zapisz":
                save(record, data.get("REPLACE") == "true")
                print("Zapisano profil " + record["PROFILE_NAME"])
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"STOP: {exc}")
