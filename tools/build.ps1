$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Push-Location $root
try {
    if (!(Test-Path app/vendor/vision/cv2) -or !(Test-Path app/vendor/cvAutoTrack/cvAutoTrack.dll)) {
        throw "Install the required Python packages and upstream cvAutoTrack DLL as described in the README."
    }
    py -3.13 tools/package_trail.py
    if ($LASTEXITCODE -ne 0) { throw "Packaging failed" }
    New-Item -ItemType Directory -Force dist | Out-Null
    $compiler = Join-Path $env:WINDIR "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    $output = Join-Path $root "dist\TeyvatTrail.exe"
    $icon = (Resolve-Path app\data\teyvat-trail.ico).Path
    $payload = (Resolve-Path tools\TeyvatTrail-payload.zip).Path
    $source = (Resolve-Path tools\TrailLauncher.cs).Path
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ "/out:$output" "/win32icon:$icon" "/resource:$payload,TeyvatTrail.payload" /reference:System.IO.Compression.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll $source
    if ($LASTEXITCODE -ne 0) { throw "Compilation failed" }
    $p = Start-Process -FilePath (Resolve-Path dist/TeyvatTrail.exe) -ArgumentList '--self-test' -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Executable self-test failed; see dist/TeyvatTrail-user/self-test.log" }
    Get-FileHash dist/TeyvatTrail.exe -Algorithm SHA256
} finally { Pop-Location }

