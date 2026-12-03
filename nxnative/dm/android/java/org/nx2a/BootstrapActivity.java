// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nx2a;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.content.pm.SigningInfo;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.File;
import java.util.Locale;

/**
 * Shared first-launch setup Activity for every NXUnbound game APK.
 *
 * Fast path (already installed): immediately launches the configured NativeActivity host and
 * calls finish(), adding zero ongoing gameplay overhead.
 *
 * Setup path:
 *   1. Standalone APK mode -> automatically extracts verified embedded assets with progress UI.
 *   2. Authorized NXPack import (org.nxunbound.action.IMPORT_NXPACK) -> authenticates package and
 *      signing certificate, streams game data over content:// URI, and commits atomically.
 *   3. Missing data fallback -> presents a branded setup screen allowing manual .nxpack selection
 *      via Android's system file picker (SAF).
 */
public final class BootstrapActivity extends Activity implements ImportCoordinator.Observer {
    public static final String ACTION_IMPORT_NXPACK = "org.nxunbound.action.IMPORT_NXPACK";
    public static final String EXTRA_ERROR = "org.nxunbound.extra.ERROR";
    private static final int REQ_PICK_NXPACK = 4101;

    private static final int BG_CANVAS = Color.parseColor("#0A0A0F");
    private static final int BG_SURFACE = Color.parseColor("#12121A");
    private static final int BG_ELEVATED = Color.parseColor("#191924");
    private static final int BORDER_SUBTLE = Color.parseColor("#262638");
    private static final int ACCENT = Color.parseColor("#8B5CF6");
    private static final int ACCENT_SOFT = Color.parseColor("#A78BFA");
    private static final int TEXT_PRIMARY = Color.parseColor("#F4F4F8");
    private static final int TEXT_MUTED = Color.parseColor("#9CA3AF");
    private static final int COLOR_WARN = Color.parseColor("#FBBF24");
    private static final int COLOR_ERR = Color.parseColor("#EF4444");
    private static final int COLOR_OK = Color.parseColor("#22C55E");

    private TextView statusTitle;
    private TextView statusDetail;
    private TextView metricsText;
    private ProgressBar progressBar;
    private Button primaryBtn;
    private Button cancelBtn;
    private boolean launchedHost = false;
    private boolean standaloneMode = false;
    private boolean recoveredAbandoned = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        super.onCreate(savedInstanceState);

        File filesDir = getExternalFilesDir(null);
        boolean isImportIntent = isImportIntent(getIntent());
        standaloneMode = DataInstaller.readEmbeddedManifest(getAssets()) != null;

        // Fast path: when data is already complete and no import was requested, launch game immediately!
        if (!isImportIntent && !ImportCoordinator.get().isRunning()
            && DataInstaller.isDataReady(filesDir, getAssets())) {
            launchHostAndFinish();
            return;
        }

        if (!ImportCoordinator.get().isRunning()) {
            recoveredAbandoned = DataInstaller.recoverInterruptedState(filesDir);
        }

        buildUi();
        ImportCoordinator.Snapshot snap = ImportCoordinator.get().attach(this);
        if (snap.phase == ImportCoordinator.Phase.RUNNING) {
            renderSnapshot(snap);
            return;
        }
        ImportCoordinator.get().resetIfNotRunning();

        if (isImportIntent) {
            startImportFromUri(getIntent().getData(), true);
        } else if (standaloneMode) {
            ImportCoordinator.get().startStandalone(getAssets(), filesDir, getPackageName(), ownSignerSha256());
        } else {
            showManualFallback();
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (isImportIntent(intent) && !ImportCoordinator.get().isRunning()) {
            ImportCoordinator.get().resetIfNotRunning();
            startImportFromUri(intent.getData(), true);
        }
    }

    @Override
    protected void onDestroy() {
        ImportCoordinator.get().detach(this);
        super.onDestroy();
    }

    private boolean isImportIntent(Intent intent) {
        return intent != null && ACTION_IMPORT_NXPACK.equals(intent.getAction()) && intent.getData() != null;
    }

    private void startImportFromUri(Uri uri, boolean fromInstaller) {
        if (uri == null) {
            showError("No NXPack file URI was provided.", fromInstaller);
            return;
        }
        File filesDir = getExternalFilesDir(null);
        ImportCoordinator.get().startNxPack(getContentResolver(), uri, filesDir,
            getPackageName(), ownSignerSha256(), fromInstaller);
    }

    private void openFilePicker() {
        Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        pick.addCategory(Intent.CATEGORY_OPENABLE);
        pick.setType("*/*");
        pick.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        try {
            startActivityForResult(pick, REQ_PICK_NXPACK);
        } catch (Exception e) {
            showError("System file picker is unavailable: " + e.getMessage(), false);
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_PICK_NXPACK && resultCode == RESULT_OK && data != null && data.getData() != null) {
            Uri uri = data.getData();
            try {
                getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Exception ignored) {
                // Non-persistable URI is still readable for this session
            }
            startImportFromUri(uri, false);
        }
    }

