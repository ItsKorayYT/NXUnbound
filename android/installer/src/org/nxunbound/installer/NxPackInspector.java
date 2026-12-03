// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nxunbound.installer;

import android.content.ContentResolver;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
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
import org.nx2a.NxPackSafety;
import org.nx2a.NxPackZip64Reader;

/** Streaming preview, full SHA-256 verification, and APK extraction for .nxpack URIs. */
public final class NxPackInspector {
    public static final class Preview {
        public final String installId;
        public final String packageName;
        public final String titleId;
        public final String name;
        public final String gameVersion;
        public final String displayVersion;
        public final int versionCode;
        public final String signerSha256;
        public final long apkSize;
        public final String apkSha256;
        public final int totalFiles;
        public final long totalBytes;
        public final String headerSha256;
        public final Bitmap artwork;

        Preview(String installId, String packageName, String titleId, String name,
                String gameVersion, String displayVersion, int versionCode,
                String signerSha256, long apkSize, String apkSha256,
                int totalFiles, long totalBytes, String headerSha256, Bitmap artwork) {
            this.installId = installId;
            this.packageName = packageName;
            this.titleId = titleId;
            this.name = name;
            this.gameVersion = gameVersion;
            this.displayVersion = displayVersion;
            this.versionCode = versionCode;
            this.signerSha256 = signerSha256;
            this.apkSize = apkSize;
            this.apkSha256 = apkSha256;
            this.totalFiles = totalFiles;
            this.totalBytes = totalBytes;
            this.headerSha256 = headerSha256;
            this.artwork = artwork;
        }
    }

    public interface Progress {
        void onProgress(String stage, long done, long total, long bps);
    }

    private NxPackInspector() {}

    /** Fast O(1) preview: reads only header.json and optional artwork.png from offset 0. */
    public static Preview readPreview(ContentResolver cr, Uri uri) throws IOException {
        try (InputStream raw = cr.openInputStream(uri)) {
            if (raw == null) throw new IOException("Cannot open selected file");
            try (NxPackZip64Reader zip = new NxPackZip64Reader(raw)) {
                NxPackZip64Reader.Entry e0 = zip.nextEntry();
                if (e0 == null || !"header.json".equals(e0.name)) {
                    throw new IOException("Not a valid NXPack archive (header.json must be first)");
                }
                byte[] headerBytes = zip.readEntryBytes(NxPackSafety.MAX_HEADER_BYTES, null);
                String headerSha = sha256(headerBytes);
                JSONObject h = validateHeader(headerBytes);
                Bitmap art = null;
                if (h.optBoolean("has_artwork", false)) {
                    NxPackZip64Reader.Entry e1 = zip.nextEntry();
                    if (e1 != null && "artwork.png".equals(e1.name)) {
                        byte[] artBytes = zip.readEntryBytes(NxPackSafety.MAX_ARTWORK_BYTES, null);
                        if (!sha256(artBytes).equals(h.optString("artwork_sha256", ""))) {
                            throw new IOException("NXPack artwork.png integrity check failed");
                        }
                        art = BitmapFactory.decodeByteArray(artBytes, 0, artBytes.length);
                    }
                }
                return new Preview(
                    h.getString("install_id"),
                    h.getString("package"),
                    h.getString("title_id"),
                    h.getString("name"),
                    h.getString("game_version"),
                    h.optString("display_version", h.getString("game_version")),
                    h.getInt("version_code"),
                    h.getString("signer_sha256"),
                    h.getLong("apk_size"),
                    h.getString("apk_sha256"),
                    h.getInt("total_files"),
                    h.getLong("total_bytes"),
                    headerSha,
                    art
                );
            }
        } catch (JSONException je) {
            throw new IOException("Malformed NXPack header: " + je.getMessage(), je);
        }
    }

