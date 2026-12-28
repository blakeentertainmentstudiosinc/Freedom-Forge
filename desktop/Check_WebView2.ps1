# Forge 0.5.2: scoped Windows download-mark repair.
# Do not disable SmartScreen, Defender, execution policy or .NET trust checks.
param([switch]$Repair)
$ErrorActionPreference = 'Stop'

$parts = @(
    @{ File = 'Microsoft.Web.WebView2.Core.dll'; Sha256 = '8219a3135436c147f8eb02fb831e99596103eebc18b6d7b794ca93f4c67018a2' }
    @{ File = 'Microsoft.Web.WebView2.WinForms.dll'; Sha256 = 'c48f8d729dc531288d2c53a6241effe7922ed1b947850b2442008a945c098c48' }
    @{ File = 'win-x64/WebView2Loader.dll'; Sha256 = 'eb5335edeaa6f2122c044e82aab2351dc8c9b4e0fe5e578c71922fb61be285e7' }
)
foreach ($part in $parts) {
    $path = Join-Path $PSScriptRoot $part.File
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "A required WebView2 component is missing: $($part.File). Extract the whole Forge ZIP again."
    }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.IO.File]::ReadAllBytes($path)
        $digest = [System.BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '')
    } finally {
        $sha.Dispose()
    }
    if ($digest -ine $part.Sha256) {
        throw "WebView2 component failed integrity verification: $($part.File). Re-extract the official Forge package; no files were unblocked."
    }
    $marked = $false
    try {
        $marked = $null -ne (Get-Item -LiteralPath $path -Stream Zone.Identifier -ErrorAction SilentlyContinue)
    } catch {
        # Some filesystems don't expose NTFS alternate data streams.
    }
    if ($Repair) {
        try {
            # Remove only the Internet-zone marker on integrity-verified package DLLs.
            if (Get-Command Unblock-File -ErrorAction SilentlyContinue) {
                Unblock-File -LiteralPath $path -ErrorAction Stop
            } else {
                Remove-Item -LiteralPath ($path + ':Zone.Identifier') -ErrorAction Stop
            }
        } catch {
            throw "Cannot clear Windows' downloaded-file mark on $($part.File). Right-click the original Forge ZIP, open Properties, choose Unblock (if shown), Apply, and extract it again. Details: $($_.Exception.Message)"
        }
    }
    $markText = if ($marked) { 'Internet zone mark detected' } else { 'No Internet zone mark detected' }
    $actionText = if ($Repair) { ' (verified; unblocking attempted)' } else { ' (verified)' }
    Write-Output "$($part.File): $markText$actionText"
}
