# API SD — odczyt sprawy

**API-SD-LISTA-001**

Kolekcja RAV używa GET /api.php/api/sd/lista-spraw. Pilot stosuje
wymagane w Swaggerze stanowisko i JRWA oraz filtr po dokładnym znaku
istniejącej sprawy testowej. Osoba przygotowująca dane potwierdza wcześniej,
że konto integracyjne ma dostęp do tej sprawy na podanym stanowisku.

| Krok | Czynność | Oczekiwany rezultat |
|---:|---|---|
| 1 | Wywołaj GET lista-spraw z tokenem, stanowiskiem, JRWA i znakiem sprawy testowej. | HTTP 200. |
| 2 | Sprawdź nagłówek i strukturę odpowiedzi. | JSON z polami code, message i tablicą data. |
| 3 | Sprawdź wynik według znaku sprawy. | Dokładnie jedna pozycja z tym znakiem, ID i tytułem. |

Uruchom runner z Node.js 18 lub nowszym i dostępnym modułem Newman 6.2.3:

```sh
NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt node automation/sd/run-case-read.cjs
```

Wymagane zmienne procesu to SD_TOKEN, SD_STATION, SD_JRWA i SD_CASE_SYMBOL.
Token pobierz z istniejącego magazynu sekretów. Domyślna instancja to
olcom2.dev.ezd. Raport konsolowy podaje kod HTTP i wynik
asercji, bez nagłówków, parametrów i treści odpowiedzi.

Mapowanie Kiwi i oznaczenie automatyzacji po potwierdzonym przebiegu
z rzeczywistymi danymi testowymi.

## Kolejne odczyty

Runner przyjmuje opcjonalny tryb z tabeli. Bez argumentu wykonuje `list`.
Każdy przypadek uruchamia się osobno i używa własnych danych kontrolnych.
Wspólne wymagania to SD_TOKEN i SD_STATION.

| Tryb | Dodatkowe dane | Asercja biznesowa |
|---|---|---|
| list | SD_JRWA, SD_CASE_SYMBOL | Dokładnie jedna sprawa według znaku. |
| details | SD_CASE_ID, SD_CASE_SYMBOL, SD_CASE_TITLE, SD_JRWA | Zgodny ID, znak, tytuł i JRWA. |
| documents | SD_CASE_ID, SD_DOCUMENT_ID, SD_DOCUMENT_TITLE | Wskazany dokument występuje dokładnie raz i ma zgodny tytuł. |
| document | SD_DOCUMENT_ID, SD_DOCUMENT_SYMBOL, SD_DOCUMENT_TITLE | Zgodny ID, symbol i tytuł dokumentu. |
| attachments | SD_DOCUMENT_ID, SD_ATTACHMENT_ID, SD_ATTACHMENT_NAME | Wskazany załącznik występuje dokładnie raz i ma zgodną nazwę. |
| attachment | SD_ATTACHMENT_ID, SD_ATTACHMENT_NAME, SD_ATTACHMENT_MIME, SD_ATTACHMENT_SHA256 | Zgodne metadane, rozmiar i SHA-256 bajtów odczytanych z Base64. |

Plan sprawdzeń wszystkich metod znajduje się w [macierzy](regression-matrix.md).
Opisy przypadków utrzymujemy według [szablonu kroków i oczekiwań Kiwi](kiwi-case-template.md).