    /** Stream app.apk directly into PackageInstaller Session OutputStream, verifying SHA-256 before commit. */
    public static void streamApk(ContentResolver cr, Uri uri, Preview preview, OutputStream dest,
                                 AtomicBoolean cancel, Progress progress) throws IOException {
        byte[] buf = new byte[1 << 20];
        long startNs = System.nanoTime();
        final long[] done = new long[] { 0L };
        final long[] lastUi = new long[] { 0L };
        try (InputStream raw = cr.openInputStream(uri)) {
            if (raw == null) throw new IOException("Cannot open NXPack URI");
            try (NxPackZip64Reader zip = new NxPackZip64Reader(raw)) {
                NxPackZip64Reader.Entry e;
                while ((e = zip.nextEntry()) != null) {
                    if ("app.apk".equals(e.name)) {
                        if (e.size != preview.apkSize) {
                            throw new IOException("Embedded app.apk size mismatch");
                        }
                        MessageDigest md = newSha256();
                        zip.copyEntry(dest, md, buf, cancel, new NxPackZip64Reader.ByteCounter() {
                            @Override public void onBytes(int count) {
                                done[0] += count;
                                emit(progress, "Staging APK", done[0], preview.apkSize, startNs, lastUi, false);
                            }
                        });
                        String gotSha = NxPackSafety.toHex(md.digest());
                        if (!gotSha.equals(preview.apkSha256)) {
                            throw new IOException("Embedded app.apk SHA-256 verification failed");
                        }
                        emit(progress, "Staging APK", done[0], preview.apkSize, startNs, lastUi, true);
                        return;
                    }
                    zip.skipEntry(buf, cancel);
                }
            }
        }
        throw new IOException("NXPack is missing app.apk");
    }

    /** Full streaming integrity check of every entry in the NXPack against trailing manifest.json. */
    public static void verifyFull(ContentResolver cr, Uri uri, AtomicBoolean cancel, Progress progress) throws IOException {
        byte[] buf = new byte[1 << 20];
        long startNs = System.nanoTime();
        final long[] done = new long[] { 0L };
        final long[] lastUi = new long[] { 0L };
        try (InputStream raw = cr.openInputStream(uri)) {
            if (raw == null) throw new IOException("Cannot open NXPack URI");
            try (NxPackZip64Reader zip = new NxPackZip64Reader(raw)) {
                NxPackZip64Reader.Entry first = zip.nextEntry();
                if (first == null || !"header.json".equals(first.name)) {
                    throw new IOException("Invalid NXPack: header.json must be first");
                }
                byte[] headerBytes = zip.readEntryBytes(NxPackSafety.MAX_HEADER_BYTES, cancel);
                String headerSha = sha256(headerBytes);
                JSONObject h = validateHeader(headerBytes);
                final long totalWork = h.getLong("apk_size") + h.getLong("total_bytes");
                int expectedFiles = h.getInt("total_files");
                long expectedDataBytes = h.getLong("total_bytes");

                Map<String, long[]> sizes = new HashMap<String, long[]>(Math.min(expectedFiles * 2, 16384));
                Map<String, String> hashes = new HashMap<String, String>(Math.min(expectedFiles * 2, 16384));
                boolean sawApk = false;
                JSONObject manifest = null;
                long dataBytes = 0L;

                NxPackZip64Reader.Entry e;
                while ((e = zip.nextEntry()) != null) {
                    if ("artwork.png".equals(e.name)) {
                        byte[] art = zip.readEntryBytes(NxPackSafety.MAX_ARTWORK_BYTES, cancel);
                        if (!sha256(art).equals(h.optString("artwork_sha256", ""))) {
                            throw new IOException("artwork.png SHA-256 mismatch");
                        }
                    } else if ("app.apk".equals(e.name)) {
                        if (e.size != h.getLong("apk_size")) throw new IOException("app.apk size mismatch");
                        MessageDigest md = newSha256();
                        zip.copyEntry(null, md, buf, cancel, new NxPackZip64Reader.ByteCounter() {
                            @Override public void onBytes(int count) {
                                done[0] += count;
                                emit(progress, "Verifying archive", done[0], totalWork, startNs, lastUi, false);
                            }
                        });
                        if (!NxPackSafety.toHex(md.digest()).equals(h.getString("apk_sha256"))) {
                            throw new IOException("app.apk SHA-256 mismatch");
                        }
                        sawApk = true;
                    } else if ("manifest.json".equals(e.name)) {
                        byte[] mb = zip.readEntryBytes(NxPackSafety.MAX_MANIFEST_BYTES, cancel);
                        manifest = new JSONObject(new String(mb, StandardCharsets.UTF_8));
                    } else if (e.name.startsWith("data/")) {
                        if (manifest != null) throw new IOException("Data entry after manifest.json");
                        String rel = e.name.substring(5);
                        NxPackSafety.validateDataRelPath(rel);
                        dataBytes += e.size;
                        if (dataBytes > expectedDataBytes) throw new IOException("Data exceeds declared total_bytes");
                        MessageDigest md = newSha256();
                        zip.copyEntry(null, md, buf, cancel, new NxPackZip64Reader.ByteCounter() {
                            @Override public void onBytes(int count) {
                                done[0] += count;
                                emit(progress, "Verifying archive", done[0], totalWork, startNs, lastUi, false);
                            }
                        });
                        sizes.put(rel, new long[] { e.size });
                        hashes.put(rel, NxPackSafety.toHex(md.digest()));
                    } else {
                        throw new IOException("Unexpected NXPack entry: " + e.name);
                    }
                }
                if (!sawApk) throw new IOException("NXPack is missing app.apk");
                if (manifest == null) throw new IOException("NXPack is missing trailing manifest.json");
                if (!headerSha.equals(manifest.optString("header_sha256", ""))) {
                    throw new IOException("manifest.json header_sha256 mismatch");
                }
                JSONArray files = manifest.getJSONArray("files");
                if (files.length() != expectedFiles || files.length() != hashes.size()) {
                    throw new IOException("Archive file count disagrees with manifest.json");
                }
                Set<String> seen = new HashSet<String>(files.length() * 2);
                for (int i = 0; i < files.length(); i++) {
                    JSONObject rec = files.getJSONObject(i);
                    String rel = rec.getString("path");
                    long sz = rec.getLong("size");
                    String sha = rec.getString("sha256");
                    if (!seen.add(rel)) throw new IOException("Duplicate manifest path: " + rel);
                    long[] gotSz = sizes.get(rel);
                    String gotSha = hashes.get(rel);
                    if (gotSz == null || gotSz[0] != sz || !sha.equals(gotSha)) {
                        throw new IOException("Corrupted file in NXPack: " + rel);
                    }
                }
                emit(progress, "Archive verified", totalWork, totalWork, startNs, lastUi, true);
            }
        } catch (JSONException je) {
            throw new IOException("Malformed NXPack JSON: " + je.getMessage(), je);
        }
    }

