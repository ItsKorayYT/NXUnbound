// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nxunbound.installer;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.content.pm.SigningInfo;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.FileNotFoundException;
import java.security.MessageDigest;
import java.util.Iterator;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.nx2a.NxPackSafety;

/**
 * Narrowly scoped, token-authenticated read-only proxy ContentProvider.
 *
 * Allows NXUnbound Installer to grant the installed game package read access to the user-selected
 * .nxpack content:// URI without copying multi-GB files or exposing any private files.
 * Every openFile() call verifies:
 *   1. Read-only mode ("r").
 *   2. Active, non-expired session token.
 *   3. Caller package name matches the exact target game package.
 *   4. Caller's installed APK signing certificate SHA-256 matches the NXPack's signer_sha256.
 */
public final class NxPackBridgeProvider extends ContentProvider {
    public static final String AUTHORITY = "org.nxunbound.installer.nxpack";
    private static final long SESSION_TTL_MS = 30L * 60L * 1000L;   // 30 minutes

    private static final class Grant {
        final Uri sourceUri;
        final String targetPackage;
        final String expectedSignerSha256;
        final long expiresAtMs;

        Grant(Uri sourceUri, String targetPackage, String expectedSignerSha256, long expiresAtMs) {
            this.sourceUri = sourceUri;
            this.targetPackage = targetPackage;
            this.expectedSignerSha256 = expectedSignerSha256;
            this.expiresAtMs = expiresAtMs;
        }
    }

    private static final ConcurrentHashMap<String, Grant> GRANTS = new ConcurrentHashMap<String, Grant>();

    public static Uri registerGrant(Uri sourceUri, String targetPackage, String expectedSignerSha256) {
        purgeExpired();
        String token = UUID.randomUUID().toString();
        GRANTS.put(token, new Grant(sourceUri, targetPackage, expectedSignerSha256.toLowerCase(),
            System.currentTimeMillis() + SESSION_TTL_MS));
        return Uri.parse("content://" + AUTHORITY + "/pack/" + token);
    }

    public static void revokeGrant(Uri bridgeUri) {
        if (bridgeUri == null) return;
        String token = tokenFrom(bridgeUri);
        if (token != null) GRANTS.remove(token);
    }

    private static void purgeExpired() {
        long now = System.currentTimeMillis();
        Iterator<Map.Entry<String, Grant>> it = GRANTS.entrySet().iterator();
        while (it.hasNext()) {
            if (it.next().getValue().expiresAtMs < now) it.remove();
        }
    }

    private static String tokenFrom(Uri uri) {
        if (uri == null || !AUTHORITY.equals(uri.getAuthority())) return null;
        java.util.List<String> segs = uri.getPathSegments();
        if (segs == null || segs.size() != 2 || !"pack".equals(segs.get(0))) return null;
        return segs.get(1);
    }

    private Grant authorizeCaller(Uri uri) {
        purgeExpired();
        String token = tokenFrom(uri);
        if (token == null) throw new SecurityException("Invalid NXPack bridge URI");
        Grant grant = GRANTS.get(token);
        if (grant == null || grant.expiresAtMs < System.currentTimeMillis()) {
            GRANTS.remove(token);
            throw new SecurityException("NXPack transfer session expired or revoked");
        }
        String callerPkg = getCallingPackage();
        Context ctx = getContext();
        if (ctx == null || callerPkg == null || !callerPkg.equals(grant.targetPackage)) {
            throw new SecurityException("Unauthorized caller package: " + callerPkg);
        }
        String callerSigner = installedSignerSha256(ctx.getPackageManager(), callerPkg);
        if (callerSigner == null || !callerSigner.equalsIgnoreCase(grant.expectedSignerSha256)) {
            throw new SecurityException("Caller signing certificate does not match authorized NXPack");
        }
        return grant;
    }

    static String installedSignerSha256(PackageManager pm, String pkg) {
        try {
            PackageInfo pi = pm.getPackageInfo(pkg, PackageManager.GET_SIGNING_CERTIFICATES);
            SigningInfo si = pi.signingInfo;
            if (si == null) return null;
            Signature[] sigs = si.hasMultipleSigners() ? si.getApkContentsSigners() : si.getSigningCertificateHistory();
            if (sigs == null || sigs.length == 0) return null;
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            md.update(sigs[0].toByteArray());
            return NxPackSafety.toHex(md.digest());
        } catch (Exception ignored) {
            return null;
        }
    }

    @Override public boolean onCreate() { return true; }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) {
            throw new SecurityException("NXPackBridgeProvider only permits read-only access");
        }
        Grant grant = authorizeCaller(uri);
        Context ctx = getContext();
        if (ctx == null) throw new FileNotFoundException("Provider context unavailable");
        return ctx.getContentResolver().openFileDescriptor(grant.sourceUri, "r");
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        authorizeCaller(uri);
        MatrixCursor mc = new MatrixCursor(new String[] { OpenableColumns.DISPLAY_NAME });
        mc.addRow(new Object[] { "game.nxpack" });
        return mc;
    }

    @Override public String getType(Uri uri) { return "application/x-nxpack"; }
    @Override public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String selection, String[] selectionArgs) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) { throw new UnsupportedOperationException(); }
}
