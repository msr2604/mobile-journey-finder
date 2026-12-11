"""The project's own files agree with each other: one version everywhere, and every link
in the docs to a file of this repository points at a file that exists."""

import re
from pathlib import Path

import journey_finder

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/msr2604/mobile-journey-finder"


def test_the_version_is_the_same_everywhere() -> None:
    version = journey_finder.__version__
    citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f"\nversion: {version}\n" in citation
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    top = re.search(r"^## (\S+) \((\d{4}-\d\d-\d\d|unreleased)\)", changelog, re.M)
    assert top is not None
    assert top.group(1) == version
    # until the top version is released, the citation keeps the last release's date
    released = re.search(r"^## \S+ \((\d{4}-\d\d-\d\d)\)", changelog, re.M)
    assert released is not None
    assert f"\ndate-released: {released.group(1)}\n" in citation


def test_links_into_the_repository_point_at_files_that_exist() -> None:
    docs = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
            *sorted((ROOT / "docs").glob("*.md")), ROOT / "src" / "journey_finder" / "README.md"]
    pattern = re.compile(re.escape(REPO) + r"/(?:blob|tree)/main/([^)\s#]+)"
                         r"|raw\.githubusercontent\.com/msr2604/mobile-journey-finder/main/"
                         r"([^)\s]+)")
    missing = []
    for doc in docs:
        for match in pattern.finditer(doc.read_text(encoding="utf-8")):
            target = match.group(1) or match.group(2)
            if not (ROOT / target).exists():
                missing.append(f"{doc.name}: {target}")
    assert not missing, missing


def test_the_package_readme_names_only_files_that_exist() -> None:
    package = ROOT / "src" / "journey_finder"
    text = (package / "README.md").read_text(encoding="utf-8")
    for name in re.findall(r"`([\w/]+\.py)`", text):
        assert (package / name).exists(), name


def test_the_readme_example_app_is_the_example_file() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert 'android_package = "org.wikipedia"' in readme
    assert 'android_package = "org.wikipedia"' in (ROOT / "examples" / "app.toml").read_text(
        encoding="utf-8")
