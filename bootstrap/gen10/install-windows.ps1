# Provision the verified Windows bootstrap independently of a developer checkout.
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$env:GIT_TERMINAL_PROMPT='0'
$root=Join-Path $env:LOCALAPPDATA 'MNCS-Gen10'
$work=Join-Path $root 'build-968206c'
New-Item -ItemType Directory -Force $work | Out-Null
function Invoke-Checked([string]$Program,[string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed ($LASTEXITCODE)" }
}
function Get-Snapshot($Name,$Revision,[string[]]$Paths) {
    $dir=Join-Path $work $Name
    if (!(Test-Path "$dir\.git")) {
        Invoke-Checked git @('init','-q',$dir)
    }
    Invoke-Checked git @('-C',$dir,'-c','credential.helper=','fetch','-q','--depth=1',"https://github.com/epi13/$Name.git",$Revision)
    if ((git -C $dir rev-parse FETCH_HEAD) -ne $Revision) { throw "Unexpected revision for $Name" }
    Invoke-Checked git (@('-C',$dir,'-c','core.autocrlf=false','checkout',$Revision,'--')+$Paths)
}
Get-Snapshot mncs-language f06513c35583ab74258b360ca4a903d9b487f14f @('Cargo.toml','Cargo.lock','crates','library')
Get-Snapshot mncs-compiler 968206cd01adecdc1f3c3d0d6728593c1ce3c2d3 @('bootstrap/gen10')
Get-Snapshot mncs-stdlib 90eaa0c5a94355ab7f3ecaf46c0f93c79d62e4b0 @('library')
Get-Snapshot mncs-test 312bb983067d60b160424fe5397e9a53b917dad5 @('native','native-applications','schemas','mncs-test.toml')
Push-Location "$work\mncs-language"
try {
    foreach ($patch in 'windows-publication','owned-admission','paged-observation','application-stdin','static-proofs') {
        Invoke-Checked git @('-c','core.autocrlf=false','apply','--index',"$work\mncs-compiler\bootstrap\gen10\$patch.patch")
    }
    $src='crates\mncs-cli\src\main.rs'
    $text=[IO.File]::ReadAllText((Resolve-Path $src))
    $before=[regex]::new('(?s)fn library_roots\(\) -> Vec<PathBuf> \{.*?\n\}')
    if ($before.Matches($text).Count -ne 1) { throw 'Unexpected path resolver' }
    $after='fn library_roots() -> Vec<PathBuf> {
    std::env::split_paths(&std::env::var_os("MNCS_LIBRARY_PATH").unwrap_or_default())
        .filter(|path| !path.as_os_str().is_empty()).collect()
}'
    [IO.File]::WriteAllText((Resolve-Path $src),$before.Replace($text,$after),[Text.UTF8Encoding]::new($false))
    Invoke-Checked cargo @('build','--locked','-p','mncs-cli','--release','-j','4')
} finally { Pop-Location }
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'MNCS-Gen10'
$work=Join-Path $root 'build-968206c'
$bin=Join-Path $root 'bin'
$cli=Join-Path $bin 'mncs-gen10.exe'
$build=Join-Path $work 'mncs-language\target\release\mncs.exe'
if (!(Test-Path $build -PathType Leaf)) {throw 'Build is missing'}
$vars=@{
    MNCS_LIBRARY_PATH="$root\mncs-stdlib\library"
    MNCS_STDLIB_ROOT="$root\mncs-stdlib"
    MNCS_TEST_ROOT="$root\mncs-test"
}
foreach($name in 'mncs-stdlib','mncs-test') {
    New-Item -ItemType Directory -Force "$root\$name" | Out-Null
    & robocopy.exe "$work\$name" "$root\$name" /E /XD .git /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) {throw "Could not install $name"}
}
foreach ($key in $vars.Keys) {
    [Environment]::SetEnvironmentVariable($key,$vars[$key],'Process')
}
$fixture=Join-Path $work 'gen10-path.mncs'
@'
mncs 0.19;
module mncs.windows.probe;
use mncs.test.assertions;
use mncs.test.suite;
use mncs.std.hex.v1 as hex;
test gen10_path() -> (result: TestResult) {
    return from_assertion(equals_bool(true, hex.encode_nibble(10) == 97, 80131));
}
'@ | Set-Content -Encoding ASCII $fixture
$report=& $build test $fixture --library "$env:MNCS_TEST_ROOT\native" --library "$env:MNCS_LIBRARY_PATH" --format json
if ($LASTEXITCODE -ne 0) {throw "Gen-10 test failed: $report"}
$result=$report | ConvertFrom-Json
if ($result.classification -ne 'passed' -or $result.execution.fallback -ne $false -or $result.tests.Count -ne 1) {throw 'Unexpected test evidence'}
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_static_proofs.py", $build)
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_proof_joins.py", $build)
New-Item -ItemType Directory -Force $bin | Out-Null
Copy-Item $build "$cli.new" -Force
if ((Get-FileHash $build).Hash -ne (Get-FileHash "$cli.new").Hash) {throw 'Binary copy failed'}
if (Test-Path $cli) {
    [IO.File]::Replace("$cli.new",$cli,"$cli.previous")
} else {
    Move-Item "$cli.new" $cli
}
foreach ($key in $vars.Keys) {
    [Environment]::SetEnvironmentVariable($key,$vars[$key],'User')
}
# Preserve other user entries and keep repeated installs idempotent.
$userPath=[Environment]::GetEnvironmentVariable('Path','User')
if (($userPath -split ';') -notcontains $bin) {
    [Environment]::SetEnvironmentVariable('Path',"$bin;$userPath",'User')
}
$env:Path="$bin;$env:Path"
Get-Command mncs-gen10 | Select-Object -ExpandProperty Source
Get-FileHash $cli | Select-Object -ExpandProperty Hash
Write-Output "Gen-10 $($result.classification) $($result.execution.backend)"
