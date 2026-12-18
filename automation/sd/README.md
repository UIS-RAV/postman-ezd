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
Token pobierz z istniejącego magazynu sekretów. Runner wysyła żądanie
wyłącznie do olcom2.dev.ezd. Raport konsolowy podaje kod HTTP i wynik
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

Na serwerze Postmana potrzebny jest klient Python `tcms-api` z
autoryzacją konta testowego Kiwi, taką jak w istniejących uruchomieniach.
Ustaw zmienne danych SD opisane w tabeli dla przypadków zawartych w TR.
Token pozostaje w magazynie sekretów i jest przekazywany przez środowisko
procesu. Katalog pakietu nie zawiera konfiguracji uwierzytelniającej.
Runner korzysta z konfiguracji NODE_EXTRA_CA_CERTS. Adapter Kiwi ustawia
domyślnie /etc/ssl/certs/ca-certificates.crt, jeśli plik istnieje i zmienna
nie została podana. Weryfikacja TLS pozostaje włączona.

```sh
python3 ~/postman/api-tests/current/run-kiwi.py NUMER_TR
python3 ~/postman/api-tests/current/run-kiwi.py NUMER_TR --publish
```

Pierwsze polecenie wykonuje odczyty API i podaje wynik w konsoli. Drugie
wykonuje te same odczyty i zapisuje wynik w Kiwi. Użyj jednego wariantu.
TR musi należeć do planu API-EZD. Runner wykonuje zmapowane TC-4862–4867
w statusie IDLE. Kod 0 oznacza zaliczony przebieg, 1 oznacza co najmniej
jeden niezaliczony przypadek, 2 oznacza brak mapowania, zablokowaną próbę
lub problem z zapisem. Problem z konfiguracją lub dostępem pozostawia
wykonanie bez zmiany statusu. Przed zapisem runner ponownie sprawdza TR,
TC i stan IDLE. Jenkins może wykonać to samo polecenie na serwerze Postmana.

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

Ustaw jednorazowo klienta Kiwi dla konta wykonującego zadanie. Zainstaluj
go w prywatnym środowisku Pythona i użyj istniejącego sposobu konfiguracji
klienta TCMS, z prawem odczytu planu 71 i zapisu wyniku w jego wykonaniach.

```sh
python3 -m venv "$HOME/.venvs/postman-kiwi"
"$HOME/.venvs/postman-kiwi/bin/pip" install tcms-api
```

Runner odczytuje domyślny plik config/olcom2.json, jeżeli istnieje. Po
ustawieniu danych pierwszy przebieg odpal bez zapisu wyniku:

```sh
"$HOME/.venvs/postman-kiwi/bin/python" "$HOME/postman/api-tests/current/run-kiwi.py" NUMER_TR
```

Przykład zadania Jenkins jest w [Jenkinsfile](Jenkinsfile). Wstaw go jako
skrypt Pipeline, przypisz agentowi na serwerze Postmana etykietę
`postman` i wykonuj zadanie na koncie z dostępem do prywatnej
konfiguracji. Zadanie przekazuje tylko parametr `KIWI_TR` i używa
zainstalowanego pakietu. Polecenie w zadaniu zawiera `--publish`.
Przed jego użyciem potwierdź próbę na olcom2 bez zapisu wyników.