Przypadki Kiwi w [planie API-EZD](https://kiwitcms.e-instytucja.local/plan/71/):
[TC-4862](https://kiwitcms.e-instytucja.local/case/4862/) dla list,
[TC-4863](https://kiwitcms.e-instytucja.local/case/4863/) dla szczegółów sprawy,
[TC-4864](https://kiwitcms.e-instytucja.local/case/4864/) dla listy dokumentów,
[TC-4865](https://kiwitcms.e-instytucja.local/case/4865/) dla szczegółów dokumentu,
[TC-4866](https://kiwitcms.e-instytucja.local/case/4866/) dla listy załączników i
[TC-4867](https://kiwitcms.e-instytucja.local/case/4867/) dla pobrania pliku.

Lokalne sprawdzenie asercji wszystkich sześciu metod:

```sh
node automation/sd/check-assertions.cjs
```

Skrypt używa Newmana i lokalnego serwera na 127.0.0.1. Dla każdej metody
sprawdza trzy odpowiedzi: zgodną z próbką, z rozbieżnością danych i
z błędem biznesowym przy HTTP 200.

## Wykonanie zakresu z Kiwi

Klient Kiwi pozostaje na serwerze Playwright. Odczytuje zakres TR z
planu API-EZD, przekazuje przez SSH wyłącznie nazwy wybranych trybów
i zapisuje zwrócone wyniki w wykonaniach nadal w stanie IDLE.
Token SD i dane próbki zostają na Postmanie.

W katalogu roboczym repozytorium na agencie Playwright:

```sh
/opt/ezd-playwright-ts/.venv-kiwi/bin/python automation/sd/run-kiwi.py NUMER_TR
```

Ten wariant wykonuje odczyty i nie zmienia statusów w Kiwi. Opcja
`--publish` jest przeznaczona dla zadania zapisującego zweryfikowany
wynik. Domyślne połączenie SSH używa aliasu `postman`.
Można wskazać inny sprawdzony alias przez `--postman-host`.
Weryfikacja klucza hosta jest wymagana.

Przypadki finansowe TC-4883 i TC-4884 uruchamiają przygotowanie faktury na serwerze
Playwright. Przy aktualizacji skryptów zadania umieść obok `run-kiwi.py` także
`finance-playwright.config.cjs` i `finance-smoke.spec.cjs`. Konfiguracja korzysta
z istniejącej instalacji `/opt/ezd-playwright-ts`, jej profili testowych i
formularza faktury papierowej. Do Postmana przekazuje wyłącznie ID i tytuł
nowej faktury. Odczyt zapisanego opisu odbywa się w zalogowanej sesji eZD.

Na Postmanie można uruchomić odczyty niezależnie od Kiwi:

```sh
python3 ~/postman/api-tests/current/run-postman.py list details
```

Program losuje próbkę z lokalnej konfiguracji i wypisuje wynik JSON.
Używa systemowego Pythona oraz Newmana z pakietu.

## Konfiguracja jednorazowa i losowanie próbki przez API

Pakiet lokalny działa bez klonu. Dane instalacji i token trzymaj w
`~/postman/api-tests/config/`. Deploy używa osobnego katalogu wersji.

```sh
umask 077
mkdir -p "$HOME/postman/api-tests/config"
cp -n "$HOME/postman/api-tests/current/olcom2.example.json" "$HOME/postman/api-tests/config/olcom2.json"
nano "$HOME/postman/api-tests/config/olcom2.json"
nano "$HOME/postman/api-tests/config/olcom2.token"
chmod 600 "$HOME/postman/api-tests/config/olcom2.token"
```

W pliku JSON wskaż stanowisko, JRWA i prefiks tytułu przeznaczony
wyłącznie dla własnych spraw testowych. Identyfikator stanowiska i
klasę można przenieść ze sprawdzonej konfiguracji kolekcji dla olcom2.
Ustaw ścieżkę do zaufanego CA, np. `~/rootCA.crt`. Do pliku
`olcom2.token` wpisz wyłącznie testowy token SD.

Przy próbie załącznika umieść w katalogu config oryginalny plik testowy
wskazany w `attachment_fixture`. W sprawach z danego prefiksu musi
istnieć dokument z tym załącznikiem. Wpisz nazwę widoczną w EZD oraz MIME.
Program sam obliczy oczekiwany SHA-256 z lokalnego pliku.

Przed przypadkami TR program wywołuje listę spraw dla podanego stanowiska
i JRWA. Losuje sprawę wyłącznie spośród spraw o dopasowanym prefiksie.
W razie potrzeby pobiera szczegóły sprawy lub dokumentu, żeby pozyskać
ID i wartości kontrolne dla odrębnych metod odczytu. Nie wymaga ręcznego
wpisywania ich dla kolejnych TR. W logu pojawia się wybrany znak sprawy.
Kolejność kandydatów jest losowa, a przygotowanie przegląda najwyżej
dziesięć spraw i łącznie dziesięć dokumentów. Wszystkie te żądania są
odczytowe.

## Uruchomienie z Jenkinsa

[API-SD-TR](Jenkinsfile) wywołuje koordynator na serwerze Playwright.
Koordynator czyta plan Kiwi 71 i uruchamia testy przez SSH na `postman-api`.

- `RUN_ID` przyjmuje numer przebiegu. Do wykonania kwalifikują się zmapowane przypadki IDLE.
- `EZD_INSTANCE` przyjmuje nazwę instancji bez końcówki `.dev.ezd`, domyślnie `olcom2`.
- `WRITE_KIWI` włącza zapis wyników i komentarzy. Domyślnie jest wyłączony. W obu trybach operacje POST zapisują dane w eZD.
- `REPLAY_ALL` pozwala powtórzyć wszystkie przypadki z TR, również zakończone. Domyślnie wyłączony. Włączenie razem z `WRITE_KIWI` zatrzymuje zadanie przed wykonaniem.
- `PUBLISH_HOSTY` publikuje raport w trybie manualnym przez skrypt Playwright. Domyślnie wyłączony. Nie zmienia Nightly ani latest.

### Allure

Na serwerze Playwright w `~/ezd-work/api-sd-jenkins/` umieść `sd_allure.py` obok aktualnego
`run-kiwi.py` i plików finansów. Wymagane są Allure CLI 2 na PATH, zapis do
`/opt/allure-reports` i do publikacji skonfigurowany `/opt/ezd-playwright-ts/scripts/publish_allure_hosty.py`.
Na Postmanie zaktualizuj pakiet API wraz z plikami `run-postman.py`, `sd_fixture.py` i
`run-case-read.cjs`. Definicja zadania w Jenkinsie musi odpowiadać plikowi Jenkinsfile.

Raport lokalny powstaje również po błędach asercji. Brak wyniku wybranego testu oznacza
BROKEN. Błąd testów pozostawia czerwony wynik zadania nawet po udanej publikacji.
Historia jest oddzielna dla każdego TR i instancji. Załącznik JSON zawiera nazwy parametrów,
czas i status HTTP oraz dostępny kod biznesowy i liczbę elementów tablicy data.
Nie zapisujemy wartości parametrów, nagłówków ani treści odpowiedzi.
Konsola wypisuje `ALLURE_URL` i po publikacji `HOSTY_ALLURE_URL`.

Próba pełna bez zmiany wyników Kiwi na olcom2 wymaga RUN_ID=53, EZD_INSTANCE=olcom2,
REPLAY_ALL=true, WRITE_KIWI=false. Aby opublikować raport, ustaw PUBLISH_HOSTY=true.

Na Postmanie przygotuj osobny `~/postman/api-tests/config/<instancja>.json`.
Ustaw `base_url` na `https://<instancja>.dev.ezd` i wskaż właściwy token użytkownika,
CA oraz plik PDF. Profil olcom2 obsługuje również dotychczasową konfigurację bez `base_url`.
Pliki referencyjne używają tego samego prefiksu co profil. Ich zawartość i wymagania
dla odtwarzanej bazy opisuje [mapa wykonania](execution-map.md).

## Zasilanie instancji testowej

Osobne zadanie [API-ZASILANIE](Jenkinsfile.seed) korzysta z połączenia Jenkins → Playwright → Postman.
Nie wymaga TR, nie zapisuje wyników do Kiwi i nie wysyła korespondencji.

1. Wskaż EZD_INSTANCE (np. olcom2). Pozostaw pola tokenu puste dla profilu Postmana.
   Możesz wskazać TOKEN_ID poświadczenia Jenkins Secret text o nazwie ezd-api-<instancja>-<użytkownik>
   lub podać token użytkownika w polu hasłowym USER_TOKEN. Preferuj poświadczenie dla stałych prób.
   Przy własnym tokenie wpisz STATION (ID stanowiska) i JRWA. Nie wpisuj sekretów do pól tekstowych.
   Dla nowej instancji wymagane są dostępność sieciowa i certyfikat zaufany przez Postmana
   (CA profilu, ~/rootCA.crt lub systemowy magazyn). Konto wynika z tokenu.
2. Przykład dla 10 spraw: CASES=10, JRWA=3125,5344, YEARS=2025,2026,
   DKP=20, OUTGOING=10, TYPES=pismo,wniosek. To 30 pism łącznie.
   Opcja PDF dodaje po jednym syntetycznym pliku do każdego dokumentu i sprawdza jego treść po pobraniu.
   Dopuszczono 1–1000 spraw i łącznie 0–5000 dokumentów. Lata, klasy i rodzaje są przydzielane cyklicznie.
3. Uruchom z wyłączonym APPLY. Podgląd sprawdza parametry i odczyt lista-spraw,
   ale nie gwarantuje praw zapisu ani dostępności danego rodzaju w słowniku.
   Sprawdź plan i uruchom z APPLY. Każdy zapis tworzy nową partię. W razie przerwania
   sprawdź JSONL przed ponowieniem. Operacje nie są wycofywane.
4. Pobierz CSV z artefaktów wykonania. Znaki, ID i daty pochodzą z API.
   Wyszukuj po prefiksie ZASILANIE i identyfikatorze partii.

### Ograniczenia przy przygotowaniu archiwum

SD nowa-sprawa ustawia rok sprawy, data założenia pozostaje bieżąca.
GEOINFO dodaj-dokument-przychodzacy rejestruje DKP (15 czerwca roku historycznego lub dziś)
i dodaj-zarejestrowany-dokument-w-sprawie przypisuje pismo do sprawy.
SD nowy-dokument-w-sprawie tworzy pismo wychodzące z bieżącą datą bez wysyłki i wpisu DKW.
Data rejestracji może być bieżąca również w DKP. Job nie zamyka spraw ani nie zmienia dat zakończenia.
Przy ocenie kwalifikacji do archiwizacji sprawdź wymagane daty niezależnie od znaku sprawy.

### Wdrożenie

Na Postmanie instalator runner/deploy.py musi zawierać seed_data.py w API_FILES.
Po scaleniu wykonaj python3 ~/deploy-postman.py --api, następnie dodaj --apply --commit z podanym SHA.
W Jenkinsie użyj definicji Jenkinsfile.seed. Testy lokalne w automation/sd uruchamia python3 -m unittest test_seed_data.
