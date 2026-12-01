/*
 * Copyright 2026 HushGram contributors
 * https://github.com/SysAdminDoc/HushGram
 */
package app.hushgram.extension.instagram.misc;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;

/** What an import plans from the store's overrides to a file's, and how a refusal reads in its toast. */
@RunWith(RobolectricTestRunner.class)
public class OverrideImportTest {
    /** Instagram's own value for a parameter set to none of its types. */
    private static final String NULL = "__NULL_VALUE__";

    private static OverrideExchange.Snapshot snapshot() throws IOException {
        List<OverrideExchange.Parameter> schema = new ArrayList<>();
        schema.add(new OverrideExchange.Parameter(1, 0, "config_one", "a_bool", 1, 1001));
        schema.add(new OverrideExchange.Parameter(1, 1, "config_one", "a_long", 2, 1002));
        schema.add(new OverrideExchange.Parameter(1, 2, "config_one", "a_string", 3, 1003));
        return new OverrideExchange.Snapshot("457.0.0.55.73", 386314341L, schema, "{}".getBytes());
    }

    private static Map<Long, String> values(String... configIndexThenValue) {
        Map<Long, String> values = new TreeMap<>();
        for (int i = 0; i < configIndexThenValue.length; i += 2) {
            values.put(OverrideExchange.key(1, Integer.parseInt(configIndexThenValue[i])),
                    "__none__".equals(configIndexThenValue[i + 1]) ? null : configIndexThenValue[i + 1]);
        }
        return values;
    }

    /** A file that sets a value over Instagram's null, which a typed writer can do, is an import. */
    @Test
    public void aValueWrittenOverNullIsARealChange() throws IOException {
        OverrideImport.Plan plan = OverrideImport.plan(snapshot(), values("0", NULL), values("0", "1"));

        assertEquals("null to a value needs a typed write", 1, plan.changes.size());
        assertEquals(0, plan.skipped);
    }

    /** So is a null override taken away, which is a removal. */
    @Test
    public void aNullOverrideTakenAwayIsARealChange() throws IOException {
        OverrideImport.Plan plan = OverrideImport.plan(snapshot(), values("1", NULL), values());

        assertEquals(1, plan.changes.size());
        assertEquals(0, plan.skipped);
    }

    /** Writing Instagram's null still has no typed writer, so it's counted rather than planned. */
    @Test
    public void writingNullIsCounted() throws IOException {
        OverrideImport.Plan plan = OverrideImport.plan(snapshot(), values("2", "hello"), values("2", NULL));

        assertEquals(0, plan.changes.size());
        assertEquals(1, plan.skipped);
    }

    @Test
    public void aValueAlreadyThereIsNoChange() throws IOException {
        OverrideImport.Plan plan = OverrideImport.plan(snapshot(), values("1", "7"), values("1", "7"));

        assertEquals(0, plan.changes.size());
        assertEquals(0, plan.skipped);
    }

    /** A probe stub that nothing filled answers 0, which must not refuse every import of a typed value. */
    @Test
    public void aSilentTypeProbeAgreesWithAnyType() {
        assertTrue(OverrideImport.typeAgrees(0, 1));
        assertTrue(OverrideImport.typeAgrees(0, 4));
        assertTrue(OverrideImport.typeAgrees(2, 2));
        assertFalse(OverrideImport.typeAgrees(3, 2));
    }

    /** The toast comes from the message, so a refusal has to say which stage it came from. */
    @Test
    public void aRefusalNamesItsStage() {
        IOException refusal = OverrideImport.invalid("the native override store isn't available");

        assertTrue(refusal.getMessage(),
                refusal.getMessage().startsWith("Invalid or unavailable native overrides ("));
        assertTrue(refusal.getMessage(), refusal.getMessage().contains("the native override store isn't available"));
    }

    /**
     * A phone with tens of thousands of overrides set writes a file that is megabytes of records,
     * some of them long lists, and that is an import, not a refusal.
     */
    @Test
    public void aLargeFileOfOverridesIsAnImport() throws Exception {
        final int configs = 3, each = 10000;
        StringBuilder longValue = new StringBuilder();
        for (int i = 0; i < 20000; i++) longValue.append('a');
        List<OverrideExchange.Parameter> schema = new ArrayList<>();
        JSONObject overrides = new JSONObject();
        for (int config = 1; config <= configs; config++) {
            JSONArray records = new JSONArray();
            for (int index = 0; index < each; index++) {
                // The first override of each config is a string that holds a long list.
                int type = index == 0 ? 3 : 2;
                String name = "override_" + index, value = index == 0 ? longValue.toString() : Integer.toString(index);
                schema.add(new OverrideExchange.Parameter(config, index, "config_" + config, name, type,
                        config * 100000L + index));
                records.put(index + ": " + name + ": " + value);
            }
            overrides.put(config + ":config_" + config, records);
        }
        byte[] file = overrides.toString().getBytes(StandardCharsets.UTF_8);
        OverrideExchange.Snapshot snapshot =
                new OverrideExchange.Snapshot("457.0.0.55.73", 386314341L, schema, "{}".getBytes(StandardCharsets.UTF_8));

        assertTrue(file.length + " bytes", file.length > 512 * 1024);
        assertEquals(file.length, OverrideExchange.read(new ByteArrayInputStream(file)).length);
        assertEquals(configs * each, OverrideExchange.validate(file, snapshot).fits);

        Map<Long, String> target = new TreeMap<>();
        assertEquals(configs * each, OverrideExchange.validated(file, snapshot, target).fits);
        OverrideImport.Plan plan = OverrideImport.plan(snapshot, new TreeMap<>(), target);

        assertEquals(configs * each, plan.changes.size());
        assertTrue("an import bounds its own writes", plan.changes.size() <= OverrideImport.MAX_CHANGES);
    }

    /** The bound still refuses a document big enough to stall the store, and says so. */
    @Test
    public void aFilePastTheSizeBoundIsRefused() {
        try {
            OverrideExchange.read(new ByteArrayInputStream(new byte[OverrideExchange.MAX_BYTES + 1]));
            fail("a file over the bound reads");
        } catch (IOException refusal) {
            assertTrue(refusal.getMessage(), refusal.getMessage().contains("larger than"));
        }
    }
}
