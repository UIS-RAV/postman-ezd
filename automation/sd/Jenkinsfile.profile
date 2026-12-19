// Standalone inline jobs. Keep the catalogue reader identical (test_jenkins_instances.py).
def instances = [:]
node {
  def catalog = sh(returnStdout: true, script: '''#!/bin/bash
set -eu
python3 - <<'PY'
import json, re
from pathlib import Path
path = Path('/opt/jenkins-test-automation/current/config/ezd-instances.json')
def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise SystemExit('Powtórzony alias instancji.')
    return dict(pairs)
data = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)
if not isinstance(data, dict) or not 1 <= len(data) <= 100:
    raise SystemExit('Nieprawidłowy katalog instancji eZD.')
for alias, url in data.items():
    host = re.fullmatch(r'https://([a-z0-9][a-z0-9-]{0,62})[.]dev[.]ezd/?', str(url))
    if not host or alias == 'default' or not re.fullmatch('[a-z][a-z0-9_-]{0,39}', alias):
        raise SystemExit('Nieprawidłowy alias lub adres HTTPS w katalogu eZD.')
    print(alias + ';' + host[1])
PY
''').trim()
  for (String line : catalog.readLines()) {
    def pair = line.split(';')
    instances[pair[0]] = pair[1]
  }
}
def aliases = instances.keySet().toList()

def validateProfile() {
  sh '''#!/bin/bash
set +x
set -euo pipefail
python3 - <<'PY' | ssh -F /dev/null -T -i /var/lib/jenkins/.ssh/id_ed25519_playwright -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/var/lib/jenkins/.ssh/known_hosts -o GlobalKnownHostsFile=/dev/null -o ForwardAgent=no -o ClearAllForwardings=yes -o ConnectTimeout=8 rav@10.10.10.43 'python3 -B -u ~/ezd-work/api-sd-jenkins/seed_profiles.py'
import json, os
data = {key: os.environ.get(key, "") for key in ('PROFILE_NAME','EZD_INSTANCE','STATION','JRWA','STANDARD_ROLE','TOKEN_ID','ACTION','REPLACE')}
data['TOKEN'] = os.environ.get('PROFILE_SECRET', '')
print(json.dumps(data))
PY
'''
}

pipeline {
  agent none
  options { disableConcurrentBuilds(); skipDefaultCheckout() }
  parameters {
    choice(name: 'ACTION', choices: ['Podgląd', 'Sprawdź', 'Zapisz', 'Odśwież listy'], description: 'Podgląd pokazuje wszystkie instancje i profile w konsoli bez logowania do eZD. Sprawdź testuje połączenie. Zapisz sprawdza profil i dodaje go do obu formularzy. Odśwież listy ponawia publikację.')
    string(name: 'PROFILE_NAME', defaultValue: '', trim: true, description: 'Nazwa profilu, np. reorganizacja-reo1. Litery bez polskich znaków, cyfry, myślnik i podkreślenie.')
    choice(name: 'EZD_INSTANCE', choices: aliases, description: 'Wybierz alias z ezd-instances.json.')
    string(name: 'STATION', defaultValue: '', trim: true, description: 'ID aktywnego stanowiska użytkownika API i Playwright.')
    string(name: 'JRWA', defaultValue: '3125', trim: true, description: 'Jedna domyślna klasa końcowa, np. 0000.')
    string(name: 'STANDARD_ROLE', defaultValue: 'merytoryczny', trim: true, description: 'Identyfikator profilu Playwright, np. pracownikreo1.')
    string(name: 'TOKEN_ID', defaultValue: '', trim: true, description: 'ID Jenkins Secret text, np. ezd-api-reorganizacja-pracownikreo1. Nie wpisuj tokenu. Puste tylko dla istniejącego profilu Postmana.')
    booleanParam(name: 'REPLACE', defaultValue: false, description: 'Zastąp istniejący profil o podanej nazwie dopiero po poprawnej weryfikacji.')
  }
  stages {
    stage('Instancje i profile zasilania') {
      when { expression { params.ACTION == 'Podgląd' } }
      steps {
        script {
          def profiles = [:]
          node {
            def lines = sh(returnStdout: true, script: '''ssh -F /dev/null -T -i /var/lib/jenkins/.ssh/id_ed25519_playwright -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/var/lib/jenkins/.ssh/known_hosts -o GlobalKnownHostsFile=/dev/null -o ForwardAgent=no -o ClearAllForwardings=yes -o ConnectTimeout=8 rav@10.10.10.43 'python3 -B -u ~/ezd-work/api-sd-jenkins/seed_profiles.py list'
''').trim()
            for (String line : lines.readLines()) {
              def fields = line.split(';', -1)
              if (fields.size() != 6) { error('Niepoprawna lista profili.') }
              profiles[fields[0]] = fields
            }
          }
          currentBuild.description = "Podgląd | instancje: ${instances.size()}, profile: ${profiles.size()}"
          echo 'Konfiguracja bez sprawdzania połączenia i ważności tokenów'
          for (String alias : aliases) {
            def host = instances[alias]
            echo "${alias}  https://${host}.dev.ezd"
            def found = false
            for (String label : profiles.keySet().toList()) {
              def row = profiles[label]
              if (row[1] == host) {
                found = true
                echo "  ${label.split(' ')[0]} | stanowisko: ${row[2]} | JRWA: ${row[3]} | rola: ${row[4]} | token: ${row[5] == '-' ? 'Postman' : 'Jenkins'}"
              }
            }
            if (!found) { echo '  Brak profilu zasilania' }
          }
          for (String label : profiles.keySet().toList()) {
            if (!instances.containsValue(profiles[label][1])) { echo "Poza katalogiem: ${label}" }
          }
        }
      }
    }
    stage('Sprawdzenie API, stanowiska i JRWA') {
      when { beforeAgent true; expression { params.ACTION in ['Sprawdź', 'Zapisz'] } }
      agent any
      steps {
        script {
          def target = instances[params.EZD_INSTANCE]
          if (!target || !(target ==~ /[a-z0-9][a-z0-9-]{0,62}/)) { error('Niepoprawna instancja.') }
          env.EZD_INSTANCE = target
          currentBuild.description = "${params.ACTION} | ${target}"
          if (params.TOKEN_ID) {
            if (!(params.TOKEN_ID ==~ /[a-zA-Z0-9_-]+/) || !params.TOKEN_ID.startsWith("ezd-api-${target}-")) {
              error("Wymagany prefiks ezd-api-${target}-.")
            }
            withCredentials([string(credentialsId: params.TOKEN_ID, variable: 'PROFILE_SECRET')]) {
              validateProfile()
            }
          } else {
            validateProfile()
          }
        }
      }
    }
    stage('Listy profili') {
      when { expression { params.ACTION in ['Zapisz', 'Odśwież listy'] } }
      steps {
        script {
          if (params.ACTION == 'Odśwież listy') {
            build job: 'API-SD-TR', wait: true, parameters: [string(name: 'EZD_INSTANCE', value: 'Odśwież listę')]
          }
          for (String jobName : ['API-ZASILANIE', 'API-ZASILANIE-STANDARD']) {
            build job: jobName, wait: true, parameters: [string(name: 'PROFILE', value: 'Odśwież listę')]
          }
        }
      }
    }
  }
}
