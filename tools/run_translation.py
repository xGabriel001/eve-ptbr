import argparse
import math
import os
import sqlite3
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(BASE, "work", "loc.db")
LOGDIR = os.path.join(BASE, "work", "logs")
WORKER = os.path.join(BASE, "tools", "worker.py")


def get_counts(conn):
    d = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}
    for status, n in conn.execute("SELECT status, COUNT(*) FROM texts GROUP BY status"):
        d[status] = n
    return d


def fmt_eta(seconds):
    if seconds is None or seconds < 0 or seconds > 10 ** 9:
        return "?"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%dh%02dm" % (h, m)
    return "%dm%02ds" % (m, s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="total texts for this run (0 = all)")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--reset-claims", action="store_true")
    ap.add_argument("--intra-threads", type=int, default=2)
    ap.add_argument("--inter-threads", type=int, default=1)
    ap.add_argument("--beam-size", type=int, default=4)
    ap.add_argument("--db", default=DB)
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print("DB not found, running extract.py...")
        subprocess.check_call([sys.executable, os.path.join(BASE, "tools", "extract.py")])

    os.makedirs(LOGDIR, exist_ok=True)
    conn = sqlite3.connect(args.db, timeout=120)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=120000")

    if args.reset_claims:
        n = conn.execute("UPDATE texts SET status=0 WHERE status=4").rowcount
        conn.commit()
        print("reset claims:", n)
    if args.retry_failed:
        n = conn.execute("UPDATE texts SET status=0, error=NULL WHERE status=3").rowcount
        conn.commit()
        print("requeued failed:", n)

    counts = get_counts(conn)
    total = sum(counts.values())
    baseline = counts[1] + counts[2] + counts[3]
    print("total=%d pending=%d claimed=%d done=%d failed=%d" % (
        total, counts[0], counts[4], baseline, counts[3]), flush=True)

    per_worker_limit = 0
    if args.limit:
        per_worker_limit = int(math.ceil(args.limit / float(args.workers)))

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["ARGOS_INTER_THREADS"] = str(args.inter_threads)
    env["ARGOS_INTRA_THREADS"] = str(args.intra_threads)
    env["ARGOS_BEAM_SIZE"] = str(args.beam_size)

    procs = []
    log_files = []
    for i in range(args.workers):
        log_path = os.path.join(LOGDIR, "worker_%d.log" % i)
        lf = open(log_path, "a", encoding="utf-8")
        log_files.append(lf)
        cmd = [sys.executable, "-u", WORKER, "--db", args.db, "--wid", str(i)]
        if per_worker_limit:
            cmd += ["--limit", str(per_worker_limit)]
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
        procs.append(p)
        print("started worker %d pid=%d log=%s" % (i, p.pid, log_path), flush=True)
        time.sleep(0.5)

    t0 = time.time()
    last = 0
    try:
        while True:
            alive = sum(1 for p in procs if p.poll() is None)
            counts = get_counts(conn)
            completed = counts[1] + counts[2] + counts[3]
            delta = completed - baseline
            elapsed = time.time() - t0
            rate = delta / elapsed if elapsed > 0 else 0
            remaining = total - completed
            eta = remaining / rate if rate > 0 else None
            if time.time() - last >= 15 or alive == 0:
                print(
                    "[%s] done=%d (+%d) ok=%d skip=%d fail=%d pending=%d claimed=%d "
                    "rate=%.2f/s eta=%s workers_alive=%d"
                    % (
                        time.strftime("%H:%M:%S"),
                        completed,
                        delta,
                        counts[1],
                        counts[2],
                        counts[3],
                        counts[0],
                        counts[4],
                        rate,
                        fmt_eta(eta),
                        alive,
                    ),
                    flush=True,
                )
                last = time.time()
            if alive == 0:
                break
            time.sleep(2)
    except KeyboardInterrupt:
        print("interrupted, terminating workers...", flush=True)
        for p in procs:
            if p.poll() is None:
                p.terminate()
    finally:
        for p in procs:
            try:
                p.wait(timeout=30)
            except Exception:
                p.kill()
        for lf in log_files:
            lf.close()

    counts = get_counts(conn)
    completed = counts[1] + counts[2] + counts[3]
    print("FINISHED total=%d done=%d ok=%d skip=%d fail=%d pending=%d claimed=%d elapsed=%s" % (
        total, completed, counts[1], counts[2], counts[3], counts[0], counts[4],
        fmt_eta(time.time() - t0)), flush=True)
    conn.close()


if __name__ == "__main__":
    main()
