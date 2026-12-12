import argparse
import collections
import json
import os
import pickle
import re
import sqlite3
import sys

if __package__:
    from .terminology import normalize
else:
    from terminology import normalize

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ROOT = r"C:\Fenris Creations\EVE"
DB = os.path.join(BASE, "work", "loc.db")
OUT = os.path.join(BASE, "work", "localization_fsd_en-us.nometa.pickle")
REPORT = os.path.join(BASE, "work", "build_report.txt")
FAILURES = os.path.join(BASE, "work", "failures.tsv")
CORRECTIONS = os.path.join(BASE, "translation", "corrections.json")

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

TAG_RE = re.compile(r"</?[A-Za-z][^<>]*>")
PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
FORMAT_RE = re.compile(r"%%|%[0-9.]*\$?[sdif]")
BRACKET_RE = re.compile(r"\[/?[a-z][a-z0-9_]*(?:=[^\]]*)?\]", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s<>]+")
TOKEN_RE = re.compile(r"<x+\d+>")
MARKUP_PATTERNS = (TAG_RE, PLACEHOLDER_RE, FORMAT_RE, BRACKET_RE, URL_RE)


def markup_counter(text):
    counter = collections.Counter()
    for rx in MARKUP_PATTERNS:
        counter.update(rx.findall(text))
    return counter


def validate_translation(source, translated):
    if not isinstance(translated, str) or not translated:
        return False, "empty translation"
    if TOKEN_RE.search(translated):
        return False, "unrestored token"
    if markup_counter(source) != markup_counter(translated):
        return False, "markup mismatch"
    for ch in translated:
        if ord(ch) > 0xFFFF:
            return False, "non-BMP character"
    return True, None


def esc(text, maxlen=500):
    text = text.replace("\\", "\\\\")
    text = text.replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
    return text[:maxlen]


def load_corrections():
    with open(CORRECTIONS, encoding="utf-8-sig") as f:
        pairs = json.load(f, object_pairs_hook=list)
    corrections = {}
    for source, text in pairs:
        if source in corrections:
            sys.exit(f"Duplicate translation: {source!r}")
        valid, reason = validate_translation(source, text)
        if not valid:
            sys.exit(f"Invalid manual translation ({reason}): {source!r}")
        corrections[source] = text
    return corrections


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--en", default=None, help="pickle ingles de origem (detectado pelo indice)")
    ap.add_argument("--limit", type=int, default=0, help="only first N message IDs (for testing)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--report", default=REPORT)
    ap.add_argument("--failures", default=FAILURES)
    ap.add_argument("--allow-partial", action="store_true")
    args = ap.parse_args()

    en_path = os.path.abspath(args.en) if args.en else find_english_pickle(args.root)
    if not os.path.exists(en_path):
        sys.exit("pickle ingles nao encontrado: %s" % en_path)

    print("loading translations from DB...", flush=True)
    conn = sqlite3.connect(DB)
    pending = conn.execute(
        "SELECT COUNT(*) FROM texts WHERE status IN (0, 4)"
    ).fetchone()[0]
    if pending and not args.allow_partial:
        print("ERROR: %d texts still pending/claimed. Finish translation first "
              "or pass --allow-partial." % pending)
        sys.exit(1)
    translations = {}
    for source, translated, status, error in conn.execute(
        "SELECT source, translated, status, error FROM texts"
    ):
        if status == 1 and translated and translated != source:
            translated = normalize(translated)
        translations[source] = (translated, status, error)
    conn.close()
    print("cached translations:", len(translations), flush=True)

    # Match the complete original, never a substring: "character" can also
    # mean a letter. Keep reviewed wording when the Argos cache is rebuilt.
    for source, text in load_corrections().items():
        translations[source] = (text, 1, None)

    print("loading original en-us pickle...", flush=True)
    with open(en_path, "rb") as f:
        lang, data = pickle.load(f)
    print("original: %r entries=%d" % (lang, len(data)), flush=True)

    out = {}
    n_ok = n_skip = n_fail = n_missing = n_invalid = n_untranslated = 0
    fail_rows = []
    fail_reasons = collections.Counter()

    for i, (mid, value) in enumerate(data.items()):
        if args.limit and i >= args.limit:
            break
        source = value[0]
        row = translations.get(source)
        if row is None:
            n_missing += 1
            translated = source
        else:
            candidate, status, error = row
            if status == 1 and candidate:
                good, why = validate_translation(source, candidate)
                if good:
                    translated = candidate
                    n_ok += 1
                else:
                    translated = source
                    n_invalid += 1
                    reason = "invalid: %s" % why
                    fail_reasons[reason] += 1
                    fail_rows.append((mid, status, reason, source))
            elif status == 2:
                n_skip += 1
                translated = source
            elif status == 3:
                n_fail += 1
                translated = source
                reason = error or "failed"
                fail_reasons[reason] += 1
                fail_rows.append((mid, status, reason, source))
            else:
                n_untranslated += 1
                translated = source
        out[mid] = (translated, None, None)

    print("building pickle: ok=%d skipped=%d failed=%d invalid=%d "
          "untranslated=%d absent=%d total=%d" % (
              n_ok, n_skip, n_fail, n_invalid, n_untranslated, n_missing, len(out)),
          flush=True)

    raw = pickle.dumps(("en-us", out), protocol=0)
    old_prefix = b"(Ven-us\n"
    new_prefix = b"(S'en-us'\n"
    if not raw.startswith(old_prefix):
        print("ERROR: unexpected pickle prefix:", repr(raw[:20]))
        sys.exit(1)
    raw = new_prefix + raw[len(old_prefix):]

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "wb") as f:
        f.write(raw)
    print("wrote", args.out, "size %.1f MB" % (os.path.getsize(args.out) / 1048576.0), flush=True)

    obj = pickle.loads(raw)
    assert isinstance(obj, tuple) and len(obj) == 2
    assert obj[0] == "en-us", obj[0]
    assert isinstance(obj[1], dict)
    assert len(obj[1]) == len(out)
    if not args.limit:
        assert set(obj[1]) == set(data), "message ID set differs from original"
    for mid in list(out)[:5]:
        assert mid in obj[1] and len(obj[1][mid]) == 3
    print("verification OK: language=%r entries=%d" % (obj[0], len(obj[1])), flush=True)

    with open(args.failures, "w", encoding="utf-8") as f:
        f.write("messageID\tstatus\terror\tsource\n")
        for mid, status, reason, source in fail_rows:
            f.write("%d\t%d\t%s\t%s\n" % (mid, status, esc(reason, 200), esc(source)))
    print("failures:", args.failures, "rows=%d" % len(fail_rows), flush=True)

    with open(args.report, "w", encoding="utf-8") as f:
        f.write("entries=%d\n" % len(out))
        f.write("ok=%d skipped=%d failed=%d invalid=%d untranslated=%d absent=%d\n" % (
            n_ok, n_skip, n_fail, n_invalid, n_untranslated, n_missing))
        f.write("unique_sources=%d\n" % len(translations))
        f.write("\nfailure reasons:\n")
        for reason, count in fail_reasons.most_common(30):
            f.write("%7d  %s\n" % (count, reason))
    print("report:", args.report, flush=True)


if __name__ == "__main__":
    main()
