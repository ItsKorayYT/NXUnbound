// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nxunbound.installer;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.net.Uri;
import android.os.Build;
import java.io.OutputStream;
import java.util.concurrent.atomic.AtomicBoolean;
import org.nx2a.NxPackZip64Reader;

/**
 * Process-scoped installation workflow controller for NXUnbound Installer.
 * Coordinates archive preview, integrity verification, PackageInstaller APK install,
 * scoped URI handoff to the target game's BootstrapActivity, cancellation, and cleanup.
 */
public final class InstallerSession {
    public enum State {
        EMPTY, LOADING, READY, VERIFYING, VERIFIED,
        STAGING_APK, WAITING_USER_INSTALL, HANDING_OFF_DATA, COMPLETE, CANCELLED, ERROR
    }

    public static final class UiState {
        public final State state;
        public final Uri sourceUri;
        public final NxPackInspector.Preview preview;
        public final String stage;
        public final long doneBytes;
        public final long totalBytes;
        public final long bytesPerSec;
        public final String message;
        public final Intent pendingConfirmIntent;
        public final Uri activeBridgeUri;

        UiState(State state, Uri sourceUri, NxPackInspector.Preview preview, String stage,
                long doneBytes, long totalBytes, long bytesPerSec, String message,
                Intent pendingConfirmIntent, Uri activeBridgeUri) {
            this.state = state;
            this.sourceUri = sourceUri;
            this.preview = preview;
            this.stage = stage;
            this.doneBytes = doneBytes;
            this.totalBytes = totalBytes;
            this.bytesPerSec = bytesPerSec;
            this.message = message;
            this.pendingConfirmIntent = pendingConfirmIntent;
            this.activeBridgeUri = activeBridgeUri;
        }
    }

    public interface Listener {
        void onState(UiState state);
    }

    private static final InstallerSession INSTANCE = new InstallerSession();
    public static InstallerSession get() { return INSTANCE; }

    private final Object lock = new Object();
    private UiState current = new UiState(State.EMPTY, null, null, "", 0, 0, 0, "", null, null);
    private AtomicBoolean cancelFlag = new AtomicBoolean(false);
    private int activeSessionId = -1;
    private Listener listener;

    private InstallerSession() {}

    public UiState attach(Listener l) {
        synchronized (lock) {
            this.listener = l;
            return current;
        }
    }

    public void detach(Listener l) {
        synchronized (lock) {
            if (this.listener == l) this.listener = null;
        }
    }