    @Override
    public void onSnapshot(final ImportCoordinator.Snapshot snap) {
        runOnUiThread(new Runnable() {
            @Override public void run() {
                if (!isFinishing()) renderSnapshot(snap);
            }
        });
    }

    private void renderSnapshot(ImportCoordinator.Snapshot snap) {
        switch (snap.phase) {
            case RUNNING:
                statusTitle.setTextColor(TEXT_PRIMARY);
                statusTitle.setText(snap.stage.isEmpty() ? "Preparing game data" : snap.stage);
                statusDetail.setText("Verifying files and staging safely. Existing saves are never modified.");
                progressBar.setVisibility(View.VISIBLE);
                if (snap.totalBytes > 0) {
                    progressBar.setIndeterminate(false);
                    int permille = (int) Math.min(1000L, (snap.doneBytes * 1000L) / snap.totalBytes);
                    progressBar.setProgress(permille);
                    metricsText.setText(String.format(Locale.US, "%d%%  ·  %s / %s  ·  %s/s",
                        permille / 10, fmtBytes(snap.doneBytes), fmtBytes(snap.totalBytes), fmtBytes(snap.bytesPerSec)));
                } else {
                    progressBar.setIndeterminate(true);
                    metricsText.setText("Validating archive metadata…");
                }
                primaryBtn.setVisibility(View.GONE);
                cancelBtn.setVisibility(View.VISIBLE);
                cancelBtn.setEnabled(true);
                break;

            case DONE:
                statusTitle.setTextColor(COLOR_OK);
                statusTitle.setText("Game data ready");
                statusDetail.setText("Verification complete. Launching…");
                progressBar.setVisibility(View.VISIBLE);
                progressBar.setIndeterminate(false);
                progressBar.setProgress(1000);
                metricsText.setText("100%");
                cancelBtn.setVisibility(View.GONE);
                primaryBtn.setVisibility(View.GONE);
                if (snap.launchedFromInstaller && getCallingActivity() != null) {
                    setResult(RESULT_OK);
                    finish();
                } else {
                    launchHostAndFinish();
                }
                break;

            case CANCELLED:
                if (snap.launchedFromInstaller && getCallingActivity() != null) {
                    Intent res = new Intent().putExtra(EXTRA_ERROR, "Import cancelled by user.");
                    setResult(RESULT_CANCELED, res);
                    finish();
                    return;
                }
                statusTitle.setTextColor(COLOR_WARN);
                statusTitle.setText("Setup cancelled");
                statusDetail.setText("Temporary staging files were removed. Any previous installation and saves remain intact.");
                progressBar.setVisibility(View.GONE);
                metricsText.setText("");
                cancelBtn.setVisibility(View.GONE);
                configureRetryButton();
                break;

            case ERROR:
                showError(snap.error, snap.launchedFromInstaller);
                break;

            default:
                showManualFallback();
                break;
        }
    }

