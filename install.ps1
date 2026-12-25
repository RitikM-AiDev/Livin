$ErrorActionPreference = "Stop"
$repo = "https://github.com/RitikM-AiDev/Livin"
$temp = Join-Path $env:TEMP "LivinInstaller"
$zip = Join-Path $temp "Livin.zip"
if (Test-Path $temp) {
    Remove-Item $temp -Recurse -Force
}
New-Item -ItemType Directory -Path $temp | Out-Null
Write-Host "Downloading Livin..."
Invoke-WebRequest -Uri "$repo/archive/refs/heads/main.zip" -OutFile $zip
Write-Host "Extracting Livin..."
Expand-Archive -Path $zip -DestinationPath $temp -Force
$backend = Join-Path $temp "Livin-main\backend"
$installer = Join-Path $backend "install.bat"
Write-Host "Installing Livin..."
& $installer
if ($LASTEXITCODE -ne 0) {
    throw "Livin installation failed."
}
Write-Host "Installation complete. Restart your terminal and type livin."
