# Inwentaryzacja i pilotaż API eZD

Swagger UI przekierowuje do definicji pod /swagger.json. Na olcom2.dev.ezd
oraz ezd-1-11-2-0.dev.ezd pobrano identyczne dokumenty OpenAPI 3.0.0.
Pole info.version zwraca eZD 1.9.1.0 na obu instancjach. Datę lub wersję
wdrożenia aplikacji trzeba ustalać z metadanych wdrożenia.

## Macierz zakresu

Uruchom Python 3 z katalogu repozytorium i wskaż instancję lub wcześniej
pobrany plik Swagger.

```sh
python automation/inventory.py https://olcom2.dev.ezd/swagger.json --output ./api-inventory
```

Plik inventory.json zawiera operacje, parametry, definicje żądań i odpowiedzi
oraz listy żądań znalezionych wyłącznie w kolekcjach. Odwołania do wspólnych
schematów można rozwiązać w źródłowym Swaggerze. coverage.csv służy do
przeglądu pokrycia. Dopasowanie następuje według metody HTTP i ścieżki po
usunięciu prefiksu /api.php. Obecność żądania lub skryptu Postmana opisuje
materiał początkowy. Pole verified odnosi się do zweryfikowanego wykonania
operacji i pozostaje false na etapie inwentaryzacji.

W pierwszym pomiarze 17 istniejących kolekcji zawierało 347 żądań.
Swagger opisuje 74 operacje. Dla 72 znaleziono odpowiadające żądanie,
a dla 17 dopasowanych operacji co najmniej jeden skrypt testowy, także
dziedziczony z folderu lub kolekcji. W Postmanie znaleziono ponadto
20 par metoda–ścieżka bez dopasowania w Swaggerze. Wymagają klasyfikacji.

Po wydzieleniu archiwum (PR #5) folder postman/collections obejmuje
10 aktualnych kolekcji i 226 żądań. Pomiar tej wersji daje 72 dopasowania
do 74 operacji Swaggera. Dla 15 operacji znaleziono skrypty testowe.
Osiem par metoda–ścieżka pozostaje bez dopasowania w Swaggerze.
Kolekcje archiwalne można przejrzeć osobno przez opcję --collections,
wskazując postman/archive/collections.

## API-SD-CONTRACT-001 – GET lista-spraw

**Cel.** Potwierdzić, że instancja publikuje udokumentowany kontrakt
odczytu listy spraw dla integratora SD.

**Warunki wstępne.** Testowa instancja z dostępnym Swaggerem, zaufany
certyfikat TLS, Node.js 24 i Newman 6.2.3. Przypadek używa publicznego
dokumentu Swagger.

| Krok | Czynność | Oczekiwany rezultat |
|---:|---|---|
| 1 | Pobierz /swagger.json z wybranej instancji. | HTTP 200 i poprawny JSON. |
| 2 | Odszukaj GET /api/sd/lista-spraw. | Operacja istnieje w OpenAPI 3. |
| 3 | Sprawdź nagłówek ezdtoken i parametry stanowisko_id oraz jrwa. | Wszystkie trzy są wymagane i mają typ string. |
| 4 | Odczytaj udokumentowane odpowiedzi. | Kontrakt obejmuje 200, 403 i 404. |

**Kryterium akceptacji.** Wszystkie asercje zaliczone na wskazanej
instancji. Próba weryfikuje deklarację kontraktu. Autoryzacja, dane i
zachowanie metody biznesowej wymagają odrębnych przypadków i prób.

```sh
NODE_OPTIONS=--use-system-ca newman run automation/sd-contract.postman_collection.json --env-var base_url=https://olcom2.dev.ezd --ignore-redirects --timeout-request 15000
```

Identyfikator Kiwi obok stabilnego symbolu należy uzupełnić po utworzeniu
przypadku w planie API-EZD. Token integracyjny do przyszłych prób należy
przekazać Newmanowi z istniejącego magazynu sekretów dla wybranej instancji.
