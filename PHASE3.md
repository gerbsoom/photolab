# PhotoLab – Phase 2+ / Phase 3 Prototyp

Die Galerie kann mit dem bestehenden Phase-1-Index direkt gestartet werden. Der Merkmalsindex ist optional und wird separat erzeugt.

## Start

Galerie mit `start-gallery.cmd` öffnen oder in der bestehenden virtuellen Umgebung starten:

```powershell
.\.venv\Scripts\python.exe -m photolab.gallery
```

Für die Kandidatensuche den Merkmalsindex einmal separat und lokal erzeugen:

```powershell
.\.venv\Scripts\python.exe -m photolab.features scan
```

Für neu hinzugekommene Bilder zuerst `photolab.scanner scan`, danach `photolab.features scan` ausführen. `scan --force` berechnet Merkmale erneut. Für einen abweichenden Hauptindex `--db PFAD` vor `scan` angeben. Die Galerie bindet standardmäßig an `127.0.0.1`. Für LAN-Zugriff lassen sich Bind-Adresse und erlaubte Hosts über `--host` und `--allow-host` konfigurieren. Die Galerie hat keine Authentifizierung.

## Phase 2+

- Datums-Sortierung anhand der vorhandenen Aufnahmezeit im Hauptindex; fehlende Werte zuletzt, Asset-ID als Tie-Breaker für Cursor. Kein Datumsfallback in der normalen Galerie.
- Schlagworthäufigkeiten über *alle* Treffer der aktiven Suche, einschließlich Root/Ordner, Name, AND/OR und Ausschlüssen. Toggle Treffer/Global. Die Zählung ist keine disjunktive Facette; bei AND werden nur bereits passende Bilder berücksichtigt.
- Lightbox mit Zoom per Mausrad/+/−, Pan per Ziehen, Einpassen, und bewusstem Wechsel auf volle Auflösung. `/api/full/<id>` erzeugt einen EXIF-orientierten JPEG-Derivat in voller Pixelauflösung (nicht die unveränderten Originalbytes). Große Bilder kosten RAM und Cache-Platz; keine automatische Volldekodierung aller Bilder. Der zusätzliche Cache liegt unter `gallery-cache/v1/full`.

## Phase 3.1 und experimentelle Kandidatensuche

Separate rekonstruierbare `analysis.sqlite` neben dem Hauptindex; keine Schema-Migration oder Schreibzugriffe auf den Hauptindex. Versionierte pHash/dHash-Implementierung (je 64 Bit; Hex-Text). pHash ist lokale DCT-Variante mit 32x32-Eingabe und separatem DC-Bit; keine Garantie der Kompatibilität mit anderen Bibliotheken. Normalisierung via EXIF-Orientierung. Wiederverwendung je SHA-256, unveränderte Hashes übersprungen; Fehler werden erneut versucht. Zeit aus bestehendem Index oder PXL_/IMG_-Dateinamen (provisorisches lokales Datum, Zeitzone unbekannt). GPS wird direkt aus dem EXIF-IFD gelesen; fehlende oder ungültige GPS-Werte bleiben NULL. JPEG-Fokus; RAW/HEIC ohne Pillow-Unterstützung bleiben Fehler. Keine KI-Inferenz. Checkpoints alle 100 analysierten Bilder.

Im Detailpanel gibt es **Verwandte Aufnahmen**:
- visuell: pHash-Distanz, dHash als Zusatzinformation. Über alle aktuellen Bild-Assets, unabhängig vom Galeriefilter.
- zeitlich: +/- konfigurierbare Minuten zur ausgewählten Aufnahme, **keine** persistenten Zeitserien.
- räumlich: Haversine-Radius zum GPS-Punkt der ausgewählten Aufnahme. Offlinedarstellung als lokaler schematischer Scatterplot; keine Kartenkacheln, kein Versand von GPS-Daten an externe Dienste.
- Kandidaten per Klick auswählen, maximal 120 Ergebnisse pro Abfrage; Gesamtzahl wird angegeben. Kein Gruppieren/Löschen und keine automatische Fundortzuordnung.

Wichtig: Ein GPS-Punkt ist der **Aufnahmeort**, nicht der Fundort. Zu Hause gereinigte Steine können dem Fundort später manuell oder durch bestätigte Ähnlichkeits-/Zeitvorschläge zugeordnet werden. Gleiches gilt für Fotos ohne GPS. Niemals Fundorte aus Bildähnlichkeit automatisch als Tatsache speichern.

## Zeitliche Bildserien

