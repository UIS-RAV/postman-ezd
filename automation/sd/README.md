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

### Wybór trybu SD_MODE

| Tryb | Zakres | Zapis do Kiwi |
|---|---|---|
| FULL (domyślny) | Scenariusze Kiwi z kontrolą danych wzorcowych. Playwright może logować się do eZD, włączać formularze i rejestrować pisma. | Opcjonalnie dla IDLE |
| SMOKE | Wszystkie zmapowane przypadki TR niezależnie od statusu. Zapytania do eZD tylko przez API z tokenem profilu. Bez kont pomocniczych, przełączania integracji i odczytu zapisanych wzorców biznesowych. | Zablokowany |

**Szybka próba na REO.** Wybierz SMOKE, wpisz 53 w RUN_ID, wybierz profil reorganizacja-reo1 i pozostaw wszystkie pola wyboru wyłączone. Kliknij Buduj. Sam podgląd CHECK_ONLY sprawdza dostęp do API i mapowania, bez prób POST. Oba tryby wykonawcze tworzą trwałe dane testowe przez API, w tym sprawy, importy, pisma, osoby i załączniki.

W SMOKE wynik dotyczy metody, nie zastępuje kryteriów pełnego przypadku w Kiwi. TC-4865 sprawdza ID, tytuł i powiązanie własnego pisma SD. Listy podteczek, formularzy, dokumentów integracji, przekazań na stanowisko i potwierdzeń sprawdzają odpowiedź HTTP, kod biznesowy i strukturę danych. Pusta lista oznacza wyłącznie potwierdzenie kontraktu. TC-4877 sprawdza brak oświadczenia. Pozycje wymagające zgody i rezygnacji (TC-4876, 4878), odbiorcy przekazania (4881–4882) lub własnej faktury (4883–4884) są pomijane. Bez kodu formularza pomijany jest też odczyt listy dokumentów danej integracji.

Konsola liczy różne pary metoda HTTP i ścieżka w zaliczonych asercjach. Dla TR-53 można sprawdzić do 23 z 27 metod. Brak danych do pomijanego scenariusza ma status SKIPPED. Odmowa dostępu, np. HTTP 403, blokuje test i kończy job błędem. Allure rozdziela historię SMOKE i FULL.

- `RUN_ID` przyjmuje numer przebiegu. W FULL domyślnie kwalifikują się zmapowane przypadki IDLE.
- `PROFILE` wybiera gotowy profil z API-PROFILE. Lista ogranicza się do instancji we wspólnym katalogu. Zawiera alias, nazwę, host, stanowisko i JRWA.
- `WRITE_KIWI` w FULL włącza zapis wyników i komentarzy. Domyślnie jest wyłączony. W obu trybach operacje POST zapisują dane w eZD.
- `REPLAY_ALL` w FULL pozwala powtórzyć wszystkie przypadki z TR, również zakończone. Domyślnie wyłączony. Włączenie razem z `WRITE_KIWI` zatrzymuje zadanie przed wykonaniem.
- `PUBLISH_HOSTY` publikuje raport w trybie manualnym przez skrypt Playwright. Domyślnie wyłączony. Nie zmienia Nightly ani latest.

### Pierwsze uruchomienie dla nowej instancji

1. W Jenkins Credentials dodaj raz **Secret text** z tokenem użytkownika SD. ID ma postać `ezd-api-<host bez .dev.ezd>-<login>`, np. `ezd-api-ezd-1-11-2-0-cmilosz`.
2. W **API-PROFILE** wybierz **Zapisz**, instancję i poświadczenie z listy. Potwierdź rolę Playwright oraz klasę JRWA. Puste STATION pobiera aktywne stanowisko tej roli. Puste PROFILE_NAME nadaje nazwę host-rola. Zapis zawsze sprawdza dostęp przed dodaniem profilu. Przy zmianie wpisz dotychczasową nazwę i zaznacz REPLACE.
3. W **API-SD-TR** wybierz PROFILE i RUN_ID. Dla próby wszystkich przypadków planu TP-71 w TR-53 wybierz 53, zaznacz REPLAY_ALL i pozostaw WRITE_KIWI wyłączone. Po zmianie profilu otwórz formularz ponownie.

Token Jenkins jest przekazywany przez standardowe wejście SSH. Na czas obsługi finansów plik w prywatnym katalogu Playwright ma uprawnienia 0600 i jest usuwany po odczycie lub przy wyjściu z kontekstu. Puste TOKEN_ID zachowuje tryb lokalny dotychczasowego olcom2. Wybór poświadczenia Jenkins wyklucza zastąpienie go tokenem lokalnym.

