# PhotoLab Phase 2 – lokale Galerie

## Start mit dem bestehenden Index

**Kein erneutes Tagging und kein neuer Scan erforderlich**, sofern Phase 1 bereits abgeschlossen ist.

Das ZIP enthält auch die unveränderten Phase-1-Dateien. Entpacke es, kopiere die neuen Dateien aus dem enthaltenen PhotoLab-Ordner in dein bisheriges Projekt (bzw. den Ordner mit deiner Python-Installation und `data/photolab.sqlite`). Die ZIP-Datei enthält keine Datenbank und überschreibt damit keine vorhandenen Bilddaten.

Im bisherigen PhotoLab-Projektordner (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m photolab.gallery
```

Oder bei bereits aktivierter virtueller Umgebung:

```powershell
python -m photolab.gallery
```

Der Browser öffnet sich unter **http://127.0.0.1:8765/**. Alternativ die mitgelieferte `start-gallery.cmd` doppelklicken. Beenden mit Strg+C im Terminal.

Andere DB bzw. Port:

```powershell
python -m photolab.gallery --db "E:\PhotoIndex\photolab.sqlite" --port 8080
```

Für den Webserver wurde bewusst Python-Standardbibliothek statt Flask verwendet: keine zusätzlichen Abhängigkeiten installieren. Pillow aus Phase 1 reicht. Der Server lauscht ausschließlich auf 127.0.0.1. Kein öffentlich erreichbarer oder authentifizierter Mehrbenutzerserver.

## Oberfläche

- **Links:** Storage Roots, aufklappbare Unterverzeichnisse, globale Tag-Häufigkeiten und Tagsuche.
- **Mitte:** Kombination aus Tags, Dateinamens-/Pfadfilter und Ordner; 120 Bilder pro Seite; Kachelgröße; Gesamtzahl und Seitensteuerung. Sortierung nach Asset-ID (nicht nach EXIF-Datum).
- **Rechts:** Vorschau, flache und hierarchische Tags, Dateipfade, Sidecars, EXIF und SHA-256. Pfade lassen sich kopieren.
- Klick auf Tag fügt ihn als Filter hinzu. Mehrere Tags per Komma in der Suchleiste eingeben (`mineral, quartz`). Leerzeichen bleiben Teil des Tags. AND/OR umschaltbar. Minus neben einem Schlagwort schließt ihn aus.
- Klick auf ein Bild öffnet Details; Doppelklick oder Klick auf die Vorschau öffnet eine große Vorschau (bis 1600 px, nicht Originalauflösung). Links/Rechts navigieren innerhalb der geladenen Seite.
- **Aktualisieren** liest den Index neu, startet aber keinen Scan. Neue Ordner und Bilder: Phase-1-Scanner ausführen, anschließend aktualisieren.
- Die Zählung links ist global, nicht nach aktuellen Filtern begrenzt. Ordnerzahlen zählen Dateien, die Galerie eindeutige Assets (Dateiinhalte).

## Cache und Performance

Thumbnail: maximal 320 px; große Vorschau: maximal 1600 px; EXIF-Orientierung berücksichtigt. Der Server erzeugt die JPEG-Vorschaubilder erst bei Bedarf. Der Cache liegt neben der DB unter `gallery-cache/v1/thumb` und `gallery-cache/v1/preview`, unterteilt nach Hash-Präfix. Er kann bei beendetem Server vollständig gelöscht werden. Maximal drei parallele Dekodierungen. Bereits gecachte Vorschaubilder sind auch bei nicht verbundenem Original verfügbar. Browser lädt Rasterbilder lazy. Die Galerie verwendet Cursor-Paginierung; die Anzahl der DOM-Kacheln bleibt begrenzt, es gibt noch keinen kontinuierlichen Virtual-Scrolling-Modus.

Zum Start führt der Server keine Hashberechnung oder KI-Inferenz durch. Er öffnet die Phase-1-Datenbank im SQLite-Read-only-Modus. Keine Änderungen an Bildern, Sidecars oder Datenbank; lediglich Cache-Dateien werden geschrieben. Bei neu indizierten Originalen aktualisieren. Nicht dekodierbare RAW-/HEIC-Dateien können als Bild ohne Vorschau erscheinen.

## Tests

`python -m unittest discover -s tests -v`

9 Tests bestanden (6 Phase-1-Tests, 3 neue Galerie-Tests), einschließlich HTTP, Tagkombination, Ausschluss, Pfadfilter, Cursor, Tagzählung, Details, Vorschaubilder und Cache. JavaScript mit Node syntaktisch geprüft. Der Browser-Smoke-Test konnte in dieser Umgebung wegen fehlendem Chromium-Binary nicht ausgeführt werden. Windows und reale 13.000 Bilder nicht getestet.

Ein synthetischer SQLite-Benchmark mit 13.000 Bilddatensätzen, 13.000 Sidecars und 2.703 mineral/quartz-Treffern lieferte die erste 120er-Seite inklusive Gesamtzahl in ca. 28 ms; ohne Tags ca. 20 ms. Ohne Bilddekodierung und nicht als Benchmark der tatsächlichen Hardware zu verstehen.

## Noch nicht implementiert

Originalauflösungs-Viewer, manuelle Tags/Dateioperationen, persistierte Alben/Favoriten, kontinuierliches Virtual Scrolling, facettierte Tag-Zählung für aktuelle Suche, RAW/JPEG-Asset-Zusammenführung, pHash/Ähnlichkeitssuche.
