# Install in a new, disposable tree without a Start menu entry or uninstall registry entry.
$ErrorActionPreference = 'Stop'
$installer = Get-Item -Path 'artifacts/GeoShottr-*-windows-x64-setup.exe'
if (@($installer).Count -ne 1) { throw 'Expected a single setup executable' }
$work = New-Item -ItemType Directory -Path (Join-Path (Resolve-Path build) ([guid]::NewGuid().ToString()))
$target = Join-Path $work 'Test Install'
$previousHome = $env:GEOSHOTTR_HOME
$previousPlatform = $env:QT_QPA_PLATFORM
function Invoke-GeoShottrTestProcess([string] $Executable, [string] $Arguments) {
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -PassThru -WindowStyle Hidden
    if (-not $process.WaitForExit(90000)) { throw "Timed out running $Executable" }
    if ($process.ExitCode -ne 0) { throw "Failed with exit $($process.ExitCode) in $Executable" }
}

function Assert-GeoShottrLog([string] $Path, [string] $Expected) {
    # Inno Setup can suppress a scripting exception and still exit with code zero.
    $log = Get-Content -LiteralPath $Path -Raw
    $problem = 'Exception message:|Internal error:|Runtime error|suppressed message box|Could not remove the GeoShottr login entry|Need to restart Windows\? Yes'
    if ($log -match $problem) { throw "Installer reported an error in $Path ($($Matches[0]))" }
    if (-not $log.Contains($Expected)) { throw "Missing '$Expected' in $Path" }
}

$flags = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
$setupFlags = "$flags /NOICONS /SP- /TestInstall=1 /NOCLOSEAPPLICATIONS /NORESTARTAPPLICATIONS /DIR=""$target"""
$exe = Join-Path $target 'GeoShottr.exe'
$uninstaller = Join-Path $target 'unins000.exe'
$expectedHash = (Get-FileHash -LiteralPath 'dist/GeoShottr/GeoShottr.exe').Hash
$sentinel = Join-Path $target 'user-file.txt'
try {
    $env:GEOSHOTTR_HOME = Join-Path $work 'test-profile'
    $env:QT_QPA_PLATFORM = 'offscreen'
    foreach ($phase in 'install', 'upgrade') {
        $logPath = Join-Path $work "$phase.log"
        Invoke-GeoShottrTestProcess $installer.FullName "$setupFlags /LOG=""$logPath"""
        Assert-GeoShottrLog $logPath 'Installation process succeeded.'
        if (Select-String -LiteralPath $logPath -SimpleMatch -Pattern '-- Icon entry --', 'Creating new uninstall key:', '--remove-addons') {
            throw "Unexpected shortcut, uninstall key or add-on UI during $phase"
        }
        if ((Get-FileHash -LiteralPath $exe).Hash -ne $expectedHash) { throw "Wrong executable after $phase" }
        if (-not (Test-Path -LiteralPath $uninstaller)) { throw "No uninstaller after $phase" }
        if ($phase -eq 'install') {
            Set-Content -LiteralPath $sentinel -Value 'keep' -NoNewline
        } else {
            Assert-GeoShottrLog $logPath 'Will append to existing uninstall log'
        }
        Invoke-GeoShottrTestProcess $exe '--self-test'
        Invoke-GeoShottrTestProcess $exe '--ui-test'
    }
    # The interactive uninstall helper should exit cleanly with no registered add-ons.
    Invoke-GeoShottrTestProcess $exe '--remove-addons'
    $logPath = Join-Path $work 'uninstall.log'
    Invoke-GeoShottrTestProcess $uninstaller "$flags /LOG=""$logPath"""
    for ($i=0; $i -lt 30 -and (Test-Path -LiteralPath $uninstaller); $i++) { Start-Sleep -Seconds 1 }
    Assert-GeoShottrLog $logPath 'GeoShottr: skipping the toolbar dialog during silent uninstall.'
    Assert-GeoShottrLog $logPath 'Removed all? Yes'
    if (Select-String -LiteralPath $logPath -SimpleMatch -Pattern '--remove-addons', 'GeoShottr: checking for installed toolbars.') {
        throw 'Silent uninstall attempted to launch the interactive toolbar dialog'
    }
    if ((Get-Content -LiteralPath $sentinel -Raw) -ne 'keep') { throw 'User file changed' }
    $leftovers = Get-ChildItem -LiteralPath $target -Force | Where-Object { $_.FullName -ne $sentinel }
    if ($leftovers) { throw "Files left behind after uninstall: $leftovers" }
    Write-Output "Isolated install, upgrade, app startup, uninstall and user-file preservation passed. Logs in $work"
} finally {
    $env:GEOSHOTTR_HOME = $previousHome
    $env:QT_QPA_PLATFORM = $previousPlatform
}
