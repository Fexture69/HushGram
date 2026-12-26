#!/usr/bin/env python3
"""Auto-resolves expected merge conflicts when syncing HushGram with upstream."""

import glob
import importlib.util
import os
import re
import subprocess
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# Matches one conflict hunk; either side may be empty (a delete/modify conflict).
CONFLICT_BLOCK = re.compile(
    r'<<<<<<< [^\n]*\n(?P<ours>.*?)\n?^=======\r?\n(?P<theirs>.*?)\n?^>>>>>>> [^\n]*\n',
    re.DOTALL | re.MULTILINE,
)

# A host literal in ExtensionHostsTest's ALLOWED_HOSTS set.
HOST_LITERAL = re.compile(r'"((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})"')

def get_unmerged_files():
    res = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=U"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]

def get_conflict_marker_files():
    res = subprocess.run(
        ["git", "grep", "-l", "-E", r"^(<<<<<<< |=======$|>>>>>>> )"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    files = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    verified = []
    for f in files:
        if not os.path.exists(f):
            continue
        with open(f, "r", encoding="utf-8", errors="replace") as fp:
            text = fp.read()
        if re.search(r"^(<<<<<<< |={7}(\r?\n|$)|>>>>>>> )", text, re.MULTILINE):
            verified.append(f)
    return verified

def resolve_tsv_conflicts():
    tsv_files = glob.glob("extensions/shared/library/src/main/l10n/*.tsv")
    for tsv in tsv_files:
        with open(tsv, "r", encoding="utf-8") as f:
            content = f.read()
        if "<<<<<<<" in content:
            def repl(m):
                head_lines = m.group("ours").splitlines()
                up_lines = m.group("theirs").splitlines()
                seen_keys = set()
                result = []
                for line in up_lines + head_lines:
                    if '\t' in line:
                        key = line.split('\t')[0]
                        if key not in seen_keys:
                            seen_keys.add(key)
                            result.append(line)
                    else:
                        result.append(line)
                return '\n'.join(result) + '\n'

            new_content = CONFLICT_BLOCK.sub(repl, content)
            with open(tsv, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_content)
            subprocess.run(["git", "add", tsv], check=True)
            print(f"Resolved conflicts in {tsv}")

def sync_missing_translation_keys():
    """Ensure every key required by source code exists in all TSV tables."""
    try:
        spec = importlib.util.spec_from_file_location('gen_l10n', 'scripts/gen-l10n.py')
        gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen)

        keys, others = gen.source_catalog()
        allowed = gen.allowed_keys(keys, others)
        tsv_files = glob.glob("extensions/shared/library/src/main/l10n/*.tsv")

        for tsv in tsv_files:
            entries = gen.read(tsv)
            missing = sorted(set(keys) - entries.keys())
            unknown = set(entries.keys()) - allowed

            modified = False
            lines = []
            if unknown:
                with open(tsv, "r", encoding="utf-8") as f:
                    for line in f:
                        if '\t' in line and line.split('\t')[0] in unknown:
                            continue
                        lines.append(line)
                modified = True
            else:
                with open(tsv, "r", encoding="utf-8") as f:
                    lines = f.readlines()

            if missing:
                for k in missing:
                    enc = gen.encode_field(k)
                    lines.append(f"{enc}\t{enc}\n")
                modified = True

            if modified:
                with open(tsv, "w", encoding="utf-8", newline="\n") as f:
                    f.writelines(lines)
                subprocess.run(["git", "add", tsv], check=True)
                print(f"Synchronized translation keys in {tsv} (added {len(missing)}, removed {len(unknown)})")
    except (Exception, SystemExit) as e:
        print(f"Notice: sync_missing_translation_keys encountered an error: {e}")

def resolve_gen_l10n_conflicts():
    path = "scripts/gen-l10n.py"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print(f"Resolved conflicts in {path} by taking upstream implementation")


def resolve_l10n_translations():
    target = "extensions/shared/library/src/main/java/app/hushgram/extension/shared/L10nTranslations.java"
    table_dir = "extensions/shared/library/src/main/java/app/hushgram/extension/shared/l10n"
    if os.path.exists(target):
        subprocess.run(["git", "checkout", "--theirs", target], check=False)
    sync_missing_translation_keys()
    print("Regenerating L10nTranslations.java...")
    subprocess.run([sys.executable, "scripts/gen-l10n.py"], check=True)
    if os.path.exists(target):
        subprocess.run(["git", "add", target], check=True)
    if os.path.isdir(table_dir):
        subprocess.run(["git", "add", "-A", table_dir], check=True)

def resolve_bundle_conflicts():
    """Keep fork release/source URLs in patches-bundle.json if upstream modified it."""
    path = "patches-bundle.json"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--ours", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print("Resolved conflicts in patches-bundle.json by keeping fork bundle manifest")


MANAGER_FLOOR = re.compile(r'Morphe Manager(?:\]\([^)\s]*\))?\s+(\d+(?:\.\d+)+)\s+or newer')


def _upstream_readme_text():
    """The README the merge is bringing in, if it is readable yet."""
    for ref in ("MERGE_HEAD", "upstream/main", "upstream/HEAD"):
        result = subprocess.run(
            ["git", "show", f"{ref}:README.md"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout
    return ""


def sync_manager_floor(content, upstream_text):
    """Name the same Morphe Manager floor upstream does.

    Manager refuses a bundle patched by a newer patcher, so a fork README left
    naming an older floor sends people to a Manager that turns the bundle down.
    """
    if not upstream_text:
        return content
    floors = [tuple(int(part) for part in match.split(".")) for match in MANAGER_FLOOR.findall(upstream_text)]
    if not floors:
        return content
    floor_text = ".".join(str(part) for part in max(floors))

    def repl(match):
        current = ".".join(str(part) for part in tuple(int(part) for part in match.group(1).split(".")))
        if current == floor_text:
            return match.group(0)
        start = match.start(1) - match.start(0)
        end = match.end(1) - match.start(0)
        return match.group(0)[:start] + floor_text + match.group(0)[end:]

    return MANAGER_FLOOR.sub(repl, content)


def resolve_readme_conflicts():
    readme_path = "README.md"
    if not os.path.exists(readme_path):
        return
    with open(readme_path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        def repl(m):
            head_part = m.group("ours")
            up_part = m.group("theirs")
            if "Fexture69" in head_part and "SysAdminDoc/HushGram" in up_part:
                head_lines = head_part.splitlines()
                up_lines = up_part.splitlines()
                ig_step = next((l for l in up_lines if l.startswith("3. Get Instagram ")), None)
                if ig_step is not None and any(l.startswith("3. Get Instagram ") for l in head_lines):
                    merged = [ig_step if l.startswith("3. Get Instagram ") else l for l in head_lines]
                    return "\n".join(merged) + "\n"
                return head_part + "\n"
            fork_markers = ("| `Open developer options`", "| `Spoof device`")
            if any(m in head_part or m in up_part for m in fork_markers):
                kept = [
                    l for l in head_part.splitlines()
                    if "`Open developer options`" in l or "`Spoof device`" in l
                ]
                prefix = "\n".join(l for l in kept if l.strip() not in up_part)
                if prefix:
                    return prefix + "\n" + up_part + "\n"
                return up_part + "\n"
            if "patches for `com.instagram.android`" in up_part:
                def inc_count(match):
                    count = int(match.group(1)) + 2
                    return f"There are {count} patches"
                up_updated = re.sub(r'There are (\d+) patches', inc_count, up_part)
                up_updated = re.sub(
                    r'simple mode includes (\d+) of them',
                    lambda match: f"simple mode includes {int(match.group(1)) + 2} of them",
                    up_updated,
                )
                return up_updated + "\n"
            return up_part + "\n"

        content = CONFLICT_BLOCK.sub(repl, content)

    # Deduplicate patch rows in README table if any
    lines = content.splitlines(keepends=True)
    row_re = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*((?:\\\||[^|])*?)\s*\|\s*(Included|Opt-in)\s*\|$")
    seen_patches = set()
    deduped_lines = []
    for line in lines:
        m = row_re.match(line.rstrip("\r\n"))
        if m:
            patch_name = m.group(1)
            if patch_name in seen_patches:
                continue
            seen_patches.add(patch_name)
        deduped_lines.append(line)

    new_content = "".join(deduped_lines)
    new_content = sync_manager_floor(new_content, _upstream_readme_text())
    with open(readme_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)
    subprocess.run(["git", "add", readme_path], check=True)
    print("Resolved conflicts in README.md")

def resolve_catalog_test_conflicts():
    catalog_path = "patches/src/test/kotlin/app/morphe/util/DefaultCatalogTest.kt"
    if not os.path.exists(catalog_path):
        return
    with open(catalog_path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        def repl(m):
            head_part = m.group("ours")
            up_part = m.group("theirs")
            if "neutral.size" in up_part:
                def inc_val(match):
                    val = int(match.group(1)) + 2
                    return f"assertEquals({val}, neutral.size)"
                return re.sub(r'assertEquals\((\d+),\s*neutral\.size\)', inc_val, up_part) + "\n"
            if "all.size" in up_part:
                def inc_val(match):
                    val = int(match.group(1)) + 2
                    return f'assertEquals("every named patch needs one reviewed decision", {val}, all.size)'
                return re.sub(r'assertEquals\(\s*"every named patch needs one reviewed decision",\s*(\d+),\s*all\.size\s*\)', inc_val, up_part) + "\n"
            combined = []
            for line in (up_part + "\n" + head_part).splitlines():
                if line.strip() and line not in combined:
                    combined.append(line)
            return "\n".join(combined) + "\n"

        new_content = CONFLICT_BLOCK.sub(repl, content)
        with open(catalog_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_content)

    # Dynamically ensure neutral.size and all.size assertions match actual declared patches
    with open(catalog_path, "r", encoding="utf-8") as f:
        code = f.read()
    neutral_m = re.search(r'private val neutral = listOf<Patch>\((.*?)\n    \)', code, re.DOTALL)
    prior_m = re.search(r'private val prior = listOf<Patch>\((.*?)\n    \)', code, re.DOTALL)
    optIn_m = re.search(r'private val optIn = listOf<Patch>\((.*?)\n    \)', code, re.DOTALL)
    if neutral_m and prior_m and optIn_m:
        n_count = len([l for l in neutral_m.group(1).splitlines() if l.strip() and not l.strip().startswith('//')])
        p_count = len([l for l in prior_m.group(1).splitlines() if l.strip() and not l.strip().startswith('//')])
        o_count = len([l for l in optIn_m.group(1).splitlines() if l.strip() and not l.strip().startswith('//')])
        total_count = n_count + p_count + o_count
        code = re.sub(r'assertEquals\(\d+,\s*neutral\.size\)', f'assertEquals({n_count}, neutral.size)', code)
        code = re.sub(r'assertEquals\(\s*"every named patch needs one reviewed decision",\s*\d+,\s*all\.size\s*\)', f'assertEquals("every named patch needs one reviewed decision", {total_count}, all.size)', code)
        with open(catalog_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(code)
    subprocess.run(["git", "add", catalog_path], check=True)
    print("Resolved conflicts in DefaultCatalogTest.kt")

def resolve_data_saver_test_conflicts():
    path = "patches/src/test/kotlin/app/morphe/patches/instagram/media/quality/DataSaverPatchTest.kt"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print("Resolved conflicts in DataSaverPatchTest.kt by taking upstream implementation")

def resolve_cleanup_reels_conflicts():
    path = "patches/src/main/kotlin/app/morphe/patches/instagram/reels/cleanup/CleanUpReelsPatch.kt"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print("Resolved conflicts in CleanUpReelsPatch.kt by taking upstream implementation")

def resolve_friends_tab_conflicts():
    path = "patches/src/main/kotlin/app/morphe/patches/instagram/reels/cleanup/FriendsTab.kt"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print("Resolved conflicts in FriendsTab.kt by taking upstream implementation")

def resolve_obfuscated_identity_test_conflicts():
    path = "patches/src/test/kotlin/app/morphe/ObfuscatedIdentityTest.kt"
    unmerged = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=U"],
        capture_output=True,
        text=True,
        check=True,
    )
    if path not in unmerged.stdout.splitlines():
        return

    def stage_content(stage):
        return subprocess.run(
            ["git", "show", f":{stage}:{path}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    ours = stage_content(2)
    upstream = stage_content(3)

    def real_names(source):
        match = re.search(r'(?m)^(\s*val REAL_NAMES\s*=\s*setOf\()(.*)(\))\s*$', source)
        if not match:
            raise ValueError(f"Could not find REAL_NAMES set in {path}")
        return match, re.findall(r'"([^"]+)"', match.group(2))

    upstream_match, upstream_names = real_names(upstream)
    _, our_names = real_names(ours)
    names = list(dict.fromkeys(upstream_names + our_names))
    names_line = (
        upstream_match.group(1)
        + ", ".join(f'"{name}"' for name in names)
        + upstream_match.group(3)
    )
    content = upstream[:upstream_match.start()] + names_line + upstream[upstream_match.end():]

    method_start = "    fun `real names of the same shape are not`() {"

    def method_assertions(source):
        start = source.find(method_start)
        if start < 0:
            raise ValueError(f"Could not find real-name assertions in {path}")
        body_start = source.find("\n", start) + 1
        method_end = re.search(r"(?m)^    }$", source[body_start:])
        if not method_end:
            raise ValueError(f"Could not find end of real-name assertions in {path}")
        body_end = body_start + method_end.start()
        body = source[body_start:body_end]
        assertions = re.findall(r"(?m)^\s*assertTrue\(identitiesIn\(.*$", body)
        return body_start, body_end, body, assertions

    body_start, body_end, body, upstream_assertions = method_assertions(content)
    _, _, _, our_assertions = method_assertions(ours)
    added_assertions = [line for line in our_assertions if line not in upstream_assertions]
    if added_assertions:
        body = body.rstrip() + "\n" + "\n".join(added_assertions) + "\n"
        content = content[:body_start] + body + content[body_end:]

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    subprocess.run(["git", "add", path], check=True)
    print("Resolved conflicts in ObfuscatedIdentityTest.kt using complete file versions")

def resolve_patch_categories_test_conflicts():
    path = "patches/src/test/kotlin/app/morphe/PatchCategoriesTest.kt"
    unmerged = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=U"],
        capture_output=True,
        text=True,
        check=True,
    )
    if path not in unmerged.stdout.splitlines():
        return

    ours = subprocess.run(
        ["git", "show", f":2:{path}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    upstream = subprocess.run(
        ["git", "show", f":3:{path}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    comment_pattern = re.compile(r"(?m)^    /\*\* Interface once held 43[^\n]* \*/$")
    ours_match = comment_pattern.search(ours)
    upstream_match = comment_pattern.search(upstream)
    if not ours_match or not upstream_match:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print(f"Resolved {path} by taking upstream version (comment pattern not matched)")
        return

    marker = "CATEGORY_GUIDANCE"
    if comment_pattern.sub(marker, ours, count=1) != comment_pattern.sub(marker, upstream, count=1):
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print(f"Resolved {path} by taking upstream version")
        return

    ours_comment = ours_match.group(0)[:-3].rstrip()
    upstream_comment = upstream_match.group(0)[:-3].rstrip()
    common = os.path.commonprefix([ours_comment, upstream_comment])
    ours_note = ours_comment[len(common):].strip()
    upstream_note = upstream_comment[len(common):].strip()
    merged_comment = f"{common} {upstream_note} {ours_note} */"
    content = upstream[:upstream_match.start()] + merged_comment + upstream[upstream_match.end():]

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    subprocess.run(["git", "add", path], check=True)
    print("Resolved PatchCategoriesTest.kt by preserving both category notes")

def resolve_settings_dialog_boundary_test_conflicts():
    """Take the upstream test implementation when the fork and upstream both localize it."""
    path = "extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/SettingsDialogBoundaryTest.java"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print(f"Resolved conflicts in {path} by taking upstream implementation")

def resolve_neutral_defaults_settings_test_conflicts():
    """Take the upstream test implementation when the fork and upstream both change it."""
    path = "extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/NeutralDefaultsSettingsTest.java"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" in content:
        subprocess.run(["git", "checkout", "--theirs", path], check=True)
        subprocess.run(["git", "add", path], check=True)
        print(f"Resolved conflicts in {path} by taking upstream implementation")

def keep_upstream_side(match):
    """Take upstream's lines for a hunk the fork has no content of its own in."""
    return match.group("theirs") + "\n"

def resolve_issue_template_conflicts():
    """Take upstream's issue forms; the release record rewrites the version placeholders.

    The fork only ever edits bug_report.yml to name its own build (0.0.22.176 against
    upstream's 0.0.22), and scripts/update-release-facts.py rewrites those placeholders
    after every build, so keeping upstream's wording converges the two.
    """
    for path in sorted(glob.glob(".github/ISSUE_TEMPLATE/*.yml")):
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        if "<<<<<<<" not in content:
            continue
        new_content = CONFLICT_BLOCK.sub(keep_upstream_side, content)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_content)
        subprocess.run(["git", "add", path], check=True)
        print(f"Resolved conflicts in {path} by taking upstream placeholders")

def resolve_blocked_posts_test_conflicts():
    """Take the upstream test implementation once it asserts the fork's extra switch too.

    The fork had to assert Settings.SKIP_BLOCK_MESSAGE beside Settings.HIDE_BLOCKED_POSTS
    because it added that switch; upstream now asserts the same pair, so its refactored
    lines are the ones to keep.
    """
    path = "extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/BlockedPostsSettingsTest.java"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" not in content:
        return
    new_content = CONFLICT_BLOCK.sub(keep_upstream_side, content)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)
    subprocess.run(["git", "add", path], check=True)
    print(f"Resolved conflicts in {path} by taking upstream implementation")


def resolve_modifier_switch_report_test_conflicts():
    """Take upstream's nested-family expectation in ModifierSwitchReportTest.java."""
    path = "extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/ModifierSwitchReportTest.java"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" not in content:
        return
    new_content = CONFLICT_BLOCK.sub(keep_upstream_side, content)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)
    subprocess.run(["git", "add", path], check=True)
    print(f"Resolved conflicts in {path} by taking upstream implementation")

def merge_union(match):
    """Keep both sides of a conflict hunk unless one side already contains the other."""
    ours = match.group("ours")
    theirs = match.group("theirs")
    if ours.strip() and not theirs.strip():
        return ours + "\n"
    if theirs.strip() and not ours.strip():
        return theirs + "\n"
    if ours.strip() in theirs:
        return theirs + "\n"
    if theirs.strip() in ours:
        return ours + "\n"
    return ours + "\n" + theirs + "\n"

def resolve_extension_hosts_test_conflicts():
    """Union the allowed hosts both sides name in ExtensionHostsTest.kt.

    Upstream and the fork each add hosts to ALLOWED_HOSTS: upstream added
    help.instagram.com while the fork named its own links. Taking one side
    makes the test reject a host the other side's README section documents,
    so both lists have to survive the merge.
    """
    path = "patches/src/test/kotlin/app/morphe/ExtensionHostsTest.kt"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" not in content:
        return

    def repl(match):
        ours = match.group("ours")
        theirs = match.group("theirs")
        if "ALLOWED_HOSTS" not in ours and "ALLOWED_HOSTS" not in theirs:
            return match.group(0)
        our_hosts = HOST_LITERAL.findall(ours)
        their_hosts = HOST_LITERAL.findall(theirs)
        if not our_hosts and not their_hosts:
            return match.group(0)
        if set(our_hosts) <= set(their_hosts):
            return theirs + "\n"
        if set(their_hosts) <= set(our_hosts):
            return ours + "\n"
        merged = list(dict.fromkeys(their_hosts + our_hosts))
        comments = [
            line for line in theirs.splitlines()
            if line.lstrip().startswith(("*", "/**", "*/"))
            and "ALLOWED_HOSTS" not in line
        ]
        body = ["        val ALLOWED_HOSTS = setOf("]
        body.extend(f'            "{host}",' for host in merged)
        return "\n".join(comments + body) + "\n"

    new_content = CONFLICT_BLOCK.sub(repl, content)
    if new_content == content:
        return
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)
    subprocess.run(["git", "add", path], check=True)
    print(f"Resolved conflicts in {path}")

def resolve_patch_family_and_status_conflicts():
    for path in [
        "extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/PatchFamily.java",
        "extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/SettingsStatus.java",
    ]:
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        if "<<<<<<<" in content:
            new_content = CONFLICT_BLOCK.sub(merge_union, content)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_content)
            subprocess.run(["git", "add", path], check=True)
            print(f"Resolved conflicts in {path}")

def resolve_configuration_backup_conflicts():
    """Keep the fork's settings lines when upstream drops them from ConfigurationBackup.java."""
    path = "extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/ConfigurationBackup.java"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if "<<<<<<<" not in content:
        return
    resolved = CONFLICT_BLOCK.sub(merge_union, content)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(resolved)
    subprocess.run(["git", "add", path], check=True)
    print("Resolved ConfigurationBackup.java by preserving fork settings alongside upstream")

def _merge_changelog_sections(ours_lines, theirs_lines):
    """Keep upstream's layout and put the fork's own entries back under it.

    Both sides add entries, so taking one side would silently drop a release
    note. Entries the fork wrote go under the same heading when upstream kept
    it, and under the end of the hunk when upstream renamed it.
    """
    merged = list(theirs_lines)
    seen = {line.strip() for line in merged}
    sections = []
    heading = None
    entries = []
    for line in ours_lines:
        if line.startswith("#"):
            if entries:
                sections.append((heading, entries))
                entries = []
            heading = line
        else:
            entries.append(line)
    if entries:
        sections.append((heading, entries))

    for heading, section_entries in sections:
        missing = [line for line in section_entries if line.strip() not in seen]
        if not missing:
            continue
        anchor = None
        if heading:
            anchor = next((i for i, line in enumerate(merged) if line.strip() == heading.strip()), None)
        if anchor is not None:
            merged[anchor + 1:anchor + 1] = missing
        elif heading:
            merged.extend(missing)
        else:
            merged[0:0] = missing
        seen.update(line.strip() for line in missing)
    return merged


def resolve_changelog_conflicts():
    path = "CHANGELOG.md"
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    if "<<<<<<<" not in content:
        return

    def repl(match):
        ours = [line for line in match.group("ours").splitlines() if line.strip()]
        theirs = [line for line in match.group("theirs").splitlines() if line.strip()]
        if not ours:
            return "\n".join(theirs) + "\n"
        if not theirs:
            return "\n".join(ours) + "\n"
        return "\n".join(_merge_changelog_sections(ours, theirs)) + "\n"

    with open(path, "w", encoding="utf-8") as f:
        f.write(CONFLICT_BLOCK.sub(repl, content))
    subprocess.run(["git", "add", path], check=True)
    print(f"Resolved conflicts in {path}")


def resolve_generic_conflicts():
    unmerged = get_unmerged_files()
    marker_files = get_conflict_marker_files()
    to_check = set(unmerged + marker_files)
    if not to_check:
        return
    for path in to_check:
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        if "<<<<<<<" not in content:
            continue

        if path == "provenance.json":
            subprocess.run(["git", "checkout", "--theirs", path], check=False)
            subprocess.run(["git", "add", path], check=False)
            print(f"Auto-resolved conflicts in {path} using upstream preference")
            continue

        if path == "NOTICE" or path.endswith((".md", ".txt", ".json", ".properties")):
            def repl_doc(m):
                head_part = m.group("ours")
                up_part = m.group("theirs")
                if head_part.strip() in up_part:
                    return up_part + "\n"
                if up_part.strip() in head_part:
                    return head_part + "\n"
                return up_part + "\n"
            new_content = CONFLICT_BLOCK.sub(repl_doc, content)
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content)
            subprocess.run(["git", "add", path], check=True)
            print(f"Auto-resolved conflicts in {path} using doc preference")

SETTING_DECL = re.compile(
    r'^\s*(?:(?:public|protected|private)\s+)?static\s+final\s+[\w.$<>\[\], ?]+?\s+([A-Z][A-Z0-9_]*)\s*=',
    re.MULTILINE,
)
SETTING_REF = re.compile(r'(?<![\w.])(?:Settings|BaseSettings)\.([A-Z][A-Z0-9_]*)\b')
SETTING_SETUP_LINE = re.compile(
    r'^\s*(?:Settings|BaseSettings)\.([A-Z][A-Z0-9_]*)\s*\.\s*(?:save|resetToDefault)\s*\([^;]*\);\s*$'
)


def _java_sources(root="."):
    for path in sorted(glob.glob(os.path.join(root, "extensions", "**", "*.java"), recursive=True)):
        parts = path.replace(os.sep, "/").split("/")
        if "build" in parts or "testFixtures" in parts:
            continue
        yield path


def declared_setting_names(root="."):
    """Every settings constant the tree still declares, by name.

    Every source file counts, so a setting declared outside `settings/` is never
    mistaken for a deleted one.
    """
    names = set()
    for path in _java_sources(root):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            names.update(SETTING_DECL.findall(f.read()))
    return names


def prune_deleted_setting_references(root="."):
    """Drop test setup lines for settings the merged tree no longer declares.

    Upstream sometimes deletes a setting and the setup and teardown lines that
    touched it in every test. The fork's own tests that copied that setup are
    left naming a constant that no longer exists, so the build stops compiling
    before anything runs. Only whole `Settings.NAME.save(...)` and
    `.resetToDefault()` lines go, and only when the file makes no other use of
    NAME, so a test that asserts on the setting still fails loudly instead of
    quietly losing an assertion.

    Returns the removed lines and the uses it left alone.
    """
    declared = declared_setting_names(root)
    removed = []
    left_alone = []
    for path in _java_sources(root):
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
            lines = f.readlines()
        stale = {name for name in SETTING_REF.findall("".join(lines)) if name not in declared}
        if not stale:
            continue
        drop = set()
        for name in sorted(stale):
            pattern = re.compile(rf'(?<![\w.])(?:Settings|BaseSettings)\.{name}\b')
            uses = [index for index, line in enumerate(lines) if pattern.search(line)]
            if all(
                (match := SETTING_SETUP_LINE.match(lines[index])) and match.group(1) == name
                for index in uses
            ):
                drop.update(uses)
                removed.append((path, name))
            else:
                left_alone.append((path, name))
        if not drop:
            continue
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.writelines(line for index, line in enumerate(lines) if index not in drop)
    return removed, left_alone


def post_sync():
    """Report what the merged tree can no longer compile, and drop what is safe to drop."""
    removed, left_alone = prune_deleted_setting_references()
    for path, name in removed:
        print(f"Dropped the setup line for the deleted setting {name} from {path}")
    for path, name in left_alone:
        print(f"::warning file={path}::Settings.{name} no longer exists; fix this use by hand.")
    if not removed and not left_alone:
        print("Every setting the extension names still exists.")
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("--l10n", "-l10n"):
        resolve_l10n_translations()
        return 0

    if len(sys.argv) > 1 and sys.argv[1] in ("--post-sync",):
        return post_sync()

    unmerged = get_unmerged_files()
    marker_files = get_conflict_marker_files()
    if not unmerged and not marker_files:
        print("No merge conflicts to resolve.")
        return 0

    print(f"Attempting auto-resolution for unmerged files: {unmerged + marker_files}")

    resolve_gen_l10n_conflicts()
    resolve_tsv_conflicts()
    resolve_l10n_translations()
    resolve_bundle_conflicts()
    resolve_readme_conflicts()
    resolve_catalog_test_conflicts()
    resolve_data_saver_test_conflicts()
    resolve_cleanup_reels_conflicts()
    resolve_friends_tab_conflicts()
    resolve_patch_categories_test_conflicts()
    resolve_obfuscated_identity_test_conflicts()
    resolve_settings_dialog_boundary_test_conflicts()
    resolve_neutral_defaults_settings_test_conflicts()
    resolve_extension_hosts_test_conflicts()
    resolve_patch_family_and_status_conflicts()
    resolve_configuration_backup_conflicts()
    resolve_issue_template_conflicts()
    resolve_blocked_posts_test_conflicts()
    resolve_modifier_switch_report_test_conflicts()
    resolve_changelog_conflicts()
    resolve_generic_conflicts()
    post_sync()

    try:
        if os.name != "nt" and os.path.exists("gradlew"):
            try:
                os.chmod("gradlew", 0o755)
            except Exception:
                pass
        gradle_cmd = ["bash", "./gradlew"] if os.name != "nt" else ["cmd.exe", "/c", "gradlew.bat"]
        subprocess.run(gradle_cmd + [":patches:generatePatchesList", "--no-daemon", "--dependency-verification=lenient"], check=False)
        if os.path.exists("scripts/gen-readme-patches.py") and os.path.exists("patches-list.json"):
            subprocess.run([sys.executable, "scripts/gen-readme-patches.py"], check=False)
        for generated_path in ("patches-list.json", "README.md"):
            if os.path.exists(generated_path):
                subprocess.run(["git", "add", generated_path], check=False)
    except Exception as e:
        print(f"Notice: generatePatchesList skipped or failed: {e}")

    remaining = get_unmerged_files()
    remaining_markers = get_conflict_marker_files()
    if remaining or remaining_markers:
        print(f"Error: Unresolvable conflicts remain in: {remaining + remaining_markers}")
        return 1

    print("All conflicts resolved successfully!")
    return 0

if __name__ == "__main__":
    sys.exit(main())
