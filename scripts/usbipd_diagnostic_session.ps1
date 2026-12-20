# Temporary diagnostic host. Requires explicit user approval and genuine UAC.
param(
    [Parameter(Mandatory=$true)][string]$ProjectRoot,
    [Parameter(Mandatory=$true)][string]$SessionDirectory,
    [Parameter(Mandatory=$true)][string]$ExpectedManifestHash,
    [Parameter(Mandatory=$true)][string]$ListenAddress,
    [Parameter(Mandatory=$true)][string]$ClientAddress,
    [ValidateSet('baseline','no-port-cycle')][string]$Mode='no-port-cycle',
    [ValidateRange(30,600)][int]$Seconds=300
)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
$exe=Join-Path $ProjectRoot 'build\usbipd-diagnostic\usbipd.exe'
$expectedService='"C:\Program Files\usbipd-win\usbipd.exe" server'
$server=$null
$stdoutFile=$null; $stderrFile=$null; $stdoutCopy=$null; $stderrCopy=$null
$restore=$false
$firewallCreated=$false
$ruleName="Reborn-T265-Diagnostic-"+[Guid]::NewGuid().ToString()
$result=[ordered]@{ firewallRule=$ruleName; mode=$Mode; status='PREPARING'; serviceRestored=$false; seconds=$Seconds }
function Save-Result {
    $result | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 (Join-Path $SessionDirectory 'session.json')
}
try {
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Explicit UAC elevation is required' }
    $manifestPath=Join-Path $ProjectRoot 'build\usbipd-diagnostic\checksums.json'
    if ((Get-FileHash -Algorithm SHA256 $manifestPath).Hash.ToLowerInvariant() -ne $ExpectedManifestHash) { throw 'Build manifest changed' }
    $manifest=Get-Content -Raw $manifestPath | ConvertFrom-Json
    foreach ($file in $manifest.files) {
        if ([IO.Path]::IsPathRooted($file.path) -or $file.path.Contains('..')) { throw 'Invalid manifest path' }
        $path=Join-Path (Split-Path $exe) $file.path
        if ((Get-FileHash -Algorithm SHA256 $path).Hash.ToLowerInvariant() -ne $file.sha256) { throw "Build file changed: $($file.path)" }
    }
    if (-not (Test-Path $SessionDirectory -PathType Container)) { throw 'Missing prepared private session directory' }
    $listen=[Net.IPAddress]::Parse($ListenAddress)
    $client=[Net.IPAddress]::Parse($ClientAddress)
    if ($listen.Equals([Net.IPAddress]::Any) -or $listen.Equals([Net.IPAddress]::IPv6Any)) { throw 'Wildcard binding refused' }
    $iface=Get-NetIPAddress -IPAddress $ListenAddress -AddressFamily IPv4 -ErrorAction Stop
    if ($iface.InterfaceAlias -notmatch 'WSL') { throw 'Listener is not on the WSL virtual interface' }
    $service=Get-CimInstance Win32_Service -Filter "Name='usbipd'"
    if ($service.State -ne 'Running' -or $service.PathName -ne $expectedService) { throw 'Unexpected usbipd service state or path' }
    # The unelevated launcher checks every attached device before requesting UAC.
    # Recheck now so stopping the service cannot interrupt a newly attached device.
    $psi=New-Object Diagnostics.ProcessStartInfo
    $psi.FileName='C:\Program Files\usbipd-win\usbipd.exe'; $psi.Arguments='state'
    $psi.UseShellExecute=$false; $psi.RedirectStandardOutput=$true
    $probe=[Diagnostics.Process]::Start($psi)
    $stateText=$probe.StandardOutput.ReadToEnd()
    if (-not $probe.WaitForExit(10000) -or $probe.ExitCode -ne 0) { throw 'USB state check failed' }
    $state=$stateText | ConvertFrom-Json
    if (@($state.Devices | Where-Object { $_.ClientIPAddress }).Count -ne 0) { throw 'A USB/IP device is already attached; refusing service interruption' }
    $expectedInf=($manifest.files | Where-Object { $_.path -eq 'Drivers/VBoxUSB.inf' }).sha256
    if ((Get-FileHash -Algorithm SHA256 'C:\Program Files\usbipd-win\Drivers\VBoxUSB.inf').Hash.ToLowerInvariant() -ne $expectedInf) { throw 'Installed driver metadata differs from pinned source' }
    $result.status='STOPPING_SERVICE'; Save-Result
    $restore=$true
    Stop-Service -Name usbipd -ErrorAction Stop
    (Get-Service usbipd).WaitForStatus('Stopped',[TimeSpan]::FromSeconds(15))
    if ($Mode -eq 'no-port-cycle') { $env:REBORN_T265_SKIP_PORT_CYCLE='1' }
    else { Remove-Item Env:REBORN_T265_SKIP_PORT_CYCLE -ErrorAction SilentlyContinue }
    $arguments=@('server','Logging:LogLevel:Default=Debug',"usbipd:DiagnosticListenAddress=$ListenAddress","usbipd:DiagnosticClientAddress=$ClientAddress", "usbipd:DiagnosticSeconds=$Seconds", ('usbipd:DiagnosticStopFile="'+(Join-Path $SessionDirectory 'stop')+'"'))
    New-NetFirewallRule -Name $ruleName -DisplayName 'T265 bounded USB/IP diagnostic' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 3240 -LocalAddress $ListenAddress -RemoteAddress $ClientAddress -Program $exe -Profile Any | Out-Null
    $firewallCreated=$true
    # The read-only cwd matrix fails with a UNC working directory.
    # Keep executable/data in WSL, but use a Windows cwd for the Windows host.
    $startInfo=New-Object Diagnostics.ProcessStartInfo
    $startInfo.FileName=$exe; $startInfo.Arguments=[string]::Join(' ',$arguments)
    $startInfo.UseShellExecute=$false; $startInfo.CreateNoWindow=$true
    $startInfo.WorkingDirectory=$env:SystemRoot
    $startInfo.RedirectStandardOutput=$true; $startInfo.RedirectStandardError=$true
    $server=[Diagnostics.Process]::Start($startInfo)
    $stdoutFile=[IO.File]::Open((Join-Path $SessionDirectory 'server.stdout.log'),[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::Read)
    $stderrFile=[IO.File]::Open((Join-Path $SessionDirectory 'server.stderr.log'),[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::Read)
    $stdoutCopy=$server.StandardOutput.BaseStream.CopyToAsync($stdoutFile)
    $stderrCopy=$server.StandardError.BaseStream.CopyToAsync($stderrFile)
    $result.serverPid=$server.Id; $result.status='RUNNING'; Save-Result
    $deadline=(Get-Date).AddSeconds($Seconds)
    while (-not $server.HasExited -and (Get-Date) -lt $deadline -and -not (Test-Path (Join-Path $SessionDirectory 'stop'))) {
        Start-Sleep -Milliseconds 200
        $server.Refresh()
        $stdoutFile.Flush(); $stderrFile.Flush()
    }
    $result.status='BOUNDED_STOP'
    if ($server.HasExited) {
        $result.serverExitCode=$server.ExitCode
        if ((Get-Date) -lt $deadline.AddSeconds(-2) -and -not (Test-Path (Join-Path $SessionDirectory 'stop'))) { throw "Diagnostic server exited before its deadline: $($server.ExitCode)" }
    }
}
catch { $result.status='ERROR'; $result.error=$_.Exception.Message }
finally {
    if ($server -and -not $server.HasExited) {
        New-Item -ItemType File -Path (Join-Path $SessionDirectory 'stop') -Force | Out-Null
        if (-not $server.WaitForExit(10000)) { Stop-Process -Id $server.Id -Force -ErrorAction Continue; $result.forcedServerTermination=$true }
    }
    try {
        if ($stdoutCopy) { $stdoutCopy.Wait(5000) | Out-Null }
        if ($stderrCopy) { $stderrCopy.Wait(5000) | Out-Null }
    } catch { $result.logCopyError=$_.Exception.Message }
    try { if ($stdoutFile) { $stdoutFile.Dispose() }; if ($stderrFile) { $stderrFile.Dispose() } }
    catch { $result.logCloseError=$_.Exception.Message }
    if ($firewallCreated) {
        try { Remove-NetFirewallRule -Name $ruleName -ErrorAction Stop; $result.temporaryFirewallRemoved=$true }
        catch { $result.firewallRestoreError=$_.Exception.Message }
    }
    if ($restore) {
        try {
            Start-Service -Name usbipd -ErrorAction Stop
            (Get-Service usbipd).WaitForStatus('Running',[TimeSpan]::FromSeconds(15))
            $result.serviceRestored=$true
        } catch { $result.restoreError=$_.Exception.Message }
    }
    Save-Result
}
if ($result.status -eq 'ERROR' -or $result.firewallRestoreError -or ($restore -and -not $result.serviceRestored)) { exit 1 }
