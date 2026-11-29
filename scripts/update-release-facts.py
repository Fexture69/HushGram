#!/usr/bin/env python3
"""Carry the release version and patch count into the files that name them.

README.md says which release is the latest and how many patches it carries, and the bug report
form's placeholders show the version to copy. Both are checked by validate-release-facts.ps1, so a
published release has to leave them naming itself.
"""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def patch_count(path: Path) -> int:
    return len(json.loads(read(path))["patches"])


def update_readme(text: str, version: str, tag: str, repo: str, count: int) -> str:
    text = re.sub(
        r"The latest release is \[v[^\]]+\]\([^)]*\)",
        f"The latest release is [v{version}](https://github.com/{repo}/releases/tag/{tag})",
        text,
        count=1,
    )
    return re.sub(r"(, with )\d+( patches\.)", rf"\g<1>{count}\g<2>", text, count=1)


def update_bug_form(text: str, version: str) -> str:
    # The version line a reporter copies, and the source line that names the bundle version.
    text = re.sub(r"(?m)^(\s*placeholder: HushGram )\S+( on Instagram )", rf"\g<1>{version}\g<2>", text)
    return re.sub(r"(?m)^(\s*placeholder: HushGram )\S+( only, or HushGram )\S+( with another)", rf"\g<1>{version}\g<2>{version}\g<3>", text)


def rewrite(path: Path, replacement: str, name: str) -> bool:
    current = read(path)
    if current == replacement:
        return False
    path.write_text(replacement, encoding="utf-8", newline="\n")
    print(f"Updated {name} for this release")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Name the published release in the README and the bug form.")
    parser.add_argument("--repo", required=True, help="GitHub repository owner/name")
    parser.add_argument("--tag", required=True, help="Release tag name, e.g. v0.0.22.170-build170")
    parser.add_argument("--version", required=True, help="Published version, e.g. 0.0.22.170")
    parser.add_argument("--root", default=str(ROOT), help="Checkout to update")
    parser.add_argument("--patch-list", default="patches-list.json", help="Catalog to count patches from")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    count = patch_count(root / args.patch_list)
    readme = root / "README.md"
    bug_form = root / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml"

    rewrite(readme, update_readme(read(readme), args.version, args.tag, args.repo, count), readme.name)
    rewrite(bug_form, update_bug_form(read(bug_form), args.version), bug_form.name)
    print(f"{readme.name} and {bug_form.name} name v{args.version} and {count} patches")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
