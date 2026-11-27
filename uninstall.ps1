# Removes Reel Editor on Windows: only the skill folders our installer marked as ours. Nothing you made with it is ever touched.
$ErrorActionPreference = "Stop"
$Commands = @("cut", "plan", "setup")   # written by scripts/sync.py from skill.json
$removed = 0
foreach ($base in "reeleditor", "bmac-reeleditor") {
  foreach ($name in @($base) + @($Commands | ForEach-Object { "$base-$_" })) {
    $dir = Join-Path $HOME ".claude\skills\$name"
    if (-not (Test-Path -LiteralPath $dir)) { continue }
    if (Test-Path -LiteralPath (Join-Path $dir ".reeleditor-install")) {
      Remove-Item -Recurse -Force -LiteralPath $dir; $removed++
    } else {
      Write-Output "Left $dir alone: Reel Editor did not install it."
    }
  }
}
if ($removed -gt 0) { Write-Output "Removed Reel Editor ($removed skill folders)." } else { Write-Output "Reel Editor was not installed." }
