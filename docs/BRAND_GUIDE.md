# NXUnbound Brand & UI Style Guide

**Project Name:** NXUnbound  
**Tagline:** *Native execution. Beyond boundaries.*

NXUnbound is a dark-first, precision-engineered open-source tool. Its visual identity balances low-level systems credibility with calm, modern usability—clean dark neutral surfaces, subtle violet accents, high-contrast typography, and zero noisy emulator chrome.

---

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

### Logo Construction & Clear Space
- The NXUnbound mark pairs an **open architectural frame** (representing platform constraints) with a **violet geometric execution vector** cutting cleanly past the upper-right boundary.
- Keep clear space equal to at least **25% of the mark height** on all sides.
- Minimum recommended display size: `16×16 px` for the simplified mark, `180 px` width for the full horizontal wordmark.
- **Do not** recolor the violet vector into neon/rainbow gradients, distort aspect ratios, add drop shadows behind the wordmark, or place the dark wordmark on light surfaces.

---

## 2. Color Palette

NXUnbound uses a dark-neutral obsidian foundation with a restrained violet accent. Accent color is reserved for primary actions, active navigation/tabs, focused inputs, progress fills, and key highlights.

| Token | Hex / RGBA | Usage |
|---|---|---|
| `bg-canvas` | `#0A0A0F` | Main desktop canvas, banner base |
| `bg-surface` | `#12121A` | Sidebar rail, cards, Android pause menu panel (`rgba(11, 11, 16, 0.95)`) |
| `bg-elevated` | `#191924` | Input fields, recessed wells, hover states, table headers |
| `bg-control` | `#242434` | Secondary buttons, inactive segmented tracks, off toggle tracks |
| `border-subtle` | `#262638` | Card hairlines, table rules, dividers |
| `border-strong` | `#36364F` | Hover borders, active control outlines |
| `accent-primary` | `#8B5CF6` | Primary CTA, active tab pill, switch ON state, progress bar fill |
| `accent-hover` | `#7C3AED` | Primary button pressed / hover depth |
| `accent-soft` | `#A78BFA` | Inline highlights, links, Resume label, wordmark accent |
| `accent-wash` | `rgba(139, 92, 246, 0.16)` | Selected nav pill, focused row highlight, soft badges |
| `text-primary` | `#F4F4F8` | Headings, primary labels, active controls |
| `text-secondary` | `#A1A1B5` | Helper copy, inactive labels, metadata |
| `text-muted` | `#6E6E85` | Placeholders, disabled text, timestamps |
| `status-ok` | `#34D399` | Playable status, checkmarks, on-time frametime bars |
| `status-warn` | `#FBBF24` | WIP / Experimental / Boots status, amber late frametime bars |
| `status-error` | `#F87171` | Errors, thermal warning, dropped frametime bars |
| `status-info` | `#60A5FA` | Informational hints and neutral telemetry |

---

## 3. Typography

- **UI Sans-Serif (Desktop & Docs):** `'Inter'`, `'Segoe UI'`, `-apple-system`, `BlinkMacSystemFont`, `'Helvetica Neue'`, `sans-serif`
- **Monospace (Logs, Title IDs, CLI):** `'JetBrains Mono'`, `'Cascadia Code'`, `'Consolas'`, `'Menlo'`, `monospace`
- **Android In-Game Overlay:** Crisp bitmap font (`assets/font/ui.bin` / clean-room `pixel_font_latin1.h`), integer-scaled for zero subpixel blur and zero runtime shader overhead.

### Scale (Desktop)
- **Page Title:** `20px`, SemiBold (`600`), `#F4F4F8`
- **Section / Card Title:** `13px`, SemiBold (`600`), uppercase or crisp sentence case, `#F4F4F8`
- **Body / Form Labels:** `13px`, Regular (`400`), `#D8D8E6`
- **Helper / Metadata:** `12px`, Regular (`400`), `#A1A1B5`
- **Log / Monospace:** `12px` (`9pt`), Regular, line-height `1.45`

---

## 4. Spacing, Elevation & Surface Hierarchy

- **Base Grid:** `4px` increments (`8px` tight, `12px` control gap, `16px` card padding, `20px` section gap).
- **Border Radius:** `12px` cards & modal panels, `8px` buttons & inputs, `6px` badges & inner pills, `999px` toggles & status dots.
- **Elevation:** Communicated through subtle surface luminance steps (`#0A0A0F` → `#12121A` → `#191924`) and `1px` crisp borders (`#262638`) rather than heavy drop shadows.
- **Progressive Disclosure:** Keep the primary porting workflow focused on Game Input → Core Options → Build & Install. Power-user options (custom package, versionCode offset, RomFS path overrides, custom Vulkan `.so`, debug flags) live cleanly in a collapsible **Advanced & Packaging Options** section.

---

## 5. Android Overlay Principles

- **Zero gameplay overhead:** Panel chrome is software-rasterized only when the pause menu opens or changes state; active gameplay renders only the minimal HUD/gamepad quads.
- **Minimal visual noise:** The FPS/frametime HUD uses a restrained obsidian backdrop with crisp tabular digits and muted semantic graph bars (`#34D399` / `#FBBF24` / `#F87171`).
- **Cohesive touch & controller UX:** Same `#0B0B10` surface + `#8B5CF6` purple accent language as the desktop app, with unmistakable focus highlights for both touch and physical gamepads.

---

## 6. Regenerating Raster Assets

After updating any SVG in `docs/brand/`, regenerate the exported PNG and Windows ICO files with:

```bash
python devtools/make_app_icon.py
```
