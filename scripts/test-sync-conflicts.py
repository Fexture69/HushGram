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

    def test_issue_template_takes_upstream_placeholders(self):
        path = ".github/ISSUE_TEMPLATE/bug_report.yml"
        self.write(path,
                   "      label: HushGram and Instagram versions\n"
                   "<<<<<<< HEAD\n"
                   "      placeholder: HushGram 0.0.22.176 on Instagram 457.0.0.55.73\n"
                   "=======\n"
                   "      placeholder: HushGram 0.0.23 on Instagram 457.0.0.55.73\n"
                   ">>>>>>> upstream/main\n")

        resolver.resolve_issue_template_conflicts()

        self.assert_resolved(path, ["      placeholder: HushGram 0.0.23 on Instagram 457.0.0.55.73"])
        self.assertNotIn("0.0.22.176", self.read(path))

    def test_blocked_posts_test_takes_upstream_once_it_asserts_both_switches(self):
        path = "extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/BlockedPostsSettingsTest.java"
        self.write(path,
                   "class BlockedPostsSettingsTest {\n"
                   "<<<<<<< HEAD\n"
                   "        int rowIndex = indexIn(section, row);\n"
                   "=======\n"
                   "        assertEquals(section.getPreferenceCount() - 2, indexIn(section, row));\n"
                   ">>>>>>> upstream/main\n"
                   "        assertEquals(Arrays.asList(Settings.HIDE_BLOCKED_POSTS, Settings.SKIP_BLOCK_MESSAGE),\n"
                   "                PatchFamily.BLOCKED_POSTS.switches);\n"
                   "}\n")

        resolver.resolve_blocked_posts_test_conflicts()

        self.assert_resolved(path, ["assertEquals(section.getPreferenceCount() - 2, indexIn(section, row));",
                                    "Settings.SKIP_BLOCK_MESSAGE"])
        self.assertNotIn("int rowIndex", self.read(path))


    def test_changelog_keeps_the_fork_entry_upstream_restructured_around(self):
        changelog = ("## Unreleased\n"
                     "<<<<<<< HEAD\n"
                     "### Fixes\n"
                     "* **Import overrides takes a big backup:** a file of megabytes is read again.\n"
                     "=======\n"
                     "### Features\n"
                     "* `Liquid glass` gains a row.\n"
                     "### Bug Fixes\n"
                     "* The Save icon keeps its size.\n"
                     ">>>>>>> upstream/main\n"
                     "## 0.0.23\n")
        self.write("CHANGELOG.md", changelog)

        resolver.resolve_changelog_conflicts()

        self.assert_resolved("CHANGELOG.md", ["* **Import overrides takes a big backup:** a file of megabytes is read again.",
                                              "### Features", "* `Liquid glass` gains a row.",
                                              "* The Save icon keeps its size."])
        self.assertNotIn("### Fixes", self.read("CHANGELOG.md"))

    def test_changelog_keeps_the_fork_entry_under_the_same_heading(self):
        self.write("CHANGELOG.md",
                   "## Unreleased\n"
                   "### Bug Fixes\n"
                   "<<<<<<< HEAD\n"
                   "* **Import overrides takes a big backup:** a file of megabytes is read again.\n"
                   "=======\n"
                   "* The Save icon keeps its size.\n"
                   ">>>>>>> upstream/main\n"
                   "### Improvements\n"
                   "* Faster patching.\n")

        resolver.resolve_changelog_conflicts()

        text = self.read("CHANGELOG.md")
        self.assert_resolved("CHANGELOG.md", ["* **Import overrides takes a big backup:** a file of megabytes is read again.",
                                              "* The Save icon keeps its size."])
        self.assertLess(text.index("big backup"), text.index("Save icon"))
        self.assertLess(text.index("Save icon"), text.index("### Improvements"))

    def test_changelog_does_not_repeat_an_entry_both_sides_kept(self):
        changelog = ("## Unreleased\n"
                     "<<<<<<< HEAD\n"
                     "* Shared fix.\n"
                     "=======\n"
                     "* Shared fix.\n"
                     "* Upstream only.\n"
                     ">>>>>>> upstream/main\n")
        self.write("CHANGELOG.md", changelog)

        resolver.resolve_changelog_conflicts()

        self.assertEqual(1, self.read("CHANGELOG.md").count("Shared fix."))
        self.assert_resolved("CHANGELOG.md", ["* Upstream only."])


    def test_readme_names_the_manager_floor_upstream_does(self):
        self.write("README.md",
                   "# HushGram\n"
                   "<img src=\"https://img.shields.io/badge/for-Morphe%20Manager%202.10.1%2B-8A2BE2\""
                   " alt=\"For Morphe Manager 2.10.1 or newer\">\n"
                   "1. Install [Morphe Manager](https://github.com/MorpheApp/morphe-manager) 2.8.0 or newer.\n")
        self.addCleanup(setattr, resolver, "_upstream_readme_text", resolver._upstream_readme_text)
        resolver._upstream_readme_text = lambda: (
            "1. Install [Morphe Manager](https://github.com/MorpheApp/morphe-manager) 2.10.1 or newer.\n")

        resolver.resolve_readme_conflicts()

        text = self.read("README.md")
        self.assertIn("morphe-manager) 2.10.1 or newer", text)
        self.assertNotIn("2.8.0", text)

    def test_readme_manager_floor_is_left_when_it_already_matches(self):
        self.write("README.md",
                   "1. Install [Morphe Manager](https://github.com/MorpheApp/morphe-manager) 2.10.1 or newer.\n")
        self.addCleanup(setattr, resolver, "_upstream_readme_text", resolver._upstream_readme_text)
        resolver._upstream_readme_text = lambda: (
            "1. Install [Morphe Manager](https://github.com/MorpheApp/morphe-manager) 2.10.1 or newer.\n")

        resolver.resolve_readme_conflicts()

        self.assertEqual("1. Install [Morphe Manager](https://github.com/MorpheApp/morphe-manager)"
                         " 2.10.1 or newer.\n", self.read("README.md"))


    def test_extension_hosts_test_keeps_hosts_each_side_added(self):
        path = "patches/src/test/kotlin/app/morphe/ExtensionHostsTest.kt"
        self.write(path,
                   "    private companion object {\n"
                   "        /**\n"
                   "<<<<<<< HEAD\n"
                   "         * Fork wording.\n"
                   "         */\n"
                   "        val ALLOWED_HOSTS = setOf(\n"
                   "            \"github.com\",\n"
                   "            \"ko-fi.com\",\n"
                   "=======\n"
                   "         * Upstream wording.\n"
                   "         */\n"
                   "        val ALLOWED_HOSTS = setOf(\n"
                   "            \"github.com\", \"help.instagram.com\",\n"
                   ">>>>>>> upstream/main\n"
                   "        )\n"
                   "    }\n")

        resolver.resolve_extension_hosts_test_conflicts()

        self.assert_resolved(path, ['"github.com",', '"ko-fi.com",', '"help.instagram.com",',
                                    "val ALLOWED_HOSTS = setOf("])
        self.assertEqual(1, self.read(path).count("val ALLOWED_HOSTS"))
        self.assertIn("         */\n        val ALLOWED_HOSTS", self.read(path))

    def test_extension_hosts_test_takes_upstream_when_it_names_every_host(self):
        path = "patches/src/test/kotlin/app/morphe/ExtensionHostsTest.kt"
        upstream = ("        val ALLOWED_HOSTS = setOf(\n"
                    "            \"github.com\", \"www.instagram.com\", \"help.instagram.com\",\n")
        self.write(path,
                   "    private companion object {\n"
                   "<<<<<<< HEAD\n"
                   "        val ALLOWED_HOSTS = setOf(\n"
                   "            \"github.com\",\n"
                   "=======\n"
                   + upstream +
                   ">>>>>>> upstream/main\n"
                   "        )\n"
                   "    }\n")

        resolver.resolve_extension_hosts_test_conflicts()

        self.assert_resolved(path, ['"github.com", "www.instagram.com", "help.instagram.com",'])

    def test_extension_hosts_test_leaves_an_unrelated_hunk_unresolved(self):
        path = "patches/src/test/kotlin/app/morphe/ExtensionHostsTest.kt"
        self.write(path,
                   "class ExtensionHostsTest {\n"
                   "<<<<<<< HEAD\n"
                   "    fun fork() = 1\n"
                   "=======\n"
                   "    fun upstream() = 2\n"
                   ">>>>>>> upstream/main\n"
                   "}\n")

        resolver.resolve_extension_hosts_test_conflicts()

        self.assertIn("<<<<<<<", self.read(path))

    def test_deleted_setting_setup_lines_are_dropped(self):
        self.write("extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/Settings.java",
                   "public class Settings extends BaseSettings {\n"
                   "    public static final BooleanSetting KEPT = new BooleanSetting(\"kept\", false);\n"
                   "}\n")
        self.write("extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/SomeTest.java",
                   "class SomeTest {\n"
                   "    void prepare() {\n"
                   "        Settings.KEPT.save(true);\n"
                   "        Settings.SIGN_IN_NOTICE_HIDDEN.save(true);\n"
                   "    }\n"
                   "    void close() {\n"
                   "        Settings.SIGN_IN_NOTICE_HIDDEN.resetToDefault();\n"
                   "    }\n"
                   "}\n")

        removed, left_alone = resolver.prune_deleted_setting_references()

        self.assertEqual([], left_alone)
        self.assertEqual(["SIGN_IN_NOTICE_HIDDEN"], [name for _, name in removed])
        self.assertEqual("class SomeTest {\n"
                         "    void prepare() {\n"
                         "        Settings.KEPT.save(true);\n"
                         "    }\n"
                         "    void close() {\n"
                         "    }\n"
                         "}\n", self.read("extensions/instagram/src/test/java/app/hushgram/"
                                           "extension/instagram/settings/SomeTest.java"))

    def test_a_deleted_setting_a_test_asserts_on_is_left_alone(self):
        self.write("extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/Settings.java",
                   "public class Settings extends BaseSettings {\n"
                   "}\n")
        use = ("class SomeTest {\n"
               "    void prepare() {\n"
               "        Settings.SIGN_IN_NOTICE_HIDDEN.save(true);\n"
               "    }\n"
               "    void hides() {\n"
               "        assertFalse(Settings.SIGN_IN_NOTICE_HIDDEN.savedValue());\n"
               "    }\n"
               "}\n")
        self.write("extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/SomeTest.java", use)

        removed, left_alone = resolver.prune_deleted_setting_references()

        self.assertEqual([], removed)
        self.assertEqual(["SIGN_IN_NOTICE_HIDDEN"], [name for _, name in left_alone])
        self.assertEqual(use, self.read("extensions/instagram/src/test/java/app/hushgram/"
                                        "extension/instagram/settings/SomeTest.java"))

    def test_a_setting_inherited_from_base_settings_still_exists(self):
        self.write("extensions/shared/library/src/main/java/app/hushgram/extension/shared/settings/BaseSettings.java",
                   "public class BaseSettings {\n"
                   "    public static final BooleanSetting PAUSED = new BooleanSetting(\"paused\", false);\n"
                   "}\n")
        self.write("extensions/instagram/src/main/java/app/hushgram/extension/instagram/settings/Settings.java",
                   "public class Settings extends BaseSettings {\n"
                   "}\n")
        use = ("class SomeTest {\n"
               "    void prepare() {\n"
               "        Settings.PAUSED.save(true);\n"
               "    }\n"
               "}\n")
        self.write("extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/SomeTest.java", use)

        removed, left_alone = resolver.prune_deleted_setting_references()

        self.assertEqual([], removed)
        self.assertEqual([], left_alone)
        self.assertEqual(use, self.read("extensions/instagram/src/test/java/app/hushgram/"
                                        "extension/instagram/settings/SomeTest.java"))

    def test_readme_keeps_fork_source_while_taking_upstream_instagram_step(self):
        self.write("README.md",
                   "1. Install Morphe Manager 2.11.0 or newer.\n"
                   "<<<<<<< HEAD\n"
                   "2. Add this fork (`Fexture69/HushGram`).\n"
                   "3. Get Instagram 457.0.0.55.73 from APKMirror.\n"
                   "=======\n"
                   "2. Add HushGram (`SysAdminDoc/HushGram`).\n"
                   "3. Get Instagram 458.0.0.58.163 from APKMirror.\n"
                   ">>>>>>> upstream/main\n")

        resolver.resolve_readme_conflicts()

        self.assert_resolved("README.md", [
            "2. Add this fork (`Fexture69/HushGram`).",
            "3. Get Instagram 458.0.0.58.163 from APKMirror.",
        ])
        self.assertNotIn("457.0.0.55.73", self.read("README.md"))

    def test_modifier_switch_report_test_takes_upstream_families(self):
        path = "extensions/instagram/src/test/java/app/hushgram/extension/instagram/settings/ModifierSwitchReportTest.java"
        self.write(path,
                   "assertEquals(EnumSet.of(\n"
                   "<<<<<<< HEAD\n"
                   "    PatchFamily.STORY_FONTS, PatchFamily.STOP_LOOPING),\n"
                   "=======\n"
                   "    PatchFamily.STORY_FONTS, PatchFamily.SHARE_SHEET, PatchFamily.STOP_LOOPING),\n"
                   ">>>>>>> upstream/main\n")

        resolver.resolve_modifier_switch_report_test_conflicts()

        self.assert_resolved(path, ["PatchFamily.STORY_FONTS, PatchFamily.SHARE_SHEET, PatchFamily.STOP_LOOPING),"])


if __name__ == "__main__":
    sys.exit(unittest.main(verbosity=2))