    private static JSONObject validateHeader(byte[] bytes) throws IOException, JSONException {
        JSONObject h = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
        if (!NxPackSafety.FORMAT_NAME.equals(h.optString("format", ""))
            || h.optInt("format_version", -1) != NxPackSafety.FORMAT_VERSION) {
            throw new IOException("Unsupported NXPack format or version");
        }
        if (!NxPackSafety.isValidPackageName(h.optString("package", ""))
            || !NxPackSafety.isValidTitleId(h.optString("title_id", ""))
            || !NxPackSafety.isValidSha256(h.optString("signer_sha256", ""))
            || !NxPackSafety.isValidSha256(h.optString("apk_sha256", ""))) {
            throw new IOException("Invalid package or integrity fields in header.json");
        }
        long apkSize = h.optLong("apk_size", -1L);
        int files = h.optInt("total_files", -1);
        long totalBytes = h.optLong("total_bytes", -1L);
        if (apkSize <= 0 || apkSize > NxPackSafety.MAX_APK_BYTES
            || files <= 0 || files > NxPackSafety.MAX_DATA_FILES
            || totalBytes < 0 || totalBytes > NxPackSafety.MAX_TOTAL_DATA_BYTES) {
            throw new IOException("Out-of-bounds sizes in NXPack header");
        }
        return h;
    }

    private static void emit(Progress p, String stage, long done, long total, long startNs, long[] lastUi, boolean force) {
        if (p == null) return;
        long now = System.nanoTime();
        if (!force && now - lastUi[0] < 100_000_000L) return;
        lastUi[0] = now;
        long ms = Math.max(1L, (now - startNs) / 1_000_000L);
        p.onProgress(stage, done, total, (done * 1000L) / ms);
    }

    private static MessageDigest newSha256() throws IOException {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException e) { throw new IOException("SHA-256 unavailable", e); }
    }

    private static String sha256(byte[] data) throws IOException {
        MessageDigest md = newSha256();
        md.update(data);
        return NxPackSafety.toHex(md.digest());
    }
}
