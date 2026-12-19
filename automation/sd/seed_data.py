"""Create and read back a bounded set of synthetic cases and documents."""
import base64
import os
from pathlib import Path
from datetime import datetime, timedelta
import json
import re
from random import choice, randint
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

FLAGS = dict(czy_szczegoly_interesantow="false", czy_tresc_zalacznikow="false")


def split(text):
    values = [s.strip() for s in text.split(",")]
    if not all(values) or len(values) != len(set(values)):
        raise ValueError("Usuń puste lub powtórzone pozycje.")
    return values


def plan(cases, incoming, outgoing, years, classes, kinds, now):
    if not 1 <= cases <= 1000 or min(incoming, outgoing) < 0 or incoming + outgoing > 5000:
        raise ValueError("Podaj 1–1000 spraw i 0–5000 dokumentów łącznie.")
    years = split(years) if years else [str(now.year)]
    kinds = split(kinds)
    classes = split(classes)
    if any(not re.fullmatch(r"[0-9]{4}", y) or not 1900 <= int(y) <= now.year for y in years):
        raise ValueError("Podaj lata od 1900 do bieżącego roku.")
    if any(not re.fullmatch(r"[a-z0-9_-]{1,64}", k) for k in kinds):
        raise ValueError("Podaj identyfikatory rodzajów ze słownika eZD.")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", code) for code in classes):
        raise ValueError("Niepoprawny symbol JRWA.")
    if max(len(years), len(classes)) > cases or (incoming + outgoing and len(kinds) > incoming + outgoing):
        raise ValueError("Za mało spraw lub dokumentów dla wszystkich podanych lat, klas lub rodzajów.")
    result = []
    # Rotate classes between full cycles, including when both lists have equal length.
    from math import lcm
    cycle = lcm(len(years), len(classes))
    for i in range(cases):
        year = int(years[i % len(years)])
        day = now.date() if year == now.year else datetime(year, 6, 15).date()
        code = classes[(i + i // cycle) % len(classes)]
        result.append((day, code, []))
    for i in range(incoming + outgoing):
        result[i % cases][2].append(("DKP" if i < incoming else "OUT", kinds[i % len(kinds)]))
    return result


def require(row, **expected):
    missing = [key for key, value in expected.items()
               if not isinstance(row, dict) or str(row.get(key)) != str(value)]
    if missing:
        raise ValueError("Niezgodny odczyt pól: " + ", ".join(missing))


def identity(row, key, seen):
    value = str(row.get(key, ""))
    if not re.fullmatch("[1-9][0-9]*", value) or value in seen or not row.get("symbol"):
        raise ValueError("Brak znaku lub nieprawidłowe albo powtórzone ID.")
    seen.add(value)
    return value


def emit(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def make_pdf(title):
    """Single-page PDF with a readable subject instead of an internal ID."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", title.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^a-zA-Z0-9 ,.-]", "", plain)[:74]
    text = f"BT /F1 10 Tf 50 750 Td (Zalacznik: {plain}) Tj ET\n"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}endstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    content = "%PDF-1.4\n"
    offsets = ["0000000000 65535 f \n"]
    for index, obj in enumerate(objects, 1):
        offsets.append(f"{len(content):010} 00000 n \n")
        content += f"{index} 0 obj\n{obj}\nendobj\n"
    start = len(content)
    content += f"xref\n0 {len(offsets)}\n" + "".join(offsets)
    content += f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    return content.encode("ascii")


def add_pdf(post, get, did, title):
    content = base64.b64encode(make_pdf(title)).decode("ascii")
    name = "Zalacznik do pisma.pdf"
    saved = post("sd", "dodaj-zalacznik-do-dokumentu", dokument_id=did, file_name=name,
                 file_mime="application/pdf", file_content=content)
    require(saved, dokument_id=did)
    fid = str(saved.get("file_id"))
    if not fid.isdecimal() or int(fid) <= 0:
        raise ValueError(f"Dokument {did}: brak ID załącznika.")
    received = get("wez-zalacznik", zalacznik_id=fid)
    require(received, file_content=content, file_name=name, file_mime="application/pdf", file_id=fid)
    return fid


# Pools from TESTY WERSJI API SD, including repeated entries to preserve weighting.
MALE_NAMES = (
    "Jan", "Piotr", "Krzysztof", "Michał", "Tomasz", "Paweł", "Andrzej",
    "Marcin", "Mateusz", "Jakub", "Łukasz", "Adam", "Marek", "Grzegorz",
    "Dariusz", "Rafał", "Kamil", "Patryk", "Damian", "Bartosz",
    "Wojciech", "Maciej", "Szymon", "Mikołaj", "Karol", "Sebastian",
    "Artur", "Norbert", "Przemysław", "Daniel", "Robert", "Tadeusz",
    "Jerzy", "Henryk", "Zbigniew", "Jacek", "Ryszard", "Cezary",
)
FEMALE_NAMES = (
    "Anna", "Katarzyna", "Agnieszka", "Magdalena", "Ewa", "Joanna",
    "Małgorzata", "Monika", "Aleksandra", "Natalia", "Paulina",
    "Karolina", "Patrycja", "Marta", "Justyna", "Weronika",
    "Kinga", "Barbara", "Elżbieta", "Zofia", "Emilia", "Julia",
    "Maria", "Hanna", "Oliwia", "Wiktoria", "Laura", "Alicja",
    "Antonina", "Gabriela", "Lena", "Dominika", "Sylwia",
)
FIRST_NAMES = MALE_NAMES + FEMALE_NAMES
LAST_NAMES = (
    "Nowak", "Kowalski", "Wiśniewski", "Wójcik", "Kowalczyk",
    "Kamiński", "Lewandowski", "Zieliński", "Szymański", "Woźniak",
    "Dąbrowski", "Kozłowski", "Jankowski", "Mazur", "Krawczyk",
    "Piotrowski", "Grabowski", "Nowakowski", "Pawłowski", "Michalski",
    "Król", "Wieczorek", "Wróbel", "Jabłoński", "Dudek",
    "Stępień", "Jaworski", "Malinowski", "Adamczyk", "Walczak",
    "Zając", "Górski", "Pawlak", "Rutkowski", "Sikora",
    "Olszewski", "Baran", "Tomaszewski", "Pietrzak", "Marciniak",
    "Kubiak", "Lis", "Jakubowski", "Wasilewski", "Kaczmarek",
    "Kalinowski", "Bąk", "Piątek", "Chmielewski", "Sawicki",
    "Czarnecki", "Kucharski", "Kopeć", "Kurek", "Borkowski",
    "Kania", "Mazurek", "Kłos", "Bednarek", "Wilk",
    "Głowacki", "Sokołowski", "Tomczak", "Kaczor", "Urban",
    "Mucha", "Majewski", "Szczepański", "Błaszczyk", "Cieślak",
    "Mikołajczyk", "Rogowski", "Domański", "Sobczak", "Szulc",
    "Kowalik", "Krajewski", "Zalewski", "Olejniczak", "Kołodziej",
    "Kubiak", "Włodarczyk", "Bielawski", "Rybak", "Pawelski",
    "Ratajczak", "Gajewski", "Musiał", "Sadowski", "Czarna",
    "Brzeziński", "Matuszewski", "Kędzierski", "Puchała", "Kurek",
)
ADDRESSES = (
    ("Świebodzice", "58-160", ("Wałbrzyska", "Piłsudskiego", "Mickiewicza", "Sienkiewicza", "Żeromskiego")),
    ("Wrocław", "50-001", ("Legnicka", "Grabiszyńska", "Powstańców Śląskich", "Hallera", "Kościuszki")),
    ("Warszawa", "00-001", ("Marszałkowska", "Puławska", "Aleje Jerozolimskie", "Mokotowska", "Targowa")),
    ("Kraków", "30-001", ("Dietla", "Karmelicka", "Opolska", "Lubicz", "Starowiślna")),
    ("Poznań", "60-001", ("Głogowska", "Dąbrowskiego", "Hetmańska", "Grunwaldzka", "Bukowska")),
    ("Gdańsk", "80-001", ("Kartuska", "Grunwaldzka", "Długa", "Słowackiego", "Kołobrzeska")),
)


def surname(base, female):
    if base == "Czarna":
        return "Czarna" if female else "Czarny"
    if female and base.endswith(("ski", "cki", "dzki")):
        return base[:-1] + "a"
    return base


def person_data(pesel=None):
    names = FIRST_NAMES if not pesel else (MALE_NAMES if int(pesel[9]) % 2 else FEMALE_NAMES)
    first = choice(names)
    last = surname(choice(LAST_NAMES), first in FEMALE_NAMES)
    name = f"{first} {last}"
    city, code, streets = choice(ADDRESSES)
    street = choice(streets)
    house, flat = str(randint(1, 200)), str(randint(1, 100))
    fields = dict(typ="osoba", imie=first, nazwisko=last, nazwa=name, miasto=city,
                  kod_pocztowy=code, ulica=street, nr_domu=house, nr_mieszkania=flat)
    if pesel:
        fields["pesel"] = pesel
    return fields


def person_form(fields):
    return {f"interesant[{key}]": value for key, value in fields.items()}


def check_person(people, person, fields):
    if not isinstance(people, list) or len(people) != 1:
        raise ValueError(f"Dokument: brak jednoznacznych danych interesanta {person}.")
    require(people[0], interesant_id=person, interesant_typ="osoba", interesant_imie=fields["imie"],
            interesant_nazwisko=fields["nazwisko"], interesant_nazwa=fields["nazwa"])
    addresses = people[0].get("interesantAdres")
    if not isinstance(addresses, list) or len(addresses) != 1:
        raise ValueError(f"Interesant {person}: oczekiwano jednego adresu.")
    require(addresses[0], interesant_id=person, interesant_adres_miasto=fields["miasto"],
            interesant_adres_kod_pocztowy=fields["kod_pocztowy"], interesant_adres_ulica=fields["ulica"],
            interesant_adres_nrdomu=fields["nr_domu"], interesant_adres_nrmieszkania=fields["nr_mieszkania"])


def add_person(post, get, did, fields=None):
    fields = fields or person_data()
    saved = post("sd", "dodaj-interesanta-do-dokumentu", dokument_id=did, **person_form(fields))
    require(saved, dokument_id=did)
    person = str(saved.get("interesant_id"))
    if not person.isdecimal() or int(person) <= 0:
        raise ValueError(f"Dokument {did}: brak ID interesanta.")
    rows = get("lista-interesantow-w-dokumencie", dokument_id=did)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError(f"Dokument {did}: oczekiwano jednego interesanta.")
    require(rows[0], id=person, nazwa=fields["nazwa"])
    check_person(get("wez-interesanta", interesant_id=person), person, fields)
    return person


# Genitive phrases shared by the case and its correspondence (municipal JRWA).
SUBJECTS = {
    "0000": ("organizacji pracy rady gminy", "harmonogramu dyżurów radnych"),
    "0001": ("planu pracy rady gminy", "sprawozdania z działalności rady gminy"),
    "0002": ("porządku obrad rady gminy", "terminu sesji rady gminy"),
    "0003": ("interpelacji radnego w sprawie remontu drogi", "budowy chodnika zgłoszonej przez radnego"),
    "0004": ("dyżurów przewodniczącego rady gminy", "spotkania z przewodniczącym rady gminy"),
    "0005": ("budowy placu zabaw na prośbę mieszkańców", "spotkania mieszkańców z radą gminy"),
    "0006": ("projektu uchwały budżetowej", "projektu uchwały w sprawie nazw ulic"),
    "0007": ("publikacji uchwały rady gminy", "wykonania uchwały rady gminy"),
    "0030": ("wyborów do młodzieżowej rady gminy", "zgłoszenia kandydatów do młodzieżowej rady gminy"),
    "0032": ("wyborów do rady seniorów", "zgłoszenia kandydatów do rady seniorów"),
    "0042": ("aktualizacji danych radnego", "zmiany adresu do korespondencji radnego"),
    "0045": ("szkolenia radnych gminy", "udziału radnych w warsztatach samorządowych"),
    "0147": ("przeglądu systemu zarządzania jakością", "audytu jakości obsługi mieszkańców"),
    "1610": ("serwisu skanera kancelaryjnego", "wymiany czytnika kodów kreskowych"),
    "1633": ("wypożyczenia akt z archiwum zakładowego", "udostępnienia dokumentacji archiwalnej"),
    "3111": ("aktualizacji rejestru podatkowego", "korekty danych w ewidencji podatkowej"),
    "3120": ("wymiaru podatku od nieruchomości", "korekty powierzchni budynku do celów podatkowych"),
    "3121": ("zwolnienia z podatku rolnego", "przeliczenia podatku rolnego"),
    "3122": ("wymiaru podatku leśnego", "korekty deklaracji na podatek leśny"),
    "3123": ("łącznego zobowiązania podatkowego rolnika", "korekty nakazu płatniczego dla rolnika"),
    "3124": ("podatku od środków transportowych", "korekty deklaracji podatkowej po sprzedaży pojazdu"),
    "3126": ("podatku od spadku", "podatku od darowizny"),
    "3127": ("łącznego zobowiązania podatkowego osoby niebędącej rolnikiem",),
    "3130": ("zwrotu opłaty skarbowej", "zwolnienia z opłaty skarbowej"),
    "3131": ("rozliczenia opłaty eksploatacyjnej", "korekty opłaty eksploatacyjnej"),
    "3132": ("poboru opłaty targowej", "rozliczenia opłaty targowej"),
    "3133": ("rozliczenia opłaty ewidencyjnej CEPiK",),
    "5345": ("udostępnienia danych z ewidencji ludności", "zaświadczenia o zameldowaniu"),
    "5361": ("wydania zaświadczenia o braku przeszkód do zawarcia małżeństwa",),
    "6131": ("zezwolenia na usunięcie drzewa", "usunięcia krzewów z terenu działki"),
    "6232": ("ewidencji wytwarzanych odpadów", "sposobu gospodarowania odpadami"),
}
# Broader topics for other classes in the municipal schedule.
GROUPS = {
    "00": "prac organów gminy", "01": "organizacji gminy", "02": "udziału gminy w organizacjach",
    "03": "współpracy z innymi jednostkami", "04": "dofinansowania projektu gminnego",
    "05": "promocji gminy", "06": "realizacji programu gminnego", "07": "obsługi prawnej gminy",
    "10": "udziału w posiedzeniu", "11": "prac zespołu urzędu", "12": "zbioru aktów normatywnych",
    "13": "informatyzacji urzędu", "14": "udostępniania i ochrony informacji",
    "15": "rozpatrzenia zgłoszenia mieszkańca", "16": "obiegu dokumentacji urzędu",
    "17": "kontroli wewnętrznej", "20": "stosowania przepisów kadrowych", "21": "warunków zatrudnienia",
    "22": "ewidencji pracowników", "23": "organizacji bezpiecznej pracy", "24": "szkolenia pracowników",
    "25": "utrzymania obiektów gminnych", "26": "gospodarki materiałowej", "27": "zamówienia publicznego",
    "30": "realizacji budżetu gminy", "31": "rozliczenia należności gminnych", "32": "rozliczeń księgowych",
    "40": "działalności kulturalnej", "41": "ochrony zabytków", "42": "organizacji zajęć sportowych",
    "43": "turystyki i wypoczynku", "44": "organizacji oświaty", "50": "organizacji prac komisji",
    "51": "działalności organizacji pozarządowej", "52": "działalności pożytku publicznego",
    "53": "obsługi spraw obywatelskich", "54": "dokumentacji pojazdów i kierowców",
    "55": "bezpieczeństwa mieszkańców", "60": "ochrony środowiska", "61": "ochrony zasobów przyrody",
    "62": "oddziaływania na środowisko", "63": "gospodarki wodnej", "64": "ochrony gruntów",
    "65": "eksploatacji złóż", "66": "dokumentacji geodezyjnej", "67": "zagospodarowania przestrzennego",
    "68": "gospodarowania nieruchomościami", "70": "usług komunalnych", "71": "zasobów mieszkaniowych",
    "72": "organizacji komunikacji drogowej", "73": "wsparcia lokalnego rynku pracy",
    "74": "ochrony praw konsumenta", "80": "ochrony zdrowia", "81": "pomocy społecznej",
    "82": "świadczeń z pomocy społecznej", "83": "wypłaty świadczeń", "84": "rehabilitacji społecznej",
}
CASE_LABELS = ("Rozpatrzenie wniosku w sprawie", "Ustalenia dotyczące", "Zebranie informacji na temat",
               "Weryfikacja dokumentacji dotyczącej")
INCOMING = ("Wniosek w sprawie", "Uzupełnienie wniosku w sprawie", "Zapytanie w sprawie")
OUTGOING = ("Odpowiedź na pismo w sprawie", "Wezwanie do uzupełnienia dokumentów w sprawie",
            "Zawiadomienie w sprawie", "Informacja dotycząca")
KINDS = {"wniosek": "Wniosek", "decyzja": "Decyzja", "postanowienie": "Postanowienie",
         "zaswiadczenie": "Zaświadczenie", "wezwanie": "Wezwanie", "zawiadomienie": "Zawiadomienie",
         "informacja": "Informacja", "protokol": "Protokół", "oswiadczenie": "Oświadczenie"}


def draw_title(labels, subjects, used):
    pool = [(f"{label} {subject}", subject) for subject in subjects for label in labels]
    title, subject = choice([pair for pair in pool if pair[0] not in used] or pool)
    used.add(title)
    return title, subject


INVOICE_SERVICES = (
    "dostawę papieru do drukarek", "przegląd instalacji elektrycznej",
    "serwis urządzeń biurowych", "wymianę oświetlenia w sali obrad",
    "dostawę materiałów biurowych", "naprawę kserokopiarki",
)


def invoice_data():
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    number = f"FV/{randint(10000, 99999)}/{now:%m/%Y}"
    return dict(number=number, title=f"Faktura za {choice(INVOICE_SERVICES)} – {number}")


# Case subject, incoming correspondence, outgoing correspondence.
TOPICS = {
    "3125": (
        ("Zwrot nadpłaty podatku od nieruchomości", "Wniosek o zwrot nadpłaty podatku od nieruchomości", "Zawiadomienie o zwrocie nadpłaty podatku od nieruchomości"),
        ("Rozłożenie zaległości podatkowej na raty", "Wniosek o rozłożenie zaległości podatkowej na raty", "Propozycja harmonogramu spłaty zaległości podatkowej"),
        ("Korekta powierzchni użytkowej budynku mieszkalnego", "Informacja o zmianie powierzchni użytkowej budynku", "Wezwanie do przedłożenia pomiarów powierzchni budynku"),
        ("Odroczenie terminu płatności podatku rolnego", "Prośba o odroczenie płatności podatku rolnego", "Zawiadomienie o nowym terminie płatności podatku rolnego"),
        ("Umorzenie odsetek od zaległości podatkowej", "Wniosek o umorzenie odsetek za zwłokę", "Wezwanie do uzupełnienia wniosku o umorzenie odsetek"),
        ("Zaliczenie nadpłaty na poczet przyszłych rat podatku", "Dyspozycja zaliczenia nadpłaty na kolejną ratę podatku", "Potwierdzenie rozliczenia nadpłaty na poczet kolejnych rat"),
        ("Zmiana wymiaru podatku po sprzedaży mieszkania", "Zgłoszenie sprzedaży lokalu mieszkalnego", "Informacja o zmianie wymiaru podatku po sprzedaży lokalu"),
        ("Zwolnienie budynku gospodarczego z podatku od nieruchomości", "Wniosek o zwolnienie budynku gospodarczego z podatku", "Wezwanie do udokumentowania sposobu użytkowania budynku gospodarczego"),
        ("Ustalenie wysokości podatku leśnego po nabyciu gruntu", "Informacja o nabyciu działki leśnej", "Zawiadomienie o wysokości podatku leśnego"),
        ("Wyjaśnienie rozbieżności w rozliczeniu podatku od nieruchomości", "Kopia potwierdzenia wpłaty raty podatku od nieruchomości", "Wyjaśnienie sposobu zaksięgowania wpłaty podatku od nieruchomości"),
        ("Zmiana podatnika po nabyciu spadku", "Zgłoszenie nabycia nieruchomości w drodze spadku", "Wezwanie do przedstawienia dokumentów potwierdzających nabycie spadku"),
        ("Korekta udziałów współwłaścicieli nieruchomości", "Zgłoszenie zmiany udziałów we współwłasności działki", "Potwierdzenie aktualizacji udziałów w ewidencji podatkowej"),
    ),
    "001": (
        ("Przygotowanie sesji poświęconej raportowi o stanie gminy", "Zgłoszenie udziału mieszkańca w debacie nad raportem", "Potwierdzenie udziału w debacie nad raportem o stanie gminy"),
        ("Rozpatrzenie zmian w budżecie na sesji rady gminy", "Projekt zmian w budżecie gminy", "Przekazanie materiałów na sesję w sprawie zmian budżetowych"),
        ("Udostępnienie nagrania z sesji rady gminy", "Prośba o dostęp do nagrania obrad rady gminy", "Informacja o publikacji nagrania z sesji rady"),
        ("Organizacja wspólnego posiedzenia komisji rady", "Propozycje tematów wspólnego posiedzenia komisji", "Zaproszenie na wspólne posiedzenie komisji rady"),
        ("Zmiana miejsca obrad rady gminy", "Wniosek o przeniesienie obrad do sali konferencyjnej", "Zawiadomienie o zmianie miejsca sesji rady gminy"),
        ("Ustalenie porządku obrad sesji rady gminy", "Wniosek o rozszerzenie porządku obrad", "Zawiadomienie o zmianie porządku obrad sesji rady gminy"),
        ("Organizacja sesji budżetowej rady gminy", "Projekt budżetu do rozpatrzenia na sesji rady", "Zaproszenie na sesję budżetową rady gminy"),
        ("Przyjęcie protokołu z sesji rady gminy", "Uwagi radnego do protokołu z sesji", "Odpowiedź na uwagi do protokołu z sesji"),
        ("Zwołanie nadzwyczajnej sesji rady gminy", "Wniosek radnych o zwołanie sesji nadzwyczajnej", "Zawiadomienie o terminie sesji nadzwyczajnej"),
        ("Uzgodnienie terminarza posiedzeń rady gminy", "Propozycja terminów posiedzeń rady gminy", "Harmonogram posiedzeń rady gminy"),
    ),
    "5344": (
        ("Wymiana dowodu osobistego po upływie terminu ważności", "Wniosek o wydanie dowodu w związku z upływem terminu ważności", "Informacja o terminie odbioru dowodu osobistego"),
        ("Wydanie dowodu osobistego dziecku", "Wniosek rodzica o wydanie dowodu osobistego dziecku", "Informacja o zasadach odbioru dowodu dziecka"),
        ("Zawieszenie certyfikatów dowodu osobistego", "Zgłoszenie zawieszenia certyfikatów dowodu osobistego", "Potwierdzenie zawieszenia certyfikatów dowodu osobistego"),
        ("Cofnięcie zawieszenia certyfikatów dowodu osobistego", "Zgłoszenie odnalezienia dowodu osobistego", "Potwierdzenie cofnięcia zawieszenia certyfikatów"),
        ("Wymiana uszkodzonego dowodu osobistego", "Zgłoszenie uszkodzenia dowodu osobistego", "Informacja o wymianie uszkodzonego dokumentu"),
        ("Przyjęcie wniosku o dowód osobisty w miejscu pobytu", "Prośba o wizytę urzędnika w miejscu pobytu", "Uzgodnienie terminu przyjęcia wniosku poza urzędem"),
        ("Odbiór dowodu osobistego przez pełnomocnika", "Pełnomocnictwo do odbioru dowodu osobistego", "Informacja o warunkach odbioru dowodu przez pełnomocnika"),
        ("Wymiana dowodu osobistego po zmianie nazwiska", "Wniosek o wymianę dowodu po zmianie nazwiska", "Zawiadomienie o możliwości odbioru nowego dowodu osobistego"),
        ("Zgłoszenie utraty dowodu osobistego", "Zawiadomienie o utracie dowodu osobistego", "Potwierdzenie zgłoszenia utraty dowodu osobistego"),
        ("Wydanie pierwszego dowodu osobistego", "Wniosek o wydanie pierwszego dowodu osobistego", "Wezwanie do uzupełnienia fotografii do dowodu osobistego"),
    ),
}


def case_titles(code, items, used):
    if code in TOPICS:
        pool = TOPICS[code]
        title, incoming, outgoing = choice([row for row in pool if row[0] not in used] or pool)
        used.add(title)
        documents = []
        for direction, kind in items:
            subject = incoming if direction == "DKP" else outgoing
            label = KINDS.get(kind.lower())
            if label and not subject.startswith(label + " "):
                subject = f"{label} – {title[0].lower()}{title[1:]}"
            if subject in documents:
                subject = ("Uzupełnienie pisma" if direction == "DKP" else "Dodatkowe wyjaśnienia") + " – " + subject
            documents.append(subject)
        return title, documents

    subjects = SUBJECTS.get(code)
    if not subjects:
        subjects = (GROUPS[code[:2]],) if code[:2] in GROUPS else (
            "uzupełnienia dokumentacji", "sprostowania danych we wniosku",
            "udostępnienia informacji", "przekazania dodatkowych wyjaśnień")
    title, subject = draw_title(CASE_LABELS, subjects, used)
    documents = []
    seen = set()
    for direction, kind in items:
        label = KINDS.get(kind.lower())
        if label:
            labels = (label + " w sprawie", label + " w przedmiocie")
        else:
            labels = INCOMING if direction == "DKP" else OUTGOING
        documents.append(draw_title(labels, [subject], seen)[0])
    return title, documents



def populate(config, rows, batch, apply, pdf, dates, party, previous_titles=()):
    from sd_fixture import ORIGIN, REQUESTS, client, writer
    get = client(config)
    post = writer(config)
    cases, docs = set(), set()
    used_titles = set(previous_titles)
    emit(instance=ORIGIN, batch=batch, apply=apply, pdf=pdf, party=party, cases=len(rows),
         documents=sum(len(items) for _, _, items in rows))
    for i, (day, code, items) in enumerate(rows, 1):
        REQUESTS.clear()
        if not apply:
            emit(case=i, jrwa=code, date=day.isoformat(), documents=items, close=dates.get(i))
            continue
        title, names = case_titles(code, items, used_titles)
        deadline = (day + timedelta(days=14)).isoformat() + " 12:00:00"
        case = post("sd", "nowa-sprawa", tytul_sprawy=title, symbol_jrwa=code,
                    rok=day.year, termin_sprawy=deadline)
        cid = identity(case, "id", cases)
        emit(created="case", batch=batch, jrwa=code, id=cid, symbol=case["symbol"], title=title)
        details = get("szczegoly-sprawy", sprawa_id=cid, czy_lista_dokumentow="false", **FLAGS)
        require(details, sprawa_id=cid, symbol=case["symbol"], rok=day.year,
                jrwa_symbol=code, stanowisko_id=config["station"], tytul_sprawy=title)
        expected = {}
        for (direction, kind), name in zip(items, names):
            fields = dict(dokument_tytul=name, typ_dokumentu=kind)
            if direction == "DKP":
                doc = post("geoinfo", "dodaj-dokument-przychodzacy", **fields,
                           data_wplywu=day.isoformat(), data_widniejaca_na_pismie=day.isoformat())
            else:
                doc = post("sd", "nowy-dokument-w-sprawie", sprawa_id=cid, **fields)
                doc["symbol"] = doc.get("symbol_dokumentu")
            did = identity(doc, "dokument_id", docs)
            emit(created=direction, batch=batch, id=did, symbol=doc["symbol"], title=name, case_id=cid)
            if direction == "DKP":
                post("geoinfo", "dodaj-zarejestrowany-dokument-w-sprawie", returns_data=False,
                     sprawa_id=cid, dokument_id=did)
            else:
                require(doc, sprawa_id=cid)
            fid = add_pdf(post, get, did, name) if pdf else ""
            person = add_person(post, get, did) if party else ""
            expected[did] = (name, kind, doc["symbol"], direction, fid, person)
        saved = get("lista-dokumentow-w-sprawie", sprawa_id=cid, **FLAGS)
        if not isinstance(saved, list) or len(saved) != len(expected) or {
            str(d.get("dokument_id")) for d in saved
        } != set(expected):
            raise ValueError(f"Sprawa {cid}: niezgodna liczba lub ID dokumentów.")
        for d in saved:
            did = str(d["dokument_id"])
            name, kind, symbol, direction, fid, person = expected[did]
            require(d, dokument_rodzaj=kind, dokument_tytul=name)
            if direction == "DKP":
                require(d, symbol=symbol)
                for field in ("data_wplywu", "dokument_data_na_dokumencie"):
                    if str(d.get(field))[:10] != day.isoformat():
                        raise ValueError(f"Dokument {did}: {field} oczekiwano {day}, odczytano {str(d.get(field))[:10]}.")
            emit(verified_document=did, pdf_id=fid, person_id=person, direction=direction, kind=kind, registered=d.get("data_rejestracji"),
                 received=d.get("data_wplywu"), document_date=d.get("dokument_data_na_dokumencie"))
        emit(verified=case["symbol"], batch=batch, title=details["tytul_sprawy"], jrwa=code, year=day.year, opened=details.get("data_zalozenia"), case_id=cid, documents=len(saved), close=dates.get(i))
    emit(result="OK" if apply else "PREVIEW", cases=len(cases), documents=len(docs))


def configuration(settings, profile, read_config):
    token = settings.get("TOKEN", "")
    if token:
        cfg = {"token": token, "ca_cert": None}
        if (Path.home() / "rootCA.crt").is_file():
            cfg["ca_cert"] = str(Path.home() / "rootCA.crt")
        if profile.is_file():
            ca = Path(json.loads(profile.read_text(encoding="utf-8"))["ca_cert"]).expanduser()
            cfg["ca_cert"] = str(ca if ca.is_absolute() else profile.parent / ca)
    else:
        cfg = read_config(profile, False)
    if not cfg["token"].isascii() or not cfg["token"].isprintable() or " " in cfg["token"]:
        raise ValueError("Niepoprawny format tokenu użytkownika.")
    for field, key in (("STATION", "station"), ("JRWA", "jrwa")):
        value = settings[field].strip() or cfg.get(key, "")
        if not value or (key == "station" and not re.fullmatch(r"[\w.-]{1,128}", value)):
            raise ValueError(f"Uzupełnij poprawne {field}.")
        cfg[key] = value
    return cfg


def closing_dates(settings, schedule, today):
    if settings.get("CLOSE") != "true":
        return {}
    percent = int(settings["PERCENT"])
    if not 1 <= percent <= 100:
        raise ValueError("Odsetek zakończonych spraw musi wynosić od 1 do 100.")
    count = (len(schedule) * percent + 99) // 100
    raw = settings.get("END_DATE", "auto").strip()
    fixed = None if raw == "auto" else datetime.strptime(raw, "%Y-%m-%d").date()
    result = {}
    for i, (day, _, _) in enumerate(schedule[:count], 1):
        end = fixed or min(today, day.replace(month=12, day=31))
        if end > today or end.year < day.year:
            raise ValueError(f"Data zakończenia musi mieścić się między {day.year}-01-01 a {today}.")
        result[i] = end.isoformat()
    return result


def confirm_closed(get, cfg, rows):
    for row in rows:
        details = get("szczegoly-sprawy", sprawa_id=row["id"], czy_lista_dokumentow="false", **FLAGS)
        require(details, sprawa_id=row["id"], symbol=row["symbol"], tytul_sprawy=row["title"],
                stanowisko_id=cfg["station"], status="Zakończona")
        actual = str(details.get("data_zakonczenia"))[:10]
        if actual != row["close"]:
            raise ValueError(f"{row['symbol']}: oczekiwano {row['close']}, odczytano {actual}.")
        emit(closed=row["id"], symbol=row["symbol"], actual=actual)


def main(settings):
    instance = settings["EZD_INSTANCE"].strip().removesuffix(".dev.ezd")
    os.environ["SD_INSTANCE"] = instance
    from sd_fixture import DEFAULT_CONFIG, client, read_config

    if settings["APPLY"] not in ("true", "false"):
        raise ValueError("Nieprawidłowy tryb zapisu.")
    cfg = configuration(settings, DEFAULT_CONFIG, read_config)
    if "verify_closed" in settings:
        confirm_closed(client(cfg), cfg, settings["verify_closed"])
        return
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    years = settings["YEARS"].strip()
    if years == "auto":
        years = f"{now.year-1},{now.year}" if int(settings["CASES"]) > 1 else str(now.year-1)
    count = int(settings["CASES"])
    outgoing = count if settings["OUTGOING"] == "auto" else int(settings["OUTGOING"])
    schedule = plan(count, int(settings["DKP"]), outgoing,
                    years, cfg["jrwa"], settings["TYPES"], now)
    dates = closing_dates(settings, schedule, now.date())
    schedule = [(min(day, datetime.fromisoformat(dates[i]).date()) if i in dates else day, code, docs)
                for i, (day, code, docs) in enumerate(schedule, 1)]
    emit(station=cfg["station"], source="Jenkins" if settings.get("TOKEN") else "Postman")
    get = client(cfg)
    for code in split(cfg["jrwa"]):
        if not isinstance(get("lista-spraw", jrwa=code, symbol_sprawy="ZASILANIE-" + uuid4().hex), list):
            raise ValueError("Nie udało się potwierdzić dostępu do listy spraw.")
    populate(cfg, schedule, uuid4().hex[:12], settings["APPLY"] == "true", settings.get("PDF") == "true", dates,
             settings.get("PARTY") == "true", settings.get("USED_TITLES", ()))


if __name__ == "__main__":
    try:
        main(json.load(sys.stdin))
    except (OSError, ValueError, KeyError) as error:
        print(f"STOP: {error}. Przed ponowieniem sprawdź zapisane ID w raporcie.", file=sys.stderr)
        sys.exit(2)
