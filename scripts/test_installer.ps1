# Install in a new, disposable tree without a Start menu entry or uninstall registry entry.
$ErrorActionPreference = 'Stop'
$installer = Get-Item -Path 'artifacts/GeoShottr-*-windows-x64-setup.exe'
if (@($installer).Count -ne 1) { throw 'Expected a single setup executable' }
$work = New-Item -ItemType Directory -Path (Join-Path (Resolve-Path build) ([guid]::NewGuid().ToString()))
$target = Join-Path $work 'Test Install'
$env:GEOSHOTTR_HOME = Join-Path $work 'test-profile'
$env:QT_QPA_PLATFORM = 'offscreen'
function Invoke-GeoShottrTestProcess([string] $Executable, [string] $Arguments) {
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -PassThru -WindowStyle Hidden
    if (-not $process.WaitForExit(90000)) { throw "Timed out running $Executable" }
    if ($process.ExitCode -ne 0) { throw "Failed with exit $($process.ExitCode) in $Executable" }
}
$flags = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
Invoke-GeoShottrTestProcess $installer.FullName "$flags /NOICONS /SP- /TestInstall=1 /DIR=""$target"" /LOG=""$work\install.log"""
$exe = Join-Path $target 'GeoShottr.exe'
if ((Get-FileHash $exe).Hash -ne (Get-FileHash dist/GeoShottr/GeoShottr.exe).Hash) { throw 'Installed EXE differs from portable EXE' }
Invoke-GeoShottrTestProcess $exe '--self-test'
Invoke-GeoShottrTestProcess $exe '--ui-test'
Invoke-GeoShottrTestProcess (Join-Path $target 'unins000.exe') $flags
for ($i=0; $i -lt 30 -and (Test-Path $exe); $i++) { Start-Sleep 1 }
if (Test-Path $exe) { throw 'Application was not uninstalled' }
Write-Output 'Isolated Windows install, EXE verification, self-test, UI startup and uninstall passed.'
