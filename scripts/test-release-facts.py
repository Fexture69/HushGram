#!/usr/bin/env python3
"""Exercise update-release-facts.py against a stand-in checkout.

The release workflow runs it after publishing, so a release has to leave the README and the bug
report form naming itself without touching anything else in them.
"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SPEC = importlib.util.spec_from_file_location(
    "update_release_facts", Path(__file__).resolve().parent / "update-release-facts.py"
)
FACTS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FACTS)

README = """# HushGram

[![Version](https://img.shields.io/badge/version-0.0.22.169-blue.svg)](x)

The latest release is [v0.0.22.169](https://github.com/Fexture69/HushGram/releases/tag/v0.0.22.169-build169), with 211 patches.

There are 211 patches, and simple mode includes 100 of them.
"""

BUG_FORM = """body:
  - type: input
    attributes:
      placeholder: HushGram 0.0.22.169 on Instagram 457.0.0.55.73
  - type: input
    attributes:
      placeholder: Morphe Manager 2.8.0
  - type: input
    attributes:
      placeholder: HushGram 0.0.22.169 only, or HushGram 0.0.22.169 with another
"""


def build(root: Path) -> tuple[Path, Path]:
    readme = root / "README.md"
    readme.write_text(README, encoding="utf-8", newline="\n")
    form = root / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml"
    form.parent.mkdir(parents=True)
    form.write_text(BUG_FORM, encoding="utf-8", newline="\n")
    (root / "patches-list.json").write_text(
        json.dumps({"patches": [{"name": f"p{n}"} for n in range(207)]}), encoding="utf-8"
    )
    return readme, form


def run(root: Path) -> int:
    return run_capture(root)[0]


def run_capture(root: Path) -> tuple[int, str]:
    argv = sys.argv
    sys.argv = [
        "update-release-facts.py",
        "--repo",
        "Fexture69/HushGram",
        "--tag",
        "v0.0.22.170-build170",
        "--version",
        "0.0.22.170",
        "--root",
        str(root),
    ]
    stream = io.StringIO()
    try:
        with contextlib.redirect_stdout(stream):
            code = FACTS.main()
    finally:
        sys.argv = argv
    return code, stream.getvalue()


def test_release_names_itself() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        readme, form = build(root)

        assert run(root) == 0

        text = readme.read_text(encoding="utf-8")
        assert (
            "The latest release is [v0.0.22.170]"
            "(https://github.com/Fexture69/HushGram/releases/tag/v0.0.22.170-build170), with 207 patches."
        ) in text, text
        # The other version on that line is the badge and the patch totals elsewhere, which the
        # release gate reads from the catalog rather than from what a release rewrites.
        assert "badge/version-0.0.22.169" in text, text
        assert "There are 211 patches" in text, text

        placeholders = form.read_text(encoding="utf-8")
        assert "placeholder: HushGram 0.0.22.170 on Instagram 457.0.0.55.73" in placeholders, placeholders
        assert "placeholder: Morphe Manager 2.8.0" in placeholders, placeholders
        assert (
            "placeholder: HushGram 0.0.22.170 only, or HushGram 0.0.22.170 with another" in placeholders
        ), placeholders

        before = (readme.read_bytes(), form.read_bytes())
        assert run(root) == 0
        assert (readme.read_bytes(), form.read_bytes()) == before, "a second run rewrote a file"


def test_unchanged_release_reports_no_edit() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        readme, form = build(root)
        assert run(root) == 0
        before = readme.read_bytes(), form.read_bytes()

        code, output = run_capture(root)
        assert code == 0
        assert "Updated" not in output, output
        assert "name v0.0.22.170 and 207 patches" in output, output
        assert (readme.read_bytes(), form.read_bytes()) == before


def test_only_the_count_moves() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        readme, form = build(root)
        assert run(root) == 0

        (root / "patches-list.json").write_text(
            json.dumps({"patches": [{"name": f"p{n}"} for n in range(210)]}), encoding="utf-8"
        )
        assert run(root) == 0
        text = readme.read_text(encoding="utf-8")
        assert "releases/tag/v0.0.22.170-build170), with 210 patches." in text, text
        assert "There are 211 patches" in text, text


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print(f"{name} passed")
    print("all passed")
