# Publishes the version just built by build.ps1 as an update the installed programs find on their own (3.1).
#   .\publish-update.ps1 [-Repo Fifum/dental-desk-updates] [-Version 3.1.0]
# Signs release\<name>-<version>.exe (encrypted with brand.json → update_key), puts it with latest.json into
# build\update\ and uploads both as the GitHub release v<version> (gh CLI; the repository is created on first use).
# Once per clinic build, before building: .venv\Scripts\python.exe tools\update_sign.py feed --github <repo>
# 3.12: also the update «только изменения» from the version now in the feed (its list of files: release\manifests\
# or manifest-<v>.bin of that release) and the list of files of this version for the next release.
# 3.24.3: -NewestOnly — the feed gets only the newest version's part of «Что нового» (the update dialog of programs up
# to 3.10 does not scroll: the whole file of a minor version pushed its title and buttons off a laptop's screen).
param([string]$Repo = "Fifum/dental-desk-updates", [string]$Version = "", [switch]$NewestOnly)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"
if (-not $Version) {
  $Version = ([regex]::Match((Get-Content app\config.py -Raw -Encoding UTF8), 'VERSION\s*=\s*"([^"]+)"')).Groups[1].Value
}
if (-not $Version) { throw "VERSION not found in app\config.py" }
$exe = Get-ChildItem release -File -Filter "*-$Version.exe" | Select-Object -First 1
if (-not $exe) { throw "Нет установщика версии $Version в release\ — сначала .\build.ps1" }
if (-not (Test-Path build\app.zip)) { throw "Нет build\app.zip — сначала .\build.ps1" }
$notesName = "Что нового в версии $(($Version -split '\.')[0..1] -join '.').txt"
$notes = Get-ChildItem release, docs -File -Filter $notesName -ErrorAction SilentlyContinue | Select-Object -First 1
$out = "build\update"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory -Force build | Out-Null
$prev = "build\prev-manifest.json"
if (Test-Path $prev) { Remove-Item $prev -Force }
& $py tools\publish_update.py --prev-manifest --github $Repo --manifests release\manifests --out $prev
$signArgs = @("tools\update_sign.py", "release", $exe.FullName, "--version", $Version, "--out", $out,
              "--app-zip", "build\app.zip", "--manifests", "release\manifests")
if (Test-Path $prev) { $signArgs += @("--prev-manifest", $prev) }
if ($notes) { $signArgs += @("--notes", $notes.FullName); if ($NewestOnly) { $signArgs += "--notes-newest" } }
& $py @signArgs
if ($LASTEXITCODE -ne 0) { throw "Не удалось подписать обновление" }
& $py tools\publish_update.py $out --github $Repo
if ($LASTEXITCODE -ne 0) { throw "Не удалось опубликовать обновление" }
