import argparse
import os
import sqlite3
import sys
import time

os.environ.setdefault("ARGOS_INTER_THREADS", "1")
os.environ.setdefault("ARGOS_INTRA_THREADS", "2")
os.environ.setdefault("ARGOS_BEAM_SIZE", "4")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(BASE, "work", "loc.db")
LOGDIR = os.path.join(BASE, "work", "logs")


def _is_busy(exc):
    s = str(exc).lower()
    return "locked" in s or "busy" in s


def claim_batch(conn, batch, tries=60):
    """Claim a batch with commit-per-claim, retrying if SQLite is busy."""
    sql = (
        "UPDATE texts SET status=4, updated=datetime('now') "
        "WHERE id IN (SELECT id FROM texts WHERE status=0 ORDER BY id LIMIT ?) "
        "RETURNING id, source"
    )
    delay = 0.2
    for _ in range(tries):
        try:
            rows = conn.execute(sql, (batch,)).fetchall()
            conn.commit()
            return rows
        except sqlite3.OperationalError as e:
            if not _is_busy(e):
                raise
            try:
                conn.rollback()
            except Exception:
                pass
            time.sleep(delay)
            delay = min(delay * 2, 5.0)
    raise RuntimeError("database busy while claiming batch")


def update_row(conn, tid, translated, status, error, tries=60):
    """Update one row and commit immediately so the write lock is held only
    for milliseconds, even when translating long texts."""
    sql = (
        "UPDATE texts SET translated=?, status=?, error=?, "
        "updated=datetime('now') WHERE id=?"
    )
    delay = 0.2
    for _ in range(tries):
        try:
            conn.execute(sql, (translated, status, error, tid))
            conn.commit()
            return
        except sqlite3.OperationalError as e:
            if not _is_busy(e):
                raise
            try:
                conn.rollback()
            except Exception:
                pass
            time.sleep(delay)
            delay = min(delay * 2, 5.0)
    raise RuntimeError("database busy while updating id=%s" % tid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--wid", type=int, required=True)
    ap.add_argument("--limit", type=int, default=0, help="max texts for this worker (0 = all)")
    ap.add_argument("--batch", type=int, default=24)
    args = ap.parse_args()

    os.makedirs(LOGDIR, exist_ok=True)
    fail_path = os.path.join(LOGDIR, "failures_w%d.log" % args.wid)
    partial_path = os.path.join(LOGDIR, "partial_w%d.log" % args.wid)
    fail_f = open(fail_path, "a", encoding="utf-8", buffering=1)
    partial_f = open(partial_path, "a", encoding="utf-8", buffering=1)

    sys.path.insert(0, os.path.join(BASE, "tools"))
    import loc_core as core
    from argostranslate import translate

    print("[w%d] loading glossary..." % args.wid, flush=True)
    names = core.load_names()
    A = core.build_automaton(names)
    print("[w%d] names=%d, loading Argos..." % (args.wid, len(names)), flush=True)
    langs = translate.get_installed_languages()
    en = next(l for l in langs if l.code == "en")
    pt = next(l for l in langs if l.code == "pt")
    tr = en.get_translation(pt)
    print("[w%d] ready" % args.wid, flush=True)

    conn = sqlite3.connect(args.db, timeout=300)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=300000")
    conn.execute("PRAGMA synchronous=NORMAL")

    done = ok = skipped = failed = 0
    t_start = time.time()
    last_report = t_start

    while True:
        if args.limit and done >= args.limit:
            break
        batch = args.batch
        if args.limit:
            batch = min(batch, args.limit - done)
        rows = claim_batch(conn, batch)
        if not rows:
            break

        for tid, source in rows:
            try:
                out, status, reason = core.translate_with_tokens(source, A, tr.translate)
            except Exception as e:
                out, status, reason = source, "failed", "worker exception: %r" % (e,)
            if status == "ok":
                ok += 1
                update_row(conn, tid, out, 1, reason)
                if reason:
                    partial_f.write("%d\t%s\t%s\n" % (tid, "partial", reason))
            elif status == "skipped":
                skipped += 1
                note = reason or "no translatable text / protected name"
                update_row(conn, tid, source, 2, note)
            else:
                failed += 1
                update_row(conn, tid, source, 3, reason)
                fail_f.write(
                    "%d\t%s\t%s\t%s\n"
                    % (tid, status, (reason or "").replace("\t", " "), source[:500].replace("\n", " "))
                )
            done += 1

        now = time.time()
        if now - last_report >= 5:
            elapsed = now - t_start
            rate = done / elapsed if elapsed else 0
            print(
                "[w%d] done=%d ok=%d skip=%d fail=%d rate=%.2f/s elapsed=%.0fs"
                % (args.wid, done, ok, skipped, failed, rate, elapsed),
                flush=True,
            )
            last_report = now

    elapsed = time.time() - t_start
    print(
        "[w%d] FINISHED done=%d ok=%d skip=%d fail=%d elapsed=%.0fs rate=%.2f/s"
        % (args.wid, done, ok, skipped, failed, elapsed, done / elapsed if elapsed else 0),
        flush=True,
    )
    fail_f.close()
    partial_f.close()
    conn.close()


if __name__ == "__main__":
    main()
