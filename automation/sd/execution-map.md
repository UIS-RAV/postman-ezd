# Mapa wykonania testów API SD

Każdy przebieg zapisu tworzy własne dane testowe. Najpierw przygotowuje próbkę, potem odczytuje dokładnie te obiekty, które utworzył. Testy odczytu można też uruchamiać samodzielnie na przygotowanej próbce referencyjnej.

Bieżący zakres to testy dymne API. Dla każdej metody priorytetem jest podstawowa operacja i potwierdzenie jej efektu. Warianty brzegowe z macierzy pozostają zakresem późniejszej regresji.

## Próby na wybranym profilu

Numer TR określa zakres. Kolejność wykonywania wynika z mapy runnera. Wybierz profil z uprawnieniami do testów i właściwą klasą JRWA. Nie trzeba odtwarzać bazy. CHECK_ONLY sprawdza profil i dostępne dane dla całego TR niezależnie od statusów w Kiwi. Nie wymaga REPLAY_ALL i nie wykonuje logowań w przeglądarce. Brak pliku próbki podczas podglądu nie przesądza o wyniku przygotowania w zwykłym przebiegu. Zwykły przebieg tworzy dane w eZD również przy wyłączonym zapisie do Kiwi.

Podczas wykonania Playwright korzysta z konta kancelarii na wybranej instancji. W katalogu stanowisk sprawdza login i stanowisko profilu. Dla TC-4881 wybiera aktywne stanowisko z rolą `!Kierownik` w tej samej komórce i sprawdza odbiorcę `jslowacki`. TC-4882 korzysta ze stanowiska profilu. Dla TC-4865 i TC-4890 rejestruje jedno pismo do użytkownika profilu. Na współdzielonym stanowisku sprawdza login, stanowisko i jednoznaczne wystąpienie imienia i nazwiska w etykiecie. Dla TC-4885 przegląda wysłane przesyłki DKW, w tym UPD. Nie wykonuje wysyłki. Lokalny wzorzec zwrotki ma pierwszeństwo.

Kody GKEP i DEK_ODP oraz opis formularza wynikają ze scenariuszy Kiwi. Brak wymaganego kodu w odpowiedzi oznacza FAIL. Bez lokalnego wzorca dokumentu runner szuka kandydata z bieżącego i dwóch poprzednich roczników. Z odrębnej metody szczegółów dokumentu odczytuje znak, czas rejestracji i jedną powiązaną sprawę. Porównuje te wartości z listą dla jednego dnia. Brak danych do takiego porównania pozostawia test zablokowany.

### Załączniki PDF (TC-4866, TC-4867, TC-4893)

Domyślna nazwa wysyłana do API to `zalacznik.pdf`. Lokalny plik wzorcowy nadal nosi nazwę `proba-sd.pdf`. Jeśli profil określa `attachment_name`, używamy jej bez zmian. Porównanie nazwy jest dokładne. Odczyt sprawdza również ID, MIME, długość i zgodność treści z oryginałem.

### Radix (TC-4887) i Arisco (TC-4889)

W pełnym przebiegu z profilem Jenkins administrator sprawdza tylko przełączniki potrzebne wybranym testom dokumentów. Włącza brakujące integracje i potwierdza stan po zapisie. Włączone ustawienia pozostają na instancji. CHECK_ONLY nie zmienia konfiguracji.

Jeżeli wybrano test dokumentów integracji i profil Jenkinsa, a na Postmanie nie ma pliku `<instancja>-integrations.json`, automat sprawdza słownik wybranej integracji (GKEP dla Radix, DEK_ODP dla Arisco) i trzy roczniki. Dopiero trzy poprawne, puste listy przy zgodnym opisie deklaracji uruchamiają przygotowanie. Błąd odczytu, niezgodny słownik lub istniejące rekordy wykluczają automatyczne dopisywanie danych. Same testy formularzy TC-4886 i TC-4888 oraz tryb CHECK_ONLY niczego nie tworzą.

