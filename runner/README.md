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

Po scaleniu PR zainstaluj skrypt wdrożeniowy jednorazowo. Wykorzystuje
ten sam dostęp Git przez HTTPS, którego używa git clone.

```sh
(
  set -e
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT
  git clone --quiet --depth 1 --branch main --no-checkout https://github.com/UIS-RAV/postman-ezd.git "$tmp"
  git -C "$tmp" show HEAD:runner/deploy.py > "$tmp/deploy-postman.py"
  git -C "$tmp" show HEAD:deploy.sh > "$tmp/deploy.sh"
  install -m 700 "$tmp/deploy.sh" "$HOME/deploy.sh"
  install -m 700 "$tmp/deploy-postman.py" "$HOME/deploy-postman.py"
)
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

## Lokalny pakiet API na serwerze Postmana

Po jednorazowej instalacji obu skryptów w katalogu domowym uruchom jako rav:

```sh
~/deploy.sh --check  # opcjonalny podgląd
~/deploy.sh          # wdrożenie API i kontrola aktywnej wersji
```

Skrypt sam ustala SHA main. Jeśli main zmieni się przed pobraniem, instalator
przerwie operację. Uruchom skrypt ponownie. Ponowne wywołanie dla aktywnej
wersji pomija instalację. Skrypt nie uruchamia testów na eZD i nie aktualizuje
prunnera, kolekcji, środowisk ani tokenów. Przy zmianach samego instalatora
lub deploy.sh powtórz instalację obu plików z sekcji powyżej.

Wymagania na serwerze to Node.js 18 lub nowszy, npm i Git. Podczas wdrożenia npm
instaluje wersję Newman z pliku blokady. Skrypt aktywuje wersję dopiero
po lokalnych próbach kontrolnych na syntetycznych odpowiedziach HTTP.
Pakiet działa z katalogu `~/postman/api-tests/current`. Poprzednią wersję
można odtworzyć, wskazując w dowiązaniu `current` właściwy katalog pod
`~/postman/api-tests/releases`. Do uruchomienia zainstalowanego pakietu
GitHub ani rejestr npm nie są potrzebne.