**Bildserien gruppieren** zeigt eine Repräsentativaufnahme je Serie und lässt einzelne Bilder sichtbar. Die früheste Aufnahme, die zu den aktiven Filtern passt, repräsentiert die Serie. Aufklappen zeigt alle passenden Aufnahmen in Zeitreihenfolge. Ein Zähler zeigt bei aktiven Filtern, wie viele Bilder der Serie passen. **Bildserie** im Bilddetail öffnet die vollständige Serie auch aus der Einzelbildansicht.

Die Startwerte unter **Serieneinstellungen** sind fünf Minuten maximale Aufnahmepause, 30 Minuten maximale Gesamtdauer und mindestens drei Bilder. **Anwenden** übernimmt die Werte für die laufende Seite. Die Konfiguration lässt sich als JSON kopieren.

Die Galerie berechnet die Serien aus den Aufnahmezeiten im bestehenden Index. Für fehlende Zeitwerte kommen datierte `PXL_`- und `IMG_`-Dateinamen als Ersatz infrage. Explizite Zeitoffsets und `PXL_`-UTC werden auf einer gemeinsamen UTC-Zeitachse verglichen. Zeitwerte unbekannter Zeitzone bilden eine eigene Zeitachse. Bilder ohne verwertbare Aufnahmezeit bleiben Einzelbilder. Tags, GPS und visuelle Merkmale beeinflussen die Erkennung in diesem Schritt nicht. Ein Merkmalslauf ist dafür nicht nötig.

## Fundstellen und Wiederbesuche

**Fundstellen** in der Galerie zeigt gespeicherte Fundstellen und GPS-Vorschläge aus dem gesamten Archiv. Ein Vorschlag setzt GPS-Aufnahmen an mindestens zwei verschiedenen erfassten Kalendertagen voraus. Mehrere Besuche am selben Tag zählen in dieser Ansicht als ein Besuchstag. Aufnahmen ohne Datum können innerhalb eines Clusters erscheinen, zählen aber nicht zum Mindestwert.

Der GPS-Radius startet bei 20 Metern und ist zwischen 5 und 200 Metern einstellbar. Alle Treffer liegen innerhalb des Radius um einen festen Ankerpunkt. So können Zwischenpunkte ein Cluster nicht beliebig verlängern. Bei einem Radius von 20 Metern kann der Abstand zwischen zwei Treffern innerhalb eines Clusters bis zu 40 Meter betragen. Die Werte hängen von der Qualität der Foto-GPS-Daten ab.

Einen Vorschlag öffnen, benennen und **Fundstelle speichern** wählen. Über **Fundstelle zuordnen** im Bilddetail lässt sich ein beliebiges Bild einer gespeicherten Fundstelle zuordnen. **Keine manuelle Zuordnung** hebt die Verknüpfung wieder auf. Die Fundstellenansicht kennzeichnet GPS-Treffer und manuelle Zuordnungen getrennt. Das Speichern einer Fundstelle bestätigt ihren Standort als Fundstelle. Die Fotos im Umkreis bleiben GPS-Treffer, bis du ein Bild ausdrücklich zuordnest.

Automatische Vorschläge lesen die vorhandene `analysis.sqlite`. Bestätigte Fundstellen und manuelle Zuordnungen werden separat neben dem Hauptindex gespeichert, standardmäßig in `data/photolab.sqlite.findspots.sqlite`. Diese Datei enthält eigene Benutzerdaten und sollte mitgesichert werden. Ein erneuter Merkmalslauf lässt sie bestehen.

## Karte zum Einzelbild

**Karte** im Bilddetail oder in der großen Vorschau öffnet ein Leaflet-Popup. Der blaue Punkt zeigt den GPS-Aufnahmeort. Orange kennzeichnet eine manuell zugeordnete Fundstelle samt Radius. Gibt es beide, springt die Karte auf Wunsch zu einem der Orte oder zeigt beide gemeinsam. Die Aufnahme-GPS-Daten kommen aus dem Merkmalsindex oder, falls verfügbar, direkt aus dem EXIF des Originals.

Das Popup öffnet in der lokalen Punktansicht. Bei Bedarf lässt sich **Online-Karte (OpenStreetMap)** für das aktuelle Popup zuschalten. Der Anbieter erhält dabei Anfragen für den sichtbaren Kartenausschnitt. Leaflet 1.9.4 wird lokal ausgeliefert. Die Lizenz liegt bei den Bibliotheksdateien unter `photolab/web/leaflet/LICENSE`.

## Touren und Kartenübersicht

