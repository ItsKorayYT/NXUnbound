// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nx2a;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

/** Strict untrusted-archive path and security checks shared by NXPack and Standalone imports. */
public final class NxPackSafety {
    public static final String FORMAT_NAME = "nxunbound-nxpack";
    public static final int FORMAT_VERSION = 1;
    public static final int MAX_REL_PATH_BYTES = 512;
    public static final int MAX_HEADER_BYTES = 64 * 1024;
    public static final int MAX_ARTWORK_BYTES = 8 * 1024 * 1024;
    public static final int MAX_MANIFEST_BYTES = 64 * 1024 * 1024;
    public static final long MAX_APK_BYTES = 256L * 1024L * 1024L;
    public static final int MAX_DATA_FILES = 250000;
    public static final long MAX_TOTAL_DATA_BYTES = 128L * 1024L * 1024L * 1024L;

    public static final Set<String> ALLOWED_TOP_ENTRIES = Collections.unmodifiableSet(new HashSet<String>(
        Arrays.asList("header.json", "artwork.png", "app.apk", "manifest.json")));
    public static final Set<String> ALLOWED_DATA_FILES = Collections.unmodifiableSet(new HashSet<String>(
        Arrays.asList("nx2a-data.json", "env.txt", "settings.txt", "shaders.dmsv",
                      "fpslock.tsv", "nintendo_ext.ttf", "standard.ttf")));
    public static final Set<String> ALLOWED_DATA_DIRS = Collections.unmodifiableSet(new HashSet<String>(
        Arrays.asList("mods", "RomFS", "aoc", "sysdata")));

    private static final String[] FORBIDDEN_EXTS = {
        ".nsp", ".nsz", ".xci", ".xcz", ".nca", ".keys", ".keystore", ".jks", ".p12", ".pem"
    };
    private static final Set<String> FORBIDDEN_NAMES = Collections.unmodifiableSet(new HashSet<String>(
        Arrays.asList("prod.keys", "title.keys", "signing-key.json", "probe-signing-key.json")));
    private static final Pattern DM_SAVE_RX = Pattern.compile("(?m)^\\s*DM_SAVE\\s*=");
    private static final Pattern HEX64_RX = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern TITLE_ID_RX = Pattern.compile("[0-9A-Fa-f]{16}");
    private static final Pattern PKG_RX = Pattern.compile("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+");

    private NxPackSafety() {}

    public static void validateArchivePath(String rel) throws IOException {
        if (rel == null || rel.isEmpty()) throw new IOException("Empty archive path");
        if (rel.indexOf('\0') >= 0 || rel.indexOf('\\') >= 0 || rel.startsWith("/") || rel.endsWith("/")) {
            throw new IOException("Unsafe archive path: " + rel);
        }
        if (rel.getBytes(StandardCharsets.UTF_8).length > MAX_REL_PATH_BYTES) {
            throw new IOException("Archive path exceeds maximum length: " + rel);
        }
        for (int i = 0; i < rel.length(); i++) {
            if (rel.charAt(i) < 32) throw new IOException("Control character in archive path: " + rel);
        }
        String[] parts = rel.split("/", -1);
        for (String part : parts) {
            if (part.isEmpty() || ".".equals(part) || "..".equals(part)) {
                throw new IOException("Path traversal segment in archive path: " + rel);
            }
        }
        String lowName = parts[parts.length - 1].toLowerCase(Locale.US);
        if (FORBIDDEN_NAMES.contains(lowName) || lowName.endsWith("-signing-key.json")) {
            throw new IOException("Forbidden key/credential file in archive: " + rel);
        }
        for (String ext : FORBIDDEN_EXTS) {
            if (lowName.endsWith(ext)) throw new IOException("Forbidden dump/key file in archive: " + rel);
        }
        String firstLow = parts[0].toLowerCase(Locale.US);
        if ("save".equals(firstLow) || "saves".equals(firstLow)) {
            throw new IOException("Personal save data is forbidden in archive: " + rel);
        }
    }

    public static void validateDataRelPath(String rel) throws IOException {
        validateArchivePath(rel);
        String[] parts = rel.split("/", -1);
        String top = parts[0];
        if (parts.length == 1) {
            if (!ALLOWED_DATA_FILES.contains(top)) {
                throw new IOException("Disallowed top-level data file: " + rel);
            }
        } else {
            if (!ALLOWED_DATA_DIRS.contains(top)) {
                throw new IOException("Disallowed top-level data directory: " + rel);
            }
            String secondLow = parts[1].toLowerCase(Locale.US);
            if ("save".equals(secondLow) || "saves".equals(secondLow)) {
                throw new IOException("Personal save directory is forbidden in data pack: " + rel);
            }
        }
    }

    public static boolean hasDmSaveOverride(String envText) {
        return envText != null && DM_SAVE_RX.matcher(envText).find();
    }

    public static boolean isValidSha256(String s) {
        return s != null && HEX64_RX.matcher(s).matches();
    }

    public static boolean isValidTitleId(String s) {
        return s != null && TITLE_ID_RX.matcher(s).matches();
    }

    public static boolean isValidPackageName(String s) {
        return s != null && PKG_RX.matcher(s).matches();
    }

    public static File safeResolve(File root, String rel) throws IOException {
        validateDataRelPath(rel);
        File target = new File(root, rel);
        String rootCanon = root.getCanonicalPath();
        String targetCanon = target.getCanonicalPath();
        if (!targetCanon.equals(rootCanon) && !targetCanon.startsWith(rootCanon + File.separator)) {
            throw new IOException("Resolved path escapes destination directory: " + rel);
        }
        return target;
    }

    public static String toHex(byte[] bytes) {
        char[] hex = "0123456789abcdef".toCharArray();
        char[] out = new char[bytes.length * 2];
        for (int i = 0; i < bytes.length; i++) {
            int v = bytes[i] & 0xFF;
            out[i * 2] = hex[v >>> 4];
            out[i * 2 + 1] = hex[v & 0x0F];
        }
        return new String(out);
    }
}
