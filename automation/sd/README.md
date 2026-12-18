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

Uruchom runner z Node.js 24 i dostępnym modułem Newman 6.2.3:

```sh
NODE_OPTIONS=--use-system-ca node automation/sd/run-case-read.cjs
```

Wymagane zmienne procesu to SD_TOKEN, SD_STATION, SD_JRWA i SD_CASE_SYMBOL.
Token pobierz z istniejącego magazynu sekretów. Runner wysyła żądanie
wyłącznie do olcom2.dev.ezd. Raport konsolowy podaje kod HTTP i wynik
asercji, bez nagłówków, parametrów i treści odpowiedzi.

Mapowanie Kiwi i oznaczenie automatyzacji po potwierdzonym przebiegu
z rzeczywistymi danymi testowymi.
