// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nx2a;

import android.content.ContentResolver;
import android.content.res.AssetManager;
import android.net.Uri;
import android.os.StatFs;
import java.io.File;
import java.io.InputStream;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Process-scoped coordinator for active game data import/extraction.
 * Survives Activity destruction/recreation (rotation, split screen) cleanly without
 * duplicating work or corrupting staged data.
 */
public final class ImportCoordinator {
    public enum Phase { IDLE, RUNNING, DONE, CANCELLED, ERROR }

    public static final class Snapshot {
        public final Phase phase;
        public final String stage;
        public final long doneBytes;
        public final long totalBytes;
        public final long bytesPerSec;
        public final String error;
        public final boolean launchedFromInstaller;

        Snapshot(Phase phase, String stage, long doneBytes, long totalBytes,
                 long bytesPerSec, String error, boolean launchedFromInstaller) {
            this.phase = phase;
            this.stage = stage;
            this.doneBytes = doneBytes;
            this.totalBytes = totalBytes;
            this.bytesPerSec = bytesPerSec;
            this.error = error;
            this.launchedFromInstaller = launchedFromInstaller;
        }
    }

    public interface Observer {
        void onSnapshot(Snapshot snap);
    }

    private static final ImportCoordinator INSTANCE = new ImportCoordinator();
    public static ImportCoordinator get() { return INSTANCE; }

    private final Object lock = new Object();
    private Snapshot current = new Snapshot(Phase.IDLE, "", 0, 0, 0, "", false);
    private AtomicBoolean cancelFlag = new AtomicBoolean(false);
    private Observer observer;

    private ImportCoordinator() {}

    public Snapshot attach(Observer obs) {
        synchronized (lock) {
            this.observer = obs;
            return current;
        }
    }

    public void detach(Observer obs) {
        synchronized (lock) {
            if (this.observer == obs) this.observer = null;
        }
    }

    public boolean isRunning() {
        synchronized (lock) {
            return current.phase == Phase.RUNNING;
        }
    }

    public void cancel() {
        synchronized (lock) {
            cancelFlag.set(true);
        }
    }

    public void resetIfNotRunning() {
        synchronized (lock) {
            if (current.phase != Phase.RUNNING) {
                current = new Snapshot(Phase.IDLE, "", 0, 0, 0, "", false);
            }
        }
    }

    public void startStandalone(final AssetManager assets, final File filesDir,
                                final String pkg, final String signerSha256) {
        synchronized (lock) {
            if (current.phase == Phase.RUNNING) return;
            cancelFlag = new AtomicBoolean(false);
            publishLocked(new Snapshot(Phase.RUNNING, "Preparing game data", 0, 0, 0, "", false));
        }
        final AtomicBoolean cancel = cancelFlag;
        Thread t = new Thread(new Runnable() {
            @Override public void run() {
                try {
                    long avail = availableBytes(filesDir);
                    DataInstaller.importFromAssets(assets, filesDir, pkg, signerSha256, avail, cancel,
                        new DataInstaller.Listener() {
                            @Override public void onStatus(String stage, long done, long total, long bps) {
                                publish(new Snapshot(Phase.RUNNING, stage, done, total, bps, "", false));
                            }
                        });
                    publish(new Snapshot(Phase.DONE, "Ready to launch", 1, 1, 0, "", false));
                } catch (NxPackZip64Reader.CancelledException ce) {
                    publish(new Snapshot(Phase.CANCELLED, "Preparation cancelled", 0, 0, 0, "", false));
                } catch (Exception e) {
                    String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                    publish(new Snapshot(Phase.ERROR, "Preparation failed", 0, 0, 0, msg, false));
                }
            }
        }, "nxu-standalone-extract");
        t.start();
    }

    public void startNxPack(final ContentResolver resolver, final Uri uri, final File filesDir,
                            final String pkg, final String signerSha256, final boolean fromInstaller) {
        synchronized (lock) {
            if (current.phase == Phase.RUNNING) return;
            cancelFlag = new AtomicBoolean(false);
            publishLocked(new Snapshot(Phase.RUNNING, "Opening NXPack archive", 0, 0, 0, "", fromInstaller));
        }
        final AtomicBoolean cancel = cancelFlag;
        Thread t = new Thread(new Runnable() {
            @Override public void run() {
                try {
                    long avail = availableBytes(filesDir);
                    try (InputStream in = resolver.openInputStream(uri)) {
                        if (in == null) throw new IllegalStateException("Cannot open NXPack URI");
                        DataInstaller.importFromNxPack(in, filesDir, pkg, signerSha256, avail, cancel,
                            new DataInstaller.Listener() {
                                @Override public void onStatus(String stage, long done, long total, long bps) {
                                    publish(new Snapshot(Phase.RUNNING, stage, done, total, bps, "", fromInstaller));
                                }
                            });
                    }
                    publish(new Snapshot(Phase.DONE, "Import complete", 1, 1, 0, "", fromInstaller));
                } catch (NxPackZip64Reader.CancelledException ce) {
                    publish(new Snapshot(Phase.CANCELLED, "Import cancelled", 0, 0, 0, "", fromInstaller));
                } catch (Exception e) {
                    String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                    publish(new Snapshot(Phase.ERROR, "Import failed", 0, 0, 0, msg, fromInstaller));
                }
            }
        }, "nxu-nxpack-import");
        t.start();
    }

    private void publish(Snapshot snap) {
        Observer obs;
        synchronized (lock) {
            current = snap;
            obs = observer;
        }
        if (obs != null) obs.onSnapshot(snap);
    }

    private void publishLocked(Snapshot snap) {
        current = snap;
        if (observer != null) observer.onSnapshot(snap);
    }

    private static long availableBytes(File dir) {
        try {
            File target = dir;
            while (target != null && !target.exists()) target = target.getParentFile();
            if (target == null) return -1L;
            StatFs sf = new StatFs(target.getAbsolutePath());
            return sf.getAvailableBytes();
        } catch (Exception ignored) {
            return -1L;
        }
    }
}