    public void loadUri(final Context appCtx, final Uri uri) {
        revokeActiveGrant();
        synchronized (lock) {
            cancelFlag.set(true);
            cancelFlag = new AtomicBoolean(false);
            publishLocked(new UiState(State.LOADING, uri, null, "Reading NXPack header", 0, 0, 0, "", null, null));
        }
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    NxPackInspector.Preview prev = NxPackInspector.readPreview(appCtx.getContentResolver(), uri);
                    publish(new UiState(State.READY, uri, prev, "Ready to install", 0, 0, 0, "", null, null));
                } catch (Exception e) {
                    String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                    publish(new UiState(State.ERROR, uri, null, "Invalid NXPack", 0, 0, 0, msg, null, null));
                }
            }
        }, "nxu-preview").start();
    }

    public void verifyIntegrity(final Context appCtx) {
        final Uri uri;
        final NxPackInspector.Preview prev;
        final AtomicBoolean cancel;
        synchronized (lock) {
            if (current.sourceUri == null || current.preview == null) return;
            uri = current.sourceUri;
            prev = current.preview;
            cancelFlag = new AtomicBoolean(false);
            cancel = cancelFlag;
            publishLocked(new UiState(State.VERIFYING, uri, prev, "Verifying archive", 0, prev.totalBytes + prev.apkSize, 0, "", null, null));
        }
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    NxPackInspector.verifyFull(appCtx.getContentResolver(), uri, cancel, new NxPackInspector.Progress() {
                        @Override public void onProgress(String stage, long done, long total, long bps) {
                            publish(new UiState(State.VERIFYING, uri, prev, stage, done, total, bps, "", null, null));
                        }
                    });
                    publish(new UiState(State.VERIFIED, uri, prev, "Integrity verified",
                        prev.totalBytes + prev.apkSize, prev.totalBytes + prev.apkSize, 0,
                        "All " + prev.totalFiles + " files and app.apk matched SHA-256.", null, null));
                } catch (NxPackZip64Reader.CancelledException ce) {
                    publish(new UiState(State.CANCELLED, uri, prev, "Verification cancelled", 0, 0, 0, "", null, null));
                } catch (Exception e) {
                    String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                    publish(new UiState(State.ERROR, uri, prev, "Integrity check failed", 0, 0, 0, msg, null, null));
                }
            }
        }, "nxu-verify").start();
    }

    public void startInstallApk(final Context appCtx) {
        final Uri uri;
        final NxPackInspector.Preview prev;
        final AtomicBoolean cancel;
        synchronized (lock) {
            if (current.sourceUri == null || current.preview == null) return;
            uri = current.sourceUri;
            prev = current.preview;
            cancelFlag = new AtomicBoolean(false);
            cancel = cancelFlag;
            publishLocked(new UiState(State.STAGING_APK, uri, prev, "Staging APK", 0, prev.apkSize, 0, "", null, null));
        }
        new Thread(new Runnable() {
            @Override public void run() {
                PackageInstaller pi = appCtx.getPackageManager().getPackageInstaller();
                PackageInstaller.Session session = null;
                int sessionId = -1;
                try {
                    PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(
                        PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                    params.setAppPackageName(prev.packageName);
                    params.setSize(prev.apkSize);
                    sessionId = pi.createSession(params);
                    synchronized (lock) { activeSessionId = sessionId; }
                    session = pi.openSession(sessionId);
                    try (OutputStream out = session.openWrite("app.apk", 0, prev.apkSize)) {
                        NxPackInspector.streamApk(appCtx.getContentResolver(), uri, prev, out, cancel,
                            new NxPackInspector.Progress() {
                                @Override public void onProgress(String stage, long done, long total, long bps) {
                                    publish(new UiState(State.STAGING_APK, uri, prev, stage, done, total, bps, "", null, null));
                                }
                            });
                        session.fsync(out);
                    }
                    Intent callback = new Intent(appCtx, InstallResultReceiver.class);
                    callback.setAction(InstallResultReceiver.ACTION_INSTALL_RESULT);
                    int piFlags = PendingIntent.FLAG_UPDATE_CURRENT
                        | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    PendingIntent pending = PendingIntent.getBroadcast(appCtx, sessionId, callback, piFlags);
                    publish(new UiState(State.WAITING_USER_INSTALL, uri, prev, "Confirm Android installation",
                        prev.apkSize, prev.apkSize, 0, "Confirm the Android package install prompt to continue.", null, null));
                    session.commit(pending.getIntentSender());
                    session.close();
                    session = null;
                } catch (NxPackZip64Reader.CancelledException ce) {
                    abandonQuietly(pi, session, sessionId);
                    publish(new UiState(State.CANCELLED, uri, prev, "Installation cancelled", 0, 0, 0, "", null, null));
                } catch (Exception e) {
                    abandonQuietly(pi, session, sessionId);
                    String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                    publish(new UiState(State.ERROR, uri, prev, "APK install failed", 0, 0, 0, msg, null, null));
                }
            }
        }, "nxu-install-apk").start();
    }

    public void onPackageInstallerResult(int status, String message, Intent confirmIntent) {
        synchronized (lock) {
            Uri uri = current.sourceUri;
            NxPackInspector.Preview prev = current.preview;
            if (prev == null || uri == null) return;
            if (status == PackageInstaller.STATUS_PENDING_USER_ACTION && confirmIntent != null) {
                publishLocked(new UiState(State.WAITING_USER_INSTALL, uri, prev, "Confirm Android installation",
                    prev.apkSize, prev.apkSize, 0, "Approve installing " + prev.name + ".", confirmIntent, null));
            } else if (status == PackageInstaller.STATUS_SUCCESS) {
                activeSessionId = -1;
                Uri bridge = NxPackBridgeProvider.registerGrant(uri, prev.packageName, prev.signerSha256);
                publishLocked(new UiState(State.HANDING_OFF_DATA, uri, prev, "Importing game data",
                    0, prev.totalBytes, 0, "APK installed. Handing off verified NXPack stream to " + prev.name + "…", null, bridge));
            } else if (status == PackageInstaller.STATUS_FAILURE_ABORTED) {
                activeSessionId = -1;
                publishLocked(new UiState(State.CANCELLED, uri, prev, "Installation cancelled",
                    0, 0, 0, "APK installation was cancelled.", null, null));
            } else {
                activeSessionId = -1;
                String err = (message != null && !message.isEmpty()) ? message : ("PackageInstaller error code " + status);
                if (status == PackageInstaller.STATUS_FAILURE_CONFLICT) {
                    err = "Package conflict (signing key mismatch or version downgrade). Saves were not deleted. " + err;
                } else if (status == PackageInstaller.STATUS_FAILURE_STORAGE) {
                    err = "Insufficient device storage to install APK. " + err;
                }
                publishLocked(new UiState(State.ERROR, uri, prev, "APK install failed", 0, 0, 0, err, null, null));
            }
        }
    }

    public void clearPendingConfirm() {
        synchronized (lock) {
            if (current.pendingConfirmIntent != null) {
                current = new UiState(current.state, current.sourceUri, current.preview, current.stage,
                    current.doneBytes, current.totalBytes, current.bytesPerSec, current.message, null, current.activeBridgeUri);
            }
        }
    }

    public void onDataImportFinished(boolean ok, String error) {
        synchronized (lock) {
            revokeActiveGrantLocked();
            Uri uri = current.sourceUri;
            NxPackInspector.Preview prev = current.preview;
            if (ok) {
                publishLocked(new UiState(State.COMPLETE, uri, prev, "Installation complete",
                    prev != null ? prev.totalBytes : 1, prev != null ? prev.totalBytes : 1, 0,
                    "Game APK and data installed and verified. Ready to play!", null, null));
            } else {
                String msg = (error != null && !error.isEmpty()) ? error : "Game data import did not complete.";
                publishLocked(new UiState(State.ERROR, uri, prev, "Data import failed", 0, 0, 0, msg, null, null));
            }
        }
    }

    public void cancel(Context appCtx) {
        synchronized (lock) {
            cancelFlag.set(true);
            if (activeSessionId >= 0) {
                try { appCtx.getPackageManager().getPackageInstaller().abandonSession(activeSessionId); }
                catch (Exception ignored) {}
                activeSessionId = -1;
            }
            revokeActiveGrantLocked();
        }
    }

    private void revokeActiveGrant() {
        synchronized (lock) { revokeActiveGrantLocked(); }
    }

    private void revokeActiveGrantLocked() {
        if (current.activeBridgeUri != null) {
            NxPackBridgeProvider.revokeGrant(current.activeBridgeUri);
        }
    }

    private static void abandonQuietly(PackageInstaller pi, PackageInstaller.Session s, int id) {
        try { if (s != null) s.abandon(); } catch (Exception ignored) {}
        try { if (id >= 0) pi.abandonSession(id); } catch (Exception ignored) {}
    }

    private void publish(UiState st) {
        Listener l;
        synchronized (lock) {
            current = st;
            l = listener;
        }
        if (l != null) l.onState(st);
    }

    private void publishLocked(UiState st) {
        current = st;
        if (listener != null) listener.onState(st);
    }
}
