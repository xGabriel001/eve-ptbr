#!/usr/bin/env python3
"""Patch translated texts into the English pickle without re-serializing it.

The EVE client hangs when the localization pickle is re-pickled with Python 3,
even when the structure looks identical.  This tool therefore keeps the
English pickle's exact Python 2 layout (including all metadata entries) and
replaces only the protocol-0 unicode payload of each text token.

Usage:
    python tools/patch_pickle_texts.py
    python tools/patch_pickle_texts.py --mids 41 --out work/patch41.pickle
"""

import argparse
import hashlib
import json
import os
import pickle
import shutil
import sys
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import game_patch
DEFAULT_ROOT = r"C:\Fenris Creations\EVE"
PT = os.path.join(BASE, "work", "localization_fsd_en-us.nometa.pickle")
DEFAULT_OUT = os.path.join(BASE, "work", "localization_fsd_en-us.pickle")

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


def encode_v(text):
    """Encode a Python 2 pickle protocol-0 UNICODE opcode payload."""
    text = text.replace("\\", "\\u005c")
    text = text.replace("\0", "\\u0000")
    text = text.replace("\n", "\\u000a")
    text = text.replace("\r", "\\u000d")
    text = text.replace("\x1a", "\\u001a")
    return b"V" + text.encode("raw_unicode_escape") + b"\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--en", default=None, help="pickle ingles de origem (detectado pelo indice)")
    ap.add_argument("--pt", default=PT, help="pickle pt-BR sem metadados")
    ap.add_argument("--out", default=None)
    ap.add_argument("--mids", default="", help="ids separados por virgula (padrao: todos)")
    ap.add_argument("--name", default="", help="tambem grava index/resfileindex_<name>.txt")
    args = ap.parse_args(argv)

    en_path = os.path.abspath(args.en) if args.en else find_english_pickle(args.root)
    if not os.path.exists(en_path):
        raise SystemExit("pickle ingles nao encontrado: %s" % en_path)

    only = set()
    if args.mids:
        only = {int(x) for x in args.mids.split(",") if x.strip()}

    print("loading english pickle...", flush=True)
    with open(en_path, "rb") as f:
        en_lang, en = pickle.load(f)
    print("loading pt pickle...", flush=True)
    with open(args.pt, "rb") as f:
        pt_lang, pt = pickle.load(f)
    print("english", en_path, flush=True)
    print("langs", repr(en_lang), repr(pt_lang), "entries", len(en), len(pt), flush=True)
    if set(en) != set(pt):
        sys.exit("id sets differ")

    data = open(en_path, "rb").read()
    out = bytearray()
    pos = 0
    patched = skipped_ref = missing = unexpected = unchanged = 0
    samples = []

    for mid in en:
        marker = ("I%d\n(" % mid).encode("ascii")
        idx = data.find(marker, pos)
        if idx < 0:
            missing += 1
            continue
        start = idx + len(marker)
        op = data[start:start + 1]
        if op in (b"V", b"S"):
            end = data.find(b"\n", start)
            if end < 0:
                sys.exit("unterminated string for mid %d" % mid)
            if only and mid not in only:
                out += data[pos:end + 1]
                pos = end + 1
                unchanged += 1
                continue
            new_text = pt[mid][0]
            if not isinstance(new_text, str):
                sys.exit("pt text not str for mid %d: %r" % (mid, new_text))
            out += data[pos:start]
            out += encode_v(new_text)
            pos = end + 1
            patched += 1
            if len(samples) < 5:
                samples.append((mid, new_text[:60]))
        elif op == b"g":
            skipped_ref += 1
        else:
            unexpected += 1
            if unexpected <= 10:
                print("unexpected op mid", mid, "op", op,
                      "context", data[start:start + 40], flush=True)

    out += data[pos:]
    raw = bytes(out)
    print("patched", patched, "unchanged", unchanged, "memo-ref", skipped_ref,
          "missing", missing, "unexpected", unexpected, flush=True)
    for s in samples:
        print("  sample", s, flush=True)
    if missing or unexpected:
        sys.exit("refusing to write incomplete patch")

    print("validating...", flush=True)
    obj_lang, obj = pickle.loads(raw)
    if obj_lang != "en-us" or set(obj) != set(en):
        sys.exit("validation failed: structure")
    check = only if only else en
    for mid in check:
        if obj[mid][0] != pt[mid][0]:
            sys.exit("validation failed: mid %d text" % mid)
    for mid in list(en)[:50]:
        if obj[mid][2] != en[mid][2]:
            sys.exit("validation failed: metadata changed at %d" % mid)

    out_path = os.path.abspath(args.out) if args.out else (
        os.path.join(BASE, "work", "patch_%s.pickle" % args.mids.replace(",", "_"))
        if only else DEFAULT_OUT
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(raw)
    digest = hashlib.md5(raw).hexdigest()
    print("wrote", out_path, len(raw), digest, flush=True)

    enus = game_patch.get_enus(os.path.join(args.root, "tq", "resfileindex.txt"))
    source_meta = {
        "en_path": en_path,
        "en_rel": enus["rel"],
        "en_md5": hashlib.md5(data).hexdigest(),
        "en_size": len(data),
        "pickle_path": out_path,
        "pickle_md5": digest,
        "pickle_size": len(raw),
        "patched_texts": patched,
        "partial": bool(only),
        "created": datetime.now(timezone.utc).isoformat(),
    }
    with open(out_path + ".source.json", "w", encoding="utf-8") as f:
        json.dump(source_meta, f, ensure_ascii=False, indent=2)
    print("source", out_path + ".source.json", flush=True)

    if args.name:
        index_dir = os.path.join(BASE, "index")
        new_rel = game_patch.content_rel(enus["rel"], digest)
        main_index = os.path.join(index_dir, "resfileindex_%s.txt" % args.name)
        win_index = os.path.join(index_dir, "resfileindex_%s_Windows.txt" % args.name)
        game_patch.build_custom_index(os.path.join(args.root, "tq", "resfileindex.txt"),
                                      main_index, new_rel, digest, len(raw))
        shutil.copy2(os.path.join(args.root, "tq", "resfileindex_Windows.txt"), win_index)
        print("index", main_index, flush=True)
        print("windows", win_index, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
