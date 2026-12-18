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
