// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nx2a;

import android.content.res.AssetManager;
import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Atomic, save-safe, bounded-RAM data staging and commit engine for both:
 *   - NXPack (.nxpack) streaming imports over content:// URIs
 *   - Standalone APK embedded asset extraction (assets/nxpack_embedded/)
 *
 * Saves live in internalDataPath/save/ and are NEVER touched.
 * Player preferences (settings.txt) are preserved across updates.
 * All writes go strictly into .nxpack-staging/ until full SHA-256 verification succeeds,
 * then swap atomically with rollback support via .nxpack-backup/.
 */
public final class DataInstaller {
    public static final String COMPLETE_MARKER = ".nxunbound-install-complete.json";
    public static final String STAGING_DIR = ".nxpack-staging";
    public static final String BACKUP_DIR = ".nxpack-backup";
    public static final String EMBEDDED_PREFIX = "nxpack_embedded";
    public static final String EMBEDDED_MANIFEST = EMBEDDED_PREFIX + "/manifest.json";
    private static final int STREAM_BUF = 1 << 20;   // 1 MiB bounded buffer

    public interface Listener {
        void onStatus(String stage, long doneBytes, long totalBytes, long bytesPerSec);
    }

    public static final class FileDigest {
        public final long size;
        public final String sha256;
        FileDigest(long size, String sha256) {
            this.size = size;
            this.sha256 = sha256;
        }
    }

    public static final class Result {
        public final String installId;
        public final String gameName;
        public final int fileCount;
        public final long totalBytes;

        Result(String installId, String gameName, int fileCount, long totalBytes) {
            this.installId = installId;
            this.gameName = gameName;
            this.fileCount = fileCount;
            this.totalBytes = totalBytes;
        }
    }

    private DataInstaller() {}

    private static boolean hasRewrittenModule(File filesDir) {
        if (new File(filesDir, "mods/main.patched.bin").isFile()
            || new File(filesDir, "mods/main").isFile()) {
            return true;
        }
        File modsDir = new File(filesDir, "mods");
        File[] kids = modsDir.listFiles();
        if (kids != null) {
            for (File f : kids) {
                if (f.isFile() && f.getName().endsWith(".patched.bin")) return true;
            }
        }
        return false;
    }

    private static boolean hasRewrittenModule(Set<String> relPaths) {
        if (relPaths.contains("mods/main.patched.bin") || relPaths.contains("mods/main")) {
            return true;
        }
        for (String p : relPaths) {
            if (p.startsWith("mods/") && p.endsWith(".patched.bin")) return true;
        }
        return false;
    }

    /** Clean up any abandoned staging directories and roll back interrupted commits safely. */
    public static boolean recoverInterruptedState(File filesDir) {
        if (filesDir == null || !filesDir.isDirectory()) return false;
        boolean recovered = false;
        File backup = new File(filesDir, BACKUP_DIR);
        File marker = new File(filesDir, COMPLETE_MARKER);
        if (backup.isDirectory()) {
            // If backup exists and target data is missing/incomplete, restore previous working install!
            if (!hasRewrittenModule(filesDir)) {
                restoreBackup(filesDir, backup);
                recovered = true;
            } else if (marker.isFile()) {
                deleteTree(backup);
            }
        }
        File staging = new File(filesDir, STAGING_DIR);
        if (staging.exists()) {
            deleteTree(staging);
            recovered = true;
        }
        return recovered;
    }

    /** Return embedded manifest JSON if this APK was built in Standalone mode, else null. */
    public static JSONObject readEmbeddedManifest(AssetManager assets) {
        if (assets == null) return null;
        InputStream in = null;
        try {
            in = assets.open(EMBEDDED_MANIFEST);
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[32768];
            int n;
            int total = 0;
            while ((n = in.read(buf)) >= 0) {
                total += n;
                if (total > NxPackSafety.MAX_MANIFEST_BYTES) return null;
                baos.write(buf, 0, n);
            }
            return new JSONObject(new String(baos.toByteArray(), StandardCharsets.UTF_8));
        } catch (Exception ignored) {
            return null;
        } finally {
            if (in != null) try { in.close(); } catch (IOException ignored) {}
        }
    }

