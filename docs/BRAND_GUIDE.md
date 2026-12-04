# NXUnbound Brand & UI Style Guide

The NXUnbound desktop app and Android installer use a violet N on an obsidian dark tile. The same mark appears on launchers, documentation and release artwork.

## 1. Logo & Icon Assets

All master assets are authored as clean vectors in [`docs/brand/`](brand/) and mirrored to [`docs/images/`](images/) where referenced by existing tooling.

| Asset | Vector Source | Exported Raster / Packaging | Purpose |
|---|---|---|---|
| **Primary Logo (Dark)** | [`docs/brand/logo-primary-dark.svg`](brand/logo-primary-dark.svg) | — | Dark surfaces, GitHub dark mode, docs |
| **Primary Logo (Light)** | [`docs/brand/logo-primary-light.svg`](brand/logo-primary-light.svg) | — | Light surfaces, GitHub light mode |
| **App Mark / Simplified Icon** | [`docs/brand/mark.svg`](brand/mark.svg) | `gui/icon.png` (256px), `docs/brand/mark-512.png`, `packaging/nxunbound.ico` | Desktop window icon, Windows EXE, Linux AppImage, avatars |
| **Android Adaptive Icon** | [`docs/brand/android-icon-fg.svg`](brand/android-icon-fg.svg) + [`android-icon-bg.svg`](brand/android-icon-bg.svg) | `docs/brand/android-icon-512.png`, `android-icon-fg.png`, `android-icon-bg.png` | Default Android launcher icon / adaptive layers (66dp safe zone) |
| **README Hero Banner** | [`docs/brand/banner-hero.svg`](brand/banner-hero.svg) | [`docs/brand/banner-hero.png`](brand/banner-hero.png) (1280×360) | Repository README header |
| **GitHub Social Preview** | [`docs/brand/social-preview.svg`](brand/social-preview.svg) | [`docs/brand/social-preview.png`](brand/social-preview.png) (1280×640) | GitHub repository social card |

### Logo construction

The mark is a single slanted N with a broad diagonal. Keep it square when scaling. Use the symbol alone for launcher icons and the horizontal wordmark where the product name needs to be visible.

## 2. App colors

| Color | Use |
|---|---|
| Obsidian `#0D0E14` | Workspace and installer canvas |
| Midnight `#12141C` | Navigation rail |
| Charcoal `#161822` | Brand tile and card surfaces |
| Elevated `#1D202D` | Inputs, wells and tables |
| Off-white `#F2F3F8` | Primary text and dark-surface wordmark |
| Violet `#7C3AED` / `#8B5CF6` | Brand mark, focus states and primary actions |
| Lavender `#B49CFC` | Links, highlights and selected options |

## 3. Typography and controls

Use the system sans-serif for labels and headings. Reserve monospace for logs and identifiers. Pair status colors with text. Keep the desktop build action visible while the user scrolls. Keep essential game, package, output and preset controls directly visible, and reveal advanced tuning only when the Custom preset is selected.

## 4. Android Overlay Principles

- **Zero gameplay overhead:** Panel chrome is software-rasterized only when the pause menu opens or changes state; active gameplay renders only the minimal HUD/gamepad quads.
- **Minimal visual noise:** The FPS/frametime HUD uses a restrained obsidian backdrop with crisp tabular digits and muted semantic graph bars (`#34D399` / `#FBBF24` / `#F87171`).
- **Cohesive touch & controller UX:** The in-game overlay uses a `#0B0B10` surface and `#8B5CF6` accent with focus highlights for both touch and physical gamepads.

---

## 5. Regenerating Raster Assets

After updating any SVG in `docs/brand/`, regenerate the exported PNG and Windows ICO files with:

```bash
python devtools/make_app_icon.py
```
