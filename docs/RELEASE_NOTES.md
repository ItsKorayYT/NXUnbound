# NXUnbound v0.5.0-rc2

Packaging hotfix for `v0.5.0-rc1` that rebuilds the Windows x64 bundle from a clean standalone CPython `3.12.14` environment so HTTPS certificate validation, the update checker, and Setup & Tools downloads work out of the box. Android runtime code, Mali Vulkan optimizations, and game compatibility are unchanged from `v0.5.0-rc1`.

> Windows users on `v0.5.0-rc1` should download `v0.5.0-rc2` manually, as `v0.5.0-rc1` on Windows cannot run HTTPS update checks.

## Changes

- Rebuilt `nxunbound-v0.5.0-rc2-windows-x64.zip` from clean standalone CPython `3.12.14` (`python-build-standalone 20260825`, OpenSSL `3.5.8`) with strict TLS certificate and hostname verification (`CERT_REQUIRED`, `check_hostname=True`).
- Verified live update checks, Setup & Tools toolchain downloads, and end-to-end game conversion with the standalone Windows executable.
- Added clean-runtime packaging guards and live HTTPS regression tests (`packaging/build_bundle.py`, `tests/test_packaging_https.py`).
- Published matching Windows x64 and Linux x64 binaries, source archive, third-party source archives, and checksums.

## Downloads

- **Windows x64:** `nxunbound-v0.5.0-rc2-windows-x64.zip` — extract the entire archive (keep `_internal` next to `nxunbound.exe`); requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/).
- **Linux x64:** `nxunbound-v0.5.0-rc2-linux-x64.AppImage` — requires x86_64 Linux with `glibc 2.34+` (`chmod +x` and run, or use `--appimage-extract-and-run` without FUSE).
- Verify downloads against `SHA256SUMS.txt`. Full setup details: [Install Guide](https://github.com/ItsKorayYT/NXUnbound/blob/main/packaging/INSTALL.md).

## Hardware & Limitations

- **Verified by NXUnbound:** MediaTek Dimensity 9500 / ARM Mali-G1-Ultra MC12 (stock ARM Vulkan `54.1.0`, Android 16) running *Kirby's Return to Dream Land Deluxe* `1.0.0`.
- **Untested by NXUnbound:** Other Mali GPUs (including Dimensity 7400 Ultra / Mali-G615 MC2), Adreno, Xclipse, and PowerVR devices are not physically verified by NXUnbound; inherited upstream profiles are separated in the Game Library.
- See [Tested Devices](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/TESTED_DEVICES.md) and [Compatibility Matrix](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/COMPATIBILITY_MATRIX.md).

## Licensing & Corresponding Source

Distributed under `GPL-3.0-only` with preserved upstream MIT and third-party notices ([LICENSE](https://github.com/ItsKorayYT/NXUnbound/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/ItsKorayYT/NXUnbound/blob/main/THIRD_PARTY_NOTICES.md)). Attached source and compliance assets: `nxunbound-v0.5.0-rc2-source.tar.gz`, `nxunbound-v0.5.0-rc2-windows-x64-third-party-source.zip`, `nxunbound-v0.5.0-rc2-linux-x64-third-party-source.zip`, platform `*-deps.txt`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and `SHA256SUMS.txt`.