    /** True when the app's external files folder holds complete, ready game data. */
    public static boolean isDataReady(File filesDir, AssetManager assets) {
        if (filesDir == null || !filesDir.isDirectory()) return false;
        recoverInterruptedState(filesDir);
        if (!hasRewrittenModule(filesDir)) return false;

        JSONObject embedded = readEmbeddedManifest(assets);
        if (embedded != null) {
            // Standalone APK: require matching install_id so an updated APK re-extracts automatically
            String wantId = embedded.optString("install_id", "");
            JSONObject done = readJsonFile(new File(filesDir, COMPLETE_MARKER));
            return done != null && !wantId.isEmpty() && wantId.equals(done.optString("install_id", ""));
        }
        // Standard ADB install or NXPack import: rewritten module + nx2a-data.json
        return new File(filesDir, "nx2a-data.json").isFile();
    }

    /** Single-pass streaming NXPack import from an InputStream (content:// URI) with full SHA-256 verification. */
    public static Result importFromNxPack(InputStream rawIn, File filesDir, String expectedPackage,
                                          String expectedSignerSha256, long availBytes,
                                          AtomicBoolean cancel, Listener listener) throws IOException {
        if (filesDir == null) throw new IOException("App external storage directory is unavailable");
        if (!filesDir.exists() && !filesDir.mkdirs()) {
            throw new IOException("Cannot create app files directory: " + filesDir);
        }
        recoverInterruptedState(filesDir);

        File stagingRoot = new File(filesDir, STAGING_DIR);
        deleteTree(stagingRoot);
        if (!stagingRoot.mkdirs()) throw new IOException("Cannot create staging directory");

        byte[] buf = new byte[STREAM_BUF];
        long startNs = System.nanoTime();
        long[] lastUiNs = new long[] { 0L };

        try (NxPackZip64Reader zip = new NxPackZip64Reader(rawIn)) {
            NxPackZip64Reader.Entry first = zip.nextEntry();
            if (first == null || !"header.json".equals(first.name)) {
                throw new IOException("Invalid NXPack: header.json must be the first entry");
            }
            byte[] headerBytes = zip.readEntryBytes(NxPackSafety.MAX_HEADER_BYTES, cancel);
            String headerSha256 = sha256Bytes(headerBytes);
            JSONObject header = parseAndValidateHeader(headerBytes, expectedPackage, expectedSignerSha256);

            String installId = header.getString("install_id");
            String gameName = header.optString("name", expectedPackage);
            int expectedFiles = header.getInt("total_files");
            long expectedBytes = header.getLong("total_bytes");
            long requiredBytes = expectedBytes + Math.max(256L << 20, expectedBytes / 20L);
            if (availBytes >= 0 && availBytes < requiredBytes) {
                throw new IOException(String.format(
                    "Insufficient storage: need %.2f GB free, only %.2f GB available",
                    requiredBytes / (double) (1L << 30), availBytes / (double) (1L << 30)));
            }

            File stageDir = new File(stagingRoot, installId);
            if (!stageDir.mkdirs()) throw new IOException("Cannot create staging target folder");
            writeStagingState(stagingRoot, installId, expectedPackage, header.getInt("version_code"), "nxpack");

            Map<String, FileDigest> stagedDigests = new HashMap<String, FileDigest>(Math.min(expectedFiles * 2, 16384));
            final long[] copied = new long[] { 0L };
            int dataFileCount = 0;
            JSONObject manifest = null;

            NxPackZip64Reader.Entry entry;
            while ((entry = zip.nextEntry()) != null) {
                if (cancel != null && cancel.get()) {
                    throw new NxPackZip64Reader.CancelledException("Import cancelled by user");
                }
                if ("artwork.png".equals(entry.name) || "app.apk".equals(entry.name)) {
                    zip.skipEntry(buf, cancel);
                    continue;
                }
                if ("manifest.json".equals(entry.name)) {
                    byte[] manBytes = zip.readEntryBytes(NxPackSafety.MAX_MANIFEST_BYTES, cancel);
                    manifest = new JSONObject(new String(manBytes, StandardCharsets.UTF_8));
                    continue;
                }
                if (!entry.name.startsWith("data/")) {
                    throw new IOException("Unexpected entry in NXPack: " + entry.name);
                }
                if (manifest != null) {
                    throw new IOException("Invalid NXPack: data entry appeared after manifest.json");
                }
                String rel = entry.name.substring(5);
                NxPackSafety.validateDataRelPath(rel);
                dataFileCount++;
                if (dataFileCount > expectedFiles) {
                    throw new IOException("NXPack contains more data files than declared in header.json");
                }
                if (copied[0] + entry.size > expectedBytes) {
                    throw new IOException("NXPack data exceeds declared total_bytes in header.json");
                }

                File outFile = NxPackSafety.safeResolve(stageDir, rel);
                File parent = outFile.getParentFile();
                if (parent != null && !parent.exists() && !parent.mkdirs()) {
                    throw new IOException("Cannot create directory: " + parent);
                }
                MessageDigest md = newSha256();
                try (BufferedOutputStream out = new BufferedOutputStream(new FileOutputStream(outFile), 256 * 1024)) {
                    zip.copyEntry(out, md, buf, cancel, new NxPackZip64Reader.ByteCounter() {
                        @Override public void onBytes(int count) {
                            copied[0] += count;
                            emitProgress(listener, "Importing game data", copied[0], expectedBytes, startNs, lastUiNs, false);
                        }
                    });
                }
                String digest = NxPackSafety.toHex(md.digest());
                stagedDigests.put(rel, new FileDigest(entry.size, digest));

                if ("env.txt".equals(rel)) {
                    String envText = readTextFile(outFile);
                    if (NxPackSafety.hasDmSaveOverride(envText)) {
                        throw new IOException("Save protection blocked DM_SAVE override in env.txt");
                    }
                }
            }

            if (manifest == null) {
                throw new IOException("Truncated NXPack: missing trailing manifest.json");
            }
            emitProgress(listener, "Verifying integrity", copied[0], expectedBytes, startNs, lastUiNs, true);
            verifyManifestMatchesStaged(header, headerSha256, manifest, stagedDigests);

            emitProgress(listener, "Committing installation", copied[0], expectedBytes, startNs, lastUiNs, true);
            commitStaged(filesDir, stageDir, installId, expectedPackage, header.getString("title_id"),
                         header.getInt("version_code"), expectedSignerSha256, expectedFiles, expectedBytes);
            deleteTree(stagingRoot);
            return new Result(installId, gameName, expectedFiles, expectedBytes);
        } catch (JSONException je) {
            deleteTree(stagingRoot);
            throw new IOException("Malformed NXPack JSON metadata: " + je.getMessage(), je);
        } catch (IOException | RuntimeException e) {
            deleteTree(stagingRoot);
            throw e;
        }
    }