**Touren** schlägt zusammenhängende Abschnitte innerhalb eines erfassten Kalendertags vor. Die Startwerte sind höchstens 45 Minuten Aufnahmepause, 6 Stunden Gesamtdauer und 5 km Abstand vom ersten GPS-Aufnahmeort des Abschnitts. Ein Vorschlag enthält mindestens drei Bilder, davon zwei mit GPS. Bilder mit Zeitstempel können auch ohne GPS Teil des Abschnitts sein. Zeitangaben ohne bekannten Offset werden getrennt von UTC-Zeitwerten ausgewertet. Das Kalenderdatum stammt aus der Aufnahmezeit, bei `PXL_`-Ersatzwerten aus UTC.

In der Tourenliste kannst du mehrere Abschnitte auswählen und unter einem Namen speichern, auch über Mitternacht hinweg. **Kurze Abschnitte einblenden** zeigt zusätzliche Teilstücke zur manuellen Auswahl. Wähle eine gespeicherte Tour zusammen mit neuen Abschnitten, um sie zu erweitern. Über **Tour zuordnen** im Bilddetail kannst du einzelne Fotos einer gespeicherten Tour zuweisen oder die Zuordnung wieder aufheben.

**Kartenübersicht** zeigt Fundstellen und Tourverläufe aus dem gesamten Archiv. Die Ebenen für Aufnahmeorte, Fundstellen und Touren sind einzeln schaltbar. Tourlinien verbinden fotografierte Stationen in zeitlicher Reihenfolge. Die Galerie hat außerdem unter **Chronologie** aufklappbare Gruppen nach Jahr, Monat, Tag und Tour. Aktive Pfad- und Tag-Filter gelten auch in dieser Ansicht.

**Gruppenanalyse speichern** unter **Tourregeln und Analyseläufe** speichert einen Stand der errechneten Serien und Tourvorschläge samt Parametern, Mitgliedschaften, Algorithmusversion und Laufzeit. Die Galerie zeigt die Ergebnisse für die aktuell angewendeten Regeln. Gespeicherte Touren und Analyseläufe liegen standardmäßig in `data/photolab.sqlite.groups.sqlite`. Manuelle Tourzuordnungen bleiben bei einer neuen Analyse oder beim erneuten Merkmalslauf erhalten. Die Datei enthält eigene Benutzerdaten und sollte mitgesichert werden.

## Bildähnlichkeit kalibrieren

Für die Kalibrierung eine UTF-8-CSV mit bekannten Bildpaaren anlegen. Die Asset-IDs stehen im Bilddetail. `same=1` bedeutet gleicher Fund bzw. dasselbe Motiv, `same=0` ein anderes. Die IDs hier sind Beispiele:

```csv
asset_a,asset_b,same,label
101,224,1,nass-trocken
101,305,0,aehnlich-anderer-Fund
```

```powershell
.\.venv\Scripts\python.exe -m photolab.features calibrate paare.csv --threshold 8 --sweep
```

Der Bericht zeigt pHash- und dHash-Distanzen pro Paar, getrennte Treffer- und Fehlerzahlen bei der gewählten pHash-Schwelle und mit `--sweep` die Werte von 0 bis 64 Bit. Paare ohne berechnete Merkmale werden separat ausgewiesen. Für die praktische Kalibrierung gehören bekannte Positivpaare bei wechselnden Perspektiven oder Zuständen und visuell ähnliche Negativpaare in die Stichprobe.

## Noch offen

- Kalibrierung mit beschrifteten Paaren aus dem realen Bestand. Anschließend lässt sich entscheiden, ob lokale Bild-Embeddings zusätzliche brauchbare Treffer liefern.
- EXIF-Pflege im Scanner (insbesondere separate `OffsetTimeOriginal`-Felder) sowie robustere RAW-EXIF-Extraktion.
- Optimierung der Merkmalsberechnung, Cache-Begrenzung, Touch-Pinch, echte Originaldatei-Ansicht.
- Keine all-pairs-Distanzen im Index.
- Manuelle Abnahme der Oberfläche sowie Touch-, Speicher- und Performance-Tests stehen aus.

`python -m unittest discover -s tests -v` prüft unter anderem die Facetten, Datumssortierung, den Vollauflösungsendpunkt und den inkrementellen Merkmalsindex. Ein Windows-Test in Edge mit synthetischen Bildern hat Filter, Viewer, Mausrad-Zoom, Bildwechsel und visuelle Kandidaten geprüft. Der Start mit dem vorhandenen Index wurde separat geprüft.
