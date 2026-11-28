/*
 * Copyright 2026 HushGram contributors
 * https://github.com/SysAdminDoc/HushGram
 */
package app.hushgram.extension.instagram.settings;

import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;

import android.app.Activity;

import java.util.EnumSet;

import org.junit.After;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;

import app.hushgram.extension.shared.SettingsContextRule;

/** Override actions are shown only when their reader and writer stubs made it into the build. */
@RunWith(RobolectricTestRunner.class)
public class OverrideAvailabilitySettingsTest {
    @Rule public final SettingsContextRule settings = new SettingsContextRule();

    @Before public void setup() {
        PatchFamily.inBuildForTests = EnumSet.of(PatchFamily.DEVELOPER_OPTIONS);
        PatchFamily.overrideExchangeForTests = null;
        PatchFamily.overrideImportForTests = null;
    }

    @After public void restore() {
        PatchFamily.inBuildForTests = null;
        PatchFamily.overrideExchangeForTests = null;
        PatchFamily.overrideImportForTests = null;
    }

    @Test public void readerWithoutWriterDoesNotOfferImportOrRecoveryActions() {
        PatchFamily.overrideExchangeForTests = true;
        PatchFamily.overrideImportForTests = false;

        try (ActivityController<Activity> host = Robolectric.buildActivity(Activity.class).setup()) {
            HushgramPreferenceFragment page = DownloadSettingsTest.pageIn(host);

            assertNotNull(page.findPreference("hushgram_export_overrides"));
            assertNull(page.findPreference("hushgram_import_overrides"));
            assertNull(page.findPreference("hushgram_restore_overrides"));
            assertNull(page.findPreference("hushgram_discard_overrides"));
            assertNull(page.findPreference("hushgram_reset_overrides"));
        }
    }

    @Test public void writerMakesImportAndRecoveryActionsAvailable() {
        PatchFamily.overrideExchangeForTests = true;
        PatchFamily.overrideImportForTests = true;

        try (ActivityController<Activity> host = Robolectric.buildActivity(Activity.class).setup()) {
            HushgramPreferenceFragment page = DownloadSettingsTest.pageIn(host);

            assertNotNull(page.findPreference("hushgram_export_overrides"));
            assertNotNull(page.findPreference("hushgram_import_overrides"));
            assertNotNull(page.findPreference("hushgram_restore_overrides"));
            assertNotNull(page.findPreference("hushgram_discard_overrides"));
            assertNotNull(page.findPreference("hushgram_reset_overrides"));
        }
    }
}
