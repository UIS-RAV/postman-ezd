# Regresja metod API SD

Poniższe 27 metod odpowiada definicji Swagger na olcom2.dev.ezd.
Warianty to zakres prób. Statusy HTTP i kody biznesowe należy porównywać
z kontraktem danej metody, a każdą rozbieżność rejestrować osobno.

Dla każdej operacji sprawdzamy poprawne dane, brak wymaganego pola, zły
typ lub format, granice udokumentowanych wartości i nieistniejący
identyfikator, jeśli te warianty mają zastosowanie. Dla filtrów uwzględniamy
wynik pusty, filtrowanie i granice zakresu. Dostęp sprawdzamy na rolach i
danych testowych zgodnie z kontraktem. Wywołania usług zewnętrznych
wymagają kontrolowanych danych testowych dla danej integracji.

| Metoda SD | Próba poprawna i warianty specyficzne |
|---|---|
| GET lista-interesantow-w-dokumencie | Dokładny zbiór powiązanych interesantów, dokument bez powiązań i dokument innej sprawy. |
| GET wez-interesanta | Identyfikator i atrybuty własnej próbki, brak rekordu i rozróżnienie osób od podmiotów. |
| GET get-oswiadczenia | Dane złożonego oświadczenia, brak oświadczenia, rozróżnienie typów. |
| GET lista-dokumentow-przekazanych-na-stanowisko | Właściwe stanowisko, przypisane dokumenty, pusta lista i filtry. |
| GET lista-dokumentow-w-sprawie | Właściwa sprawa i dokumenty po ID, pusta sprawa, udokumentowane flagi szczegółów. |
| GET lista-zalacznikow-w-dokumencie | Właściwe nazwy i ID, wiele załączników, dokument bez załączników. |
| GET szczegoly-dokumentu | Porównanie ID, symbolu i tytułu, jawne flagi szczegółów. |
| GET wez-zalacznik | Właściwy plik, format i porównanie skrótu bajtów, brak pliku. |
| GET lista-spraw | Znak, stanowisko, JRWA, filtr dat, wynik pusty i granice dat. Porównaj widoczność sprawy zakończonej przy ignoruj_status_sprawy 0 i 1. |
| GET lista-spraw-interesanta | Sprawy kontrolnego interesanta, brak wyników i rozdzielenie dwóch interesantów. |
| GET szczegoly-sprawy | ID, znak, tytuł, JRWA oraz zachowanie udokumentowanych flag szczegółów. |
| GET lista-podteczek | Właściwa JRWA, rok, symbol i wynik pusty. |
| GET lista-wszystkich-podteczek | Zakres widoczny dla stanowiska, podteczki z różnych lat i klas. |
| GET potwierdzenia-dostarczenia | Właściwe potwierdzenie, poprawne powiązanie z przesyłką i brak potwierdzenia. |
| GET radix-lista-formularzy | Właściwe formularze z kontrolnej konfiguracji Radix oraz wynik pusty. |
| GET radix-lista-dokumentow | Właściwy zbiór dokumentów dla konfiguracji Radix i pusty filtr. |
| GET arisco-lista-formularzy | Właściwe formularze z kontrolnej konfiguracji Arisco oraz wynik pusty. |
| GET arisco-lista-dokumentow | Właściwy zbiór dokumentów dla konfiguracji Arisco i pusty filtr. |
| GET opisy-dokumentu-finansowego | Właściwy dokument finansowy i komplet opisów, dokument bez opisu. |
| POST nowa-sprawa | Nowy ID i znak, odczyt tych samych pól, brak zapisu po błędzie walidacji. Potwierdź udokumentowane pierwszeństwo podteczka_id nad symbol_jrwa na własnych danych. |
| POST nowy-dokument-w-sprawie | Własny dokument w oczekiwanej sprawie, brak powiązania przy błędnej sprawie. |
| POST dodaj-zalacznik-do-dokumentu | Właściwy dokument, nazwa i bajty odczytane po zapisie, błędny format lub brak pliku. |
| POST dodaj-interesanta-do-dokumentu | Powiązanie z właściwym dokumentem, powtórzenie i sprawdzenie duplikatu. |
| POST importuj-sprawe | Kompletna sprawa z powiązaniami, powtórzenie według identyfikatora oraz kontrola zapisu po błędzie częściowym. |
| POST przekaz-sprawe-innemu-pracownikowi | Tożsamość sprawy i odbiorcy, końcowy stan przekazania, błędny odbiorca. |
| POST ustaw-opis-dokumentu-finansowego | Trwałość i treść opisu, nieprawidłowy dokument i zachowanie innych opisów. |
| POST ustaw-dokument-finansowy-status-oplacony | Zmiana statusu i odczyt końcowy, powtórzenie oraz niedozwolone przejście. |

Pierwsze sześć przypadków wykonywalnych używa tylko odczytów. W wariantach
zapisu każda próba tworzy własne dane, a ponowienie musi uwzględniać
ryzyko podwójnego zapisu. Po potwierdzeniu odpowiedzi API wybrane procesy
będą miały dodatkową kontrolę w interfejsie eZD po zwróconym ID i znaku.


## Ustalenia z dokumentacji technicznej v2.19

- Przykłady udanych odpowiedzi SD rozróżniają HTTP i pole code. Przypadki
  odczytu wymagają zarówno HTTP 200, jak i biznesowego code = 200.
- Przykład nowa-sprawa pokazuje poprawne ID i znak z code = 200 mimo
  komunikatu „Brak danych”. Przed ustaleniem asercji komunikatu sprawdzimy
  rzeczywiste zachowanie metody na danych testowych.
- Dokument opisuje domyślne dołączanie szczegółów interesantów i treści
  załączników. Odczyty podstawowe ustawiają flagi na false. Oddzielne
  próby porównają opuszczenie flagi, true i false.
- Opis słowny odpowiedzi szczegoly-sprawy jest niespójny z przykładem JSON.
  Przykład i aktualny Swagger pokazują obiekt data. Na olcom2 należy
  potwierdzić jego kształt i zgodność danych.
