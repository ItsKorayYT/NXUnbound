// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 NXUnbound contributors
package org.nxunbound.installer;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.os.StatFs;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.File;
import java.util.Locale;

/**
 * NXUnbound Installer main Activity — completely offline, local companion app for installing
 * .nxpack game archives without ADB, USB debugging, or root.
 */
public final class MainActivity extends Activity implements InstallerSession.Listener {
    private static final int REQ_PICK_NXPACK = 5101;
    private static final int REQ_INSTALL_CONFIRM = 5102;
    private static final int REQ_DATA_IMPORT = 5103;
    private static final int REQ_UNKNOWN_SOURCES = 5104;

    private static final int BG_CANVAS = Color.parseColor("#0D0E14");
    private static final int BG_SURFACE = Color.parseColor("#161822");
    private static final int BG_ELEVATED = Color.parseColor("#1D202D");
    private static final int BORDER_SUBTLE = Color.parseColor("#2A2E40");
    private static final int ACCENT = Color.parseColor("#7C3AED");
    private static final int ACCENT_SOFT = Color.parseColor("#B49CFC");
    private static final int TEXT_ON_ACCENT = Color.parseColor("#FFFFFF");
    private static final int TEXT_PRIMARY = Color.parseColor("#F2F3F8");
    private static final int TEXT_MUTED = Color.parseColor("#A0A5BA");
    private static final int COLOR_OK = Color.parseColor("#34D399");
    private static final int COLOR_WARN = Color.parseColor("#FBBF24");
    private static final int COLOR_ERR = Color.parseColor("#F87171");

    private LinearLayout previewCard;
    private ImageView artView;
    private TextView gameTitle;
    private TextView gameMeta;
    private Button detailsBtn;
    private Uri displayedUri;
    private TextView heading;
    private TextView subheading;
    private TextView storageMeta;
    private TextView compatBadge;

    private LinearLayout statusCard;
    private TextView statusTitle;
    private TextView statusMsg;
    private ProgressBar progressBar;
    private TextView speedText;

    private Button pickBtn;
    private Button installBtn;
    private Button verifyBtn;
    private Button cancelBtn;
    private Button launchBtn;