Nowa instancja z poświadczeniem Jenkins nie wymaga pliku tokenu ani osobnego JSON z połączeniem. Nadal obowiązują zaufane CA, PDF (domyślnie config/proba-sd.pdf), właściwe role oraz dane referencyjne na Postmanie. Brak plików `<host>-{statements,delivery,station-document,integrations,transfer}.json` blokuje przypisane przypadki i powoduje niepowodzenie przebiegu. Nie kopiuj wzorców z innej bazy.

Kolejność wdrożenia po scaleniu — pakiet API na Postmanie, pliki koordynatora i obsługi profili na Playwright, definicje Jenkinsfile i Jenkinsfile.profile w Jenkinsie. Pierwsze odświeżenie API-SD-TR ze starego formularza obsługuje jeszcze EZD_INSTANCE = Odśwież listę. Następnie API-PROFILE → Podgląd, potem Odśwież listy.

### Wdrożenie API na Playwright

Po scaleniu zmian do main, między uruchomieniami jobów API, jako rav na ezd-playwright:

```bash
~/deploy-api
```

Opcjonalnie `~/deploy-api --check` pokazuje wersję i listę zmian bez instalacji.
Polecenie pobiera main do katalogu tymczasowego, sprawdza składnię Python i Node
i aktualizuje tylko osiem skryptów API SD, profili i zasilania w `~/ezd-work/api-sd-jenkins`.
Plik `.deploy-api.json` zapisuje commit i sumy kontrolne. Przy pierwszym uruchomieniu
istniejące pliki muszą być zgodne z main. Przy różnicach lokalnych porównaj wskazany plik z Git.
Blokada chroni przed drugim wdrożeniem API. Nie zatrzymuje uruchomionych jobów.
Skrypt nie zmienia profili, wyników, definicji w Jenkinsie ani pakietu Postmana.
Dotychczasowe `~/deploy.sh` na Playwright służy do wdrażania testów interfejsu.

Jednorazowa instalacja lub aktualizacja samego polecenia z pobranego repozytorium na Linuksie:

```bash
install -m 700 runner/deploy_playwright.py "$HOME/deploy-api"
```

### Allure

Na serwerze Playwright uruchom `~/deploy-api`. Wymagane są Allure CLI 2 na PATH, zapis do
`/opt/allure-reports` i do publikacji skonfigurowany `/opt/ezd-playwright-ts/scripts/publish_allure_hosty.py`.
Na Postmanie zaktualizuj pakiet API wraz z plikami `run-postman.py`, `sd_fixture.py` i
`run-case-read.cjs`. Definicja zadania w Jenkinsie musi odpowiadać plikowi Jenkinsfile.

Raport lokalny powstaje również po błędach asercji. Brak wyniku wybranego testu oznacza
BROKEN. Błąd testów pozostawia czerwony wynik zadania nawet po udanej publikacji.
Historia jest oddzielna dla każdego TR i instancji. Załącznik JSON zawiera nazwy parametrów,
czas i status HTTP oraz dostępny kod biznesowy i liczbę elementów tablicy data.
Nie zapisujemy wartości parametrów, nagłówków ani treści odpowiedzi.
W trybach SMOKE i FULL etap „Raport Allure” przesyła gotowy raport na wewnętrzny serwer Nginx
przez `kiwi_run_and_sync.publish_allure_report` z instalacji Playwright. Wymaga tych samych
uprawnień SSH i rsync co joby Playwright. Dopiero po udanym transferze wypisuje `ALLURE_URL`
z adresem zwróconym przez tę funkcję. Błąd transferu przerywa etap i pozostawia raport na dysku.
Dodatkowa publikacja na HOSTY (`HOSTY_ALLURE_URL`) zależy od `PUBLISH_HOSTY`.

Próba pełna bez zmiany wyników Kiwi na olcom2 wymaga RUN_ID=53, PROFILE z aliasem olcom2-dev,
REPLAY_ALL=true, WRITE_KIWI=false. Aby dodatkowo opublikować raport na HOSTY, ustaw PUBLISH_HOSTY=true.

Na Postmanie przygotuj osobny `~/postman/api-tests/config/<instancja>.json`.
Ustaw `base_url` na `https://<instancja>.dev.ezd` i wskaż właściwy token użytkownika,
CA oraz plik PDF. Profil olcom2 obsługuje również dotychczasową konfigurację bez `base_url`.
Pliki referencyjne używają tego samego prefiksu co profil. Ich zawartość i wymagania
dla odtwarzanej bazy opisuje [mapa wykonania](execution-map.md).

## Zasilanie instancji testowej

