[CmdletBinding()]
param(
    [string] $Python = "python",
    [string] $Output,
    [string] $Solver,
    [string[]] $SolverDlls = @()
)

$ErrorActionPreference = "Stop"
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$resources = Join-Path $project "src/nonlocgui/resources"
$pythonExe = (Get-Command $Python -CommandType Application -ErrorAction Stop).Source
$version = & $pythonExe -c "import platform, sys; sys.path.insert(0,sys.argv[1]); from nonlocgui import __version__; assert platform.machine() == 'AMD64'; print(__version__)" (Join-Path $project "src")
if ($LASTEXITCODE -ne 0) { throw "Install .[portable] with Windows x64 Python in a clean virtual environment." }

$extras = @{}
if ($Solver) {
    $file = Get-Item -LiteralPath $Solver
    if ($file.Extension -ine ".exe" -or $file.PSIsContainer) { throw "Provide a Windows NonLocFEM executable." }
    $extras["NonLocFEM.exe"] = $file.FullName
}
foreach ($dll in $SolverDlls) {
    $file = Get-Item -LiteralPath $dll
    if (-not $Solver -or $file.Extension -ine ".dll" -or $file.PSIsContainer -or $extras.ContainsKey($file.Name)) {
        throw "Specify -Solver and distinct solver DLL files."
    }
    $extras[$file.Name] = $file.FullName
}

# Use a fresh release directory so PyInstaller cannot delete an existing installation.
if (-not $Output) { $Output = Join-Path $project "dist/windows" }
if (Test-Path -LiteralPath $Output) {
    if (-not (Test-Path -LiteralPath $Output -PathType Container) -or
        (Get-ChildItem -LiteralPath $Output -Force | Select-Object -First 1)) {
        throw "Use -Output with a new or empty directory. Existing files are preserved."
    }
}
$outputPath = (New-Item -ItemType Directory -Force -Path $Output).FullName
$work = (New-Item -ItemType Directory -Force -Path (Join-Path $project "build/pyinstaller")).FullName
$bundle = Join-Path $outputPath "NonLocGUI"
$previousPath = $env:Path
$previousCache = $env:PYINSTALLER_CONFIG_DIR
try {
    # Other tools on PATH sometimes supply incompatible ICU libraries for Qt.
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot;$(Split-Path -Parent $pythonExe)"
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $work "cache"
    $gmsh = & $pythonExe -c "import gmsh; print(gmsh.libpath)"
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $gmsh -PathType Leaf)) {
        throw "The selected Python environment needs a working Windows Gmsh package."
    }
    $builder = @(
        "-m", "PyInstaller", "--clean", "--windowed", "--onedir", "--noupx",
        "--name", "NonLocGUI", "--paths", (Join-Path $project "src"),
        "--distpath", $outputPath, "--workpath", $work, "--specpath", $work,
        "--icon", (Join-Path $resources "assets/nonloc.ico"),
        "--add-data", "${resources}:nonlocgui/resources",
        "--collect-data", "latex2mathml",
        "--recursive-copy-metadata", "mdit-py-plugins",
        "--copy-metadata", "Pygments",
        "--recursive-copy-metadata", "PySide6-WebEngine",
        "--add-binary", "${gmsh}:.", (Join-Path $project "tools/desktop.py")
    )
    & $pythonExe @builder
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
} finally {
    $env:Path = $previousPath
    $env:PYINSTALLER_CONFIG_DIR = $previousCache
}

foreach ($name in @("LICENSE", "THIRD_PARTY.md", "README.md", "windows_run.bat")) {
    Copy-Item -LiteralPath (Join-Path $project $name) -Destination $bundle
}
Copy-Item -LiteralPath (Join-Path $resources "GUI.md") -Destination $bundle
$docs = (New-Item -ItemType Directory -Path (Join-Path $bundle "docs")).FullName
foreach ($name in @("start.md", "setup.md", "troubleshooting.md", "solver.md", "development.md", "release.md")) {
    Copy-Item -LiteralPath (Join-Path $project "docs/$name") -Destination $docs
}
$images = (New-Item -ItemType Directory -Path (Join-Path $docs "images")).FullName
Copy-Item -Path (Join-Path $project "docs/images/*.png") -Destination $images
$licenses = (New-Item -ItemType Directory -Path (Join-Path $bundle "licenses")).FullName
$prefix = & $pythonExe -c "import sys; print(sys.prefix)"
$base = & $pythonExe -c "import sys; print(sys.base_prefix)"
Copy-Item -LiteralPath (Join-Path $base "LICENSE.txt") -Destination (Join-Path $licenses "Python.txt")
foreach ($name in @("LICENSE.txt", "CREDITS.txt")) {
    Copy-Item -LiteralPath (Join-Path $prefix "share/doc/gmsh/$name") -Destination (Join-Path $licenses "gmsh-$name")
}
Copy-Item -Path (Join-Path $resources "assets/licenses/*.txt") -Destination $licenses
Copy-Item -Path (Join-Path $prefix "Lib/site-packages/pyinstaller-*.dist-info/licenses/COPYING.txt") -Destination (Join-Path $licenses "PyInstaller.txt")

Add-Type -AssemblyName System.IO.Compression.FileSystem
$stem = Join-Path $outputPath "NonLocGUI-$version-windows-x64"
$zip = "$stem.zip"
[IO.Compression.ZipFile]::CreateFromDirectory($bundle, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
$digest = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText("$zip.sha256", "$digest  $([IO.Path]::GetFileName($zip))`n", [Text.Encoding]::ASCII)
Write-Output (Join-Path $bundle "NonLocGUI.exe")
Write-Output $zip
Write-Output "$zip.sha256"
if ($Solver) {
    # Keep both the base directory and its ZIP independent of the optional solver.
    $combined = "$stem-with-solver.zip"
    Copy-Item -LiteralPath $zip -Destination $combined
    $archive = [IO.Compression.ZipFile]::Open($combined, [IO.Compression.ZipArchiveMode]::Update)
    try {
        foreach ($entry in $extras.GetEnumerator()) {
            [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $entry.Value, "NonLocGUI/$($entry.Key)")
        }
    } finally {
        $archive.Dispose()
    }
    Write-Output $combined
}
