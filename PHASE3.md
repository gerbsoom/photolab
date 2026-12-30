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

## Noch offen

- 3.3: echte zeitliche Sitzungen und räumliche Cluster (wiederkehrende Besuche, über Jahre), sinnvolle Regeln für GPS-Ausreißer, maximalen Cluster-Durchmesser und Transitivität. Kartenintegration optional, Datenschutz und Offline-Strategie klären.
- 3.4: Serien in Galerie auf-/zuklappen, repräsentatives Bild, Filter und stabile Gruppen-IDs.
- 3.5: Kalibrieren anhand realer Fotos, insbesondere nass/trocken und dreckig/gewaschen; Perspektiven können pHash stark verändern.
- Zeitnormalisierung (EXIF OffsetTimeOriginal, PXL-Zeit UTC, lokale Zeitzonen) und robustere RAW-EXIF-Extraktion.
- Optimierung der Merkmalsberechnung, Cache-Begrenzung, Touch-Pinch, echte Originaldatei-Ansicht.
- Analyse-DB hat noch keine persistierten Gruppen; keine all-pairs-Distanzen im Index.
- Manuelle Abnahme der Oberfläche sowie Touch-, Speicher- und Performance-Tests stehen aus.

`python -m unittest discover -s tests -v` prüft unter anderem die Facetten, Datumssortierung, den Vollauflösungsendpunkt und den inkrementellen Merkmalsindex. Ein Windows-Test in Edge mit synthetischen Bildern hat Filter, Viewer, Mausrad-Zoom, Bildwechsel und visuelle Kandidaten geprüft. Der Start mit dem vorhandenen Index wurde separat geprüft.
