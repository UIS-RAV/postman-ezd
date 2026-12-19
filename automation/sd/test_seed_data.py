import base64
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import seed_data as seed
import seed_job


class SeedTests(unittest.TestCase):
    def schedule(self, cases=4, incoming=5, outgoing=2, years="2024,2025", classes="001,3125"):
        return seed.plan(cases, incoming, outgoing, years, classes, "pismo,wniosek", datetime(2026, 1, 1))

    def test_titles_match_case_and_direction(self):
        for code, topics in seed.SUBJECTS.items():
            with self.subTest(code=code):
                title, docs = seed.case_titles(code, [("DKP", "pismo"), ("OUT", "pismo"),
                                                       ("OUT", "decyzja")], set())
                subject = next(t for t in topics if title.endswith(t))
                self.assertIn(docs[0], [f"{label} {subject}" for label in seed.INCOMING])
                self.assertIn(docs[1], [f"{label} {subject}" for label in seed.OUTGOING])
                self.assertTrue(docs[2].startswith("Decyzja ") and docs[2].endswith(subject))
                for value in [title, *docs]:
                    self.assertNotRegex(value, r"ZASILANIE|OUT|DKP|[0-9]{4}")

    def test_specific_jrwa_pairs(self):
        for code, topics in seed.TOPICS.items():
            used = set()
            for _ in topics:
                title, documents = seed.case_titles(code, [("DKP", "pismo"), ("OUT", "pismo")], used)
                self.assertIn((title, *documents), topics)
                self.assertEqual(len(set([title, *documents])), 3)
                for text in [title, *documents]:
                    self.assertNotRegex(text, "AUTO|ZASILANIE|[a-f0-9]{8}")
            self.assertEqual(len(used), len(topics))

    def test_standard_history_then_current(self):
        for code in ("001", "3125", "5344"):
            history = set()
            for _ in range(5):
                seed.case_titles(code, [], history)
            current = set(history)
            for _ in range(5):
                seed.case_titles(code, [], current)
            self.assertEqual(len(current), 10)

    def test_gender_and_address(self):
        for base, male, female in [("Wójcik", "Wójcik", "Wójcik"), ("Czarna", "Czarny", "Czarna"),
                                   ("Rogowski", "Rogowski", "Rogowska"), ("Sawicki", "Sawicki", "Sawicka"),
                                   ("Kania", "Kania", "Kania"), ("Brzeziński", "Brzeziński", "Brzezińska")]:
            self.assertEqual(seed.surname(base, False), male)
            self.assertEqual(seed.surname(base, True), female)
        for digit, names in [("0", seed.FEMALE_NAMES), ("1", seed.MALE_NAMES)]:
            data = seed.person_data("902101000" + digit + "0")
            self.assertIn(data["imie"], names)
            self.assertIn((data["miasto"], data["kod_pocztowy"], data["ulica"]),
                          [(c, z, st) for c, z, streets in seed.ADDRESSES for st in streets])
            self.assertTrue(data["nr_domu"].isdigit() and data["nr_mieszkania"].isdigit())
            self.assertEqual(data["nazwa"], data["imie"] + " " + data["nazwisko"])
        self.assertNotIn("pesel", seed.person_data())

    def test_title_rotation_and_fallback(self):
        used = set()
        for _ in range(10):
            seed.case_titles("3125", [], used)
        self.assertEqual(len(used), 10)
        for group, subject in seed.GROUPS.items():
            title, docs = seed.case_titles(group + "999", [("OUT", "pismo")] * 5, set())
            self.assertTrue(title.endswith(subject))
            self.assertTrue(all(d.endswith(subject) for d in docs))
            self.assertEqual(len(set(docs[:4])), 4)
        self.assertTrue(seed.case_titles("XYZ", [], set())[0])

    def test_close_only_verified_batch(self):
        settings = dict(CASES="1", CLOSE="true", PERCENT="100", ROLE="merytoryczny",
                        EZD_INSTANCE="olcom2", APPLY="true")
        meta = dict(batch="123456abcdef", title="Zwrot opłaty skarbowej", jrwa="3130")
        created = dict(meta, created="case", id="42", symbol="Fn.3130.1.2024")
        verified = dict(meta, case_id="42", verified=created["symbol"], close="2024-12-31")
        for change in (dict(batch="abcdef123456"), dict(case_id="43"), dict(title="Inna"),
                       dict(verified="Inny"), dict(jrwa="3125"), {}):
            rows = [dict(station="st"), dict(batch=meta["batch"]), created,
                    dict(verified, **change), dict(result="OK")]
            with self.subTest(change=change), patch.object(seed_job, "browser") as browser, \
                    patch.object(seed_job, "postman", side_effect=[rows, [dict(closed="42")]]):
                if change:
                    with self.assertRaises(SystemExit):
                        seed_job.run(settings)
                    browser.assert_not_called()
                else:
                    seed_job.run(settings)
                    browser.assert_called_once_with("olcom2", "st", "merytoryczny",
                                                    [dict(created, close=verified["close"])])

    def test_exact_totals_and_distribution(self):
        rows = self.schedule()
        self.assertEqual(len({(d.year, code) for d, code, _ in rows}), 4)
        self.assertEqual([len(items) for _, _, items in rows], [2, 2, 2, 1])
        directions = [direction for _, _, items in rows for direction, kind in items]
        self.assertEqual(directions.count("DKP"), 5)
        self.assertEqual(directions.count("OUT"), 2)
        self.assertEqual(self.schedule(incoming=0, outgoing=0)[0][2], [])

    def test_invalid_plan(self):
        for changes in (dict(cases=0), dict(cases=1), dict(years="2027"), dict(classes="12,12"),
                        dict(incoming=-1), dict(outgoing=5000), dict(classes="12;34")):
            with self.subTest(changes), self.assertRaises(ValueError):
                self.schedule(**changes)

    def test_custom_identity_without_profile(self):
        settings = {"TOKEN": "opaque", "STATION": "stan_1", "JRWA": "001,3125"}
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "missing"
            config = seed.configuration(settings, profile, None)
            self.assertEqual(config["station"], "stan_1")
            with self.assertRaises(ValueError):
                seed.configuration(dict(settings, STATION=""), profile, None)

    @patch("seed_data.emit")
    @patch("sd_fixture.writer")
    @patch("sd_fixture.client")
    def test_preview_no_writes(self, client, writer, emit):
        seed.populate({}, self.schedule(), "abc", False, True, {}, True)
        writer.return_value.assert_not_called()
        self.assertEqual(emit.call_args.kwargs["result"], "PREVIEW")

    def test_archive_dates(self):
        today = datetime(2026, 12, 19).date()
        settings = {"CLOSE": "true", "PERCENT": "30", "END_DATE": "auto"}
        rows = self.schedule()
        self.assertEqual(seed.closing_dates({}, rows, today), {})
        self.assertEqual(seed.closing_dates(settings, rows, today), {1: "2024-12-31", 2: "2025-12-31"})
        for value in ("2027-01-01", "2023-10-10", "2025-02-29"):
            with self.assertRaises(ValueError):
                seed.closing_dates(dict(settings, END_DATE=value), rows, today)

    def test_random_person_and_address(self):
        post = Mock(return_value={"dokument_id": "42", "interesant_id": 88})
        name = "Łukasz Wójcik"
        address = dict(interesant_id=88, interesant_adres_miasto="Gdańsk",
                       interesant_adres_kod_pocztowy="80-001", interesant_adres_ulica="Długa",
                       interesant_adres_nrdomu="200", interesant_adres_nrmieszkania="1")
        person = dict(interesant_id=88, interesant_nazwa=name, interesant_typ="osoba",
                      interesant_imie="Łukasz", interesant_nazwisko="Wójcik", interesantAdres=[address])
        city = next(row for row in seed.ADDRESSES if row[0] == "Gdańsk")
        linked = [{"id": 88, "nazwa": name}]

        def run(rows):
            get = Mock(side_effect=[rows, [person]])
            with patch.object(seed, "choice", side_effect=["Łukasz", "Wójcik", city, "Długa"]) as pick, \
                    patch.object(seed, "randint", side_effect=[200, 1]) as number:
                result = seed.add_person(post, get, "42")
                self.assertEqual([x.args[0] for x in pick.call_args_list],
                                 [seed.FIRST_NAMES, seed.LAST_NAMES, seed.ADDRESSES, city[2]])
                self.assertEqual([x.args for x in number.call_args_list], [(1, 200), (1, 100)])
                return result

        self.assertEqual(run(linked), "88")
        fields = dict(typ="osoba", imie="Łukasz", nazwisko="Wójcik", nazwa=name, miasto="Gdańsk",
                      kod_pocztowy="80-001", ulica="Długa", nr_domu="200", nr_mieszkania="1")
        post.assert_called_once_with("sd", "dodaj-interesanta-do-dokumentu", dokument_id="42",
                                     **{f"interesant[{k}]": v for k, v in fields.items()})
        with self.assertRaises(ValueError):
            run([])
        for bad in ([], [address, address], [dict(address, interesant_id=89)],
                    [dict(address, interesant_adres_nrdomu="201")]):
            person["interesantAdres"] = bad
            with self.assertRaises(ValueError):
                run(linked)

    def test_confirm_actual_date(self):
        case = dict(id="42", symbol="ABC", title="test", close="2025-12-31")
        get = Mock(return_value=dict(sprawa_id=42, symbol="ABC", tytul_sprawy="test", stanowisko_id="st",
                                     status="Zakończona", data_zakonczenia=None))
        with self.assertRaises(ValueError):
            seed.confirm_closed(get, {"station": "st"}, [case])

    def test_pdf_readback(self):
        post = Mock(return_value={"dokument_id": 1, "file_id": 12})
        get = Mock(return_value={"file_id": 12, "file_mime": "application/pdf", "file_name": "Zalacznik do pisma.pdf",
                                 "file_content": base64.b64encode(seed.make_pdf("Pismo")).decode()})
        self.assertEqual(seed.add_pdf(post, get, "1", "Pismo"), "12")
        get.return_value["file_content"] = "changed"
        with self.assertRaises(ValueError):
            seed.add_pdf(post, get, "1", "Pismo")


if __name__ == "__main__":
    unittest.main()
