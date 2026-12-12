# SystemLens

SystemLens is a local-first system observability and diagnostics tool, starting with Linux. Its terminal view covers CPU, memory, disk, network, and process activity.

## Getting started

Create and activate the virtual environment, then install SystemLens and its dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Show and save one snapshot:

```bash
systemlens --once
```

Start the live view (updates every two seconds by default):

```bash
systemlens
```

Show an aggregate summary for the last 24 hours:

```bash
systemlens history
```

Choose a different history window or refresh interval:

```bash
systemlens history --hours 6
systemlens --interval 1
```

Compare the latest five minutes with the preceding 25 minutes of local history:

```bash
systemlens diagnose
```

Start the local dashboard:

```bash
systemlens dashboard
```

Open `http://127.0.0.1:8765` on this computer. Press `Ctrl+C` in the terminal to stop it. The dashboard reads the same local history database and refreshes live metrics from the local collector.

Use **Mark something that changed** in the dashboard to add a short timeline note, such as when you started a build or connected to a service. Notes are typed by you, stay on this device, and expire after seven days.

SystemLens also shows temporary diagnostic warnings after three consecutive samples exceed a default threshold: CPU 85%, memory 90%, swap 80%, or root disk 90%. Warnings appear in the live terminal view and dashboard, clear when readings fall below the limit, and are not saved in the history database. The diagnostics view compares recent aggregate metrics with the local baseline and reports the measurements behind each observation; it does not claim that correlation proves a cause. Diagnostic findings are computed when requested and are not saved.

Press `Ctrl+C` to stop the live view.

## Project layout

```text
src/systemlens/
├── collectors/       One collector per system metric
├── storage/          Local SQLite history store
├── templates/        Dashboard HTML
├── static/           Dashboard CSS and JavaScript
├── dashboard.py      Loopback-only Flask dashboard
├── cli.py            Terminal display and command-line options
└── __init__.py       Package metadata
pyproject.toml        Project and dependency configuration
```

## Privacy and data handling

SystemLens collects metrics locally and displays them in the terminal. The monitor stores aggregate CPU, memory, swap, disk capacity and I/O, and network throughput samples in a SQLite database at `~/.local/share/systemlens/history.sqlite3`. The dashboard can also store short, user-authored timeline notes in the same database. The database and containing directory are restricted to the current user. Samples and notes older than seven days are pruned. Process names and process identifiers are displayed live but are not saved in history, and command arguments are not collected for timeline notes.

The application does not send monitoring data to external services, inspect network packet contents, or upload readings to GitHub. The dashboard is served only on `127.0.0.1`, so other computers on the network cannot connect to it. It uses bundled HTML, CSS, and JavaScript with no remote assets or APIs. The history database is outside the Git repository, so it is not included when project source is committed or pushed. Installing dependencies contacts the Python package index, but monitoring data is not sent there.
