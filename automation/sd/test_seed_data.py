import base64
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import seed_data as seed


class SeedTests(unittest.TestCase):
    def schedule(self, cases=4, incoming=5, outgoing=2, years="2024,2025", classes="001,3125"):
        return seed.plan(cases, incoming, outgoing, years, classes, "pismo,wniosek", datetime(2026, 1, 1))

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
        get = Mock(return_value={"file_id": 12, "file_mime": "application/pdf", "file_name": "test-1.pdf",
                                 "file_content": base64.b64encode(seed.make_pdf("1")).decode()})
        self.assertEqual(seed.add_pdf(post, get, "1"), "12")
        get.return_value["file_content"] = "changed"
        with self.assertRaises(ValueError):
            seed.add_pdf(post, get, "1")


if __name__ == "__main__":
    unittest.main()
