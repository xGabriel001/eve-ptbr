#!/usr/bin/env python3
"""Create loc.db from the current English pickle.

For the first installation only.  For game updates use extract_new.py, which
preserves the existing translations and only adds new texts.
"""

import argparse
import os
import pickle
import sqlite3
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ROOT = r"C:\Fenris Creations\EVE"
DEFAULT_DB = os.path.join(BASE, "work", "loc.db")

ENUS_PREFIX = b"res:/localizationfsd/localization_fsd_en-us.pickle,"


def find_english_pickle(root):
    index_path = os.path.join(root, "tq", "resfileindex.txt")
    lines = open(index_path, "rb").read().split(b"\n")
    for line in lines:
        if line.startswith(ENUS_PREFIX):
            fields = line.rstrip(b"\r").split(b",")
            if len(fields) < 5:
                break
            rel = fields[1].decode("ascii")
            return os.path.join(root, "ResFiles", rel.replace("/", "\\"))
    raise SystemExit("entrada en-us nao encontrada em %s" % index_path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cria o banco de traducoes a partir do pickle en-us.")
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--en", default=None, help="pickle en-us atual (detectado pelo indice)")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--force", action="store_true", help="apaga e recria o banco")
    args = ap.parse_args(argv)

    en_path = os.path.abspath(args.en) if args.en else find_english_pickle(args.root)
    if not os.path.exists(en_path):
        raise SystemExit("pickle en-us nao encontrado: %s" % en_path)

    if os.path.exists(args.db):
        if not args.force:
            print("Banco ja existe:", args.db)
            print("Para atualizar textos novos use: python tools\\extract_new.py")
            print("Para apagar e recriar tudo use: python tools\\extract.py --force")
            return 0
        for suffix in ("", "-wal", "-shm"):
            path = args.db + suffix
            if os.path.exists(path):
                os.remove(path)
        print("banco antigo removido")

    t0 = time.time()
    with open(en_path, "rb") as f:
        lang, data = pickle.load(f)
    print("pickle en-us:", en_path)
    print("idioma:", repr(lang), "entradas:", len(data))

    os.makedirs(os.path.dirname(args.db), exist_ok=True)
    conn = sqlite3.connect(args.db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(
        """
        CREATE TABLE texts (
            id INTEGER PRIMARY KEY,
            source TEXT NOT NULL UNIQUE,
            translated TEXT,
            status INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            updated TEXT
        )
        """
    )
    conn.execute("CREATE INDEX idx_texts_status ON texts(status)")

    batch = []
    total = 0
    non_str = 0
    surrogates = 0

    def clean(text):
        nonlocal surrogates
        if any(0xD800 <= ord(c) <= 0xDFFF for c in text):
            surrogates += 1
            return text.encode("utf-8", "replace").decode("utf-8")
        return text

    for value in data.values():
        text = value[0] if isinstance(value, (tuple, list)) and value else None
        if not isinstance(text, str):
            non_str += 1
            continue
        batch.append((clean(text),))
        total += 1
        if len(batch) >= 5000:
            conn.executemany("INSERT OR IGNORE INTO texts(source) VALUES (?)", batch)
            conn.commit()
            batch = []
            if total % 50000 == 0:
                print("  lidos", total, "registros...")

    if batch:
        conn.executemany("INSERT OR IGNORE INTO texts(source) VALUES (?)", batch)
    conn.commit()

    unique = conn.execute("SELECT COUNT(*) FROM texts").fetchone()[0]
    print("entradas lidas:", total, "sem texto:", non_str, "surrogates:", surrogates)
    print("textos unicos:", unique)
    print("duracao: %.1fs" % (time.time() - t0))
    print("tamanho do banco: %.1f MB" % (os.path.getsize(args.db) / 1048576.0))
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
