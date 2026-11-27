# UniFi Talk für Home Assistant

Inoffizielle Custom Integration für eine lokale UniFi Talk-Installation auf einer UniFi OS Console. Sie nutzt reverse-engineerte, nicht offiziell unterstützte Endpunkte. Änderungen durch UniFi können die Integration jederzeit unterbrechen.

## Funktionen

- Sensor **Letzter Anruf** mit Rufnummer, Richtung, Status, Zeit und Dauer als Attribute
- Sensor **Telefoniegeräte** mit Anzahl und Geräteübersicht als Attribut
- Abruf alle 30 Sekunden
- Ereignis `unifi_talk_new_call` bei einem neu erkannten Anruf

## Installation

1. Ordner `custom_components/unifi_talk` in dein Home-Assistant-Konfigurationsverzeichnis kopieren.
2. Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → UniFi Talk** öffnen.
4. IP/Host deiner UniFi OS Console und einen **lokalen** Benutzer mit Talk-Leserechten eintragen.

Bei selbstsigniertem Console-Zertifikat „TLS-Zertifikat prüfen“ deaktiviert lassen. Verwende ein separates lokales Konto mit möglichst geringen Rechten. Fehlversuche können UniFi OS temporär sperren.

## Einschränkungen

Die API ist undokumentiert und die verwendeten Pfade/Antwortfelder wurden gegen einzelne Talk-Versionen beobachtet. SIP-Anrufsteuerung, Audioaufzeichnung und Voicemail-Abruf sind nicht enthalten. Cloud-/SSO-Konten werden nicht unterstützt.
