#!/usr/bin/env bash
# Postman host, API package only.
set -euo pipefail
umask 077
die() { echo "STOP: $*" >&2; exit 1; }
[[ $# == 0 || ( $# == 1 && $1 == --check ) ]] || die "Użycie: ~/deploy.sh [--check]"
[[ $EUID != 0 ]] || die "Uruchom bez sudo."
installer="$HOME/deploy-postman.py"
root="$HOME/postman/api-tests"
[[ -f $installer && -d $HOME/postman ]] || die "Brak instalatora lub katalogu Postmana."
for tool in python3 git node npm readlink; do
  command -v "$tool" >/dev/null || die "Brak programu: $tool"
done

previous=$(readlink -f "$root/current" || true)
echo "Aktywna wersja: ${previous##*/}"
if [[ ${1:-} == --check ]]; then
  exec python3 "$installer" --api
fi

export GIT_TERMINAL_PROMPT=0
ref=$(git ls-remote --exit-code https://github.com/UIS-RAV/postman-ezd.git refs/heads/main)
sha=${ref%%$'\t'*}
[[ $sha =~ ^[0-9a-f]{40}$ ]] || die "Nie udało się ustalić wersji main."
echo "Sprawdzam pakiet API z main: $sha"
# The installer checks main again, locks the package and switches current atomically.
python3 "$installer" --api --apply --commit "$sha"
target=$(readlink -f "$root/current") || die "Nie można odczytać aktywnej wersji."
[[ $target == "$root/releases/$sha" && -f $target/seed_data.py && -f $target/run-postman.py ]] ||
  die "Sprawdź aktywny pakiet API i wersję deploy-postman.py."
echo "[OK] Aktywna wersja API: $sha"
