# Forge 0.5.3 desktop runtime diagnostic. No downloads or system changes.
$ErrorActionPreference = 'Stop'
Write-Output 'Desktop dependency smoke test:'
try {
    Write-Output ('PowerShell: ' + $PSVersionTable.PSVersion)
    Write-Output ('.NET: ' + [System.Environment]::Version)
    $core = Join-Path $PSScriptRoot 'Microsoft.Web.WebView2.Core.dll'
    $forms = Join-Path $PSScriptRoot 'Microsoft.Web.WebView2.WinForms.dll'
    Add-Type -AssemblyName System.Windows.Forms
    & (Join-Path $PSScriptRoot 'Check_WebView2.ps1') | Out-Null
    Add-Type -Path $core
    Add-Type -Path $forms
    [Microsoft.Web.WebView2.Core.CoreWebView2Environment]::SetLoaderDllFolderPath((Join-Path $PSScriptRoot 'win-x64'))
    Write-Output 'WebView2 .NET assemblies: loaded successfully'
    $runtimeRoot = Join-Path $PSScriptRoot '../runtime/webview2'
    $runtime = Get-ChildItem -Path $runtimeRoot -Filter msedgewebview2.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    $runtimePath = if ($runtime) { $runtime.DirectoryName } else { $null }
    $version = [Microsoft.Web.WebView2.Core.CoreWebView2Environment]::GetAvailableBrowserVersionString($runtimePath)
    Write-Output ('WebView2 browser runtime: ' + $version)
    Write-Output 'Desktop dependency test: PASS'
} catch {
    Write-Output ('Desktop dependency test: FAIL - ' + $_.Exception.ToString())
    exit 1
}
