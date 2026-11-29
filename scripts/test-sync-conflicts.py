"""Exercise the upstream sync conflict resolver against delete/modify and modify/modify hunks.

Copyright 2026 HushGram contributors. GPL-3.0-only.
https://github.com/SysAdminDoc/HushGram
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("hushgram_sync_conflicts", ROOT / "scripts/resolve-sync-conflicts.py")
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)

TSV = "extensions/shared/library/src/main/l10n/ar.tsv"
BACKUP = "extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/ConfigurationBackup.java"
SPOOF = ("if (PatchFamily.SPOOF_DEVICE.inBuild()) "
         "settings.put(Settings.SPOOF_DEVICE_PROFILE.key, Settings.SPOOF_DEVICE_PROFILE);")


class SyncConflictTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="sync-conflicts-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.git("init", "-q")
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.root)

    def git(self, *arguments):
        return subprocess.run(["git", *arguments], cwd=self.root, check=True,
                              capture_output=True, text=True)

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, relative):
        return (self.root / relative).read_text(encoding="utf-8")

    def assert_resolved(self, relative, expected_lines):
        text = self.read(relative)
        self.assertNotIn("<<<<<<<", text)
        self.assertNotIn(">>>>>>>", text)
        self.assertNotIn("\n=======\n", "\n" + text)
        for line in expected_lines:
            self.assertIn(line, text)

    def test_tsv_keeps_fork_rows_upstream_deleted(self):
        self.write(TSV, "Hello\tHallo\n<<<<<<< HEAD\nFork only\tنسخة فقط\n"
                        "=======\n>>>>>>> upstream/main\nOther\tآخر\n")

        resolver.resolve_tsv_conflicts()

        self.assert_resolved(TSV, ["Hello\tHallo", "Fork only\tنسخة فقط", "Other\tآخر"])

    def test_tsv_keeps_one_copy_of_a_key_both_sides_changed(self):
        self.write(TSV, "Hello\tHallo\n<<<<<<< HEAD\nfork\tفورك\nshared\tمشترك\n"
                        "=======\nup\tفوق\nshared\tمشترك\n>>>>>>> upstream/main\nBare\tعاري\n")

        resolver.resolve_tsv_conflicts()

        self.assert_resolved(TSV, ["fork\tفورك", "up\tفوق", "Bare\tعاري"])
        self.assertEqual(1, self.read(TSV).count("shared\tمشترك"))

    def test_configuration_backup_keeps_the_fork_setting_upstream_dropped(self):
        self.write(BACKUP, f"    before();\n<<<<<<< HEAD\n        {SPOOF}\n"
                           "=======\n>>>>>>> upstream/main\n    after();\n")

        resolver.resolve_configuration_backup_conflicts()

        self.assert_resolved(BACKUP, [f"        {SPOOF}", "    before();", "    after();"])

    def test_configuration_backup_keeps_both_sides(self):
        self.write(BACKUP, f"<<<<<<< HEAD\n        {SPOOF}\n"
                           "=======\n        if (PatchFamily.EXPLORE_GRID.inBuild()) {\n"
                           "            settings.put(Settings.SEARCH_DATE_FROM.key, Settings.SEARCH_DATE_FROM);\n"
                           "        }\n>>>>>>> upstream/main\n")

        resolver.resolve_configuration_backup_conflicts()

        self.assert_resolved(BACKUP, [SPOOF, "if (PatchFamily.EXPLORE_GRID.inBuild()) {",
                                      "settings.put(Settings.SEARCH_DATE_FROM.key, Settings.SEARCH_DATE_FROM);"])

    def test_merge_union_does_not_repeat_shared_lines(self):
        hunk = '<<<<<<< HEAD\n    keep();\n=======\n    keep();\n>>>>>>> upstream/main\n'
        resolved = resolver.CONFLICT_BLOCK.sub(resolver.merge_union, hunk)
        self.assertEqual("    keep();\n", resolved)

    def test_union_resolver_leaves_no_marker_in_patch_family(self):
        path = "extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/PatchFamily.java"
        self.write(path, "<<<<<<< HEAD\n    FORK(\"fork\"),\n=======\n    UP(\"up\"),\n>>>>>>> upstream/main\n")

        resolver.resolve_patch_family_and_status_conflicts()

        self.assert_resolved(path, ['FORK("fork"),', 'UP("up"),'])


if __name__ == "__main__":
    sys.exit(unittest.main(verbosity=2))
