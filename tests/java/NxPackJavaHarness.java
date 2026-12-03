// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;
import org.nx2a.DataInstaller;
import org.nx2a.NxPackSafety;
import org.nx2a.NxPackZip64Reader;

/**
 * Host JVM harness exercising the real Android NxPackSafety, NxPackZip64Reader, and DataInstaller
 * classes (insufficient storage, cancellation, process-death rollback, save & settings preservation,
 * wrong package/signer rejection, and streaming ZIP64).
 */
public final class NxPackJavaHarness {
    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            throw new IllegalArgumentException("usage: NxPackJavaHarness <valid.nxpack> <workDir> <pkg> <signerSha256>");
        }
        File pack = new File(args[0]);
        File work = new File(args[1]);
        String pkg = args[2];
        String signer = args[3];

        // 1. Path safety checks
        assertThrows(() -> NxPackSafety.validateArchivePath("../evil"));
        assertThrows(() -> NxPackSafety.validateArchivePath("data/RomFS/../../x"));
        assertThrows(() -> NxPackSafety.validateArchivePath("data/prod.keys"));
        assertThrows(() -> NxPackSafety.validateArchivePath("saves/slot0"));
        assertThrows(() -> NxPackSafety.validateDataRelPath("evil.txt"));
        if (!NxPackSafety.hasDmSaveOverride("DM_LANG=en-US\nDM_SAVE=/tmp/bad\n")) {
            throw new AssertionError("Failed to detect DM_SAVE override");
        }

        // 2. Insufficient storage rejected before modifying filesDir
        File filesDir = new File(work, "files");
        File internalSave = new File(work, "internal/save/slot0.sav");
        internalSave.getParentFile().mkdirs();
        writeStr(internalSave, "PLAYER_SAVE_V1");
        filesDir.mkdirs();
        assertThrows(() -> {
            try (FileInputStream in = new FileInputStream(pack)) {
                DataInstaller.importFromNxPack(in, filesDir, pkg, signer, 1024L, new AtomicBoolean(false), null);
            }
        });
        if (new File(filesDir, "mods/main").exists()) {
            throw new AssertionError("Insufficient storage test left files behind");
        }

        // 3. Wrong package and wrong signer rejected
        assertThrows(() -> {
            try (FileInputStream in = new FileInputStream(pack)) {
                DataInstaller.importFromNxPack(in, filesDir, "org.nx2a.wrong", signer, 10L << 30, new AtomicBoolean(false), null);
            }
        });
        assertThrows(() -> {
            try (FileInputStream in = new FileInputStream(pack)) {
                DataInstaller.importFromNxPack(in, filesDir, pkg, "0000000000000000000000000000000000000000000000000000000000000000", 10L << 30, new AtomicBoolean(false), null);
            }
        });

        // 4. First clean streaming import succeeds
        DataInstaller.Result r1;
        try (FileInputStream in = new FileInputStream(pack)) {
            r1 = DataInstaller.importFromNxPack(in, filesDir, pkg, signer, 10L << 30, new AtomicBoolean(false), null);
        }
        if (!DataInstaller.isDataReady(filesDir, null)) {
            throw new AssertionError("isDataReady false after clean import");
        }
        if (new File(filesDir, DataInstaller.STAGING_DIR).exists() || new File(filesDir, DataInstaller.BACKUP_DIR).exists()) {
            throw new AssertionError("Temporary staging/backup directories were not cleaned up");
        }

        // Customize player settings.txt to verify preservation across updates and cancellations
        File settings = new File(filesDir, "settings.txt");
        writeStr(settings, "overlay=0\nfps=1\nopacity=85\n");

        // 5. Cancellation mid-import cleans staging and preserves previous install + settings + saves
        AtomicBoolean cancel = new AtomicBoolean(false);
        assertThrows(() -> {
            try (FileInputStream in = new FileInputStream(pack)) {
                DataInstaller.importFromNxPack(in, filesDir, pkg, signer, 10L << 30, cancel,
                    new DataInstaller.Listener() {
                        @Override public void onStatus(String stage, long done, long total, long bps) {
                            cancel.set(true);
                        }
                    });
            }
        });
        // Also test pre-cancelled
        assertThrows(() -> {
            try (FileInputStream in = new FileInputStream(pack)) {
                DataInstaller.importFromNxPack(in, filesDir, pkg, signer, 10L << 30, new AtomicBoolean(true), null);
            }
        });
        if (!readStr(settings).contains("opacity=85")) {
            throw new AssertionError("Cancellation overwrote player settings.txt");
        }
        if (!readStr(internalSave).equals("PLAYER_SAVE_V1")) {
            throw new AssertionError("Cancellation touched player save");
        }
        if (new File(filesDir, DataInstaller.STAGING_DIR).exists()) {
            throw new AssertionError("Cancellation left staging dir behind");
        }

        // 6. Simulate OS process death mid-commit (backup exists, mods/main missing, staging abandoned)
        File backup = new File(filesDir, DataInstaller.BACKUP_DIR);
        backup.mkdirs();
        new File(filesDir, "mods").renameTo(new File(backup, "mods"));
        File abandoned = new File(filesDir, DataInstaller.STAGING_DIR + "/half");
        abandoned.mkdirs();
        writeStr(new File(abandoned, "partial.bin"), "junk");
        boolean recovered = DataInstaller.recoverInterruptedState(filesDir);
        if (!recovered || !new File(filesDir, "mods/main").isFile() || new File(filesDir, DataInstaller.STAGING_DIR).exists()) {
            throw new AssertionError("Process-death recovery did not restore previous install cleanly");
        }

        // 7. Re-import update preserves player settings.txt and internal saves
        try (FileInputStream in = new FileInputStream(pack)) {
            DataInstaller.importFromNxPack(in, filesDir, pkg, signer, 10L << 30, new AtomicBoolean(false), null);
        }
        if (!readStr(settings).contains("opacity=85")) {
            throw new AssertionError("Update overwrote player settings.txt");
        }
        if (!readStr(internalSave).equals("PLAYER_SAVE_V1")) {
            throw new AssertionError("Update modified internal save");
        }

        System.out.println("JAVA_HARNESS_OK installId=" + r1.installId + " files=" + r1.fileCount);
    }

    private interface ThrowingRunnable { void run() throws Exception; }
    private static void assertThrows(ThrowingRunnable r) {
        try {
            r.run();
        } catch (Exception expected) {
            return;
        }
        throw new AssertionError("Expected exception was not thrown");
    }

    private static void writeStr(File f, String s) throws IOException {
        try (FileOutputStream out = new FileOutputStream(f)) {
            out.write(s.getBytes(StandardCharsets.UTF_8));
        }
    }

    private static String readStr(File f) throws IOException {
        byte[] b = new byte[(int) f.length()];
        try (FileInputStream in = new FileInputStream(f)) {
            int n = in.read(b);
            return new String(b, 0, Math.max(0, n), StandardCharsets.UTF_8);
        }
    }
}
