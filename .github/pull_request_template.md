<!-- Read CONTRIBUTING.md first. Runtime/profile PRs require a real Android device run by the author. -->

## Summary

<!-- Describe what this PR changes and why. Keep scope focused on one logical change. -->

## Upstream / Third-Party Attribution

<!-- If adapting code from shirai91/nx2android or seedds/nxnative, note: "Adapted from <repo> <commit> under the MIT License". Otherwise write "Original NXUnbound contribution (GPL-3.0-only)". -->

## Verification

### Device Test (Required for runtime, shader, overlay, or game profile changes)
- **Device & SoC / GPU:**
- **Vulkan driver (stock Mali / Qualcomm / Turnip, version):**
- **Game, Title ID, and version:**
- **NXUnbound commit:**
- **Before (baseline behavior / scene):**
- **After (measured result, playtest duration):**
- **Evidence (sanitized log lines, metrics, or safe captures):**

### Host Tests & Build
- [ ] `python -m unittest discover tests` passes
- [ ] `python tests/arch_rules.py` passes
- [ ] `python docs/gen_tables.py --check` passes (if docs/profiles changed)
- [ ] Android host compiles cleanly with NDK r27c (if C/shader code changed)
- [ ] No private paths, device IDs, keys, firmware, APKs, or copyrighted assets included
