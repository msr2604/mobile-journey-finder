"""The package's parts and the one-way rules between them.

Layers, lowest first. A part may use the parts listed for it and nothing else:

- base: `estimate`, `lenses`, `prompts` (they use no other part)
- checking quotes: `sources` (prompts, for the hosts never read)
- the research loop: `researcher` (estimate, lenses, prompts, sources)
- one call for the whole job: `finder` (researcher, sources)
- edges: `cli` (the command), the package's `__init__` and `__main__`

And from outside, only `journey_core`'s shared types: the journey list, the app catalog,
the model interface, the stop rule and the folder layout. The finder never touches a phone
and never reads the app's source.
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "journey_finder"
PACKAGE = "journey_finder"
CORE = "journey_core"

ALLOWED: dict[str, set[str]] = {
    "estimate": set(),
    "lenses": set(),
    "prompts": set(),
    "sources": {"__init__", "prompts"},
    "researcher": {"estimate", "lenses", "prompts", "sources"},
    "finder": {"researcher", "sources"},
    "cli": {"__init__", "finder", "researcher", "sources"},
    "__init__": {"finder", "researcher"},
    "__main__": {"cli"},
}

# the parts of journey_core the finder may use: no phone (platform, screen, record,
# imaging) and no test stand-ins in shipped code
CORE_ALLOWED = {"book", "catalog", "errors", "llm", "stopping", "workspace"}

# words that name a phone, an explorer or the app's source code
NEVER = ("adb", "device", "emulator", "simulator", "explore", "screen", "source_map",
         "checkout", "screen_graph", "mobile_screen_graph", "appium", "uiautomator")
STARTS_PROGRAMS = ("subprocess", "pty", "multiprocessing", "asyncio")


def _files() -> list[Path]:
    return sorted(ROOT.rglob("*.py"))


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imported(path: Path) -> list[str]:
    """Every module `path` imports, by its full dotted name (`from a import b` gives a.b
    as well, since b may be a module)."""
    names: list[str] = []
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names += [f"{node.module}.{a.name}" for a in node.names]
    return names


def _uses(path: Path) -> set[str]:
    used: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.ImportFrom) and node.module:
            bits = node.module.split(".")
            if bits[0] != PACKAGE:
                continue
            if len(bits) > 1:
                used.add(bits[1])
            else:  # `from journey_finder import x`: a part, or a name from __init__
                for alias in node.names:
                    used.add(alias.name if (ROOT / f"{alias.name}.py").exists() else "__init__")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bits = alias.name.split(".")
                if bits[0] == PACKAGE:
                    used.add(bits[1] if len(bits) > 1 else "__init__")
    return used


def test_every_part_has_a_rule() -> None:
    parts = {p.stem for p in _files()}
    assert parts == set(ALLOWED), sorted(parts ^ set(ALLOWED))


def test_parts_use_only_what_their_layer_allows() -> None:
    wrong = []
    for path in _files():
        extra = _uses(path) - ALLOWED[path.stem] - {path.stem}
        if extra:
            wrong.append(f"{path.name} uses {sorted(extra)}")
    assert not wrong, "\n".join(wrong)


def test_from_journey_core_only_the_shared_types_are_used() -> None:
    wrong = []
    for path in _files():
        for name in _imported(path):
            bits = name.split(".")
            if bits[0] == CORE and len(bits) > 1 and bits[1] not in CORE_ALLOWED:
                wrong.append(f"{path.name} uses {name}")
    assert not wrong, "\n".join(wrong)


def test_the_finder_never_touches_a_phone_or_the_apps_source() -> None:
    wrong = []
    for path in _files():
        for name in _imported(path):
            lowered = name.lower()
            if any(word in lowered for word in NEVER) or lowered.split(".")[0] == "journey":
                wrong.append(f"{path.name} imports {name}")
    assert not wrong, "\n".join(wrong)


def test_the_finder_starts_no_other_program() -> None:
    """The model may run `claude`, inside journey_core; the finder itself starts nothing.
    One exception: finder.py's ModelCalls, the runner it hands core, starts what core asks
    for (the `claude` calls) in a process group of their own, so a Ctrl-C does not end
    them. It names no program itself."""
    wrong = []
    for path in _files():
        for name in _imported(path):
            if name == "subprocess" and path.name == "finder.py":
                continue
            if name.split(".")[0] in STARTS_PROGRAMS:
                wrong.append(f"{path.name} imports {name}")
        for node in ast.walk(_tree(path)):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id == "os"
                    and node.attr in ("system", "popen", "execv", "execvp", "spawnv")):
                wrong.append(f"{path.name} calls os.{node.attr}")
    assert not wrong, "\n".join(wrong)


def test_the_package_needs_nothing_outside_the_standard_library_and_journey_core() -> None:
    outside = set()
    for path in _files():
        for name in _imported(path):
            top = name.split(".")[0]
            if top not in (PACKAGE, CORE) and top not in sys.stdlib_module_names:
                outside.add(top)
    assert not outside, sorted(outside)


def test_the_readme_says_what_it_takes_gives_and_depends_on() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for row in ("**Takes in**", "**Gives back**", "**Depends on**"):
        assert row in text, f"README.md lacks {row}"
