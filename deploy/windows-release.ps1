[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Probe','Stage','Activate','Rollback')][string]$Mode,
    [Parameter(Mandatory)][string]$CandidateDirectory,
    [Parameter(Mandatory)][string]$InstallDirectory,
    [string]$DataDirectory = $(if ($env:FLOEM_SERVER_DATA) {$env:FLOEM_SERVER_DATA} else {Join-Path $env:LOCALAPPDATA 'FloemBI\pilot-server'})
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$installed=(Get-Item -LiteralPath $InstallDirectory).FullName
$candidate=(Get-Item -LiteralPath $CandidateDirectory).FullName
$manifest=Join-Path $candidate 'manifest.json'
$id=(Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash.Substring(0,16)
$release=Join-Path $installed ('release-assistant-'+$id)
$built=Join-Path $candidate 'dist\FloemBI-Sunucu'
$nextExe=Join-Path $release 'FloemBI-Sunucu.exe'
$previous=Join-Path $release 'previous'
$liveExe=Join-Path $installed 'FloemBI-Sunucu.exe'
$liveWeb=Join-Path $installed 'web'
$taskName='FloemBI-Yayin'
$base='http://127.0.0.1:8811'

function Assert-Directory([string]$target) {
    $item=Get-Item -LiteralPath $target
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw "Unexpected directory: $target"}
}
function Verify-Directory([string]$dir,[string]$prefix) {
    Assert-Directory $dir
    $count=0
    foreach ($file in Get-ChildItem -Force -Recurse -LiteralPath $dir) {
        if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Release contains a filesystem link'}
        if ($file.PSIsContainer) {continue}
        $relative=$prefix+$file.FullName.Substring($dir.Length+1).Replace('\','/')
        $entry=$hashes.PSObject.Properties[$relative]
        if ($null -eq $entry -or (Get-FileHash -LiteralPath $file.FullName).Hash -ine $entry.Value) {throw "Release hash mismatch: $relative"}
        $count++
    }
    $expectedCount=@($hashes.PSObject.Properties.Name | Where-Object {$_.StartsWith($prefix,[StringComparison]::Ordinal)}).Count
    if ($count -ne $expectedCount) {throw 'Release is incomplete'}
}
function Verify-Staged {
    Verify-Directory (Join-Path $release 'web') 'web/'
    Verify-Directory $runtime ($rtName+'/')
    if ((Get-FileHash -LiteralPath $nextExe).Hash -ine $hashes.'FloemBI-Sunucu.exe') {throw 'Publisher hash mismatch'}
}
function Move-InstalledDirectory([string]$from,[string]$to) {
    foreach ($dir in @($from,$to)) {
        $full=[IO.Path]::GetFullPath($dir)
        if (!$full.StartsWith($installed+'\',[StringComparison]::OrdinalIgnoreCase)) {throw 'Move outside installation refused'}
        $parent=[IO.DirectoryInfo]::new([IO.Path]::GetDirectoryName($full))
        while ($parent.FullName -ine $installed) {
            Assert-Directory $parent.FullName
            $parent=$parent.Parent
        }
    }
    Assert-Directory $from
    [IO.Directory]::Move($from,$to)
}
function Exercise-Swap {
    $probe=[IO.Directory]::CreateDirectory((Join-Path $installed ('probe-'+[guid]::NewGuid().ToString('N')))).FullName
    $one=Join-Path $probe 'old'
    $two=Join-Path $probe 'new'
    $backup=Join-Path $probe 'backup'
    try {
        [IO.File]::WriteAllText($one,'old'); [IO.File]::WriteAllText($two,'new')
        [IO.File]::Replace($two,$one,$backup)
        [IO.File]::Replace($backup,$one,$two)
        if ([IO.File]::ReadAllText($one) -ne 'old') {throw 'Rollback probe failed'}
        $web=[IO.Directory]::CreateDirectory((Join-Path $probe 'web')).FullName
        $moved=Join-Path $probe 'saved'
        Move-InstalledDirectory $web $moved
        Move-InstalledDirectory $moved $web
        [IO.Directory]::Delete($web)
    } finally {
        foreach ($item in $one,$two,$backup) {[IO.File]::Delete($item)}
        [IO.Directory]::Delete($probe)
    }
}
function Task([string]$name) {
    Get-ScheduledTask -TaskName $name -TaskPath '\'
}
function Stop-JobTask([string]$name) {
    if ((Task $name).State -eq 'Running') {Stop-ScheduledTask -TaskName $name -TaskPath '\'}
    for ($i=0;$i -lt 60;$i++) {
        if ((Task $name).State -ne 'Running') {return}
        Start-Sleep -Milliseconds 250
    }
    throw "Could not stop $name"
}
function Start-JobTask([string]$name) {
    if ((Task $name).State -ne 'Running') {Start-ScheduledTask -TaskName $name -TaskPath '\'}
}
function Stop-Publisher {
    Stop-JobTask $taskName
    # Görev PowerShell sarmalayıcısıyla çalışıyorsa durdurma yalnız sarmalayıcıyı kapatabilir; bu kurulumun
    # 'sunucu' süreci açık kalırsa 8811 boşalmaz. Tünel ('tunel') ve başka kurulumların süreçlerine dokunulmaz.
    Get-CimInstance Win32_Process -Filter "Name='FloemBI-Sunucu.exe'" | Where-Object {
        $_.ExecutablePath -ieq $liveExe -and $_.CommandLine.Trim().EndsWith(' sunucu')
    } | ForEach-Object {Stop-Process -Id $_.ProcessId -Force}
}
function Code([string]$url,[switch]$Post) {
    $method=if ($Post) {'POST'} else {'GET'}
    $code=& curl.exe --noproxy '*' --silent --connect-timeout 2 --max-time 3 -X $method -o NUL -w '%{http_code}' $url
    return [string]$code
}
function Wait-Publisher([string]$directory,[bool]$assistant) {
    $index=[IO.File]::ReadAllText((Join-Path $directory 'web\index.html'))
    $asset=[regex]::Match($index,'src="(/assets/[^"]+\.js)"').Groups[1].Value
    if (!$asset) {throw 'Bundle entry missing'}
    for ($i=0;$i -lt 80;$i++) {
        if ((Code ($base+'/api/health')) -eq '200') {break}
        Start-Sleep -Milliseconds 500
    }
    $html=& curl.exe --noproxy '*' --silent --fail --max-time 5 ($base+'/')
    if ($LASTEXITCODE -or !($html -join '').Contains($asset) -or (Code ($base+$asset)) -ne '200') {throw 'Frontend release mismatch'}
    if ((Code ($base+'/api/reports/1')) -ne '401') {throw 'Report authentication check failed'}
    if ($assistant) {
        foreach ($name in 'plan','commands') {
            if ((Code ($base+'/api/workspaces/1/assistant/'+$name) -Post) -ne '401') {throw "Assistant endpoint check failed: $name"}
        }
        if ((Code ($base+'/api/workspaces/1/assistant/evidence/00000000-0000-4000-8000-000000000001')) -ne '401') {throw 'Assistant evidence authentication check failed'}
    }
}
Assert-Directory $installed
if ($Mode -eq 'Probe') {
    Exercise-Swap
    Write-Output 'Installation ACL probe passed: isolated file replace, directory swap and restore'
    return
}
$hashes=Get-Content -Raw -Encoding UTF8 -LiteralPath $manifest | ConvertFrom-Json
$runtimes=@($hashes.PSObject.Properties.Name | ForEach-Object {$_.Split('/')[0]} | Where-Object {$_ -match '^_internal-asst-[a-f0-9]{16}$'} | Select-Object -Unique)
if ($runtimes.Count -ne 1) {throw 'A unique runtime directory is required'}
$rtName=$runtimes[0]
$runtime=Join-Path $installed $rtName
$lock=[IO.File]::Open((Join-Path $installed '.publication-switch.lock'),'OpenOrCreate','ReadWrite','None')
try {
    if ($Mode -eq 'Stage') {
        Exercise-Swap
        if (!(Test-Path -LiteralPath $runtime)) {
            $incoming=Join-Path $installed ('stage-runtime-'+[guid]::NewGuid().ToString('N'))
            Copy-Item -LiteralPath (Join-Path $built $rtName) -Destination $incoming -Recurse
            Verify-Directory $incoming ($rtName+'/')
            Move-InstalledDirectory $incoming $runtime
        }
        if (!(Test-Path -LiteralPath $release)) {
            $incoming=[IO.Directory]::CreateDirectory((Join-Path $installed ('stage-web-'+[guid]::NewGuid().ToString('N')))).FullName
            Copy-Item -LiteralPath (Join-Path $built 'web') -Destination (Join-Path $incoming 'web') -Recurse
            Copy-Item -LiteralPath (Join-Path $built 'FloemBI-Sunucu.exe') -Destination $incoming
            Move-InstalledDirectory $incoming $release
        }
        Verify-Staged
        Write-Output "Staged $release"
        return
    }
    Verify-Staged
    $task=Task $taskName
    $current=$task.Actions[0]
    # Görev yayın programını doğrudan ya da pencereyi gizleyen PowerShell sarmalayıcısıyla çalıştırabilir.
    $hidden=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $wrapped='-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -Command "& '''+$liveExe+''' sunucu; exit $LASTEXITCODE"'
    $direct=($current.Execute -ieq $liveExe -and $current.Arguments.Trim() -ieq 'sunucu')
    $viaShell=($current.Execute -ieq $hidden -and $current.Arguments.Trim() -ieq $wrapped)
    if (@($task.Actions).Count -ne 1 -or -not ($direct -or $viaShell) -or
        $current.WorkingDirectory -ine $installed) {throw 'Unexpected scheduled publisher action'}
    if ($Mode -eq 'Activate') {
        $target=$release
        if ((Get-FileHash -LiteralPath $liveExe).Hash -ieq $hashes.'FloemBI-Sunucu.exe') {Wait-Publisher $release $true; return}
        if (!(Test-Path -LiteralPath $previous)) {
            $snap=[IO.Directory]::CreateDirectory((Join-Path $release ('save-'+[guid]::NewGuid().ToString('N')))).FullName
            Copy-Item -LiteralPath $liveWeb -Destination (Join-Path $snap 'web') -Recurse
            Copy-Item -LiteralPath $liveExe -Destination $snap
            if ((Get-FileHash -LiteralPath $liveExe).Hash -ne (Get-FileHash -LiteralPath (Join-Path $snap 'FloemBI-Sunucu.exe')).Hash) {throw 'Rollback copy mismatch'}
            Move-InstalledDirectory $snap $previous
        } elseif ((Get-FileHash -LiteralPath $liveExe).Hash -ne (Get-FileHash -LiteralPath (Join-Path $previous 'FloemBI-Sunucu.exe')).Hash) {
            throw 'Current publisher differs from recorded rollback point'
        }
    } else {
        $target=$previous
        Assert-Directory $target
        $active=(Get-FileHash -LiteralPath $liveExe).Hash
        $prior=(Get-FileHash -LiteralPath (Join-Path $previous 'FloemBI-Sunucu.exe')).Hash
        if ($active -ieq $prior -and (Test-Path -LiteralPath (Join-Path $liveWeb 'index.html'))) {
            $liveIndex=(Get-FileHash -LiteralPath (Join-Path $liveWeb 'index.html')).Hash
            $oldIndex=(Get-FileHash -LiteralPath (Join-Path $previous 'web/index.html')).Hash
            if ($liveIndex -eq $oldIndex) {Wait-Publisher $previous $false; return}
        }
        if ($active -ine $hashes.'FloemBI-Sunucu.exe' -and $active -ine $prior) {throw 'This release is not the active publisher'}
    }
    $work=[IO.Directory]::CreateDirectory((Join-Path $release ('switch-'+[guid]::NewGuid().ToString('N')))).FullName
    $newWeb=Join-Path $work 'web'
    $newExe=Join-Path $work 'new.exe'
    $oldWeb=Join-Path $work 'old-web'
    $oldExe=Join-Path $work 'old.exe'
    Copy-Item -LiteralPath (Join-Path $target 'web') -Destination $newWeb -Recurse
    Copy-Item -LiteralPath (Join-Path $target 'FloemBI-Sunucu.exe') -Destination $newExe
    $db=(Get-Item -LiteralPath (Join-Path $DataDirectory 'floem.db')).FullName
    $python=(Get-Item -LiteralPath (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe')).FullName
    $helper=Join-Path $PSScriptRoot 'windows_release_metadata.py'
    $backupRoot=[IO.Directory]::CreateDirectory((Join-Path (Split-Path $db -Parent) 'deployment-backups')).FullName
    $backup=Join-Path $backupRoot ('meta-'+[guid]::NewGuid().ToString('N')+'.sqlite')
    $webInstalled=$false
    try {
        Stop-Publisher
        for ($i=0;$i -lt 40;$i++) {
            if ((Code ($base+'/api/health')) -eq '000') {break}
            Start-Sleep -Milliseconds 250
        }
        if ((Code ($base+'/api/health')) -ne '000') {throw 'Port 8811 still in use'}
        & $python $helper backup $db $backup
        if ($LASTEXITCODE -ne 0) {throw 'Metadata backup failed'}
        if (Test-Path -LiteralPath $liveWeb) {Move-InstalledDirectory $liveWeb $oldWeb}
        Move-InstalledDirectory $newWeb $liveWeb
        $webInstalled=$true
        [IO.File]::Replace($newExe,$liveExe,$oldExe)
        Start-JobTask $taskName
        Wait-Publisher $target ($Mode -eq 'Activate')
        & $python $helper check $db $backup
        if ($LASTEXITCODE -ne 0) {throw 'Account or metadata check failed'}
    } catch {
        $failure=$_
        if (Test-Path -LiteralPath $oldExe) {
            Stop-Publisher
            [IO.File]::Replace($oldExe,$liveExe,$newExe)
        }
        if ($webInstalled) {Move-InstalledDirectory $liveWeb $newWeb}
        if (Test-Path -LiteralPath $oldWeb) {Move-InstalledDirectory $oldWeb $liveWeb}
        Start-JobTask $taskName
        Wait-Publisher $installed ($Mode -eq 'Rollback')
        throw $failure
    }
    Write-Output "Active $target ; metadata backup $backup"
} finally {
    $lock.Dispose()
}