[API-ZASILANIE](Jenkinsfile.seed) działa bez numeru TR. Korzysta z Jenkinsa, Playwright i Postmana.
Nie zapisuje do Kiwi, nie wysyła korespondencji ani nie rejestruje wysyłki w DKW.

### Wspólny katalog instancji i podgląd

Wszystkie cztery joby API czytają na węźle Jenkinsa `/opt/jenkins-test-automation/current/config/ezd-instances.json`. Po zmianie katalogu uruchom **API-PROFILE → Odśwież listy** i przeładuj formularze. Joby aktualizują opcje także przy uruchomieniu. Odświeżenie nie uruchamia testów ani zasilania. Używaj adresów HTTPS w domenie dev.ezd bez ścieżki.

- **API-PROFILE → Podgląd → Console Output** pokazuje wszystkie aliasy i adresy, zapisane ustawienia zasilania oraz źródło tokenu. Nie pobiera wartości tokenów, nie sprawdza ich ważności i nie zapisuje profili.
- Alias wskazuje adres. Na przykład `rc-reo` oznacza `https://reorganizacja.dev.ezd`. Do nazw plików Postmana i ID poświadczeń używaj nazwy hosta bez domeny (tutaj `reorganizacja`).
- Profil zasilania zapamiętuje stanowisko, JRWA, rolę i sposób dostępu dla danego hosta. STANDARD pokazuje też instancje bez tych ustawień. Ich wybór zatrzyma job przed zapisem. W API-ZASILANIE możesz podać ustawienia ręcznie.
- API-SD-TR pobiera stanowisko, JRWA, rolę i ID poświadczenia z tego samego profilu co oba joby zasilające. Osobne próbki testowe muszą odpowiadać danej bazie.

### Profil w Jenkinsie

1. W folderze Testy eZD dodaj poświadczenie typu **Secret text** dostępne dla jobów. W Secret wpisz token użytkownika SD. Nadaj ID w formacie `ezd-api-<instancja>-<użytkownik>`, np. `ezd-api-reorganizacja-pracownikreo1`. Jeśli Postman ma już konfigurację i token tej instancji, możesz pominąć ten krok.
2. Otwórz [API-PROFILE](Jenkinsfile.profile) → Uruchom z parametrami. Przykład do sprawdzenia na własnej bazie:

| Pole | Przykład |
|---|---|
| PROFILE_NAME | reorganizacja-reo1 |
| EZD_INSTANCE | rc-reo |
| STATION | pracownik_refe_1 |
| JRWA | 0000 |
| STANDARD_ROLE | pracownikreo1 |
| TOKEN_ID | ezd-api-reorganizacja-pracownikreo1 |

3. Ustaw ACTION na **Sprawdź**. Job sprawdzi odczyt API, logowanie istniejącym profilem Playwright, stanowisko oraz dostępność klasy końcowej. Nie utworzy spraw. Podgląd nie potwierdza praw zapisu.
4. **Zapisz** powtarza kontrolę i po sukcesie zapisuje profil. REPLACE zezwala na zastąpienie istniejącego wpisu. Playwright przechowuje ustawienia i ID poświadczenia w `~/.config/rav-playwright/seed-profiles/` bez wartości tokenu.
5. Job automatycznie odświeża trzy listy bez zasilania. Przeładuj formularz i wybierz PROFILE. Jeśli odświeżanie nie zakończyło się pomyślnie, użyj **Odśwież listy** w API-PROFILE. Profil określa instancję, stanowisko, domyślną JRWA i STANDARD_ROLE. Pola tokenu w jobie zasilającym pozostaw puste. Konfiguracja **Ręcznie** jest dostępna tylko w API-ZASILANIE.

Przy instalacji umieść seed_profiles.py obok seed_job.py na Playwright i zaktualizuj seed-close.spec.cjs. W tym samym folderze Jenkins skonfiguruj trzy joby z Jenkinsfile.profile, Jenkinsfile.seed i Jenkinsfile.standard.

### Szybka ścieżka

W **API-ZASILANIE-STANDARD** wybierz zapisany PROFILE (alias | nazwa | instancja | stanowisko | JRWA), opcjonalnie podaj jedną klasę JRWA, wpisz CASES (łącznie 1–1000, domyślnie 10) i kliknij **Buduj**. Zapis rozpocznie się bez pytań. Skrót wywołuje API-ZASILANIE w trybie Standard. W Jenkinsie użyj Jenkinsfile.standard w tym samym folderze co job główny z Jenkinsfile.seed.

