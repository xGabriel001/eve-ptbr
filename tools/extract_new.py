#!/usr/bin/env python3
"""Insert new/changed English texts from the current client into loc.db.

Run this after a game update, before run_translation.py.  It only adds source
texts that are not in the database yet; existing translations are preserved.
"""

import argparse
import os
import pickle
import sqlite3
import sys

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
    ap = argparse.ArgumentParser(description="Adiciona textos novos do cliente ao banco.")
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--en", default=None, help="pickle en-us atual (detectado pelo indice)")
    ap.add_argument("--db", default=DEFAULT_DB)
    args = ap.parse_args(argv)

    en_path = os.path.abspath(args.en) if args.en else find_english_pickle(args.root)
    if not os.path.exists(en_path):
        raise SystemExit("pickle en-us nao encontrado: %s" % en_path)
    if not os.path.exists(args.db):
        raise SystemExit(
            "banco nao encontrado: %s\n"
            "Para a primeira instalacao use: python tools\\extract.py --force" % args.db
        )

    print("pickle en-us:", en_path)
    with open(en_path, "rb") as f:
        lang, data = pickle.load(f)
    print("lang:", repr(lang), "entries:", len(data))

    sources = set()
    non_str = 0
    for value in data.values():
        if isinstance(value, (tuple, list)) and value and isinstance(value[0], str):
            sources.add(value[0])
        else:
            non_str += 1
    print("textos unicos no cliente:", len(sources), "nao-texto:", non_str)

    conn = sqlite3.connect(args.db, timeout=300)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=300000")

    existing = set(row[0] for row in conn.execute("SELECT source FROM texts"))
    missing = [s for s in sources if s not in existing]
    print("novos no banco:", len(missing))
    if missing:
        conn.executemany(
            "INSERT OR IGNORE INTO texts (source, status) VALUES (?, 0)",
            ((s,) for s in missing),
        )
        conn.commit()

    counts = dict(conn.execute("SELECT status, COUNT(*) FROM texts GROUP BY status").fetchall())
    print("pendentes (status 0):", counts.get(0, 0))
    print("ok:", counts.get(1, 0), "ignorados:", counts.get(2, 0),
          "falhas:", counts.get(3, 0), "em andamento:", counts.get(4, 0))
    conn.close()

    if missing:
        print("")
        print("Agora rode: python tools\\run_translation.py --workers 3")
    else:
        print("")
        print("Nenhum texto novo no banco.")
        print("Se o check-update pediu para regerar (metadados mudaram), continue com:")
        print("  python tools\\run_translation.py --workers 3")
        print("  python tools\\build_pickle.py")
        print("  python tools\\patch_pickle_texts.py")
        print("Caso contrario, basta rodar .\\install_ptbr.ps1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
