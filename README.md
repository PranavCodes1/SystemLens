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

Print machine-readable JSON (works with `--once`, `history`, and `diagnose`):

```bash
systemlens --once --json
systemlens history --hours 6 --json
systemlens diagnose --json
```

Use a custom local database path (by default `$XDG_DATA_HOME/systemlens/history.sqlite3` or `~/.local/share/systemlens/history.sqlite3`):

```bash
systemlens history --db /path/to/history.sqlite3
```

Run the collector quietly in the background (for example under `systemd --user`):

```bash
systemlens monitor --interval 10
```

A starter unit file is provided at `deploy/systemlens.service`. Copy it to `~/.config/systemd/user/systemlens.service`, adjust `ExecStart` to your `systemlens` path, and run:

```bash
systemctl --user daemon-reload
systemctl --user enable --now systemlens.service
```

Start the local dashboard:

```bash
systemlens dashboard
```

Open `http://127.0.0.1:8765` on this computer. Press `Ctrl+C` in the terminal to stop it. The dashboard reads the same local history database and refreshes live metrics from the local collector.

Use **Mark something that changed** in the dashboard to add a short timeline note, such as when you started a build or connected to a service. Notes are typed by you, stay on this device, can be removed anytime from the dashboard, and expire after seven days.

SystemLens also shows temporary diagnostic warnings after repeated consecutive samples exceed a threshold (defaults: 3 samples, CPU 85%, memory 90%, swap 80%, root disk 90%). To override them, copy `config.toml.example` to `~/.config/systemlens/config.toml` (or pass `--config /path/to/config.toml`). Warnings appear in the live terminal view and dashboard, clear when readings fall below the limit, and are not saved in the history database. The diagnostics view compares recent aggregate metrics with the local baseline and reports the measurements behind each observation; it does not claim that correlation proves a cause. Diagnostic findings are computed when requested and are not saved.

Press `Ctrl+C` to stop the live view.

## Testing

```bash
python -m unittest discover -s tests -v
```

If you install development dependencies (`python -m pip install -e ".[dev]"`), you can also run `pytest`.

## Project layout

```text
src/systemlens/
├── collectors/       One collector per system metric
├── diagnostics/      Alert engine and local trend analyzer
├── storage/          Local SQLite history store
├── templates/        Dashboard HTML
├── static/           Dashboard CSS and JavaScript
├── config.py         Optional TOML alert configuration loader
├── dashboard.py      Loopback-only Flask dashboard
├── cli.py            Terminal display and command-line options
└── __init__.py       Package metadata
deploy/
└── systemlens.service  Optional systemd --user service template
tests/                Unit and API tests
config.toml.example   Example local alert configuration
pyproject.toml        Project and dependency configuration
```

## Privacy and data handling

SystemLens collects metrics locally and displays them in the terminal. The monitor stores aggregate CPU, memory, swap, disk capacity and I/O, and network throughput samples in a SQLite database at `~/.local/share/systemlens/history.sqlite3`. The dashboard can also store short, user-authored timeline notes in the same database. The database and containing directory are restricted to the current user. Samples and notes older than seven days are pruned. Process names and process identifiers are displayed live but are not saved in history, and command arguments are not collected for timeline notes.

The application does not send monitoring data to external services, inspect network packet contents, or upload readings to GitHub. The dashboard is served only on `127.0.0.1`, so other computers on the network cannot connect to it. It uses bundled HTML, CSS, and JavaScript with no remote assets or APIs. The history database is outside the Git repository, so it is not included when project source is committed or pushed. Installing dependencies contacts the Python package index, but monitoring data is not sent there.