Puste JRWA zachowuje klasę z profilu. W trybie Standard inna klasa, np. 5344 zamiast 3125, obowiązuje dla obu części tylko tej partii. Playwright sprawdzi przed zapisem, czy stanowisko ma dostęp do aktywnej klasy końcowej. Zachowaj zera na początku symbolu, np. 001.

Dla 10 powstaje 5 spraw bieżących otwartych i 5 historycznych (3 z poprzedniego roku i 2 ze starszego), zamykanych 31 grudnia właściwego roku. Dla nieparzystej liczby dodatkowa sprawa jest bieżąca. CASES=1 daje jedną otwartą. Skrót korzysta z ustawień wybranego profilu. Opcja **Odśwież listę** aktualizuje formularz bez tworzenia spraw. Domyślnie jedno pismo wychodzące, PDF i losowy interesant z polskim adresem na sprawę. Daty rejestracji i pism są bieżące. Zamknięcie nie przenosi sprawy do archiwum.

Raporty CSV i JSONL obu partii znajdziesz w powiązanym wykonaniu API-ZASILANIE. W razie błędu sprawdź zapisane ID przed kolejnym uruchomieniem, ponieważ każde ponowienie tworzy nowe dane.

### Najczęstsze użycie

Wybierz **Uruchom z parametrami**. Na olcom2 wystarczą MODE i CASES.

| MODE | Efekt |
|---|---|
| Podgląd (domyślny) | Wyświetla plan na bieżący rok i sprawdza odczyt API. Nie tworzy danych. |
| Zapis | Natychmiast tworzy dane na bieżący rok i pozostawia otwarte sprawy. Bez dodatkowych ekranów. |
| Standard | Wybrana instancja, stanowisko, JRWA i parametry dokumentów. STANDARD_ROLE określa profil Playwright do zamykania. DKP i OUTGOING to sumy dla całego uruchomienia. Część historyczna otrzymuje proporcjonalny udział zaokrąglony w dół, bieżąca pozostałe pisma. Obie części przechodzą podgląd przed zapisem. |
| Kreator | Po starcie otwórz bieżące wykonanie w Jenkinsie i wybierz **Input requested**. Podaj lata, ewentualnie zamykanie, a po podglądzie wybierz, czy zapisać. |

Przy CASES=5 i pozostałych ustawieniach domyślnych powstanie pięć spraw w JRWA 3125.
Dla każdej job wykona cztery operacje zapisu SD w kolejności:

1. `nowa-sprawa` losuje temat według JRWA i tworzy sprawę z naturalnym tytułem.
2. `nowy-dokument-w-sprawie` tworzy wychodzące pismo.
3. `dodaj-zalacznik-do-dokumentu` dodaje PDF. Job porównuje zawartość po pobraniu.
4. `dodaj-interesanta-do-dokumentu` dodaje osobę fizyczną. Dla każdego pisma job losuje imię i dobiera formę nazwiska do płci z list kolekcji TESTY WERSJI API SD. Losuje też miasto z kodem, ulicę z puli tego miasta, numer domu (1–200) i mieszkania (1–100). Dane są testowe, mogą się powtarzać i nie służą do wysyłki. Kod dotyczy miasta bez weryfikacji konkretnego budynku. Bez PESEL i NIP. Job sprawdza ID i nazwę na liście interesantów pisma, a następnie dane osoby i cały adres przez wez-interesanta.

### Tytuły i identyfikacja

API-ZASILANIE, STANDARD i API-SD-TR korzystają z generatora w seed_data.py. Dla 001 (sesje rady), 3125 (podatek od osób fizycznych) i 5344 (dowody osobiste) losowany jest komplet tytułów sprawy i korespondencji. Inne klasy korzystają ze słownika tematów i grup dwucyfrowych.
Każdy nowo dodany interesant otrzymuje pełny adres. Po zapisie porównujemy imię, nazwisko i wszystkie pola adresowe. Dla prób z syntetycznym PESEL dobieramy imię zgodne z zakodowaną płcią. W próbach bez interesanta nie dodajemy osób.
Identyfikacja nowej sprawy opiera się na ID i znaku. Prefiks dawnych tytułów służy wyłącznie do odczytu istniejących próbek i ustalenia wzorca znaku dla importu. W czasie aktualizacji pakietu Postmana i finance-smoke.spec.cjs na Playwright wstrzymaj uruchamianie prób finansowych. Numer faktury w tytule jest numerem handlowym. Identyfikatory wykonania pozostają w raportach.
Dla nierozpoznanego prefiksu wybiera neutralny temat urzędowy. Przy innym wykazie znaczenie symboli może się różnić.
Każde pismo dziedziczy temat sprawy. Formę tytułu określa rodzaj dokumentu, a dla zwykłego pisma kierunek DKP lub wychodzący.
Tytuły mogą się powtarzać po wyczerpaniu puli. Numer partii, tytuły i JRWA znajdują się w CSV i JSONL.
Przed zamknięciem job porównuje partię, ID, znak, klasę i tytuł z zapisów utworzenia i weryfikacji.
Playwright sprawdza dodatkowo stanowisko, znak, tytuł i status w eZD.

