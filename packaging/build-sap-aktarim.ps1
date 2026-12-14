# FloemSapAktarim.exe'yi derler (önce arayüzü) ve yanına üçüncü taraf lisans metinlerini yazar.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$output = Join-Path $root 'build\sap-aktarim'
$work = Join-Path $root 'build\sap-aktarim-work'
$python = Join-Path $root '.venv\Scripts\python.exe'
[IO.Directory]::CreateDirectory($output) | Out-Null
Push-Location $root
try {
    & npm.cmd run build -w '@floem/aktarim'
    if ($LASTEXITCODE) { throw 'Aktarım arayüzü derlenemedi.' }
} finally { Pop-Location }
& "$root\.venv\Scripts\pyinstaller.exe" --noconfirm --distpath $output --workpath $work "$PSScriptRoot\floem-sap-aktarim.spec"
if ($LASTEXITCODE) { throw 'FloemSapAktarim paketlenemedi.' }
& $python (Join-Path $PSScriptRoot 'third_party_notices.py') (Join-Path $output 'UCUNCU-TARAF-LISANSLARI.txt') duckdb pyarrow sqlglot pyodbc pydantic pyyaml --ek (Join-Path $root 'apps\aktarim\dist\THIRD-PARTY-LICENSES.md')
if ($LASTEXITCODE) { throw 'Lisans metinleri yazılamadı.' }
Write-Output "$output\FloemSapAktarim.exe"
