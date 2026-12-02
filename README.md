# UniFi Talk für Home Assistant

**Version:** 2.0.23

Inoffizielle Custom Integration für eine lokale UniFi Talk-Installation auf einer UniFi OS Console. Sie nutzt reverse-engineerte, nicht offiziell unterstützte Endpunkte. Änderungen durch UniFi können die Integration jederzeit unterbrechen.

## Funktionen

- Sensor **Letzter Anruf** mit Kontaktname (sofern in UniFi Talk gespeichert), Rufnummer, Richtung, Status, Zeit und Dauer
- Sensor **Call logs** mit strukturierten Anrufdaten und dem Attribut `formatted_entries` im Format `Zeit  FROM: Nummer  STATUS: Status  DURATION: Dauer s`
- Sensor **Talk-Systeminfo** mit Talk-Version, Region, Feature-Flags und Systemidentität
- Sensor **Telefoniegeräte** mit Anzahl und Geräteübersicht
- Sensor **Talk-Benutzer** mit Benutzerzahl sowie Namen, Benutzer-ID, Durchwahl und Rufnummer
- Auf der Integrationsseite erscheinen **Phones**, **Users** und **Call logs** als eigene Dienste; **UniFi Talk system** bleibt der Systemdienst
- Jedes Telefon hat eigene Entitäten **Person**, **Phone line**, **Status** und **Extension**
- Gelöschte Talk-Telefone und -Benutzer werden nach drei aufeinanderfolgenden erfolgreichen Abrufen aus ihrer API automatisch aus Home Assistant entfernt; einzelne fehlende Abrufe lösen keine Löschung aus.
- **Call logs** bleibt ein Sammelsensor. Seine Anrufliste wird bei jedem erfolgreichen Abruf mit der aktuellen API-Seite ersetzt; Anrufe, die dort nicht mehr erscheinen, verschwinden aus den Attributen.
- **Phone line** zeigt nur eine zugewiesene Rufnummer; die Extension bleibt eine eigene Entität
- Telefone und Talk-Benutzer bleiben eigene Home-Assistant-Geräte. Bestehende Geräte werden bei der Gruppierung in die jeweiligen Dienste verschoben, wobei Geräte-IDs und manuell gesetzte Bereiche erhalten bleiben.
- Home-Assistant-Bereiche werden nicht angelegt oder geändert und bleiben vom Benutzer festgelegt.
- Benutzer- und Telefon-Entity-IDs bleiben unabhängig von der IP-Adresse der Console
- Eigener Status-Sensor und Home-Assistant-Gerät pro erkanntem Talk-Telefon, inklusive Modell, Firmware, IP, Erweiterung und SIP-Status als Attribute
- Abruf alle 30 Sekunden
- Ereignis `unifi_talk_new_call` bei einem neu erkannten Anruf

Der Sensor **Letzter Anruf** verwendet den Kontaktname als Zustand, wenn UniFi Talk die Nummer zuordnen kann; andernfalls zeigt er die Rufnummer. Das Ereignis `unifi_talk_new_call` enthält zusätzlich `caller_name`, sofern ein Kontakt gefunden wurde, sowie die vom Talk-Call-Log gelieferten Anruffelder.

Für jedes über die Talk-API erkannte Telefon wird in Home Assistant ein eigenes Gerät mit einem Sensor **Status** angelegt. Als Attribute erscheinen Modell, MAC-Adresse, IP, Firmware, letzte Sichtung, Durchwahl, zugeordneter Talk-Benutzer, Benutzer-ID, SIP-Registrierung und Laufzeit, sofern UniFi die jeweiligen Werte liefert. Für die Zuordnung wird zuerst die `user_id` des Geräts mit `unique_id`/`ulp_id` aus `/users` abgeglichen; anschließend werden `/number/list`, MAC-Adresse und Durchwahl herangezogen. Ein Geräte-Label wird nur als Rückfall genutzt. Die API liefert bei `/users` auch SIP-Zugangsdaten; diese Integration verwirft sie und zeigt sie nicht in Home Assistant an. Neu hinzugefügte Telefone werden nach dem nächsten Abruf erkannt.


**Phone line** zeigt ausschließlich eine zugewiesene externe Rufnummer (DID). Die Integration liest `phone_number` aus `/devices` sowie `did` und DID-Listen aus `/number/list` und `/users`. DIDs aus `/number/list` werden anhand von Geräte-MAC, User-ID, `ext` oder `ext_list` zugeordnet; bei Ringgruppen werden deren `member_list`-User berücksichtigt. Wenn UniFi keine Zuordnung liefert, bleibt **Phone line** unbekannt. Die interne Durchwahl erscheint separat in der Entität **Extension**; unzugeordnete DIDs werden nicht geraten oder automatisch verteilt.
### Beispiel: Benachrichtigung bei einem neuen Anruf

```yaml
automation:
  - alias: "UniFi Talk: neuer Anruf"
    trigger:
      - platform: event
        event_type: unifi_talk_new_call
    action:
      - service: notify.notify
        data:
          title: "UniFi Talk"
          message: >-
            Anruf von {{ trigger.event.data.caller_name
              | default(trigger.event.data.get('from', 'Unbekannt'), true) }}
```

## Installation

1. Ordner `custom_components/unifi_talk` in dein Home-Assistant-Konfigurationsverzeichnis kopieren.
2. Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → UniFi Talk** öffnen.
4. IP/Host deiner UniFi OS Console und einen **lokalen** Benutzer mit Talk-Leserechten eintragen.

Bei selbstsigniertem Console-Zertifikat „TLS-Zertifikat prüfen“ deaktiviert lassen. Verwende ein separates lokales Konto mit möglichst geringen Rechten. Fehlversuche können UniFi OS temporär sperren.

## Experimentell: Audio-Anrufe (POC)

Ein nicht unterstützter Audio-POC für ein Home-Assistant-Browsertelefon über die separate VoIP-Stack-Integration ist in [VOICE_POC.md](VOICE_POC.md) beschrieben. Er ist **nicht Teil der installierbaren UniFi-Talk-Integration** und wurde noch nicht gegen eine UniFi-Talk-Console getestet.

## Einschränkungen

Die API ist undokumentiert und die verwendeten Pfade/Antwortfelder wurden gegen einzelne Talk-Versionen beobachtet. SIP-Anrufsteuerung, Audioaufzeichnung und Voicemail-Abruf sind nicht enthalten. Cloud-/SSO-Konten werden nicht unterstützt.

## API-Referenz

Die Integration verwendet die [inoffizielle, reverse-engineerte UniFi-Talk-API-Referenz](https://github.com/millsbrandon/UniFi-Talk-API/blob/main/docs/API_REFERENCE.md). Sie ist keine offizielle Ubiquiti-API-Dokumentation.

## Versionierung

Die Integrationsversion steht in `custom_components/unifi_talk/manifest.json` und wird nach [Semantic Versioning](https://semver.org/) gepflegt. GitHub-Releases verwenden passende Tags im Format `vX.Y.Z`; Änderungen stehen in [CHANGELOG.md](CHANGELOG.md).