    private Uri handedOffBridge = null;
    private boolean signerMismatchBlocked = false;
    private boolean downgradeBlocked = false;
    private boolean storageBlocked = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildUi();
        InstallerSession.UiState st = InstallerSession.get().attach(this);
        render(st);
        handleIncomingIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIncomingIntent(intent);
    }

    @Override
    protected void onDestroy() {
        InstallerSession.get().detach(this);
        super.onDestroy();
    }

    private void handleIncomingIntent(Intent intent) {
        if (intent == null) return;
        Uri uri = null;
        String action = intent.getAction();
        if (Intent.ACTION_VIEW.equals(action)) {
            uri = intent.getData();
        } else if (Intent.ACTION_SEND.equals(action)) {
            uri = intent.getParcelableExtra(Intent.EXTRA_STREAM);
        }
        if (uri != null) {
            InstallerSession.get().loadUri(getApplicationContext(), uri);
        }
    }

    private void openPicker() {
        Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        pick.addCategory(Intent.CATEGORY_OPENABLE);
        pick.setType("*/*");
        pick.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        startActivityForResult(pick, REQ_PICK_NXPACK);
    }

    private void onInstallClicked() {
        if (!getPackageManager().canRequestPackageInstalls()) {
            Intent perm = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:" + getPackageName()));
            startActivityForResult(perm, REQ_UNKNOWN_SOURCES);
            return;
        }
        handedOffBridge = null;
        InstallerSession.get().startInstallApk(getApplicationContext());
    }

    @Override
    protected void onActivityResult(int req, int resultCode, Intent data) {
        super.onActivityResult(req, resultCode, data);
        if (req == REQ_PICK_NXPACK && resultCode == RESULT_OK && data != null && data.getData() != null) {
            Uri uri = data.getData();
            try {
                getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Exception ignored) {}
            InstallerSession.get().loadUri(getApplicationContext(), uri);
        } else if (req == REQ_UNKNOWN_SOURCES) {
            if (getPackageManager().canRequestPackageInstalls()) {
                handedOffBridge = null;
                InstallerSession.get().startInstallApk(getApplicationContext());
            }
        } else if (req == REQ_DATA_IMPORT) {
            if (resultCode == RESULT_OK) {
                InstallerSession.get().onDataImportFinished(true, "");
            } else {
                String err = data != null ? data.getStringExtra("org.nxunbound.extra.ERROR") : null;
                InstallerSession.get().onDataImportFinished(false, err);
            }
        }
    }

    @Override
    public void onState(final InstallerSession.UiState state) {
        runOnUiThread(new Runnable() {
            @Override public void run() {
                if (!isFinishing()) render(state);
            }
        });
    }

    private void render(final InstallerSession.UiState st) {
        if (st.pendingConfirmIntent != null) {
            Intent confirm = st.pendingConfirmIntent;
            InstallerSession.get().clearPendingConfirm();
            try {
                startActivityForResult(confirm, REQ_INSTALL_CONFIRM);
            } catch (Exception e) {
                InstallerSession.get().onPackageInstallerResult(-1, "Could not launch install prompt: " + e.getMessage(), null);
                return;
            }
        }

        if (st.state == InstallerSession.State.HANDING_OFF_DATA
            && st.activeBridgeUri != null && st.preview != null
            && !st.activeBridgeUri.equals(handedOffBridge)) {
            handedOffBridge = st.activeBridgeUri;
            Intent handoff = new Intent("org.nxunbound.action.IMPORT_NXPACK");
            handoff.setPackage(st.preview.packageName);
            handoff.setDataAndType(st.activeBridgeUri, "application/x-nxpack");
            handoff.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            grantUriPermission(st.preview.packageName, st.activeBridgeUri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            try {
                startActivityForResult(handoff, REQ_DATA_IMPORT);
            } catch (Exception e) {
                InstallerSession.get().onDataImportFinished(false,
                    "Installed app did not accept NXPack import: " + e.getMessage());
                return;
            }
        }

        boolean hasPrev = st.preview != null;
        previewCard.setVisibility(hasPrev ? View.VISIBLE : View.GONE);
        if (!java.util.Objects.equals(displayedUri, st.sourceUri)) {
            displayedUri = st.sourceUri;
            gameMeta.setVisibility(View.GONE);
            detailsBtn.setText("Show package details");
        }
        if (hasPrev) {
            bindPreview(st.preview);
        }

        boolean busy = st.state == InstallerSession.State.LOADING
            || st.state == InstallerSession.State.VERIFYING
            || st.state == InstallerSession.State.STAGING_APK
            || st.state == InstallerSession.State.WAITING_USER_INSTALL
            || st.state == InstallerSession.State.HANDING_OFF_DATA;

        boolean complete = st.state == InstallerSession.State.COMPLETE;
        compatBadge.setVisibility(complete ? View.GONE : View.VISIBLE);
        storageMeta.setVisibility(complete ? View.GONE : View.VISIBLE);
        statusCard.setVisibility(st.state == InstallerSession.State.EMPTY || st.state == InstallerSession.State.READY
            ? View.GONE : View.VISIBLE);
        heading.setText(st.state == InstallerSession.State.COMPLETE ? "Game installed" :
            hasPrev ? "Your game package" : "Install a game");
        subheading.setVisibility(hasPrev || busy ? View.GONE : View.VISIBLE);
        statusTitle.setText(st.stage);
        statusMsg.setText(st.message);
        statusMsg.setVisibility(android.text.TextUtils.isEmpty(st.message) ? View.GONE : View.VISIBLE);

        if (st.state == InstallerSession.State.ERROR) {
            statusTitle.setTextColor(COLOR_ERR);
        } else if (st.state == InstallerSession.State.COMPLETE || st.state == InstallerSession.State.VERIFIED) {
            statusTitle.setTextColor(COLOR_OK);
        } else if (st.state == InstallerSession.State.CANCELLED) {
            statusTitle.setTextColor(COLOR_WARN);
        } else {
            statusTitle.setTextColor(TEXT_PRIMARY);
        }

        if (busy) {
            progressBar.setVisibility(View.VISIBLE);
            if (st.totalBytes > 0 && st.doneBytes > 0) {
                progressBar.setIndeterminate(false);
                int permille = (int) Math.min(1000L, (st.doneBytes * 1000L) / st.totalBytes);
                progressBar.setProgress(permille);
                speedText.setText(String.format(Locale.US, "%d%%  ·  %s / %s  ·  %s/s",
                    permille / 10, fmtBytes(st.doneBytes), fmtBytes(st.totalBytes), fmtBytes(st.bytesPerSec)));
            } else {
                progressBar.setIndeterminate(true);
                speedText.setText("");
            }
        } else {
            progressBar.setVisibility(View.GONE);
            speedText.setText("");
        }

        speedText.setVisibility(speedText.length() == 0 ? View.GONE : View.VISIBLE);
        pickBtn.setVisibility(busy ? View.GONE : View.VISIBLE);
        pickBtn.setBackgroundTintList(android.content.res.ColorStateList.valueOf(hasPrev ? BG_ELEVATED : ACCENT));
        pickBtn.setTextColor(hasPrev ? TEXT_PRIMARY : TEXT_ON_ACCENT);
        pickBtn.setText(hasPrev ? "Choose another file" : "Choose .nxpack file");

        boolean canInstall = hasPrev && !busy && !signerMismatchBlocked && !downgradeBlocked && !storageBlocked
            && st.state != InstallerSession.State.COMPLETE;
        installBtn.setVisibility(hasPrev && !busy && st.state != InstallerSession.State.COMPLETE ? View.VISIBLE : View.GONE);
        installBtn.setEnabled(canInstall);
        installBtn.setAlpha(canInstall ? 1f : 0.55f);

        verifyBtn.setVisibility(hasPrev && !busy && st.state != InstallerSession.State.COMPLETE ? View.VISIBLE : View.GONE);
        cancelBtn.setVisibility(busy ? View.VISIBLE : View.GONE);

        launchBtn.setVisibility(st.state == InstallerSession.State.COMPLETE && hasPrev ? View.VISIBLE : View.GONE);
        if (hasPrev) {
            final String pkg = st.preview.packageName;
            launchBtn.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) {
                    Intent launch = getPackageManager().getLaunchIntentForPackage(pkg);
                    if (launch != null) startActivity(launch);
                }
            });
        }
    }

    private void bindPreview(NxPackInspector.Preview p) {
        if (p.artwork != null) {
            artView.setImageBitmap(p.artwork);
            artView.setVisibility(View.VISIBLE);
        } else {
            artView.setVisibility(View.GONE);
        }
        gameTitle.setText(p.name);
        gameMeta.setText(String.format(Locale.US,
            "Version %s (code %d)\nPackage: %s\nTitle ID: %s  ·  Signer: %s…",
            p.displayVersion, p.versionCode, p.packageName, p.titleId, p.signerSha256.substring(0, 12)));

        long avail = availableDataBytes();
        long needed = p.apkSize + p.totalBytes + Math.max(256L << 20, p.totalBytes / 20L);
        storageBlocked = avail >= 0 && avail < needed;
        storageMeta.setText(String.format(Locale.US,
            "APK: %s  ·  Game data: %s (%d files)\nFree storage: %s (need %s)",
            fmtBytes(p.apkSize), fmtBytes(p.totalBytes), p.totalFiles,
            avail >= 0 ? fmtBytes(avail) : "unknown", fmtBytes(needed)));
        storageMeta.setTextColor(storageBlocked ? COLOR_ERR : TEXT_MUTED);

        // Save-protection check against any already-installed package
        signerMismatchBlocked = false;
        downgradeBlocked = false;
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(p.packageName, PackageManager.GET_SIGNING_CERTIFICATES);
            long installedCode = pi.getLongVersionCode();
            String installedSigner = NxPackBridgeProvider.installedSignerSha256(getPackageManager(), p.packageName);
            if (installedSigner != null && !installedSigner.equalsIgnoreCase(p.signerSha256)) {
                signerMismatchBlocked = true;
                compatBadge.setTextColor(COLOR_ERR);
                compatBadge.setText("This pack uses a different signing key from the installed game. Rebuild with the original key to keep your saves.");
                installBtn.setText("Signing Key Mismatch");
            } else if (p.versionCode < installedCode) {
                downgradeBlocked = true;
                compatBadge.setTextColor(COLOR_WARN);
                compatBadge.setText("Blocked: installed versionCode (" + installedCode + ") is newer than this pack (" + p.versionCode + "). Rebuild with --vercode-offset.");
                installBtn.setText("Version Downgrade Blocked");
            } else {
                compatBadge.setTextColor(COLOR_OK);
                compatBadge.setText("Updating this installation keeps your saves and settings.");
                installBtn.setText("Update Game");
            }
        } catch (PackageManager.NameNotFoundException notInstalled) {
            if (storageBlocked) {
                compatBadge.setTextColor(COLOR_ERR);
                compatBadge.setText("Not enough free storage on device to install and unpack this game.");
            } else {
                compatBadge.setTextColor(ACCENT_SOFT);
                compatBadge.setText("Ready for a new installation.");
            }
            installBtn.setText("Install Game");
        }
    }

    private static long availableDataBytes() {
        try {
            File dir = Environment.getDataDirectory();
            StatFs sf = new StatFs(dir.getAbsolutePath());
            return sf.getAvailableBytes();
        } catch (Exception ignored) {
            return -1L;
        }
    }

    private void buildUi() {
        float dp = getResources().getDisplayMetrics().density;
        int pad = (int) (20 * dp);

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(BG_CANVAS);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, pad);
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            scroll.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(
                    android.view.WindowInsets.Type.systemBars() | android.view.WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }
        scroll.addView(root);

        LinearLayout brand = new LinearLayout(this);
        brand.setGravity(Gravity.CENTER_VERTICAL);
        ImageView mark = new ImageView(this);
        mark.setImageDrawable(getApplicationInfo().loadIcon(getPackageManager()));
        brand.addView(mark, new LinearLayout.LayoutParams((int) (38 * dp), (int) (38 * dp)));
        TextView name = new TextView(this);
        name.setText("NXUnbound Installer");
        name.setTextColor(TEXT_PRIMARY);
        name.setTypeface(Typeface.DEFAULT_BOLD);
        name.setTextSize(17);
        name.setPadding((int) (10 * dp), 0, 0, 0);
        brand.addView(name);
        root.addView(brand);

        heading = new TextView(this);
        heading.setTextColor(TEXT_PRIMARY);
        heading.setTextSize(32);
        heading.setTypeface(Typeface.DEFAULT_BOLD);
        heading.setPadding(0, (int) (36 * dp), 0, (int) (14 * dp));
        root.addView(heading);

        subheading = new TextView(this);
        subheading.setText("Choose the .nxpack file you copied from your computer. You can review the game and its storage needs before installing.");
        subheading.setTextColor(TEXT_MUTED);
        subheading.setTextSize(16);
        subheading.setPadding(0, 0, 0, (int) (22 * dp));
        root.addView(subheading);

        // Preview card
        previewCard = makeCard(dp);
        previewCard.setVisibility(View.GONE);
        LinearLayout topRow = new LinearLayout(this);
        topRow.setOrientation(LinearLayout.HORIZONTAL);
        topRow.setGravity(Gravity.CENTER_VERTICAL);
        artView = new ImageView(this);
        LinearLayout.LayoutParams artLp = new LinearLayout.LayoutParams((int) (68 * dp), (int) (68 * dp));
        artLp.rightMargin = (int) (14 * dp);
        topRow.addView(artView, artLp);

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        gameTitle = new TextView(this);
        gameTitle.setTextColor(TEXT_PRIMARY);
        gameTitle.setTextSize(18f);
        gameTitle.setTypeface(Typeface.DEFAULT_BOLD);
        titleCol.addView(gameTitle);
        gameMeta = new TextView(this);
        gameMeta.setTextColor(TEXT_MUTED);
        gameMeta.setTextSize(12.5f);
        gameMeta.setPadding(0, (int) (4 * dp), 0, 0);

        topRow.addView(titleCol, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        previewCard.addView(topRow);

        storageMeta = new TextView(this);
        storageMeta.setTextColor(TEXT_MUTED);
        storageMeta.setTextSize(13f);
        storageMeta.setPadding(0, (int) (12 * dp), 0, (int) (6 * dp));
        previewCard.addView(storageMeta);

        compatBadge = new TextView(this);
        compatBadge.setTextSize(13f);
        compatBadge.setTypeface(Typeface.DEFAULT_BOLD);
        previewCard.addView(compatBadge);
        detailsBtn = makeButton("Show package details", BG_SURFACE, ACCENT_SOFT, dp);
        detailsBtn.setOnClickListener(v -> {
            boolean show = gameMeta.getVisibility() != View.VISIBLE;
            gameMeta.setVisibility(show ? View.VISIBLE : View.GONE);
            detailsBtn.setText(show ? "Hide package details" : "Show package details");
        });
        LinearLayout.LayoutParams detailsLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        detailsLp.topMargin = (int) (12 * dp);
        previewCard.addView(detailsBtn, detailsLp);
        gameMeta.setVisibility(View.GONE);
        previewCard.addView(gameMeta);
        root.addView(previewCard, cardMargin(dp));

        // Status & progress card
        statusCard = makeCard(dp);
        statusCard.setVisibility(View.GONE);
        statusTitle = new TextView(this);
        statusTitle.setTextColor(TEXT_PRIMARY);
        statusTitle.setTextSize(16f);
        statusTitle.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        statusTitle.setTypeface(Typeface.DEFAULT_BOLD);
        statusCard.addView(statusTitle);

        statusMsg = new TextView(this);
        statusMsg.setTextColor(TEXT_MUTED);
        statusMsg.setTextSize(13.5f);
        statusMsg.setPadding(0, (int) (6 * dp), 0, (int) (10 * dp));
        statusCard.addView(statusMsg);

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setMax(1000);
        progressBar.setProgressTintList(android.content.res.ColorStateList.valueOf(ACCENT));
        progressBar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(BG_ELEVATED));
        statusCard.addView(progressBar, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, (int) (10 * dp)));

        speedText = new TextView(this);
        speedText.setTextColor(ACCENT_SOFT);
        speedText.setTextSize(12.5f);
        speedText.setPadding(0, (int) (6 * dp), 0, 0);
        statusCard.addView(speedText);
        root.addView(statusCard, cardMargin(dp));

        // Action buttons
        installBtn = makeButton("Install Game", ACCENT, TEXT_ON_ACCENT, dp);
        installBtn.setVisibility(View.GONE);
        installBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { onInstallClicked(); }
        });
        root.addView(installBtn, btnMargin(dp));

        launchBtn = makeButton("Open game", ACCENT, TEXT_ON_ACCENT, dp);
        launchBtn.setVisibility(View.GONE);
        root.addView(launchBtn, btnMargin(dp));

        verifyBtn = makeButton("Check file integrity", BG_ELEVATED, TEXT_PRIMARY, dp);
        verifyBtn.setVisibility(View.GONE);
        verifyBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { InstallerSession.get().verifyIntegrity(getApplicationContext()); }
        });
        root.addView(verifyBtn, btnMargin(dp));

        cancelBtn = makeButton("Cancel", BG_ELEVATED, COLOR_ERR, dp);
        cancelBtn.setVisibility(View.GONE);
        cancelBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { InstallerSession.get().cancel(getApplicationContext()); }
        });
        root.addView(cancelBtn, btnMargin(dp));

        pickBtn = makeButton("Select .nxpack File", ACCENT, TEXT_ON_ACCENT, dp);
        pickBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { openPicker(); }
        });
        root.addView(pickBtn, btnMargin(dp));

        setContentView(scroll);
    }

    private LinearLayout makeCard(float dp) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        int p = (int) (18 * dp);
        card.setPadding(p, p, p, p);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(BG_SURFACE);
        bg.setCornerRadius(14 * dp);
        bg.setStroke((int) Math.max(1, dp), BORDER_SUBTLE);
        card.setBackground(bg);
        return card;
    }

    private LinearLayout.LayoutParams cardMargin(float dp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = (int) (14 * dp);
        return lp;
    }

    private LinearLayout.LayoutParams btnMargin(float dp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = (int) (10 * dp);
        return lp;
    }

    private Button makeButton(String label, int bgColor, int fgColor, float dp) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(fgColor);
        b.setTextSize(15f);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(bgColor);
        bg.setCornerRadius(10 * dp);
        bg.setStroke((int) Math.max(1, dp), BORDER_SUBTLE);
        android.content.res.ColorStateList ripple =
            android.content.res.ColorStateList.valueOf(Color.argb(40, 238, 242, 246));
        b.setBackground(new android.graphics.drawable.RippleDrawable(ripple, bg, null));
        b.setMinHeight((int) (48 * dp));
        b.setPadding((int) (16 * dp), (int) (13 * dp), (int) (16 * dp), (int) (13 * dp));
        return b;
    }

    private static String fmtBytes(long b) {
        if (b >= (1L << 30)) return String.format(Locale.US, "%.2f GB", b / (double) (1L << 30));
        if (b >= (1L << 20)) return String.format(Locale.US, "%.1f MB", b / (double) (1L << 20));
        if (b >= (1L << 10)) return String.format(Locale.US, "%.0f KB", b / (double) (1L << 10));
        return b + " B";
    }
}