    /** Bounded-memory Standalone APK extraction from assets/nxpack_embedded/ with SHA-256 verification. */
    public static Result importFromAssets(AssetManager assets, File filesDir, String expectedPackage,
                                          String expectedSignerSha256, long availBytes,
                                          AtomicBoolean cancel, Listener listener) throws IOException {
        JSONObject manifest = readEmbeddedManifest(assets);
        if (manifest == null) {
            throw new IOException("Standalone embedded manifest is missing from APK assets");
        }
        if (filesDir == null) throw new IOException("App external storage directory is unavailable");
        if (!filesDir.exists() && !filesDir.mkdirs()) {
            throw new IOException("Cannot create app files directory: " + filesDir);
        }
        recoverInterruptedState(filesDir);

        File stagingRoot = new File(filesDir, STAGING_DIR);
        deleteTree(stagingRoot);
        if (!stagingRoot.mkdirs()) throw new IOException("Cannot create staging directory");

        byte[] buf = new byte[STREAM_BUF];
        long startNs = System.nanoTime();
        long[] lastUiNs = new long[] { 0L };

        try {
            if (!"nxunbound-standalone-embedded".equals(manifest.optString("format", ""))
                || manifest.optInt("format_version", -1) != NxPackSafety.FORMAT_VERSION) {
                throw new IOException("Unsupported standalone embedded manifest format");
            }
            String pkg = manifest.getString("package");
            String titleId = manifest.getString("title_id");
            String installId = manifest.getString("install_id");
            String gameName = manifest.optString("name", pkg);
            int versionCode = manifest.getInt("version_code");
            String signer = manifest.getString("signer_sha256");
            if (!pkg.equals(expectedPackage)) {
                throw new IOException("Embedded package mismatch: " + pkg + " vs " + expectedPackage);
            }
            if (expectedSignerSha256 != null && !expectedSignerSha256.isEmpty()
                && !signer.equalsIgnoreCase(expectedSignerSha256)) {
                throw new IOException("Embedded signing identity mismatch");
            }
            JSONArray files = manifest.getJSONArray("files");
            long totalBytes = manifest.getLong("total_bytes");
            int totalFiles = manifest.getInt("total_files");
            if (files.length() != totalFiles || totalFiles <= 0 || totalFiles > NxPackSafety.MAX_DATA_FILES) {
                throw new IOException("Invalid embedded file count");
            }
            long requiredBytes = totalBytes + Math.max(256L << 20, totalBytes / 20L);
            if (availBytes >= 0 && availBytes < requiredBytes) {
                throw new IOException(String.format(
                    "Insufficient storage: need %.2f GB free, only %.2f GB available",
                    requiredBytes / (double) (1L << 30), availBytes / (double) (1L << 30)));
            }

            File stageDir = new File(stagingRoot, installId);
            if (!stageDir.mkdirs()) throw new IOException("Cannot create staging folder");
            writeStagingState(stagingRoot, installId, expectedPackage, versionCode, "standalone");

            Set<String> seen = new HashSet<String>(files.length() * 2);
            long copied = 0L;
            for (int i = 0; i < files.length(); i++) {
                if (cancel != null && cancel.get()) {
                    throw new NxPackZip64Reader.CancelledException("Preparation cancelled by user");
                }
                JSONObject rec = files.getJSONObject(i);
                String rel = rec.getString("path");
                long expSize = rec.getLong("size");
                String expSha = rec.getString("sha256");
                NxPackSafety.validateDataRelPath(rel);
                if (!NxPackSafety.isValidSha256(expSha) || expSize < 0) {
                    throw new IOException("Invalid embedded manifest entry: " + rel);
                }
                if (!seen.add(rel)) {
                    throw new IOException("Duplicate entry in embedded manifest: " + rel);
                }
                File outFile = NxPackSafety.safeResolve(stageDir, rel);
                File parent = outFile.getParentFile();
                if (parent != null && !parent.exists() && !parent.mkdirs()) {
                    throw new IOException("Cannot create directory: " + parent);
                }
                MessageDigest md = newSha256();
                long gotSize = 0L;
                try (InputStream in = assets.open(EMBEDDED_PREFIX + "/data/" + rel);
                     BufferedOutputStream out = new BufferedOutputStream(new FileOutputStream(outFile), 256 * 1024)) {
                    int n;
                    while ((n = in.read(buf)) >= 0) {
                        if (cancel != null && cancel.get()) {
                            throw new NxPackZip64Reader.CancelledException("Preparation cancelled by user");
                        }
                        out.write(buf, 0, n);
                        md.update(buf, 0, n);
                        gotSize += n;
                        copied += n;
                        if (gotSize > expSize || copied > totalBytes) {
                            throw new IOException("Embedded asset exceeded declared size: " + rel);
                        }
                        emitProgress(listener, "Preparing game data", copied, totalBytes, startNs, lastUiNs, false);
                    }
                }
                String gotSha = NxPackSafety.toHex(md.digest());
                if (gotSize != expSize || !gotSha.equals(expSha)) {
                    throw new IOException("Integrity check failed for embedded file: " + rel);
                }
                if ("env.txt".equals(rel) && NxPackSafety.hasDmSaveOverride(readTextFile(outFile))) {
                    throw new IOException("Save protection blocked DM_SAVE override in env.txt");
                }
            }
            if (!hasRewrittenModule(seen)) {
                throw new IOException("Embedded manifest is missing a rewritten module in mods/");
            }
            emitProgress(listener, "Finalizing setup", copied, totalBytes, startNs, lastUiNs, true);
            commitStaged(filesDir, stageDir, installId, pkg, titleId, versionCode, signer, totalFiles, totalBytes);
            deleteTree(stagingRoot);
            return new Result(installId, gameName, totalFiles, totalBytes);
        } catch (JSONException je) {
            deleteTree(stagingRoot);
            throw new IOException("Malformed embedded manifest: " + je.getMessage(), je);
        } catch (IOException | RuntimeException e) {
            deleteTree(stagingRoot);
            throw e;
        }
    }

