# Gets the tool ready on Windows. Safe to run again.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$new = ""
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "Installing uv, which runs the tool"
  Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
  $env:Path = "$HOME\.local\bin;$env:Path"
  $new = "open a new terminal in this folder, "
}
uv sync
uv run autoapply doctor
Write-Host "Next: ${new}run claude and type /setup"
