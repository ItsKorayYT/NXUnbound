# Publishing NXUnbound v0.5.0-rc1

Use a new or empty GitHub repository for the reviewed public history. The verified Windows and source artifacts must match the public commit. Set `$Repo` to the approved repository and run these commands from the `NXUnbound-public` checkout only after release approval. `git push` uses the destination URL directly.

```powershell
$Repo = 'OWNER/NXUnbound'
$Public = (Get-Location).Path
$Root = Split-Path $Public -Parent
$Assets = Join-Path $Root 'NXUnbound-v0.5.0-rc1-public-beta'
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

The desktop update checker accepts `$Repo` in Setup & Tools. Choose **Prerelease** to receive beta releases. Upload compatibility-only updates separately under a `compat-YYYY.MM.DD-N` tag when appropriate. [GitHub CLI release documentation](https://cli.github.com/manual/gh_release_create)
