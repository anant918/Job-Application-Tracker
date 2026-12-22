"""Automated job application tracker (standard library only).

  python jobtracker.py add "Acme" "Backend Developer" --url https://acme.example/jobs/1
  python jobtracker.py list [--status applied]
  python jobtracker.py update 1 interview --note "Call on Friday"
  python jobtracker.py due            # follow-ups due today
  python jobtracker.py scan ./emails  # update statuses from saved .eml files
  python jobtracker.py stats | history 1 | import jobs.csv | export out.csv
"""

import argparse, csv, email, re, sqlite3
from contextlib import closing
from datetime import date, timedelta
from email import policy
from pathlib import Path

DB = Path(__file__).with_name("jobs.db")
STATUSES = ["applied", "interview", "offer", "rejected", "ghosted", "withdrawn"]
FOLLOW_UP = {"applied": 7, "interview": 5, "offer": 2}  # days until next follow-up
GHOST_DAYS = 30
# Checked in this order: rejections often also mention "interview"
RULES = [
    ("rejected", r"unfortunately|not (be )?moving forward|other candidates|not been selected"),
    ("offer", r"pleased to offer|offer letter|extend (you )?an offer"),
    ("interview", r"(schedule|invite you to|arrange) (an? )?(\w+ )?(interview|call)"),
]