    private static JSONObject parseAndValidateHeader(byte[] headerBytes, String expectedPackage,
                                                     String expectedSignerSha256) throws IOException, JSONException {
        JSONObject h = new JSONObject(new String(headerBytes, StandardCharsets.UTF_8));
        if (!NxPackSafety.FORMAT_NAME.equals(h.optString("format", ""))) {
            throw new IOException("Unsupported NXPack format: " + h.optString("format", ""));
        }
        if (h.optInt("format_version", -1) != NxPackSafety.FORMAT_VERSION) {
            throw new IOException("Unsupported NXPack version: " + h.optInt("format_version", -1));
        }
        String pkg = h.getString("package");
        String titleId = h.getString("title_id");
        String signer = h.getString("signer_sha256");
        String apkSha = h.getString("apk_sha256");
        if (!NxPackSafety.isValidPackageName(pkg) || !NxPackSafety.isValidTitleId(titleId)
            || !NxPackSafety.isValidSha256(signer) || !NxPackSafety.isValidSha256(apkSha)) {
            throw new IOException("Invalid identity fields in NXPack header");
        }
        if (expectedPackage != null && !expectedPackage.isEmpty() && !pkg.equals(expectedPackage)) {
            throw new IOException("Wrong game package: NXPack is for " + pkg + ", not " + expectedPackage);
        }
        if (expectedSignerSha256 != null && !expectedSignerSha256.isEmpty()
            && !signer.equalsIgnoreCase(expectedSignerSha256)) {
            throw new IOException("Signing certificate mismatch: refusing NXPack from another signing key");
        }
        int totalFiles = h.getInt("total_files");
        long totalBytes = h.getLong("total_bytes");
        if (totalFiles <= 0 || totalFiles > NxPackSafety.MAX_DATA_FILES
            || totalBytes < 0 || totalBytes > NxPackSafety.MAX_TOTAL_DATA_BYTES) {
            throw new IOException("Invalid data totals in NXPack header");
        }
        return h;
    }

