# Opis przypadku API SD w Kiwi

## Metoda API

Podaj czasownik i pełną ścieżkę, np. `GET /api.php/api/sd/szczegoly-sprawy`. Wypisz też metody potrzebne do przygotowania danych i odczytu kontrolnego.

## Warunki wstępne

Podaj środowisko, profil testowy i obiekty potrzebne do próby. Zapisz, które identyfikatory oraz wartości tester bierze z przygotowania danych lub z odpowiedzi poprzedniego żądania. Używaj danych testowych. Token wpisuje się lokalnie w Postmanie.

## Kroki w Postmanie i oczekiwane wyniki

Dla każdego żądania podaj dokładną nazwę w kolekcji albo ścieżkę, parametry URL lub pola formularza. Wpisz przy nim:

- oczekiwany status HTTP i kod biznesowy;
- kształt odpowiedzi oraz pola sprawdzane w tej próbie;
- oczekiwaną wartość każdego sprawdzanego pola lub źródło danych do porównania;
- drugi odczyt, jeśli trzeba potwierdzić zapis lub zmianę stanu.

Weryfikację w eZD oznacz jako oddzielny krok z nazwą widoku i oczekiwanym wynikiem. Dla próby odrzucenia wskaż oczekiwany kod, komunikat i stan obiektu po odmowie. Opis powinien pozwolić wykonać próbę ręcznie bez zaglądania do kodu automatu.

## Przykładowa odpowiedź JSON

Pokaż kod HTTP i przykładową treść z fikcyjnymi wartościami. Uwzględnij pola używane w asercjach oraz rzeczywiste typy danych, np. pustą tablicę lub pusty ciąg. Jeżeli sprawdzasz zmianę stanu, pokaż osobno odpowiedź zapisu i odczytu kontrolnego. Dla oczekiwanej odmowy pokaż odpowiedź błędu. Walidator z kolekcji porównuje wartości z bieżącą próbką.
