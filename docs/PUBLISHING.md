# Publishing NXUnbound v0.5.0-rc2

Use the reviewed public history from the `NXUnbound-public` checkout. Both Windows x64 and Linux x64 release binaries, dependency manifests, and third-party source archives must be staged together in one directory alongside the matching `nxunbound-v0.5.0-rc2-source.tar.gz`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and unified `SHA256SUMS.txt`. Verify the destination is ready and run these commands only after explicit release approval.

```powershell
$Repo = 'ItsKorayYT/NXUnbound'
$Public = (Get-Location).Path
$Root = Split-Path $Public -Parent
$Assets = Join-Path $Root 'NXUnbound-v0.5.0-rc2-release'
$Tag = 'v0.5.0-rc2'
$Commit = (Get-Content (Join-Path $Assets 'RELEASE_COMMIT.txt') -Raw).Trim()
$Target = "https://github.com/$Repo.git"
if (!(Test-Path (Join-Path $Assets 'SHA256SUMS.txt'))) { throw 'Missing release checksums' }
if ((git -C $Public rev-parse HEAD).Trim() -ne $Commit) { throw 'Checkout differs from the verified release' }
if (git -C $Public status --porcelain) { throw 'Public checkout has pending changes' }
foreach ($Line in Get-Content (Join-Path $Assets 'SHA256SUMS.txt')) {
    if (-not $Line.Trim()) { continue }
    $Hash, $File = $Line -split '  ', 2
    if ((Get-FileHash (Join-Path $Assets $File)).Hash.ToLower() -ne $Hash.ToLower()) { throw "Checksum mismatch for $File" }
}
gh auth status
if ($LASTEXITCODE) { throw 'GitHub CLI authentication failed' }
git -C $Public tag -a $Tag $Commit -m "NXUnbound $Tag public beta"
if ($LASTEXITCODE) { throw 'Verify the existing local tag before retrying' }
git -C $Public push --atomic $Target "${Commit}:refs/heads/main" "refs/tags/${Tag}:refs/tags/${Tag}"
if ($LASTEXITCODE) { throw 'Push failed; resolve repository state before retrying' }
$Names = @(
    'nxunbound-v0.5.0-rc2-windows-x64.zip',
    'nxunbound-v0.5.0-rc2-windows-x64-deps.txt',
    'nxunbound-v0.5.0-rc2-windows-x64-third-party-source.zip',
    'nxunbound-v0.5.0-rc2-linux-x64.AppImage',
    'nxunbound-v0.5.0-rc2-linux-x64-deps.txt',
    'nxunbound-v0.5.0-rc2-linux-x64-third-party-source.zip',
    'nxunbound-v0.5.0-rc2-source.tar.gz',
    'nxunbound_compat.json',
    'SHA256SUMS.txt',
    'RELEASE_COMMIT.txt'
)
$Files = $Names | ForEach-Object { Join-Path $Assets $_ }
gh release create $Tag @Files --repo $Repo --verify-tag --draft --prerelease --latest=false `
    --title "NXUnbound $Tag Public Beta" --notes-file (Join-Path $Public 'docs/RELEASE_NOTES.md')
if ($LASTEXITCODE) { throw 'Draft release creation failed' }
```

Review the draft prerelease and confirm both platform downloads, both third-party source archives, the NXUnbound source archive, and `SHA256SUMS.txt` are present. Then publish the draft:

```powershell
gh release edit v0.5.0-rc2 --repo $Repo --draft=false --prerelease --latest=false
```

The desktop update checker defaults to `$Repo` and accepts an override in Setup & Tools. Choose **Prerelease** to receive beta releases. Upload compatibility-only updates separately under a `compat-YYYY.MM.DD-N` tag when appropriate. [GitHub CLI release documentation](https://cli.github.com/manual/gh_release_create)

Both the Windows x64 and Linux x64 release builds use CPython `3.12.14` from Python Build Standalone `20260825` (SHA-256 verified in `.github/workflows/release-windows.yml` and `.github/workflows/release-linux.yml`), pinned dependencies in `packaging/windows-x64-requirements.txt` and `packaging/linux-x64-requirements.txt`, and corresponding third-party source archives collected by `packaging/collect_windows_sources.py` and `packaging/collect_linux_sources.py`.
