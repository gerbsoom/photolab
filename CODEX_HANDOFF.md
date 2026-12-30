# PhotoLab Übergabe für die Pilz-Klassifizierung

## Stand im Repository

PhotoLab ist eine lokale Fotogalerie mit einem inkrementellen SQLite-Index, Bildserien, Fundstellen, Touren und Leaflet-Karten. Der Funktionsstand für diese Übergabe ist `03532d4` auf `main`. Die nächste Aufgabe ist, den bereits in einem anderen Chat zum Laufen gebrachten Pilz-Klassifizierer mit PhotoLab zu verbinden und die Verarbeitung zu automatisieren. Die Modellintegration beginnt von diesem Stand aus.

| Commit | Funktionsumfang |
| --- | --- |
| `032a989` | Lokale Galerie, Vorschaubilder und projektweite Ignore-Regeln |
| `34a078b` | Datumssortierung, Trefferfacetten, Viewer, lokaler Merkmalsindex und Kandidatensuche |
| `5b8aee6` | Einstellbare zeitliche Bildserien und aufklappbare Galerie |
| `48d6c15` | GPS-Fundstellen, manuelle Zuordnungen und Karten-Popup für Einzelbilder |
| `03532d4` | Tourvorschläge, gemeinsame Karte, Chronologie, gespeicherte Analyseläufe und Kalibrierwerkzeug |

## Start und Orientierung

Die Galerie lässt sich per [start-gallery.cmd](start-gallery.cmd) oder in PowerShell starten. Die Befehle gelten im Projektordner.

```powershell
.\.venv\Scripts\python.exe -m photolab.gallery
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Die Galerie startet mit dem vorhandenen Index unter `http://127.0.0.1:8765/`. Für neu hinzugekommene Bilder zuerst den [Scanner](README.md) und bei Bedarf danach `python -m photolab.features scan` verwenden. Der normale Start benötigt keinen Merkmalslauf. Für abweichende Datenbankpfade unterstützen die Module `--db` und `PHOTOLAB_DB`. Pillow ist die einzige Python-Abhängigkeit dieses Stands. Das Frontend besteht aus HTML, CSS und JavaScript. Leaflet wird lokal aus dem Repository geladen. Bedienung und Parameter sind in [PHASE3.md](PHASE3.md) beschrieben.

## Was läuft

- **Galerie und Viewer** filtern nach Pfad, Name und Schlagwörtern. Die Tag-Facetten umfassen alle Treffer der aktiven Suche. Die Lightbox bietet Zoom, Verschieben und auf Anforderung ein EXIF-orientiertes JPEG in voller Pixelauflösung.
- **Bildserien** nutzen standardmäßig höchstens 5 Minuten Pause, höchstens 30 Minuten Gesamtdauer und mindestens 3 Aufnahmen. Die Galerie zeigt ein passendes Vorschaubild pro Serie. Beim Aufklappen greifen die Filter weiterhin. Im Bilddetail lässt sich die vollständige Serie öffnen.
- **Fundstellen** schlagen GPS-Cluster mit Aufnahmen an mindestens 2 Kalendertagen vor. Der Startradius beträgt 20 m. Vorschläge lassen sich benennen und speichern. Fotos können unabhängig vom Aufnahmeort oder von vorhandenen GPS-Daten manuell zugeordnet werden.
- **Touren** berücksichtigen standardmäßig höchstens 45 Minuten Aufnahmepause, 6 Stunden Gesamtdauer und 5 km Abstand vom ersten GPS-Aufnahmeort. Ein Vorschlag enthält mindestens 3 Bilder, davon 2 mit GPS. Vorschläge bleiben innerhalb eines erfassten Kalendertags. Einzelne Abschnitte lassen sich über Mitternacht hinweg zu einer Tour zusammenführen oder einer gespeicherten Tour hinzufügen.
- **Karten und Chronologie** umfassen ein Einzelbild-Popup und eine Übersicht mit Ebenen für Aufnahmeorte, Fundstellen und Touren. Der GPS-Aufnahmeort und eine manuell zugewiesene Fundstelle werden getrennt angezeigt. Die Karten öffnen offline und laden OpenStreetMap-Kacheln erst nach dem Zuschalten. Die Chronologie hat aufklappbare Gruppen nach Jahr, Monat, Tag oder Tour.
- **Analyse und Ähnlichkeit** berechnen pHash/dHash, Zeit und GPS inkrementell. Die Galerie zeigt visuelle, zeitliche und räumliche Kandidaten zum ausgewählten Bild. Unter **Gruppenanalyse speichern** lassen sich Serien und Tourvorschläge mit Mitgliedschaften, Parameterwerten, Version und Laufzeit als Analysestand festhalten.

## Ablage und Schnittstellen

