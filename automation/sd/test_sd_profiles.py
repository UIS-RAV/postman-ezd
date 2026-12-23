"""Offline checks for the profile transport. No calls to eZD or Kiwi."""
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

import sd_fixture as sd


class SDProfileTests(unittest.TestCase):
    def test_only_positive_transfer_needs_manager(self):
        config = dict(station="src", jrwa="3125", live=dict(transfer=dict(
            recipient_station="other", recipient_user_id=47)))
        with patch.object(sd, "read_config", return_value=config), patch.object(sd, "client"), \
                patch.object(sd, "case_titles", return_value=("Podatek", [])), \
                patch.object(sd, "post_form", return_value=(400, {})) as post:
            with self.assertRaisesRegex(ValueError, "kierownika"):
                sd.verify_case_transfer(Path("unused"), False)
            post.assert_not_called()
            with self.assertRaisesRegex(ValueError, "nowa-sprawa"):
                sd.verify_case_transfer(Path("unused"), True)
            self.assertEqual(post.call_args.args[2]["stanowisko_id"], "src")

    def test_radix_creation_requires_three_empty_years_and_valid_dictionary(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        forms = [dict(code="GKEP", desc="Deklaracja wysokości opłaty za gospodarowanie odpadami komunalnymi")]
        with tempfile.TemporaryDirectory() as tmp, patch.object(sd, "DEFAULT_CONFIG", Path(tmp) / "rc.json"), \
                patch.object(sd, "read_config", return_value={"jrwa": "3125", "station": "unit"}), \
                patch.object(sd, "client") as client, patch.object(sd, "post_new_case") as post:
            get = client.return_value
            for values in ([[]], [forms, None], [forms, [], [], [{"dokument_id": 1}]]):
                get.side_effect = values
                self.assertIsNone(runner["integration_case"]("radix", "GKEP"))
            get.side_effect = OSError("offline")
            with self.assertRaises(OSError):
                runner["integration_case"]("radix", "GKEP")
            post.assert_not_called()
            get.side_effect = [forms, [], [], [], {"sprawa_id": 34, "symbol": "Fn.3125.1.2026",
                                                 "stanowisko_id": "unit", "jrwa_symbol": "3125",
                                                 "tytul_sprawy": "Podatek"}]
            post.return_value = (200, {"code": 200, "data": {"id": 34, "symbol": "Fn.3125.1.2026"}})
            with patch.object(sd, "case_titles", return_value=("Podatek", [])):
                self.assertEqual(runner["integration_case"]("radix", "GKEP"), {"id": "34", "symbol": "Fn.3125.1.2026"})
            post.assert_called_once()
            (Path(tmp) / "rc-integrations.json").write_text("{}")
            self.assertIsNone(runner["integration_case"]("radix", "GKEP"))
            post.assert_called_once()

    def test_arisco_uses_its_own_dictionary_and_dates(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        forms = [dict(code="DEK_ODP", desc="Deklaracja wysokości opłaty za gospodarowanie odpadami komunalnymi")]
        with tempfile.TemporaryDirectory() as tmp, patch.object(sd, "DEFAULT_CONFIG", Path(tmp) / "demo.json"), \
                patch.object(sd, "read_config", return_value={"jrwa": "3125", "station": "unit"}), \
                patch.object(sd, "client") as client, patch.object(sd, "post_new_case") as post:
            get = client.return_value
            get.side_effect = [forms, [], [], [{"dokument_id": 41}]]
            self.assertIsNone(runner["integration_case"]("arisco", "DEK_ODP"))
            post.assert_not_called()
            self.assertEqual(get.call_args_list[0].args, ("arisco-lista-formularzy",))
            for call in get.call_args_list[1:]:
                self.assertEqual(call.args, ("arisco-lista-dokumentow",))
                self.assertEqual(call.kwargs["kod_formularza"], "DEK_ODP")

    def test_radix_checks_fresh_document_even_with_an_older_sample(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        case, doc = dict(id="72", symbol="Fn.72"), dict(id=14, symbol="L.dz.14")
        def discover(get, system, code, today):
            self.assertEqual(get("radix-lista-dokumentow"), [{"dokument_id": 14}])
            return dict(document_symbol="L.dz.14", case_id=72, case_symbol="Fn.72")
        with patch.object(sd, "read_config"), patch.object(sd, "client") as client, \
                patch.object(sd, "find_integration_document", side_effect=discover):
            client.return_value.return_value = [{"dokument_id": 12}, {"dokument_id": 14}]
            self.assertTrue(runner["verify_integration"]("radix", "GKEP", case, doc))
            self.assertFalse(runner["verify_integration"]("radix", "GKEP", dict(case, id="73"), doc))
            self.assertFalse(runner["verify_integration"]("radix", "GKEP", case, dict(doc, symbol="L.dz.12")))

    def test_folder_filters_preserve_both_negative_controls(self):
        rows = [{"symbol": "Fn." + suffix} for suffix in
                ("1000.1.2024", "1000.2.2025", "2000.1.2025")]
        self.assertEqual(sd.folder_filter(rows, "3125"), ("1000", "2025"))
        with self.assertRaises(ValueError):
            sd.folder_filter(rows[:2], "1000")
        with self.assertRaises(ValueError):
            sd.folder_filter(rows[1:], "1000")

    def test_details_use_registered_letter(self):
        letter = dict(document_id=42, title="Wniosek", symbol="L.dz.45.2026",
                      received_at="2026-04-04T12:00:00Z")
        with patch.object(sd, "read_config", return_value=dict(
                station="unit", ca_cert="ca", token="dummy", live={"document": letter})):
            values = sd.registered_document(Path("test.json"))
            self.assertEqual(values["SD_DOCUMENT_SYMBOL"], letter["symbol"])
            self.assertEqual(values["SD_DOCUMENT_ID"], "42")
            letter["symbol"] = None
            with self.assertRaises(ValueError):
                sd.registered_document(Path("test.json"))

    def test_discovered_document_expected_values_come_from_details(self):
        from datetime import date
        row = dict(kod_formularza="GKEP", dokument_id=77, dokument_symbol="incorrect")
        doc = dict(dokument_id=77, symbol="L.dz.2.2025", data_rejestracji="2025-02-01 10:00:00+01:00",
                   sprawy=[dict(symbol="Fn.1.2.2025", sprawa_id=10)])
        def get(endpoint, **fields):
            return doc if endpoint == "szczegoly-dokumentu" else [row]
        result = sd.find_integration_document(get, "radix", "GKEP", date(2026, 3, 10))
        self.assertEqual(result["document_symbol"], doc["symbol"])
        self.assertEqual(result["day"], "2025-02-01")
        doc["sprawy"] = []
        with self.assertRaises(ValueError):
            sd.find_integration_document(get, "radix", "GKEP", date(2026, 3, 10))

    def test_statement_pair_is_required_only_for_type_comparison(self):
        records = {"consent": {"pesel": "90210100002", "date": 1798027309, "document": 81}}
        cfg = dict(station="unit", ca_cert="ca", token="dummy", live={"statements": records})
        with patch.object(sd, "read_config", return_value=cfg):
            single = sd.prepare_statements(self.path, {"statement"})
            self.assertEqual(single["SD_STATEMENT_CONSENT_DOCUMENT"], "81")
            with self.assertRaises(ValueError):
                sd.prepare_statements(self.path, {"statement-types"})
            records["withdrawal"] = dict(records["consent"], document=82)
            with self.assertRaises(ValueError):
                sd.prepare_statements(self.path, {"statement-types"})
            records["withdrawal"]["pesel"] = "90210100017"
            pair = sd.prepare_statements(self.path, {"statement-types"})
            self.assertEqual(pair["SD_STATEMENT_WITHDRAWAL_DATE"], "2026-12-23")

    def test_delivery_needs_rkw_and_independent_timestamp(self):
        entry = dict(document_id=10, shipment_id=20, rkw="Rkw.3.2026", received=1798027309)
        cfg = dict(station="unit", ca_cert="ca", token="dummy", live={"delivery": entry})
        with patch.object(sd, "read_config", return_value=cfg):
            self.assertEqual(sd.prepare_delivery(self.path)["SD_DELIVERY_SHIPMENT_ID"], "20")
            entry["rkw"] = ""
            with self.assertRaises(ValueError):
                sd.prepare_delivery(self.path)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        from datetime import timezone
        for target in ("zoneinfo.ZoneInfo", "sd_fixture.ZoneInfo"):
            zone = patch(target, return_value=timezone.utc)
            zone.start()
            self.addCleanup(zone.stop)
        certificates = patch("ssl.get_default_verify_paths")
        certificates.start().return_value.cafile = "system-ca"
        self.addCleanup(certificates.stop)
        self.path = Path(folder.name) / "demo.json"
        overrides = patch.multiple(sd, INSTANCE="demo", ORIGIN="https://demo.dev.ezd",
                                   DEFAULT_CONFIG=self.path, _runtime=None)
        overrides.start()
        self.addCleanup(overrides.stop)
        self.data = dict(EZD_INSTANCE="demo", SD_TOKEN_ID="ezd-api-demo-person",
                         PROFILE_SECRET="test-only", SD_ROLE="pracownik", SD_JRWA="0000", SD_STATION="st_1")

    def test_no_local_profile_required(self):
        with patch("ssl.get_default_verify_paths") as paths:
            paths.return_value.cafile = "system-ca"
            sd.configure_runtime(self.data, self.path)
        (self.path.parent / "proba-sd.pdf").write_bytes(b"%PDF-1.7")
        cfg = sd.read_config(self.path, True)
        self.assertEqual(cfg["token"], self.data["PROFILE_SECRET"])
        self.assertEqual((cfg["station"], cfg["jrwa"]), ("st_1", "0000"))
        self.assertEqual(sd.read_pdf(self.path, cfg), b"%PDF-1.7")
        self.assertFalse(self.path.exists())

    def test_no_credential_fallback(self):
        for key, value in [("EZD_INSTANCE", "other"), ("SD_TOKEN_ID", "ezd-api-other-test"),
                           ("PROFILE_SECRET", ""), ("SD_TOKEN_ID", "-"), ("SD_STATION", "")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                sd.configure_runtime(dict(self.data, **{key: value}), self.path)

    def test_missing_reference_is_blocked(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-postman.py")))
        argv = ["run-postman.py", "--config", str(self.path), "delivery-confirmation"]
        with patch("sys.argv", argv), patch("sys.stderr", new_callable=io.StringIO) as log, \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            runner["main"]()
        self.assertEqual(json.loads(out.getvalue())["4885"]["outcome"], "BLOCKED")
        self.assertIn("TC-4885", log.getvalue())

    def test_preflight_checks_only_selected_cases(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        check = runner["check_samples"]
        with patch.object(sd, "read_config", return_value={"jrwa": "3125"}), patch.object(sd, "client") as client:
            self.assertEqual(check({"folders-empty"}), [])
            client.assert_not_called()
            rows = [{"symbol": "Fn.0000.1.2026", "sprawa_id": 1, "sprawa_tytul": "A"}]
            client.return_value.return_value = rows
            issues = check({"folders-filter", "delivery-confirmation", "folders-all"})
            self.assertEqual([i[0] for i in issues], [["delivery-confirmation"], ["folders-filter"]])
            for year in [2026, 2024]:
                rows.append(dict(rows[0], symbol=f"Fn.3125.1.{year}"))
            self.assertEqual(check({"folders-filter"}), [])
            rows.pop(0)
            self.assertEqual(len(check({"folders-filter"})), 1)

    def test_partial_preflight_is_advisory_for_regular_runs(self):
        runner = runpy.run_path(str(Path(__file__).with_name("run-kiwi.py")))
        with patch("subprocess.run") as remote, patch("sys.stdout", new_callable=io.StringIO):
            remote.return_value.returncode = 0
            remote.return_value.stdout = json.dumps([[["folders-filter"], "Brak danych"]])
            issues = runner["preflight"]("postman-api", [4871], self.data)
            self.assertEqual(len(issues), 1)
            self.assertNotIn(self.data["PROFILE_SECRET"], str(remote.call_args.args))

    def test_automatic_pdf_without_file(self):
        sd.configure_runtime(self.data, self.path)
        cfg = sd.read_config(self.path, True)
        self.assertTrue(sd.read_pdf(self.path, cfg).startswith(b"%PDF-"))
        self.assertEqual(cfg["attachment_name"], "zalacznik.pdf")

    def test_upload_requires_exact_filename_and_bytes(self):
        import base64
        self.path.write_text(json.dumps({"base_url": sd.ORIGIN, "ca_cert": "ca", "attachment_name": "proba-sd.pdf"}))
        sd.configure_runtime(self.data, self.path)
        cfg = sd.read_config(self.path, True)
        pdf = sd.read_pdf(self.path, cfg)
        saved = (200, {"code": 200, "data": {"file_id": 17, "dokument_id": 42}})
        with patch.object(sd, "create_control_document", return_value="42"), \
                patch.object(sd, "post_form", return_value=saved), patch.object(sd, "client") as client, \
                patch("sys.stderr", new_callable=io.StringIO):
            for name, content, count in (("proba-sd.pdf", pdf, 3), ("probasd.pdf", pdf, 1),
                                         ("proba-sd.pdf", b"!" + pdf[1:], 2)):
                row = dict(file_id=17, file_name=name)
                client.return_value.side_effect = [[row], dict(row, file_size=len(pdf),
                    file_mime="application/pdf", file_content=base64.b64encode(content).decode())]
                result = sd.verify_pdf_upload(self.path)
                self.assertEqual(result[:4], ("PASS" if count == 3 else "FAIL", 200, count, 3))

    def test_partial_seed_preserves_case_and_never_uses_geoinfo(self):
        sd.configure_runtime(self.data, self.path)
        with patch.object(sd, "writer") as writer, patch("sys.stderr", new_callable=io.StringIO):
            writer.return_value.side_effect = [{"id": 29, "symbol": "Fn.0000.1.2026"}, ValueError("500")]
            missing = set()
            case = sd.seed(self.path, required={"list", "details", "document"},
                           failed=lambda modes, msg: missing.update(modes))
            self.assertEqual(missing, {"document"})
            self.assertEqual(case["SD_CASE_ID"], "29")
            self.assertEqual([c.args for c in writer.return_value.call_args_list],
                             [("sd", "nowa-sprawa"), ("sd", "nowy-dokument-w-sprawie")])

    def test_no_reference_never_passes_real_case(self):
        sd.configure_runtime(self.data, self.path)
        main = runpy.run_path(str(Path(__file__).with_name("run-postman.py")))["main"]
        argv = ["run-postman.py", "--config", str(self.path), "radix-forms", "radix-documents", "folders-empty"]
        def execute(mode, case_id, fixture):
            if mode == "radix-forms":
                self.assertEqual(fixture["SD_RADIX_CODE"], "GKEP")
                return "FAIL", 200, 2, 3, []
            self.assertEqual(mode, "folders-empty")
            return "PASS", 200, 3, 3, []

        empty = lambda cfg: lambda *a, **k: []
        with patch("sys.argv", argv), patch("sys.stderr", new_callable=io.StringIO), patch(
                "sys.stdout", new_callable=io.StringIO) as out, patch.object(sd, "client", empty), patch.dict(
                main.__globals__, client=empty, execute=execute):
            self.assertEqual(main(), 0)
        results = json.loads(out.getvalue())
        self.assertEqual(results["4886"]["outcome"], "FAIL")
        self.assertEqual(results["4887"]["outcome"], "BLOCKED")
        self.assertEqual(results["4887"]["probe"], "no-form")
        self.assertEqual(results["4872"]["outcome"], "PASS")

    def test_import_never_posts_on_collision_without_folders(self):
        from datetime import datetime, timezone
        year = datetime.now(timezone.utc).year
        sd.configure_runtime(self.data, self.path)
        sign = f"Fn.0000.1.{year}.CM"
        def get(endpoint, **filters):
            self.assertEqual(endpoint, "lista-spraw")
            if "symbol_sprawy" in filters:
                self.assertEqual(filters["symbol_sprawy"], f"Fn.0000.12345.{year - 1}")
                return [{"symbol": filters["symbol_sprawy"] + ".CM"}]
            return [{"sprawa_id": 9, "symbol": sign}]

        with patch.object(sd, "_reference_cases", {("st_1", "9", sign)}), patch.object(
                sd, "client", return_value=get), patch.object(sd.random, "randrange", return_value=12345), patch.object(
                sd, "post_form") as submit, self.assertRaisesRegex(ValueError, "zajęty"):
            sd.verify_case_import(self.path, False)
        submit.assert_not_called()

    def test_radix_documents_use_discovered_code_and_never_promote_to_pass(self):
        sd.configure_runtime(self.data, self.path)
        probe = runpy.run_path(str(Path(__file__).with_name("run-postman.py")))["probe"]
        def get(endpoint, **filters):
            if endpoint == "radix-lista-formularzy":
                return [{"code": "F1", "desc": "Test"}]
            self.assertEqual(endpoint, "radix-lista-dokumentow")
            self.assertEqual(filters["kod_formularza"], "F1")
            return [{"kod_formularza": "F2", "dokument_data_rejestracji": filters["data_rejestracji_od"]}]
        with patch.dict(probe.__globals__, client=lambda cfg: get):
            self.assertEqual(probe(self.path, "radix-documents", None, {}), "invalid")

    def test_statement_empty_uses_synthetic_identity_without_reference(self):
        sd.configure_runtime(self.data, self.path)
        with patch.object(sd, "client") as client:
            sample = sd.prepare_statements(self.path, {"statement-empty"})
            self.assertRegex(sample["SD_STATEMENT_ABSENT_PESEL"], r"^90[23]\d{8}$")
            self.assertTrue(sample["SD_STATEMENT_TO"].startswith(sample["SD_STATEMENT_FROM"]))
            client.return_value.assert_not_called()
            with self.assertRaises(ValueError):
                sd.prepare_statements(self.path, {"statement"})

    def test_report_stage_without_secret(self):
        pipeline = Path(__file__).with_name("Jenkinsfile").read_text(encoding="utf-8")
        code = pipeline.split("python3 - <<'PY' | ssh", 1)[1].split("\n", 1)[1].split("\nPY\n")[0]
        env = self.data.copy()
        del env["PROFILE_SECRET"]
        with patch.dict("os.environ", env, clear=True), patch("sys.stdout", new_callable=io.StringIO) as out:
            exec(code, {})
        self.assertEqual(json.loads(out.getvalue()), dict(env, PROFILE_SECRET=""))