    private static void verifyManifestMatchesStaged(JSONObject header, String headerSha256,
                                                    JSONObject manifest, Map<String, FileDigest> staged)
            throws IOException, JSONException {
        if (!headerSha256.equals(manifest.optString("header_sha256", ""))) {
            throw new IOException("NXPack manifest does not match header.json");
        }
        String[] strFields = {"format", "install_id", "package", "title_id", "signer_sha256", "apk_sha256"};
        for (String k : strFields) {
            if (!header.getString(k).equals(manifest.optString(k, ""))) {
                throw new IOException("NXPack manifest mismatch on field: " + k);
            }
        }
        if (header.getInt("format_version") != manifest.optInt("format_version", -1)
            || header.getInt("version_code") != manifest.optInt("version_code", -1)
            || header.getInt("total_files") != manifest.optInt("total_files", -1)
            || header.getLong("total_bytes") != manifest.optLong("total_bytes", -1L)) {
            throw new IOException("NXPack manifest numeric fields disagree with header.json");
        }
        JSONArray files = manifest.getJSONArray("files");
        if (files.length() != staged.size() || files.length() != header.getInt("total_files")) {
            throw new IOException("NXPack file count mismatch (" + staged.size() + " staged vs " + files.length() + " declared)");
        }
        long sumBytes = 0L;
        Set<String> checked = new HashSet<String>(files.length() * 2);
        for (int i = 0; i < files.length(); i++) {
            JSONObject rec = files.getJSONObject(i);
            String rel = rec.getString("path");
            long expSize = rec.getLong("size");
            String expSha = rec.getString("sha256");
            NxPackSafety.validateDataRelPath(rel);
            if (!checked.add(rel)) throw new IOException("Duplicate path in manifest.json: " + rel);
            FileDigest got = staged.get(rel);
            if (got == null) throw new IOException("Missing data file from NXPack: " + rel);
            if (got.size != expSize || !got.sha256.equals(expSha)) {
                throw new IOException("SHA-256 verification failed for: " + rel);
            }
            sumBytes += expSize;
        }
        if (sumBytes != header.getLong("total_bytes")) {
            throw new IOException("Manifest byte total disagrees with header.json");
        }
        if (!hasRewrittenModule(checked)) {
            throw new IOException("NXPack is missing a rewritten module in mods/");
        }
    }