| Ablage | Inhalt |
| --- | --- |
| `data/photolab.sqlite` | Hauptindex des Scanners mit Assets, Dateien, Storage Roots, Tags und Sidecars |
| `data/analysis.sqlite` | Erneuerbarer Merkmalsindex mit SHA-256, Algorithmusversion, pHash/dHash, Zeit/GPS und Fehlerstatus |
| `data/photolab.sqlite.findspots.sqlite` | Bestätigte Fundstellen und manuelle Bildzuordnungen |
| `data/photolab.sqlite.groups.sqlite` | Gespeicherte Touren, manuelle Mitgliedschaften und Gruppenanalyseläufe |
| `data/gallery-cache/` | Erneuerbare Vorschaubilder für Galerie und Viewer |

Die Galerie liest den Hauptindex schreibgeschützt. Ein `assets.id` steht für ein Asset im aktuellen Index. `contents.sha256` identifiziert den Dateiinhalt und dient bereits für dauerhafte Zuordnungen und Wiederverwendung. Mehrere Dateipfade können auf dasselbe Asset zeigen. [`source(db, aid)` in `photolab/gallery.py`](photolab/gallery.py) löst einen verfügbaren Originalpfad auf und prüft Archivgrenze, Größe und Änderungszeit. `asset_tags` und `asset_tag_sources` stellen effektive Schlagwörter und ihre Herkunft bereit.

Die Fundstellen- und Gruppendatenbanken enthalten Nutzerentscheidungen und gehören ins Backup. `data/`, SQLite-Dateien, Caches, `.venv/` und `.env` sind von Git ausgeschlossen. Die Karten sind vom Inferenzworkflow unabhängig. Für eine Klassifizierung werden Bilddaten gebraucht. Dateipfade, GPS und andere Metadaten sollten nur dann an eine Schnittstelle weitergegeben werden, wenn diese sie tatsächlich benötigt und die Weitergabe vereinbart ist.

## Tests und Nutzerfeedback

- Auf Windows sind alle **25 automatisierten Tests** für den Funktionsstand bestanden. Geprüft sind unter anderem Scanner und bestehender Index, HTTP, Filter und Cursor, Viewer-Derivate, GPS-Fundstellen, getrennte manuelle Zuordnungen, Tourbildung, Zusammenführen über einen Tageswechsel, Analyseläufe, Chronologie und Kalibrierberichte.
- Edge-Tests mit synthetischen Bildern deckten die Bedienwege für Serien und Viewer, Vorschläge und Fundstellenzuordnungen, das Einzelbild-Popup sowie den Wechsel zwischen gespeicherter Tour, Kartenübersicht und gefilterter Chronologie ab. Der Kartenschalter wurde mit lokalen Testkacheln geprüft.
- Der vorhandene Index wurde schreibgeschützt geprüft. Er enthielt dabei **7.241 Bild-Assets**, davon **6.904 mit GPS im Merkmalsindex**. Mit den Tour-Startwerten entstanden **682 Vorschläge**. Das sind Beobachtungen aus diesem Bestand.
- Die Galerie wurde ausführlich ausprobiert. Die Serienansicht wurde als einwandfrei abgenommen, die Einzelbildkarte positiv bewertet und der Touren- und Kartenstand als Planungsgrundlage bestätigt. Die Fundstellen funktionieren. Ihr aktuelles Vorschaubild hilft aber zu wenig bei der Wahl der richtigen Fundstelle. Eine prominentere Anzeige der Fundstelle im Bilddetail oder eine Fundstellenfilterung sind spätere Ideen.
- **Kalibrierung ist zurückgestellt.** Der pHash-Startwert im Code bleibt bei **8 Bit**. Beim Ausprobieren war er zu streng. Im Bereich **15–20 Bit** änderte sich die Treffermenge merklich. Sehr ähnliche Aufnahmen werden gefunden, die Ergebnisse für weiter gefasste visuelle Ähnlichkeit überzeugten bisher weniger. Die Beobachtung ist noch keine kalibrierte Schwelle. `photolab.features calibrate` ist mit Testpaaren geprüft und kann später beschriftete Paare aus dem Archiv auswerten.

## Einstieg in die Pilz-Automatisierung

Der andere Chat hat den Kontext zum laufenden Klassifizierer. Modell, Aufrufstelle, Eingabeformat und Ausgabe sind in diesem Repository noch nicht festgelegt. Zuerst den bestehenden Aufruf mit einem Beispiel und das Format der Vorhersagen nachvollziehen. Besonders wichtig sind die angebotenen Labels, die Bedeutung etwaiger Scores und ob einzelne Bilder oder Batches übergeben werden.

Als erster Durchstich bietet sich ein explizit gestarteter Lauf über eine kleine Bildauswahl an. Die bestehende Asset- und Pfadauflösung kann dafür wiederverwendet werden. Ergebnisse zunächst als Modellvorschläge mit Modellversion und Verarbeitungsstatus separat ablegen. Die Kombination aus Inhalts-SHA und Modellversion erlaubt es, erneute Läufe auf offene oder fehlgeschlagene Bilder zu beschränken. So kann der erste Lauf an einer überschaubaren Auswahl geprüft werden, bevor er auf weitere Bilder oder auf einen automatischen Auslöser ausgeweitet wird.