1. API zakłada sprawę na stanowisku i w klasie JRWA profilu. Automat porównuje ID, znak, tytuł, klasę i stanowisko z odczytem szczegółów.
2. Kancelaria rejestruje w DKP deklarację z formularzem wyłącznie badanej integracji i dekretuje oryginał na wskazane stanowisko. Pracownik dołącza do własnej sprawy jedno pismo o potwierdzonym numerze i ID.
3. Automat weryfikuje powiązanie w API. Brak potwierdzenia nie może dać PASS na starszym piśmie. Po przerwaniu sprawdź w logu znak sprawy i numer pisma przed ponowieniem. Dane pozostają na instancji testowej.

Ta ścieżka nie edytuje słowników ani uprawnień.

Brak wzorca ogranicza tylko zależne próby. Dla integracji, list podteczek, dokumentów stanowiska i potwierdzeń runner może wykonać ograniczony odczyt. W Allure taki przypadek pozostaje oznaczony jako broken z opisem odpowiedzi. Kiwi zachowuje poprzedni status. Brak kodu formularza wyklucza pobranie dokumentów tej integracji. Przekazanie wymaga jednoznacznego odbiorcy testowego.

| Etap | Przypadki | Dane i zależności |
|---|---|---|
| 1. Profil i dane referencyjne | TC-4870–4872, 4876–4878, 4885–4890 | Dla pełnych asercji przygotuj podteczki z różnych lat, osoby z oświadczeniami, zwrotkę, formularze i dokumenty integracji oraz pismo zadekretowane na stanowisko. Sprawdź zgodność ID z instancją profilu. |
| 2. Przygotowanie spraw | TC-4873–4875, 4862–4869 | Runner tworzy własną sprawę z pismem SD, PDF i osobą oraz osobne sprawy dwóch osób. Do odczytów przekazuje ID z bieżącego zapisu. |
| 3. Odczyty | TC-4862–4878 | Porównanie spraw, dokumentów, PDF, osób, podteczek i oświadczeń z przygotowanymi danymi. |
| 4. Import i przekazania | TC-4879–4882 | Import używa poprzedniego roku i znaku własnej sprawy z bieżącego uruchomienia. Przed zapisem sprawdza dostępność znaku. TC-4881 wymaga stanowiska kierownika i odbiorcy z tej samej komórki. |
| 5. Dane referencyjne i zapisy | TC-4885–4894 | Odczyty zwrotki, integracji i dokumentu na stanowisku. Każdy z czterech testów zapisu tworzy własną sprawę. |
| 6. Finanse | TC-4883–4884 | Playwright tworzy fakturę. Kancelaria musi mieć dostęp do rejestracji, a w obiegu muszą być dostępne osoby na stanowiskach kierownika JST, merytorycznego i skarbnika. Sprawdzamy opis, następnie status opłacenia. |

Jeśli przygotowanie faktury się nie powiedzie, koordynator zachowuje wyniki pozostałych metod. Przy włączonym zapisie do Kiwi po usunięciu przeszkody ponów ten sam TR, aby wykonać pozostałe przypadki IDLE.

## Sprawa, dokument, PDF i interesant

| Kolejność | Metoda | Co przekazujemy dalej | Sprawdzenie i stan automatyzacji |
|---:|---|---|---|
| 1 | POST SD `nowa-sprawa` | ID, znak, tytuł, JRWA, termin i stanowisko | TC-4891 tworzy własną sprawę, porównuje dane w szczegółach i potwierdza jeden wpis o nadanym znaku na liście stanowiska. |
| 2 | POST SD `nowy-dokument-w-sprawie` | ID pisma, symbol dokumentu, ID sprawy | Potwierdź zgodność ID sprawy i obecność symbolu. TC-4865 dostaje osobne pismo z DKP. |
| 3 | POST SD `dodaj-zalacznik-do-dokumentu` | ID PDF, ID pisma, nazwa, MIME i bajty oryginału | TC-4893 tworzy własną sprawę i pismo, dodaje PDF, sprawdza jego wpis na liście załączników i porównuje pobrany plik bajt po bajcie z oryginałem. |
| 4 | POST SD `dodaj-interesanta-do-dokumentu` | ID syntetycznego interesanta i ID pisma | TC-4894 tworzy własną sprawę i pismo, dodaje osobę fizyczną, potwierdza jedno powiązanie na liście pisma i porównuje dane osoby po ID. |
| 5 | GET SD `lista-spraw`, `szczegoly-sprawy` | Znak do wyszukania, ID do odczytu szczegółów | TC-4862 i TC-4863 są zautomatyzowane. |
| 6 | GET SD `lista-dokumentow-w-sprawie`, `szczegoly-dokumentu` | ID sprawy, ID pisma, oczekiwany znak i tytuł | TC-4864 i TC-4865 zaliczone w TR-55. |
| 7 | GET SD `lista-zalacznikow-w-dokumencie`, `wez-zalacznik` | ID pisma, ID i nazwa pliku, oczekiwane MIME i SHA-256 | TC-4866 i TC-4867 zaliczone w TR-55. Listę załączników odczytujemy osobną metodą. |
| 8 | GET SD `lista-interesantow-w-dokumencie`, `wez-interesanta` | ID pisma i interesanta z etapu 4 | TC-4868 sprawdza dokładnie jedno powiązanie z oczekiwaną osobą. TC-4869 sprawdza ID, typ, imię, nazwisko i brak PESEL oraz NIP. |

