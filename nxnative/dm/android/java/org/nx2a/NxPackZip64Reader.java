// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nx2a;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Bounded-memory, ZIP64-capable streaming reader for ZIP_STORED .nxpack archives.
 * Works directly over any InputStream (including Android ContentResolver content:// URIs)
 * without copying multi-GB archives to temporary storage and without allowing decompression bombs.
 */
public final class NxPackZip64Reader implements AutoCloseable {
    private static final int SIG_LFH = 0x04034b50;
    private static final int SIG_CDH = 0x02014b50;
    private static final int SIG_EOCD = 0x06054b50;
    private static final int SIG_ZIP64_EOCD = 0x06064b50;

    public static final class Entry {
        public final String name;
        public final long size;
        public final long crc32;

        Entry(String name, long size, long crc32) {
            this.name = name;
            this.size = size;
            this.crc32 = crc32;
        }
    }

    public interface ByteCounter {
        void onBytes(int count);
    }

    private final BufferedInputStream in;
    private final Set<String> seenNames = new HashSet<String>();
    private boolean finished = false;
    private long currentRemaining = 0;

    public NxPackZip64Reader(InputStream raw) {
        this.in = (raw instanceof BufferedInputStream)
            ? (BufferedInputStream) raw
            : new BufferedInputStream(raw, 256 * 1024);
    }

    public Entry nextEntry() throws IOException {
        if (finished) return null;
        if (currentRemaining != 0) {
            throw new IOException("Previous entry was not fully consumed or skipped");
        }
        byte[] sigBuf = new byte[4];
        int r = readUpTo(sigBuf, 0, 4);
        if (r == 0) {
            finished = true;
            return null;
        }
        if (r < 4) throw new EOFException("Truncated ZIP signature");
        int sig = le32(sigBuf, 0);
        if (sig == SIG_CDH || sig == SIG_EOCD || sig == SIG_ZIP64_EOCD) {
            finished = true;
            return null;
        }
        if (sig != SIG_LFH) {
            throw new IOException(String.format("Invalid ZIP local file header signature: 0x%08x", sig));
        }

        byte[] hdr = new byte[26];
        readFully(hdr, 0, 26);
        int flags = le16(hdr, 2);
        int method = le16(hdr, 4);
        long crc32 = le32u(hdr, 10);
        long compSize = le32u(hdr, 14);
        long uncompSize = le32u(hdr, 18);
        int nameLen = le16(hdr, 22);
        int extraLen = le16(hdr, 24);

        if ((flags & 0x0001) != 0) {
            throw new IOException("Encrypted ZIP entries are not supported in NXPack");
        }
        if ((flags & 0x0008) != 0) {
            throw new IOException("Streaming data-descriptor entries without known size are forbidden in NXPack");
        }
        if (method != 0) {
            throw new IOException("Compressed entry method " + method + " is forbidden in NXPack (ZIP_STORED required)");
        }
        if (nameLen <= 0 || nameLen > NxPackSafety.MAX_REL_PATH_BYTES) {
            throw new IOException("Invalid ZIP entry name length: " + nameLen);
        }

        byte[] nameBytes = new byte[nameLen];
        readFully(nameBytes, 0, nameLen);
        String name = new String(nameBytes, StandardCharsets.UTF_8);

        byte[] extra = extraLen > 0 ? new byte[extraLen] : new byte[0];
        if (extraLen > 0) readFully(extra, 0, extraLen);

        boolean needUncomp64 = (uncompSize == 0xFFFFFFFFL);
        boolean needComp64 = (compSize == 0xFFFFFFFFL);
        if (needUncomp64 || needComp64) {
            long[] z64 = parseZip64Extra(extra, needUncomp64, needComp64);
            if (needUncomp64) uncompSize = z64[0];
            if (needComp64) compSize = z64[1];
        }
        if (uncompSize < 0 || compSize < 0 || uncompSize != compSize) {
            throw new IOException("Invalid or mismatched ZIP entry sizes for " + name);
        }
        if (uncompSize > NxPackSafety.MAX_TOTAL_DATA_BYTES) {
            throw new IOException("Entry size exceeds safety limit: " + name);
        }

        NxPackSafety.validateArchivePath(name);
        if (!seenNames.add(name)) {
            throw new IOException("Duplicate archive entry: " + name);
        }

        currentRemaining = uncompSize;
        return new Entry(name, uncompSize, crc32);
    }

    public byte[] readEntryBytes(int maxAllowed, AtomicBoolean cancel) throws IOException {
        if (currentRemaining > maxAllowed) {
            throw new IOException("Entry size " + currentRemaining + " exceeds limit " + maxAllowed);
        }
        ByteArrayOutputStream baos = new ByteArrayOutputStream((int) currentRemaining);
        byte[] buf = new byte[Math.min(65536, Math.max(1024, (int) currentRemaining))];
        copyEntry(baos, null, buf, cancel, null);
        return baos.toByteArray();
    }

    public void copyEntry(OutputStream out, MessageDigest digest, byte[] buf,
                          AtomicBoolean cancel, ByteCounter counter) throws IOException {
        while (currentRemaining > 0) {
            if (cancel != null && cancel.get()) {
                throw new CancelledException("Operation cancelled");
            }
            int want = (int) Math.min(buf.length, currentRemaining);
            int n = in.read(buf, 0, want);
            if (n < 0) throw new EOFException("Unexpected EOF inside archive entry");
            if (out != null) out.write(buf, 0, n);
            if (digest != null) digest.update(buf, 0, n);
            currentRemaining -= n;
            if (counter != null) counter.onBytes(n);
        }
    }

    public void skipEntry(byte[] buf, AtomicBoolean cancel) throws IOException {
        copyEntry(null, null, buf, cancel, null);
    }

    private static long[] parseZip64Extra(byte[] extra, boolean needUncomp, boolean needComp) throws IOException {
        int pos = 0;
        while (pos + 4 <= extra.length) {
            int id = le16(extra, pos);
            int sz = le16(extra, pos + 2);
            pos += 4;
            if (pos + sz > extra.length) throw new IOException("Truncated ZIP extra field");
            if (id == 0x0001) {
                int p = pos;
                long uncomp = -1;
                long comp = -1;
                if (needUncomp) {
                    if (p + 8 > pos + sz) throw new IOException("Truncated ZIP64 uncompressed size");
                    uncomp = le64(extra, p);
                    p += 8;
                }
                if (needComp) {
                    if (p + 8 > pos + sz) throw new IOException("Truncated ZIP64 compressed size");
                    comp = le64(extra, p);
                }
                return new long[] { uncomp, comp };
            }
            pos += sz;
        }
        throw new IOException("Missing ZIP64 extra field for 64-bit entry size");
    }

    private int readUpTo(byte[] b, int off, int len) throws IOException {
        int total = 0;
        while (total < len) {
            int n = in.read(b, off + total, len - total);
            if (n < 0) break;
            total += n;
        }
        return total;
    }

    private void readFully(byte[] b, int off, int len) throws IOException {
        if (readUpTo(b, off, len) != len) throw new EOFException("Unexpected EOF reading ZIP header");
    }

    private static int le16(byte[] b, int o) {
        return (b[o] & 0xFF) | ((b[o + 1] & 0xFF) << 8);
    }

    private static int le32(byte[] b, int o) {
        return (b[o] & 0xFF) | ((b[o + 1] & 0xFF) << 8) | ((b[o + 2] & 0xFF) << 16) | ((b[o + 3] & 0xFF) << 24);
    }

    private static long le32u(byte[] b, int o) {
        return le32(b, o) & 0xFFFFFFFFL;
    }

    private static long le64(byte[] b, int o) {
        return (le32u(b, o)) | (le32u(b, o + 4) << 32);
    }

    @Override
    public void close() throws IOException {
        in.close();
    }

    public static final class CancelledException extends IOException {
        public CancelledException(String msg) { super(msg); }
    }
}
