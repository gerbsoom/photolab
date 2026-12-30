"""Evaluate existing image fingerprints against user-labeled photo pairs."""

import csv
import sqlite3
from contextlib import closing
from pathlib import Path

from .features import VERSION, feature_path, hd


def metrics(pairs, threshold):
    tp = fp = tn = fn = 0
    for pair in pairs:
        candidate = pair['phash_distance'] <= threshold
        if pair['same']:
            tp += int(candidate)
            fn += int(not candidate)
        else:
            fp += int(candidate)
            tn += int(not candidate)
    return {'threshold': threshold, 'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn,
            'precision': tp / (tp + fp) if tp + fp else None,
            'recall': tp / (tp + fn) if tp + fn else None}


def calibrate(index_path, csv_path, threshold=8, sweep=False):
    from .gallery import database

    if not 0 <= threshold <= 64:
        raise ValueError('Die pHash-Schwelle muss zwischen 0 und 64 liegen.')
    index = Path(index_path).resolve()
    analysis = feature_path(index)
    if not analysis.is_file():
        raise FileNotFoundError('Zuerst photolab.features scan ausführen.')
    with closing(database(index)) as reader:
        hashes = dict(reader.execute('SELECT a.id,c.sha256 FROM assets a JOIN contents c ON c.id=a.content_id'))
    with closing(sqlite3.connect(analysis.as_uri() + '?mode=ro', uri=True)) as reader:
        features = {sha: (ph, dh) for sha, ph, dh in reader.execute('''
            SELECT sha256,phash,dhash FROM features WHERE version=? AND phash IS NOT NULL AND dhash IS NOT NULL
        ''', (VERSION,))}

    pairs, skipped = [], []
    seen = set()
    with Path(csv_path).open(encoding='utf-8-sig', newline='') as file:
        rows = csv.DictReader(file)
        if not {'asset_a', 'asset_b', 'same'}.issubset(rows.fieldnames or []):
            raise ValueError('CSV-Spalten asset_a, asset_b und same erforderlich.')
        for row in rows:
            try:
                a, b = int(row['asset_a']), int(row['asset_b'])
                same = int(row['same'])
                if a < 1 or b < 1 or a == b or same not in (0, 1):
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError(f'Zeile {rows.line_num}: zwei verschiedene Asset-IDs und same=0 oder 1 erforderlich.') from None
            key = tuple(sorted((a, b)))
            if key in seen:
                raise ValueError(f'Zeile {rows.line_num}: Bildpaar doppelt.')
            seen.add(key)
            case = {'asset_a': a, 'asset_b': b, 'same': bool(same), 'label': (row.get('label') or '').strip()}
            first, second = features.get(hashes.get(a)), features.get(hashes.get(b))
            if first is None or second is None:
                skipped.append(case)
                continue
            pairs.append({**case, 'phash_distance': hd(first[0], second[0]), 'dhash_distance': hd(first[1], second[1])})

    result = {'feature_version': VERSION, 'summary': metrics(pairs, threshold), 'pairs': pairs, 'skipped': skipped}
    if sweep:
        result['thresholds'] = [metrics(pairs, limit) for limit in range(65)]
    return result