TC-4892 sprawdza SD `nowy-dokument-w-sprawie`. Tworzy własną sprawę, zapisuje w niej dokument typu `pismo`, odczytuje dokument na liście sprawy i potwierdza w jego szczegółach dokładnie jedno powiązanie z tą sprawą. Numer rejestracji DKP wymaga osobnego pisma przychodzącego. Symbol dokumentu SD może różnić się od znaku zwracanego w szczegółach. Dlatego TC-4865 porównuje ID, tytuł i numer dziennika zarejestrowanego pisma z DKP. TC-4890 sprawdza także czas wpływu tego samego pisma.

## Pozostałe bloki

| Blok | Przygotowanie | Kolejność kontroli |
|---|---|---|
| Podteczki | Lista referencyjna stanowiska bez filtrów, dowolna JRWA w dwóch latach (pierwszeństwo ma klasa profilu) i inna klasa w wybranym roku | TC-4870 sprawdza listę wszystkich dostępnych podteczek i pozycję kontrolną. TC-4871 porównuje dokładny zbiór ID i symboli po JRWA i roku z lokalnie filtrowaną listą referencyjną. TC-4872 oczekuje pustej listy dla unikalnego nieistniejącego symbolu. |
| Sprawy interesanta | Osoby z odrębnymi syntetycznymi identyfikatorami, każda przypisana do własnego pisma i sprawy | TC-4873 sprawdza jedną listę po ID i tytule. TC-4874 wykonuje dwa odczyty i wymaga dla każdej osoby dokładnie jej sprawy. TC-4875 sprawdza pustą wartość `data` dla nieistniejącej osoby. |
| Oświadczenia | Trzy syntetyczne osoby, w tym dwie z preferowaną testową skrytką i własnymi dokumentami z szablonu OSW_1 | TC-4876 sprawdza zgodę, dokument i datę. TC-4877 sprawdza brak wpisu dla osoby bez oświadczenia. TC-4878 rozróżnia zgodę i rezygnację dwóch osób. Bez lokalnego pliku kancelaria dodaje syntetyczne osoby z testową skrytką i rejestruje OSW_1. Zapisane ID i daty pobiera z DKP. Nie wysyła korespondencji. Opcjonalną próbkę przechowujemy lokalnie obok konfiguracji instancji jako `olcom2-statements.json`, z zakresem `from` i `to`, polami `consent_pesel`, `consent_date`, `consent_document`, `withdrawal_pesel`, `withdrawal_date` i `absent_pesel`. |
| Import sprawy | Własny znak dla historycznego roku, na podstawie klasy JRWA i komórki z danych referencyjnych | TC-4879 sprawdza odpowiedź zapisu, szczegóły i listę po znaku. TC-4880 ponawia identyczne żądanie, sprawdza komunikat o istniejącej sprawie oraz zachowanie jednego wiersza z pierwotnym ID i danymi. |
| Przekazanie | Osobne sprawy i kontrolowany odbiorca w tej samej komórce co nadawca. Dane `source_manager_station`, `recipient_station` i `recipient_user_id` są w lokalnym pliku `olcom2-transfer.json`. | TC-4881 sprawdza bezpośrednią ścieżkę kierownika, tożsamość odbiorcy i listę jego stanowiska. TC-4882 oczekuje HTTP i kodu 500 dla błędnego użytkownika oraz potwierdza zachowanie pierwotnego prowadzącego i widoczności. |
| Finanse | Własna faktura papierowa z obiegiem, założona przez Playwright na olcom2 dla bieżącego uruchomienia | TC-4883 odczytuje obieg, zapisuje opis przez SD i porównuje tekst w szczegółach faktury w eZD. TC-4884 sprawdza brak etapu opłacenia, zapisuje status przez SD i potwierdza etap `4` ze statusem `1`. Standard kroków i oczekiwań jest w [szablonie Kiwi](kiwi-case-template.md). |
| Potwierdzenia dostarczenia | Przesyłka testowa z niezależnie odczytaną zwrotką doręczenia w eZD. Dane `document_id`, `shipment_id`, `rkw` i `confirmed_at` zapisujemy lokalnie w `olcom2-delivery.json`. | TC-4885 używa `shipments=1`; sprawdza dokładnie jeden rekord własnej przesyłki, RKW, datę doręczenia z dokładnością do sekundy i brak zwrotki niedostarczenia. |
| Radix i Arisco | Słownik oraz oznaczenie dokumentów zweryfikowane w eZD. Do oznaczania dokumentów potrzebne są aktywne moduły radix_forms_enabled i arisco_forms_enabled. Opcjonalne dane próbek są w lokalnym pliku `olcom2-integrations.json`. | TC-4886–4889 sprawdzają oba słowniki oraz listy dokumentów z kodem i dniem rejestracji. Odczyt porównuje ID i znaki dokumentu i sprawy oraz czas rejestracji. |
| Dokumenty przekazane na stanowisko | Znany dokument testowy dostępny na stanowisku z konfiguracji SD. Plik `olcom2-station-document.json` zawiera `document_id`, `symbol`, `title` i `received_at`. | TC-4890 wywołuje `GET lista-dokumentow-przekazanych-na-stanowisko` ze stanowiskiem i znakiem dokumentu. Porównuje ID, znak, tytuł po dekodowaniu i czas wpływu. |

