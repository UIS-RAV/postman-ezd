# Runner Postman CLI

Skrypty z katalogu serwerowego ~/postman.

- prunner.py wyświetla kolekcje z ~/postman/collections i konfiguracje z
  ~/postman/environments. Operator wybiera kolekcję, opcjonalny folder,
  środowisko i liczbę iteracji. CLI uruchamia kolekcję według jej identyfikatora.
- postman-sync.py pobiera kolekcje i konfiguracje z istniejącego workspace
  Postmana. Klucz Postman API jest wprowadzany interaktywnie. Przed synchronizacją
  sprawdź docelowy katalog, ponieważ pliki o tych samych nazwach mogą zostać nadpisane.

Skrypty uruchamia się przez python3. Synchronizacja wymaga curl, a runner
wymaga Postman CLI i dostępu do właściwego workspace.

Import zachowuje ustawienie serwerowe INSECURE_TLS=True, które przekazuje
Postman CLI flagę -k. Przy konfiguracji nowego wykonania ustaw zaufany
certyfikat instancji i ustaw INSECURE_TLS=False.

Ten import obejmuje dwa skrypty. Zawartość katalogów collections/ i
environments/ z serwera wymaga osobnego porównania. Pliki środowisk z
danymi dostępowymi pozostają poza importem.

## Wdrożenie na serwerze

Po scaleniu PR pobierz skrypt wdrożeniowy z GitHuba do katalogu domowego.
Przykład zakłada uwierzytelniony GitHub CLI z dostępem do repozytorium.

```sh
gh api 'repos/UIS-RAV/postman-ezd/contents/runner/deploy.py?ref=main' \
  --jq .content | base64 --decode > ~/deploy-postman.py
python3 ~/deploy-postman.py
```

Podgląd wypisze commit i odciski zmienionych skryptów. Po sprawdzeniu
różnic uruchom polecenie z podanym przez skrypt `--apply --commit`.
Wdrożenie pobiera main do automatycznie usuwanego katalogu tymczasowego.
Podmienia wyłącznie `~/postman/prunner.py` i `~/postman/postman-sync.py`.
Zastąpione pliki zachowuje w katalogu kopii wypisanym po wdrożeniu.
Wywołanie nie uruchamia runnera ani synchronizacji. Kolekcje, środowiska
i alias nadal pochodzą z bieżącej konfiguracji serwera.

Aby przywrócić poprzedni skrypt, skopiuj go z katalogu kopii zapasowej
w miejsce pliku o tej samej nazwie w `~/postman`.
