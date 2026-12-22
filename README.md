# Job Application Tracker

A command-line tool to track job applications. It uses only the Python standard library and stores data in a local SQLite file.

## Features

- Add, list and update applications
- Follow-up reminders
- Marks applications as `ghosted` after 30 days without an update
- Updates statuses from saved `.eml` emails using keyword rules
- Status counts, interview rate and a timeline for each application
- CSV import and export

## Quick start

Requires Python 3.8 or newer. There is nothing to install.

```bash
python jobtracker.py import sample_jobs.csv
python jobtracker.py list
```

## Commands

| Command | What it does |
|---|---|
| `add "Company" "Role" [--url URL] [--date YYYY-MM-DD]` | Add an application |
| `list [--status STATUS]` | Show applications |
| `update ID STATUS [--note TEXT]` | Change a status |
| `due` | Show follow-ups due today or overdue |
| `history ID` | Show the timeline of one application |
| `stats` | Show counts and interview rate |
| `scan FOLDER` | Update statuses from `.eml` files |
| `import FILE` / `export FILE` | Read or write CSV |

Statuses: `applied`, `interview`, `offer`, `rejected`, `ghosted`, `withdrawn`.

## Email scan

Save emails as `.eml` files in a folder, then run `python jobtracker.py scan emails`. An email updates an application only if it matches a keyword rule and exactly one tracked application. Others are listed for you to check manually. Keyword matching can be wrong, so review the results.

## Privacy

Your data stays in `jobs.db` on your machine. `.gitignore` keeps it, and your emails, out of Git.