def connect():
    db = sqlite3.connect(DB)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, company TEXT NOT NULL, role TEXT NOT NULL,
      url TEXT, status TEXT NOT NULL, applied TEXT NOT NULL, updated TEXT NOT NULL, follow_up TEXT,
      UNIQUE(company, role, applied));
    CREATE TABLE IF NOT EXISTS events(job_id INTEGER, day TEXT, status TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS seen(message_id TEXT PRIMARY KEY);
    """)
    return db

def next_date(status):
    return str(date.today() + timedelta(FOLLOW_UP[status])) if status in FOLLOW_UP else None

def add(db, company, role, url="", applied=None, status="applied"):
    applied = str(date.fromisoformat(applied) if applied else date.today())
    if status not in STATUSES or not company.strip() or not role.strip():
        raise ValueError("company, role and a valid status are required")
    follow = str(date.fromisoformat(applied) + timedelta(FOLLOW_UP[status])) if status in FOLLOW_UP else None
    cur = db.execute("INSERT OR IGNORE INTO jobs VALUES(NULL,?,?,?,?,?,?,?)",
                     (company.strip(), role.strip(), url, status, applied, applied, follow))
    if cur.rowcount:
        db.execute("INSERT INTO events VALUES(?,?,?,?)", (cur.lastrowid, applied, status, "added"))
    return cur.rowcount

def update(db, job_id, status, note=""):
    today = str(date.today())
    cur = db.execute("UPDATE jobs SET status=?, updated=?, follow_up=? WHERE id=?",
                     (status, today, next_date(status), job_id))
    if not cur.rowcount:
        raise SystemExit("No application with that ID.")
    db.execute("INSERT INTO events VALUES(?,?,?,?)", (job_id, today, status, note))

def auto_ghost(db):
    cutoff = str(date.today() - timedelta(GHOST_DAYS))
    for (job_id,) in db.execute("SELECT id FROM jobs WHERE status='applied' AND updated<?", (cutoff,)).fetchall():
        update(db, job_id, "ghosted", f"no reply for {GHOST_DAYS} days")

def scan(db, folder):
    if not Path(folder).is_dir():
        raise SystemExit("Folder not found.")
    changed = 0
    for path in sorted(Path(folder).glob("*.eml")):
        msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
        key = str(msg["Message-ID"] or path.name)
        if db.execute("SELECT 1 FROM seen WHERE message_id=?", (key,)).fetchone():
            continue
        body = msg.get_body(("plain", "html"))
        head = f"{msg['From']} {msg['Subject']}"
        text = " ".join(f"{head} {body.get_content() if body else ''}".split())
        status = next((s for s, pattern in RULES if re.search(pattern, text, re.I)), None)
        rows = db.execute("SELECT id, company, role FROM jobs WHERE status IN ('applied','interview','ghosted')").fetchall()
        matches = [r for r in rows if re.search(rf"(?<!\w){re.escape(r[1])}(?!\w)", text, re.I)]
        if len(matches) > 1:  # several roles at one company: need the role title too
            matches = [r for r in matches if r[2].lower() in text.lower()]
        if status and len(matches) == 1:
            update(db, matches[0][0], status, f"email: {msg['Subject']}")
            db.execute("INSERT INTO seen VALUES(?)", (key,))
            changed += 1
            print(f"#{matches[0][0]} {matches[0][1]} -> {status}")
        else:
            print(f"Check manually: {path.name}")
    print(f"{changed} application(s) updated.")

def table(rows):
    if not rows:
        return print("Nothing to show.")
    print(f"{'ID':<4}{'Company':<20}{'Role':<28}{'Status':<11}{'Applied':<12}Follow up")
    for i, company, role, status, applied, follow in rows:
        print(f"{i:<4}{company[:19]:<20}{role[:27]:<28}{status:<11}{applied:<12}{follow or '-'}")

def main():
    ap = argparse.ArgumentParser(description="Job application tracker")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("company"); p.add_argument("role")
    p.add_argument("--url", default=""); p.add_argument("--date")
    sub.add_parser("list").add_argument("--status", choices=STATUSES)
    p = sub.add_parser("update")
    p.add_argument("id", type=int); p.add_argument("status", choices=STATUSES)
    p.add_argument("--note", default="")
    sub.add_parser("due"); sub.add_parser("stats")
    sub.add_parser("history").add_argument("id", type=int)
    sub.add_parser("scan").add_argument("folder")
    sub.add_parser("import").add_argument("file")
    sub.add_parser("export").add_argument("file")
    a = ap.parse_args()
    cols = "SELECT id, company, role, status, applied, follow_up FROM jobs"

    with closing(connect()) as db, db:  # commits on success, rolls back on error
        auto_ghost(db)
        if a.cmd == "add":
            try:
                print("Added." if add(db, a.company, a.role, a.url, a.date) else "Already tracked.")
            except ValueError as e:
                raise SystemExit(f"Error: {e}")
        elif a.cmd == "list":
            table(db.execute(cols + " WHERE ? IS NULL OR status=? ORDER BY applied DESC", (a.status, a.status)).fetchall())
        elif a.cmd == "due":
            table(db.execute(cols + " WHERE follow_up<=? ORDER BY follow_up", (str(date.today()),)).fetchall())
        elif a.cmd == "update":
            update(db, a.id, a.status, a.note); print("Updated.")
        elif a.cmd == "history":
            for row in db.execute("SELECT day, status, note FROM events WHERE job_id=? ORDER BY rowid", (a.id,)):
                print(*row, sep="  ")
        elif a.cmd == "scan":
            scan(db, a.folder)
        elif a.cmd == "stats":
            total = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            for status, n in db.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status"):
                print(f"{status:<11}{n:>4}  {'#' * round(30 * n / total)}")
            got = db.execute("SELECT COUNT(DISTINCT job_id) FROM events WHERE status IN ('interview','offer')").fetchone()[0]
            print(f"Total: {total}   Interview rate: {got / total if total else 0:.0%}")
        elif a.cmd == "import":  # CSV headers: company,role,url,applied,status
            with open(a.file, newline="", encoding="utf-8-sig") as f:
                added = 0
                for line, r in enumerate(csv.DictReader(f), 2):
                    try:
                        added += add(db, r.get("company") or "", r.get("role") or "", r.get("url") or "",
                                     r.get("applied") or None, r.get("status") or "applied")
                    except ValueError as e:
                        print(f"Skipped line {line}: {e}")
            print(f"Imported {added} application(s).")
        elif a.cmd == "export":
            cur = db.execute("SELECT company, role, url, applied, status, follow_up FROM jobs")
            with open(a.file, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow([d[0] for d in cur.description])
                w.writerows(cur)
            print("Exported.")

if __name__ == "__main__":
    main()