    private void showManualFallback() {
        statusTitle.setTextColor(TEXT_PRIMARY);
        statusTitle.setText("Game data not installed yet");
        String note = "Select this game's .nxpack file to import its data, or open the .nxpack in NXUnbound Installer.";
        if (recoveredAbandoned) {
            note = "An interrupted setup was cleaned up safely. " + note;
        }
        statusDetail.setText(note);
        progressBar.setVisibility(View.GONE);
        metricsText.setText("Package: " + getPackageName());
        cancelBtn.setVisibility(View.GONE);
        primaryBtn.setVisibility(View.VISIBLE);
        primaryBtn.setText("Select .nxpack File");
        primaryBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { openFilePicker(); }
        });
    }

    private void showError(String message, boolean fromInstaller) {
        if (fromInstaller && getCallingActivity() != null) {
            Intent res = new Intent().putExtra(EXTRA_ERROR, message);
            setResult(RESULT_CANCELED, res);
            finish();
            return;
        }
        statusTitle.setTextColor(COLOR_ERR);
        statusTitle.setText("Setup could not complete");
        statusDetail.setText(message == null || message.isEmpty() ? "Unknown error during import." : message);
        progressBar.setVisibility(View.GONE);
        metricsText.setText("Existing saves were not modified.");
        cancelBtn.setVisibility(View.GONE);
        configureRetryButton();
    }

    private void configureRetryButton() {
        primaryBtn.setVisibility(View.VISIBLE);
        if (standaloneMode) {
            primaryBtn.setText("Retry Preparation");
            primaryBtn.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) {
                    ImportCoordinator.get().resetIfNotRunning();
                    ImportCoordinator.get().startStandalone(
                        getAssets(), getExternalFilesDir(null), getPackageName(), ownSignerSha256());
                }
            });
        } else {
            primaryBtn.setText("Select .nxpack File");
            primaryBtn.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) { openFilePicker(); }
            });
        }
    }

    private void launchHostAndFinish() {
        if (launchedHost) return;
        launchedHost = true;
        String hostClass = "android.app.NativeActivity";
        try {
            ActivityInfo info = getPackageManager().getActivityInfo(getComponentName(), PackageManager.GET_META_DATA);
            if (info.metaData != null) {
                String configured = info.metaData.getString("org.nxunbound.host_activity");
                if (configured != null && !configured.isEmpty()) hostClass = configured;
            }
        } catch (Exception ignored) {}
        Intent next = new Intent();
        next.setComponent(new ComponentName(getPackageName(), hostClass));
        next.addFlags(Intent.FLAG_ACTIVITY_NO_ANIMATION);
        startActivity(next);
        finish();
        overridePendingTransition(0, 0);
    }

    private String ownSignerSha256() {
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(
                getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
            SigningInfo si = pi.signingInfo;
            if (si != null) {
                Signature[] sigs = si.hasMultipleSigners() ? si.getApkContentsSigners() : si.getSigningCertificateHistory();
                if (sigs != null && sigs.length > 0) {
                    return DataInstaller.sha256Bytes(sigs[0].toByteArray());
                }
            }
        } catch (Exception ignored) {}
        return "";
    }

    private void buildUi() {
        float dp = getResources().getDisplayMetrics().density;
        int pad = (int) (24 * dp);

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(BG_CANVAS);

        LinearLayout outer = new LinearLayout(this);
        outer.setOrientation(LinearLayout.VERTICAL);
        outer.setGravity(Gravity.CENTER);
        outer.setPadding(pad, pad, pad, pad);
        scroll.addView(outer);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding((int) (22 * dp), (int) (22 * dp), (int) (22 * dp), (int) (22 * dp));
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(BG_SURFACE);
        cardBg.setCornerRadius(16 * dp);
        cardBg.setStroke((int) Math.max(1, dp), BORDER_SUBTLE);
        card.setBackground(cardBg);
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        outer.addView(card, cardLp);

        TextView brand = new TextView(this);
        brand.setText("NXUNBOUND");
        brand.setTextColor(ACCENT_SOFT);
        brand.setTextSize(12f);
        brand.setTypeface(Typeface.DEFAULT_BOLD);
        brand.setLetterSpacing(0.14f);
        card.addView(brand);

        TextView appTitle = new TextView(this);
        appTitle.setText(getApplicationInfo().loadLabel(getPackageManager()));
        appTitle.setTextColor(TEXT_PRIMARY);
        appTitle.setTextSize(22f);
        appTitle.setTypeface(Typeface.DEFAULT_BOLD);
        appTitle.setPadding(0, (int) (6 * dp), 0, (int) (14 * dp));
        card.addView(appTitle);

        statusTitle = new TextView(this);
        statusTitle.setTextColor(TEXT_PRIMARY);
        statusTitle.setTextSize(16f);
        statusTitle.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(statusTitle);

        statusDetail = new TextView(this);
        statusDetail.setTextColor(TEXT_MUTED);
        statusDetail.setTextSize(14f);
        statusDetail.setPadding(0, (int) (6 * dp), 0, (int) (16 * dp));
        card.addView(statusDetail);

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setMax(1000);
        progressBar.setProgressTintList(android.content.res.ColorStateList.valueOf(ACCENT));
        progressBar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(BG_ELEVATED));
        LinearLayout.LayoutParams pbLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, (int) (10 * dp));
        card.addView(progressBar, pbLp);

        metricsText = new TextView(this);
        metricsText.setTextColor(ACCENT_SOFT);
        metricsText.setTextSize(13f);
        metricsText.setPadding(0, (int) (8 * dp), 0, (int) (18 * dp));
        card.addView(metricsText);

        primaryBtn = makeButton("Select .nxpack File", ACCENT, TEXT_PRIMARY, dp);
        card.addView(primaryBtn);

        cancelBtn = makeButton("Cancel", BG_ELEVATED, TEXT_PRIMARY, dp);
        cancelBtn.setVisibility(View.GONE);
        cancelBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                cancelBtn.setEnabled(false);
                ImportCoordinator.get().cancel();
            }
        });
        LinearLayout.LayoutParams cLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        cLp.topMargin = (int) (10 * dp);
        card.addView(cancelBtn, cLp);

        setContentView(scroll);
    }

    private Button makeButton(String text, int bgColor, int fgColor, float dp) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(fgColor);
        b.setTextSize(15f);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(bgColor);
        bg.setCornerRadius(10 * dp);
        bg.setStroke((int) Math.max(1, dp), BORDER_SUBTLE);
        b.setBackground(bg);
        b.setPadding((int) (16 * dp), (int) (12 * dp), (int) (16 * dp), (int) (12 * dp));
        return b;
    }

    private static String fmtBytes(long b) {
        if (b >= (1L << 30)) return String.format(Locale.US, "%.2f GB", b / (double) (1L << 30));
        if (b >= (1L << 20)) return String.format(Locale.US, "%.1f MB", b / (double) (1L << 20));
        if (b >= (1L << 10)) return String.format(Locale.US, "%.0f KB", b / (double) (1L << 10));
        return b + " B";
    }
}
