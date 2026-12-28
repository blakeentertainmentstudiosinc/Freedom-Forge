# Compile the bundled WinForms/WebView2 host without opening a Forge window.
# Useful after updating docking code, before launching the application.
$ErrorActionPreference = 'Stop'
$desktop = Join-Path (Split-Path -Parent $PSScriptRoot) 'desktop'
try {
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
    Add-Type -AssemblyName System.Drawing -ErrorAction Stop
    $core = Join-Path $desktop 'Microsoft.Web.WebView2.Core.dll'
    $forms = Join-Path $desktop 'Microsoft.Web.WebView2.WinForms.dll'
    $source = Join-Path $desktop 'ForgeWindow.cs'
    $entry = Join-Path $desktop 'ForgeDesktopHost.cs'
    foreach ($file in @($core, $forms, $source, $entry)) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) {
            throw "Missing required host file: $file"
        }
    }
    # This loads precisely the same assemblies and uses the same Add-Type
    # compilation settings as desktop/Launch_Window.ps1.
    & (Join-Path $desktop 'Check_WebView2.ps1') -Repair | Out-Null
    Add-Type -Path $core -ErrorAction Stop
    Add-Type -Path $forms -ErrorAction Stop
    # Verify the real GUI executable, not an in-memory library that could
    # compile while the production WindowsApplication target fails.
    $testExe = Join-Path $env:TEMP 'Freedom Forge Desktop Compile Test.exe'
    Remove-Item -LiteralPath $testExe -Force -ErrorAction SilentlyContinue
    Add-Type -Path @($source, $entry) -OutputAssembly $testExe -OutputType WindowsApplication -ReferencedAssemblies @(
        'System.dll', 'System.Core.dll', 'System.Drawing.dll',
        'System.Windows.Forms.dll', $core, $forms
    ) -IgnoreWarnings -ErrorAction Stop
    if(!(Test-Path -LiteralPath $testExe)){throw 'Compiler returned without producing an EXE.'}
    Remove-Item -LiteralPath $testExe -Force
    Write-Host 'PASS: native Freedom Forge desktop EXE compiles.' -ForegroundColor Green
    exit 0
} catch {
    $message = ($_ | Format-List * -Force | Out-String)
    $log = Join-Path $env:TEMP 'Freedom_Forge_Host_Compile_Error.txt'
    try { Set-Content -LiteralPath $log -Value $message -Encoding UTF8 } catch {}
    Write-Host "FAIL: Host compile check did not pass. See $log" -ForegroundColor Red
    Write-Host $message
    exit 1
}
