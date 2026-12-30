# PhotoLab 0.1 – Phase 1: Filescanner

Lokaler, ausschließlich lesender Index für Fotoarchive. Python 3.10+ und SQLite, Pillow für Bildmetadaten. Keine KI-Inferenz, kein Webserver, keine Änderungen an Originalen oder XMP-Dateien. Die Datenbank liegt außerhalb der registrierten Fotoordner.

## Windows / PowerShell

ZIP entpacken, Terminal im Verzeichnis `PhotoLab` öffnen:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m photolab.scanner add-root 'D:\Fotos' --label 'Fotoarchiv'
.\.venv\Scripts\python.exe -m photolab.scanner scan
.\.venv\Scripts\python.exe -m photolab.scanner status
.\.venv\Scripts\python.exe -m photolab.scanner search mineral
```

`D:\Fotos` durch den tatsächlichen Pfad ersetzen. Alternativ `python` statt `py` verwenden. Unter Linux: `python3 -m venv .venv`, danach `.venv/bin/python` statt des Windows-Pfads. Die Datenbank wird standardmäßig unter `data/photolab.sqlite` im aktuellen Arbeitsverzeichnis erzeugt. Immer aus demselben Arbeitsverzeichnis starten oder `--db` vor dem Unterbefehl angeben. Beispiel: `python -m photolab.scanner --db E:/Index/photolab.sqlite status`. Umgebungsvariable `PHOTOLAB_DB` wird ebenfalls unterstützt.

## Befehle

In den folgenden Beispielen steht `python` für den Python-Interpreter der virtuellen Umgebung.

```sh
python -m photolab.scanner add-root 'E:/Naturarchiv' --include-raw
python -m photolab.scanner scan --root 1
python -m photolab.scanner status
python -m photolab.scanner errors
python -m photolab.scanner errors --scan 1
python -m photolab.scanner search mineral quartz --limit 50
python -m photolab.scanner search mineral --root 1 --folder 2022/Mineralien
python -m photolab.scanner search mineral --after 50 --limit 50
python -m photolab.scanner relocate-root 1 'F:/Fotos'
python -m photolab.scanner scan --root 1
python -m photolab.scanner set-raw 1 include
python -m photolab.scanner scan --root 1
python -m photolab.scanner verify --root 1
```

`search` verwendet exakte Tags (ASCII case-insensitive), mehrere Tags werden per AND kombiniert. Ausgabe JSON mit Asset-ID, Hash, Pfaden und Tags. `next_after` ist der Cursor für die nächste Seite (nicht die Anzahl der Ergebnisse). Ordnerfilter umfasst alle Unterordner; Tags und Pfade werden über alle Kopien eines Inhalts aggregiert. Sortierung nach stabiler Asset-ID. Die CLI ist ein erster Test der Datenbankschnittstelle, noch keine Galerie.

## Pfade und Scans

- Root-ID + relativer Pfad mit `/` als Trennzeichen. Unterverzeichnisse werden automatisch rekursiv erfasst. Überlappende Roots werden abgelehnt. Symlinks und Windows-Reparse-Points werden nicht verfolgt.
- SHA-256 über den vollständigen Dateiinhalt; identische Dateien teilen eine Content-ID und bei Bildern eine Asset-ID. Umbenannte Dateien werden als neuer Pfadeintrag mit bekannter Content-ID erfasst; der alte Pfad bleibt als `missing` in der Historie. Kein automatisches Löschen.
- Der erste Scan liest sämtliche eingeschlossenen Dateien. Folgescans überspringen unveränderte Pfade anhand Größe, mtime und ctime (Nanosekunden). `verify` hasht alle Dateien erneut. Das ist keine Garantie gegen absichtlich manipulierte Zeitstempel im normalen Scan.
- `relocate-root` ändert nur den Basispfad im Index, verschiebt keine Dateien. Der folgende Scan hasht zur Sicherheit erneut. Bei einem offline Root bleiben alte Indexdaten erhalten; Suchergebnisse können deshalb nicht erreichbare Pfade enthalten.
- Fehlende Dateien werden nur bei vollständigem Scan markiert; bei I/O-Fehlern bleibt der Scan `partial`. Metadatenwarnungen sind separat, weil auch ein nicht dekodierbares Bild indexierbar ist. Abbruch rollt die aktuelle Root-Transaktion zurück; frühere Roots bleiben gespeichert. Nach hartem Prozessabbruch kann ein historischer Run `running` bleiben. Nur einen Scanner gleichzeitig starten.
- SQLite WAL erlaubt parallele Leser. Scan und Sidecar-Zuordnung erfolgen transaktional je Root. Sidecar-Verknüpfungen werden aus den aktuellen Pfaden rekonstruiert. Bei sehr großen Roots kann die erste Transaktion entsprechend lange laufen.

## XMP / RAW

`aufnahme.jpg.xmp` hat Vorrang als eindeutige Namenskonvention; `aufnahme.xmp` wird über denselben Basisnamen im selben Ordner zugeordnet. `xmpMM:DerivedFrom` kann bei mehreren Formaten disambiguieren, ein veralteter Verweis verhindert die Zuordnung eines eindeutigen Basisnamens nicht. Mehrdeutige gemeinsame Sidecars werden mit `ambiguous_shared` gekennzeichnet und allen Kandidaten zugeordnet. Explizite RAW-Sidecars ohne eingeschlossenes RAW bleiben unverknüpft. Alle XMP-Dateien werden trotzdem indexiert. Verwaiste Sidecars werden gezählt. Flache und hierarchische Tags bleiben getrennt, einschließlich `st` und `st|...`. Original-XMP bleibt unverändert auf dem Datenträger.

RAW ist standardmäßig ausgeschlossen; `--include-raw` bzw. `set-raw` aktiviert es. RAW/JPEG gleichen Basisnamens im selben Verzeichnis werden als Kandidaten erfasst, nicht automatisch zusammengelegt. Das Asset repräsentiert in Phase 1 einen eindeutigen Dateiinhalt, nicht bereits eine verifizierte RAW/JPEG-Aufnahme. RAW-Metadaten hängen von der Decoderunterstützung ab. Optional ExifTool separat installieren und dann `python -m photolab.scanner scan --exiftool --refresh-metadata` verwenden (auch bei bereits indexierten Bildern; langsamer). Ohne ExifTool liest Pillow grundlegende EXIF- und unterstützte eingebettete XMP-Daten. Keine vollständige Unterstützung aller RAW/HEIC-Formate garantiert. XMP-Parser unterstützt die hier verwendeten RDF-Bags in UTF-8; DTD und UTF-16 werden aus Sicherheitsgründen nicht verarbeitet.

## SQLite

`storage_roots`, `files`, `contents`, `assets`, `tags`, `content_tags`, `sidecars`, `pair_candidates`, `scan_runs`, `scan_errors`. Views `asset_tags` und `asset_tag_sources` stellen effektive Tags samt Herkunft bereit. `contents.metadata_json` enthält ausgewählte EXIF-Felder bzw. XMP-Referenzen. Historische Inhalte bleiben erhalten, aktuelle Tag-Views beziehen nur vorhandene Pfade ein. Schema-Version 1 (`PRAGMA user_version`). Beispiel:

```sql
SELECT a.id, f.relative_path, t.name, t.kind
FROM assets a
JOIN files f ON f.content_id = a.content_id AND f.state = 'present'
JOIN asset_tags at ON at.asset_id = a.id
JOIN tags t ON t.id = at.tag_id
WHERE t.name = 'mineral';
```

Für Phase 2 sind Thumbnail-Cache nach Content-Hash, Flask-API, Cursor-Paginierung und virtualisierte Galerie vorgesehen. Keine Thumbnails, pHashes oder Weboberfläche in dieser Version. Die DB ist ein rekonstruierbarer Index; für spätere manuelle Metadaten sollte sie zusätzlich gesichert werden. SQLite-Backup-API oder geschlossene Datenbank verwenden, nicht während eines aktiven WAL-Schreibvorgangs nur die Hauptdatei kopieren.

## Tests

```sh
python -m unittest discover -s tests -v
```

Getestet mit synthetischen JPEGs/XMPs: inkrementeller Scan, Umbenennung/Verschiebung, Duplikate, XMP-Änderung, Offline-Root, RAW-Exclusion, explizite Sidecars, Hash-Verifikation und Root-Überlappung. Zusätzlich wurden 34 echte XMP-Dateien aus dem bereitgestellten Archiv erfolgreich geparst (347 flache Tag-Zuweisungen inklusive `st`). Das Archiv enthielt keine Originalbilder für einen vollständigen realen End-to-End-Test. Windows, echte RAW-Decodierung und große Bestände wurden hier nicht praktisch getestet.

## Phase 2: Galerie

Siehe [PHASE2.md](PHASE2.md) für Installation, Start, Funktionen und Tests.

## Phase 3.1 und Kandidatensuche als Prototyp

Der Windows-Starter `start-gallery.cmd` öffnet die aktuelle Galerie mit dem vorhandenen Index.
[PHASE3.md](PHASE3.md) beschreibt Datumssortierung, Trefferfacetten, den Viewer und den optionalen lokalen Merkmalsindex.
