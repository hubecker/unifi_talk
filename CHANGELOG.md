# Änderungsprotokoll

## [2.0.23] - 2026-12-02

- Talk-Benutzer werden nach drei aufeinanderfolgenden erfolgreichen `/users`-Abrufen ohne den Benutzer automatisch aus der Users-Untergruppe sowie aus Geräte- und Entitätenverwaltung entfernt.
- Fehler beim Abruf von `/users` zählen nicht als fehlender Benutzer. Call logs bleiben ein einzelner Sammelsensor; Anrufeinträge folgen weiterhin der aktuellen API-Seite.

## [2.0.22] - 2026-12-02

- Gelöschte Talk-Telefone werden nach drei aufeinanderfolgenden erfolgreichen Geräteabrufen (standardmäßig etwa 90 Sekunden) automatisch aus der Phones-Untergruppe sowie aus Geräte- und Entitätenverwaltung entfernt.
- Vorübergehende API-Fehler zählen nicht als fehlende Geräte, da nur erfolgreiche Aktualisierungen ausgewertet werden.

## [2.0.21] – Experimenteller POC, noch nicht veröffentlicht

- Experimentellen Audio-Aufbau über die separate VoIP-Stack-Integration in [VOICE_POC.md](VOICE_POC.md) dokumentiert. Dies ist eine Anleitung, keine SIP-/Audio-Funktion der UniFi-Talk-Integration.


## [2.0.20] - 2026-11-29

- **Phone line** zeigt keine interne Extension mehr als Rufnummer; ohne zugewiesene DID bleibt der Wert unbekannt.
- Die Extension wird weiterhin ausschließlich über die eigene **Extension**-Entität angezeigt.


## [2.0.19] - 2026-11-29

- **Phone line** berücksichtigt DID-Listen aus `/users` sowie `did`/`ext_list`-Zuordnungen und Mitgliedschaften von Ringgruppen aus `/number/list`.


## [2.0.18] - 2026-11-29

- **Phone line** erhält Diagnoseattribute zu den gelieferten Rufnummern- und Extension-Feldern der `/devices`-Antwort, um Abweichungen zwischen API und Sensorwert sichtbar zu machen.


## [2.0.17] - 2026-11-29

- **Phone line** liest `phone_number` direkt aus `/devices` und priorisiert die vom Telefon gelieferte Rufnummer vor Zuordnungs- und Extension-Fallbacks.


## [2.0.16] - 2026-11-29

- **Call logs** erhalten zusätzlich lesbare Einträge im Format `Zeit  FROM: Nummer  STATUS: Status  DURATION: Dauer s`.
- Die strukturierten Anrufdaten bleiben als Attribute verfügbar.


## [2.0.15] - 2026-11-29

- **Phone line** liest E.164-DIDs aus `/number/list`, auch aus verschachtelten Benutzer- und Gerätedaten. Eine Extension wird nur angezeigt, wenn UniFi keine zugewiesene Rufnummer liefert.


## [2.0.14] - 2026-11-29

- **Phone line** ignoriert leere API-Felder und zeigt verlässlich eine zugewiesene Rufnummer oder ersatzweise die Telefon-Durchwahl.


## [2.0.13] - 2026-11-29

- **Call logs** als eigener Integrationseintrag mit eigenem Dienstgerät ergänzt.
- Der Call-Logs-Sensor wird unter diesem Eintrag angezeigt; die vorhandene Entitäts-ID und Anrufdaten bleiben erhalten.
- Home-Assistant-Bereiche werden weiterhin nicht automatisch angelegt oder geändert.

## [2.0.12] - 2026-11-29

- **Phones** und **Users** werden als eigene UniFi-Talk-Dienste mit Telefonen und Benutzern als Untereinträgen dargestellt, wie bei Integrationen mit gruppierten Konfigurationseinträgen.
- Vorhandene Geräte werden in die neuen Dienste verschoben; Geräte-IDs und manuell festgelegte Bereiche bleiben erhalten.
- Der Gerätebaum verwendet keine `via_device_id`-Verknüpfungen für diese logischen Gruppen.
- Home-Assistant-Bereiche werden nicht automatisch angelegt oder geändert.

## [2.0.11] - 2026-11-29

- Gerätehierarchie auf **UniFi Talk** als Wurzel mit den Kindern **Phones**, **Users** und **UniFi Talk system** umgestellt; Telefone und Benutzer hängen jeweils unter ihrer Gruppe.
- Keine Home-Assistant-Bereiche werden angelegt oder verändert; Bereiche bleiben vollständig vom Benutzer verwaltet.

## [2.0.10] - 2026-11-29

- Bereiche **Einstellungen**, **Phones** und **Users** werden angelegt und die Integration-Geräte ihrer Funktion entsprechend zugeordnet.
- Bereits registrierte Geräte werden beim Laden der Integration in die passenden Bereiche verschoben.

## [2.0.9] - 2026-11-29

- Geräte erhalten Bereichsvorschläge: **Einstellungen** für das System, **Phones** für Telefone und **Users** für Benutzer.
- Das UniFi-Talk-Hauptgerät wird als **System** ausgewiesen.

## [2.0.8] - 2026-11-29

- Sensor **Call logs** mit den Anrufen der aktuell abgerufenen Talk-API-Protokollseite ergänzt.
- Sensor **Talk-Systeminfo** zeigt Talk-Version, Region, Feature-Flags und Systemidentität.
- **Phone line** wird über Rufnummernzuweisungen aus `/number/list` und Geräte-MAC, Benutzer-ID oder Durchwahl aufgelöst; falls keine Rufnummer vorhanden ist, wird die Durchwahl angezeigt.
- Benutzer- und Telefon-Entity-IDs enthalten nicht mehr die IP-Adresse der UniFi-Console; bestehende IDs werden bei freier Ziel-ID umbenannt.

## [0.2.4] - 2026-11-28

- Gerätehierarchie in Gruppen **Phones** und **Users** geändert.
- Telefonfelder **Person**, **Phone line**, **Status** und **Extension** als eigene Entitäten ergänzt.

## [0.2.3] - 2026-11-28

- Home-Assistant-Gerätehierarchie ergänzt: UniFi Talk ist das Hauptgerät, Talk-Benutzer sind Untergeräte und zugeordnete Telefone werden darunter gruppiert.

## [0.2.2] - 2026-11-28

- Eigene Entität pro Talk-Benutzer ergänzt, inklusive Anzahl und Liste anhand von ID, Durchwahl oder MAC-Adresse zugeordneter Telefone.

## [0.2.1] - 2026-11-28

- Talk-Benutzer werden bei Telefonen anhand der `user_id` vor lokalen Geräte-Labels zugeordnet.
- UUID-Abgleiche berücksichtigen abweichende Groß-/Kleinschreibung.

## [0.2.0] - 2026-11-28

- UniFi-Talk-Logo für die Home-Assistant-Integration ergänzt.
- Benutzerzuordnung korrigiert: `unique_id` und `ulp_id` werden den Geräte-`user_id`-Werten zugeordnet; `/number/list`-Datensätze mit `user_data` werden berücksichtigt.
- Sensor **Talk-Benutzer** ergänzt, der Benutzername, ID, Durchwahl und Rufnummer ohne SIP-Geheimnisse zeigt.

## [0.1.0] - 2026-11-28

- Erste installierbare Home-Assistant-Custom-Integration für UniFi Talk.
- Lokale Anmeldung, Sensoren für Anrufe und Geräte sowie das Ereignis `unifi_talk_new_call`.
- Kontaktauflösung für Anrufe und Telefon-Statussensoren mit zugeordnetem Talk-Benutzer.
