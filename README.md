# SystemLens

SystemLens is a local-first system observability and diagnostics tool, starting with Linux. Its first milestone is a terminal view of live CPU, memory, disk, network, and process activity.

## Getting started

Create and activate the virtual environment, then install SystemLens and its dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Show one snapshot:

```bash
systemlens --once
```

Start the live view (updates every two seconds by default):

```bash
systemlens
```

Set a different refresh interval in seconds:

```bash
systemlens --interval 1
```

Press `Ctrl+C` to stop the live view.

## Project layout

```text
src/systemlens/
├── collectors/       One collector per system metric
├── cli.py            Terminal display and command-line options
└── __init__.py       Package metadata
pyproject.toml        Project and dependency configuration
```

System metrics are collected locally on the machine where SystemLens runs.

## Privacy and data handling

SystemLens reads metrics from the local operating system and displays them in the terminal. The current application does not send metrics over the network, inspect network packet contents, or save readings to a database or log file. Network throughput is calculated from byte counters reported by the operating system.

The public GitHub repository contains project source code, not live device readings. Local `data/` and `logs/` folders and common database and log files are ignored by Git as a safeguard. Do not commit or push any file that contains device readings. Installing dependencies contacts the Python package index, but the SystemLens monitor does not send monitoring data there.