## Dane środowiskowe i uruchamianie

- **olcom2** służy do sprawdzania kontraktu metod. TR-55 korzystał ze sprawy `Fn.3125.989.2026.CM` i pisma `L.dz.2599.2026`. Te identyfikatory nie są wymaganiem dla innych instancji.
- **Docelowa instancja** ma mieć jawny profil danych. Ustalamy role i stanowiska, klasy JRWA, dostępne rejestry i integracje oraz pliki i osoby syntetyczne. ID, znaki i oczekiwane powiązania nowo utworzonych obiektów zapisujemy w danych bieżącego przebiegu.
- Przed zapisem potwierdzamy instancję i gotowość warunków wstępnych. Po niejednoznacznym wyniku zapisu najpierw sprawdzamy, czy obiekt już powstał. Brak danych lub dostępu zatrzymuje zależny blok z komunikatem o konkretnej metodzie i warunku.
- Job API SD uruchomiony dla kompletu TC-4862–4867 najpierw tworzy sprawę, rejestruje pismo, dołącza je do sprawy i zapisuje PDF. Następnie przekazuje ID z odpowiedzi zapisu do odczytów. Gdy wybrano TC-4868 lub TC-4869, przygotowuje własną próbkę także przy samodzielnym uruchomieniu i dopisuje osobę do pisma po zapisaniu PDF. Inne niepełne zestawy korzystają z próbki referencyjnej.

Osobny job do zasilania danymi będzie przyjmował docelową instancję, liczebność, lata i typy dokumentów. Wykorzysta sprawdzone metody zapisu, a lista utworzonych spraw i dokumentów będzie podstawą do odczytu kontrolnego.

Pełny zakres wariantów poszczególnych metod jest w [macierzy regresji SD](regression-matrix.md).
