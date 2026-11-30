# Upstream provenance

NXUnbound incorporates the Android port and game profiles from [shirai91/nx2android](https://github.com/shirai91/nx2android) and the Horizon HLE host, ARM64 rewriter, and NVN execution layer from [seedds/nxnative](https://github.com/seedds/nxnative). The reviewed nx2android baseline is [f451c146b3688ee389aed5e9e0f7d5e87e69366d](https://github.com/shirai91/nx2android/commit/f451c146b3688ee389aed5e9e0f7d5e87e69366d). The inherited source notices, [upstream MIT license](../nxnative/LICENSE), and [third-party notices](../THIRD_PARTY_NOTICES.md) apply to their respective code.

The first public commit is a source snapshot. The original development history and gameplay screenshot backups are kept separately. The snapshot preserves upstream copyright headers and license files and excludes inherited commercial gameplay photographs, Apple-only prebuilt translator binaries, test-device data, and private build inputs.

| Development milestone | Original private checkpoint |
| --- | --- |
| Phase 1 device bring-up | `f2b1820b` |
| Phase 2 Vulkan backend and pacing work | `4c9b77bf` |
| Phase 3 loading and submission work | `1efd8834` |
| Phase 4 GPU BC decoding, pacing, and flight recorder | `cdcfddb3` |

The upstream synchronization analyzer compares against the reviewed public [baseline file](../data/upstream-baseline.txt). Approved integrations record upstream provenance in the public commit message and update the baseline. This preserves the public ancestry while keeping the imported code attributable.