    private static void commitStaged(File filesDir, File stageDir, String installId, String pkg,
                                     String titleId, int versionCode, String signerSha256,
                                     int totalFiles, long totalBytes) throws IOException, JSONException {
        File backup = new File(filesDir, BACKUP_DIR);
        deleteTree(backup);
        if (!backup.mkdirs()) throw new IOException("Cannot create rollback backup directory");

        // Preserve player's existing settings.txt if already present
        File existingSettings = new File(filesDir, "settings.txt");
        File stagedSettings = new File(stageDir, "settings.txt");
        if (existingSettings.isFile() && stagedSettings.isFile()) {
            stagedSettings.delete();
        }

        // Move currently owned directories/files to backup first
        for (String dirName : NxPackSafety.ALLOWED_DATA_DIRS) {
            File cur = new File(filesDir, dirName);
            if (cur.exists()) moveOrThrow(cur, new File(backup, dirName));
        }
        for (String fileName : NxPackSafety.ALLOWED_DATA_FILES) {
            if ("settings.txt".equals(fileName) && existingSettings.isFile()) continue;
            File cur = new File(filesDir, fileName);
            if (cur.exists()) moveOrThrow(cur, new File(backup, fileName));
        }

        // Move staged verified payload into filesDir; roll back on any failure
        try {
            File[] items = stageDir.listFiles();
            if (items != null) {
                for (File item : items) {
                    moveOrThrow(item, new File(filesDir, item.getName()));
                }
            }
            JSONObject marker = new JSONObject();
            marker.put("install_id", installId);
            marker.put("package", pkg);
            marker.put("title_id", titleId);
            marker.put("version_code", versionCode);
            marker.put("signer_sha256", signerSha256);
            marker.put("total_files", totalFiles);
            marker.put("total_bytes", totalBytes);
            marker.put("completed_at_ms", System.currentTimeMillis());
            File tmpMarker = new File(filesDir, COMPLETE_MARKER + ".tmp");
            writeTextFile(tmpMarker, marker.toString(2) + "\n");
            File dstMarker = new File(filesDir, COMPLETE_MARKER);
            if (dstMarker.exists()) dstMarker.delete();
            moveOrThrow(tmpMarker, dstMarker);
        } catch (IOException | RuntimeException e) {
            restoreBackup(filesDir, backup);
            throw e;
        }
        deleteTree(backup);
    }

    private static void restoreBackup(File filesDir, File backup) {
        File[] items = backup.listFiles();
        if (items == null) return;
        for (File item : items) {
            File dst = new File(filesDir, item.getName());
            if (dst.exists()) deleteTree(dst);
            item.renameTo(dst);
        }
        deleteTree(backup);
    }

    private static void moveOrThrow(File src, File dst) throws IOException {
        if (dst.exists()) deleteTree(dst);
        if (!src.renameTo(dst)) {
            throw new IOException("Atomic move failed: " + src.getName() + " -> " + dst);
        }
    }

    private static void writeStagingState(File stagingRoot, String installId, String pkg,
                                          int versionCode, String mode) throws IOException, JSONException {
        JSONObject st = new JSONObject();
        st.put("install_id", installId);
        st.put("package", pkg);
        st.put("version_code", versionCode);
        st.put("mode", mode);
        st.put("started_at_ms", System.currentTimeMillis());
        writeTextFile(new File(stagingRoot, "state.json"), st.toString(2) + "\n");
    }

    private static void emitProgress(Listener listener, String stage, long done, long total,
                                     long startNs, long[] lastUiNs, boolean force) {
        if (listener == null) return;
        long now = System.nanoTime();
        if (!force && now - lastUiNs[0] < 100_000_000L) return;   // max ~10 UI updates/sec
        lastUiNs[0] = now;
        long elapsedMs = Math.max(1L, (now - startNs) / 1_000_000L);
        long bps = (done * 1000L) / elapsedMs;
        listener.onStatus(stage, done, total, bps);
    }

    private static MessageDigest newSha256() throws IOException {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException e) { throw new IOException("SHA-256 unavailable", e); }
    }

    public static String sha256Bytes(byte[] data) throws IOException {
        MessageDigest md = newSha256();
        md.update(data);
        return NxPackSafety.toHex(md.digest());
    }

    private static String readTextFile(File f) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (FileInputStream in = new FileInputStream(f)) {
            byte[] b = new byte[8192];
            int n;
            while ((n = in.read(b)) >= 0) baos.write(b, 0, n);
        }
        return new String(baos.toByteArray(), StandardCharsets.UTF_8);
    }

    private static void writeTextFile(File f, String text) throws IOException {
        try (FileOutputStream out = new FileOutputStream(f)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
        }
    }

    private static JSONObject readJsonFile(File f) {
        if (!f.isFile()) return null;
        try { return new JSONObject(readTextFile(f)); }
        catch (Exception ignored) { return null; }
    }

    public static void deleteTree(File f) {
        if (f == null || !f.exists()) return;
        if (f.isDirectory()) {
            File[] kids = f.listFiles();
            if (kids != null) {
                for (File k : kids) deleteTree(k);
            }
        }
        f.delete();
    }
}