### Zmiana próbki

- CASES od 1 do 1000. OUTGOING=auto daje jedno pismo na sprawę. Liczba zamiast auto jest sumą na całą partię. Wartość 0 wyłącza pisma wychodzące.
- DKP=0 domyślnie. Wartość dodatnia uruchamia GEOINFO dodaj-dokument-przychodzacy oraz dodaj-zarejestrowany-dokument-w-sprawie. Łącznie do 5000 dokumentów. PDF i PARTY dotyczą także DKP. Odznacz, aby pominąć daną operację.
- JRWA i TYPES przyjmują listy rozdzielone przecinkami, np. 3125,5344 oraz pismo,wniosek. Pozycje są przydzielane cyklicznie. Podgląd nie gwarantuje praw zapisu ani dostępności rodzaju w słowniku.
- EZD_INSTANCE to alias, np. olcom2-dev. STATION to ID stanowiska, domyślnie stanowisko testowe olcom2. Dla innego użytkownika dostosuj ID. Puste STATION lub JRWA korzysta z profilu Postmana przy użyciu jego tokenu.
- Domyślnie oba pola tokenu są puste. Dla własnego tokenu wypełnij STATION oraz JRWA. Użyj TOKEN_ID poświadczenia Jenkins Secret text ezd-api-<instancja>-<użytkownik> albo pola hasłowego USER_TOKEN. Nie wpisuj sekretów do pól tekstowych. Postman wymaga dostępu do instancji i zaufanego CA.

### Kreator archiwum

1. YEARS=auto wybiera poprzedni rok dla jednej sprawy albo poprzedni i bieżący naprzemiennie. Dla konkretnego rocznika wpisz np. 2023. Dla wielu podaj np. 2023,2024. Zaplanuj co najmniej jedną sprawę na każdy rok. Puste pole oznacza rok bieżący.
2. CLOSE jest domyślnie wyłączone. Tylko po zaznaczeniu ustawiasz PERCENT, END_DATE i ROLE. Profil Playwright (domyślnie merytoryczny) musi pracować na stanowisku API. Job porównuje stanowiska podczas podglądu i przed zamknięciem.
3. PERCENT=100 oznacza wszystkie sprawy. Dla niższego procentu job wybiera pierwsze sprawy w kolejności tworzenia i zaokrągla liczbę w górę. END_DATE=auto oznacza ostatni dzień roku sprawy lub dzisiaj dla bieżącego roku. Podanie RRRR-MM-DD nada tę samą datę wszystkim wybranym sprawom. Data nie może przypadać w przyszłości lub przed rokiem sprawy.
4. Sprawdź plan i wybierz **Zapisz w eZD** lub **Tylko podgląd**. Każdy krok oczekuje maksymalnie 20 minut. Po zapisie Playwright ustawia status Zakończona tylko dla wybranych spraw tej partii. SD szczegoly-sprawy potwierdza status i faktyczną datę zakończenia.
5. Pobierz CSV i JSONL z artefaktów. Każdy zapis tworzy nową partię. W razie przerwania sprawdź zapisane ID przed kolejną próbą. Operacje nie są wycofywane.

**Daty testowe.** Rok w znaku i faktyczna data zakończenia mogą być historyczne.
Data założenia sprawy, rejestracja i data pisma wychodzącego pozostają bieżące.
DKP używa 15 czerwca roku historycznego lub dzisiaj, najpóźniej w dniu wskazanego zakończenia.
Zamknięcie może więc poprzedzać techniczne utworzenie obiektów. Uwzględnij to przy ocenie archiwum.

### Wdrożenie

Przy przejściu na naturalne tytuły wstrzymaj zasilanie do aktualizacji wszystkich trzech elementów. Starszy seed_job.py wymagał identyfikatora partii w tytule. Na Postmanie wykonaj `~/deploy.sh` po scaleniu. Na Playwright uruchom `~/deploy-api`. W Jenkinsie użyj definicji Jenkinsfile.seed.
Dla wywołań zewnętrznych MODE=Zapis zastępuje dawny parametr APPLY. Testy lokalne w automation/sd
uruchom poleceniem python3 -m unittest test_seed_data.
