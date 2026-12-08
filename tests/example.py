"""The example app every test uses: Wikipedia, as written in examples/app.toml."""

from pathlib import Path

from journey_core.catalog import App, read_catalog

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
APP_TOML = EXAMPLES / "app.toml"


def wikipedia() -> App:
    return read_catalog(APP_TOML)[0]
