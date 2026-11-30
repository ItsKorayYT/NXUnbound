# Publishing NXUnbound v0.5.0-rc1

Use the reviewed public history from the `NXUnbound-public` checkout. The verified Windows and source artifacts must match the public commit. Verify the destination is ready for the first public push and run these commands only after release approval. `git push` uses the destination URL directly.

```powershell
$Repo = 'ItsKorayYT/NXUnbound'
$Public = (Get-Location).Path
$Root = Split-Path $Public -Parent
$Assets = Join-Path $Root 'NXUnbound-v0.5.0-rc1-release'
$Tag = 'v0.5.0-rc1'
$Commit = (Get-Content (Join-Path $Assets 'RELEASE_COMMIT.txt') -Raw).Trim()
$Target = "https://github.com/$Repo.git"
if (!(Test-Path (Join-Path $Assets 'SHA256SUMS.txt'))) { throw 'Missing release checksums' }
if ((git -C $Public rev-parse HEAD).Trim() -ne $Commit) { throw 'Checkout differs from the verified release' }
if (git -C $Public status --porcelain) { throw 'Public checkout has pending changes' }
foreach ($Line in Get-Content (Join-Path $Assets 'SHA256SUMS.txt')) {
    $Hash, $File = $Line -split '  ', 2
    if ((Get-FileHash (Join-Path $Assets $File)).Hash -ne $Hash) { throw "Checksum mismatch for $File" }
}
gh auth status
if ($LASTEXITCODE) { throw 'GitHub CLI authentication failed' }
git -C $Public tag -a $Tag $Commit -m "NXUnbound $Tag public beta"
if ($LASTEXITCODE) { throw 'Verify the existing local tag before retrying' }
git -C $Public push --atomic $Target "${Commit}:refs/heads/main" "refs/tags/${Tag}:refs/tags/${Tag}"
if ($LASTEXITCODE) { throw 'Push failed; resolve repository state before retrying' }
$Names = @('nxunbound-v0.5.0-rc1-windows-x64.zip', 'nxunbound-v0.5.0-rc1-source.tar.gz',
    'nxunbound-v0.5.0-rc1-windows-x64-third-party-source.zip', 'nxunbound-v0.5.0-rc1-windows-x64-deps.txt',
    'nxunbound_compat.json', 'SHA256SUMS.txt', 'RELEASE_COMMIT.txt')
$Files = $Names | ForEach-Object { Join-Path $Assets $_ }
gh release create $Tag @Files --repo $Repo --verify-tag --draft --prerelease --latest=false `
    --title "NXUnbound $Tag Public Beta" --notes-file (Join-Path $Public 'docs/RELEASE_NOTES.md')
if ($LASTEXITCODE) { throw 'Draft release creation failed' }
```

Review the draft and confirm both source archives and checksums are listed alongside the Windows ZIP. Then publish the draft.

```powershell
gh release edit v0.5.0-rc1 --repo $Repo --draft=false --prerelease --latest=false
```

The desktop update checker defaults to `$Repo` and accepts an override in Setup & Tools. Choose **Prerelease** to receive beta releases. Upload compatibility-only updates separately under a `compat-YYYY.MM.DD-N` tag when appropriate. [GitHub CLI release documentation](https://cli.github.com/manual/gh_release_create)

The Windows release build uses the x64 CPython 3.12.14 install-only archive from Python Build Standalone `20260825`. The download and SHA-256 verification are in `.github/workflows/release-windows.yml`. Build with that interpreter and the dependencies in `packaging/windows-x64-requirements.txt` to match the third-party source inventory. The runtime and image library notices are in `licenses/WINDOWS_NATIVE_NOTICES.txt` inside the desktop bundle.
