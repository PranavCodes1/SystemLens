"""Local configuration loading for SystemLens."""

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
from typing import Any

try:
    import tomllib  # type: ignore[import-not-found]
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]


DEFAULT_ALERT_THRESHOLDS: dict[str, float] = {
    "cpu": 85.0,
    "memory": 90.0,
    "swap": 80.0,
    "disk": 90.0,
}

_THRESHOLD_KEYS: dict[str, str] = {
    "cpu_percent": "cpu",
    "memory_percent": "memory",
    "swap_percent": "swap",
    "disk_percent": "disk",
}


def default_config_path() -> Path:
    """Return the default TOML config path, respecting XDG_CONFIG_HOME."""
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg_config_home:
        base_dir = Path(xdg_config_home).expanduser()
        if base_dir.is_absolute():
            return base_dir / "systemlens" / "config.toml"
    return Path.home() / ".config" / "systemlens" / "config.toml"


@dataclass(frozen=True)
class AlertConfig:
    """Configurable alert thresholds and consecutive-sample requirement."""

    required_samples: int = 3
    thresholds: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_ALERT_THRESHOLDS)
    )


def _validate_percent(key: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"alerts.{key} must be a number between 0 and 100")
    number = float(value)
    if not math.isfinite(number) or not 0 < number <= 100:
        raise ValueError(f"alerts.{key} must be greater than 0 and at most 100")
    return number


def load_alert_config(path: str | Path | None = None) -> AlertConfig:
    """Load alert configuration from TOML, falling back to defaults if absent."""
    explicit = path is not None
    config_path = default_config_path() if path is None else Path(path).expanduser()
    if not config_path.exists():
        if explicit:
            raise FileNotFoundError(f"Config file not found: {config_path}")
        return AlertConfig()

    if tomllib is None:  # pragma: no cover - Python 3.10 without tomli
        raise RuntimeError(
            "Reading TOML config files requires Python 3.11+ (or the 'tomli' package)."
        )

    with config_path.open("rb") as handle:
        data = tomllib.load(handle)

    if not isinstance(data, dict):
        raise ValueError("Config file must contain a TOML table")

    raw_alerts = data.get("alerts", {})
    if not isinstance(raw_alerts, dict):
        raise ValueError("[alerts] must be a TOML table")

    allowed_keys = {"required_samples", *_THRESHOLD_KEYS.keys()}
    unknown_keys = sorted(set(raw_alerts.keys()) - allowed_keys)
    if unknown_keys:
        raise ValueError(f"Unknown [alerts] config key(s): {', '.join(unknown_keys)}")

    required_samples = 3
    if "required_samples" in raw_alerts:
        raw_required = raw_alerts["required_samples"]
        if isinstance(raw_required, bool) or not isinstance(raw_required, int) or raw_required < 1:
            raise ValueError("alerts.required_samples must be an integer of at least 1")
        required_samples = raw_required

    thresholds = dict(DEFAULT_ALERT_THRESHOLDS)
    for config_key, metric_key in _THRESHOLD_KEYS.items():
        if config_key in raw_alerts:
            thresholds[metric_key] = _validate_percent(config_key, raw_alerts[config_key])

    return AlertConfig(required_samples=required_samples, thresholds=thresholds)
