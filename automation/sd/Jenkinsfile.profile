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
    choice(name: 'ACTION', choices: ['Sprawdź', 'Zapisz', 'Odśwież listy'], description: 'Sprawdź wykonuje wyłącznie odczyt. Zapisz sprawdza profil i dodaje go do obu formularzy. Odśwież listy ponawia publikację.')
    string(name: 'PROFILE_NAME', defaultValue: '', trim: true, description: 'Nazwa profilu, np. reorganizacja-reo1. Litery bez polskich znaków, cyfry, myślnik i podkreślenie.')
    string(name: 'EZD_INSTANCE', defaultValue: '', trim: true, description: 'Nazwa instancji, np. reorganizacja lub reorganizacja.dev.ezd.')
    string(name: 'STATION', defaultValue: '', trim: true, description: 'ID aktywnego stanowiska użytkownika API i Playwright.')
    string(name: 'JRWA', defaultValue: '3125', trim: true, description: 'Jedna domyślna klasa końcowa, np. 0000.')
    string(name: 'STANDARD_ROLE', defaultValue: 'merytoryczny', trim: true, description: 'Identyfikator profilu Playwright, np. pracownikreo1.')
    string(name: 'TOKEN_ID', defaultValue: '', trim: true, description: 'ID Jenkins Secret text, np. ezd-api-reorganizacja-pracownikreo1. Nie wpisuj tokenu. Puste tylko dla istniejącego profilu Postmana.')
    booleanParam(name: 'REPLACE', defaultValue: false, description: 'Zastąp istniejący profil o podanej nazwie dopiero po poprawnej weryfikacji.')
  }
  stages {
    stage('Sprawdzenie API, stanowiska i JRWA') {
      when { beforeAgent true; expression { params.ACTION != 'Odśwież listy' } }
      agent any
      steps {
        script {
          def target = params.EZD_INSTANCE.replaceFirst(/[.]dev[.]ezd$/, '')
          if (!(target ==~ /[a-z0-9][a-z0-9-]{0,62}/)) { error('Niepoprawna instancja.') }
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
      when { expression { params.ACTION != 'Sprawdź' } }
      steps {
        script {
          for (String jobName : ['API-ZASILANIE', 'API-ZASILANIE-STANDARD']) {
            build job: jobName, wait: true, parameters: [string(name: 'PROFILE', value: 'Odśwież listę')]
          }
        }
      }
    }
  }
}
