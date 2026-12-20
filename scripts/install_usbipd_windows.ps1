# Requires explicit user approval. Run from WSL through powershell.exe -Command.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$version = '5.3.0'
$expected = '1c984914aec944de19b64eff232421439629699f8138e3ddc29301175bc6d938'
$taskDirectory = Join-Path $env:TEMP 'realsense-t265-reborn'
New-Item -ItemType Directory -Force -Path $taskDirectory | Out-Null
$installer = Join-Path $taskDirectory "usbipd-win_${version}_x64.msi"
$installerLog = Join-Path $taskDirectory 'usbipd-install.log'
$url = "https://github.com/dorssel/usbipd-win/releases/download/v$version/usbipd-win_${version}_x64.msi"
if (-not (Test-Path -LiteralPath $installer)) {
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $installer -TimeoutSec 60
}
if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
    throw 'Installer SHA-256 mismatch; installation refused'
}
$signature = Get-AuthenticodeSignature -LiteralPath $installer
if ($signature.Status -ne 'Valid') { throw "Installer signature is not valid: $($signature.Status)" }
Write-Output "Verified usbipd $version SHA-256 and Authenticode signature. Starting approved UAC installation."
$arguments = @('/i', ('"' + $installer + '"'), '/passive', '/norestart', '/L*v', ('"' + $installerLog + '"'))
$process = Start-Process -FilePath msiexec.exe -Verb RunAs -PassThru -ArgumentList $arguments
if (-not $process.WaitForExit(180000)) {
    Write-Output "Installer remains active; PID=$($process.Id). Do not start another installer."
    exit 3
}
Write-Output "InstallerExitCode=$($process.ExitCode)"
$installed = Join-Path $env:ProgramFiles 'usbipd-win\usbipd.exe'
Write-Output "ExecutablePresent=$(Test-Path -LiteralPath $installed)"
if ($process.ExitCode -eq 3010) { Write-Output 'Restart requested by installer; no restart performed'; exit 3 }
if ($process.ExitCode -ne 0) { exit 1 }
