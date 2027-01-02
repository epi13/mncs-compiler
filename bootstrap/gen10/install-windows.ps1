# Provision the verified Windows bootstrap independently of a developer checkout.
param([switch]$PrepareOnly)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$env:GIT_TERMINAL_PROMPT='0'
$root=Join-Path $env:LOCALAPPDATA 'MNCS-Gen10'
$compilerRevision='3fd93f67f492369b8b4a33fcf27f379273ec5c45'
$work=Join-Path $root ("build-" + $compilerRevision.Substring(0,7))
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
    # Remove tracked patch additions absent from the pin on repeat builds.
    # Restrict checkout to the managed paths, leaving Cargo's target intact.
    Invoke-Checked git (@('-C',$dir,'-c','core.autocrlf=false','checkout','--no-overlay',$Revision,'--')+$Paths)
}
Get-Snapshot mncs-language f06513c35583ab74258b360ca4a903d9b487f14f @('Cargo.toml','Cargo.lock','crates','library')
Get-Snapshot mncs-compiler $compilerRevision @('bootstrap/gen10')
Get-Snapshot mncs-stdlib 90eaa0c5a94355ab7f3ecaf46c0f93c79d62e4b0 @('library')
Get-Snapshot mncs-test 312bb983067d60b160424fe5397e9a53b917dad5 @('native','native-applications','schemas','mncs-test.toml')
Push-Location "$work\mncs-language"
try {
    foreach ($patch in 'windows-publication','owned-admission','paged-observation','application-stdin','static-proofs','native-call-files','native-cache-lock','inventory-closure','test-receipt','iteration-steps','literal-range','terminal','windows-file-sync','ordered-libraries','generic-span','prefix-view','wasm-digest','process-digest','jit-digest','object-digest','thread-arenas','artifact-hex','parallel-admission','session-fingerprint','surviving-divisor','checked-index','float-vectors','lane-ranges','lane-flow','lane-reuse','binary64-math','binary64-power','module-constants','finite-default','intrinsic-success','checked-offsets','ordered-differences','selected-suffix') {
        Invoke-Checked git @('-c','core.autocrlf=false','apply','--index',"$work\mncs-compiler\bootstrap\gen10\$patch.patch")
    }
    # The sparse Language index contains Cargo.toml, Cargo.lock, crates and library.
    $tree=Invoke-Checked git @('write-tree')
    if ($tree -ne '8ddcd79b4eb9156d846a690a79959a85dc237619') {
        throw "Unexpected patched Language tree: $tree"
    }
    if ($PrepareOnly) {
        Write-Output $work
        return
    }
    Invoke-Checked cargo @('build','--locked','-p','mncs-cli','--release','-j','4')
} finally { Pop-Location }
$bin=Join-Path $root 'bin'
$cli=Join-Path $bin 'mncs-gen10.exe'
$build=Join-Path $work 'mncs-language\target\release\mncs.exe'
if (!(Test-Path $build -PathType Leaf)) {throw 'Build is missing'}
$vars=@{
    MNCS_GEN10_LIBRARY="$work\mncs-compiler\bootstrap\gen10\library"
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
# Verify the installed provider module with its real consumer before publication.
$stdlibPath=$env:MNCS_LIBRARY_PATH
try {
    $env:MNCS_LIBRARY_PATH="$env:MNCS_GEN10_LIBRARY;$stdlibPath"
    Invoke-Checked $build @('canonicalize', "$work\mncs-compiler\bootstrap\gen10\terminal_probe.mncs") | Out-Null
    Invoke-Checked $build @('canonicalize', "$work\mncs-compiler\bootstrap\gen10\generic_span.mncs") | Out-Null
    Invoke-Checked $build @('canonicalize', "$work\mncs-compiler\bootstrap\gen10\module_constants.mncs") | Out-Null
    Invoke-Checked $build @('canonicalize', "$work\mncs-compiler\bootstrap\gen10\finite_default.mncs") | Out-Null
} finally { $env:MNCS_LIBRARY_PATH=$stdlibPath }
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
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_inventory_closure.py", $build)
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_test_receipt.py", $build, "$env:MNCS_TEST_ROOT\native", "$env:MNCS_LIBRARY_PATH")
$proofs=Join-Path $work 'proofs'
if (Test-Path $proofs) { Remove-Item -Recurse -Force $proofs }
New-Item -ItemType Directory -Force $proofs | Out-Null
$obligations=& $build obligations "$work\mncs-compiler\bootstrap\gen10\static_proofs.mncs"
if ($LASTEXITCODE -ne 0) { throw "Gen-10 obligations failed ($LASTEXITCODE)" }
[IO.File]::WriteAllText("$proofs\report", (($obligations -join "`n") + "`n"), [Text.UTF8Encoding]::new($false))
$proofLog=@() | & $build run-app "$work\mncs-compiler\bootstrap\gen10\proof_gate.json" --no-cache --library "$env:MNCS_LIBRARY_PATH" --step-budget 128000000 --grant-fs "fs_root=$proofs" --grant-sha256 "binary=$build"
if ($LASTEXITCODE -ne 0) { throw "Gen-10 static proof gate failed ($LASTEXITCODE): $proofLog" }
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_signed_ranges.py", $build)
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_bit_ranges.py", $build)
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_decoder.py", $build)
Invoke-Checked python @('-I', "$work\mncs-compiler\bootstrap\gen10\check_finite_guards.py", $build)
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
if (($env:Path -split ';') -notcontains $bin) {
    $env:Path="$bin;$env:Path"
}
Get-Command mncs-gen10 | Select-Object -ExpandProperty Source
Get-FileHash $cli | Select-Object -ExpandProperty Hash
Write-Output "Gen-10 $($result.classification) $($result.execution.backend)"
