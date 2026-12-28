param([Parameter(Mandatory=$true)][string]$AppUrl,
      [Parameter(Mandatory=$true)][string]$StoragePath,
      [string]$SessionId,
      [switch]$CompileOnly)
$ErrorActionPreference = 'Stop'
$desktopLog = Join-Path $env:TEMP 'Freedom_Forge_Desktop_Error.txt'
$traceLog = Join-Path $env:TEMP 'Freedom_Forge_Desktop_Trace.txt'
# Clear stale logs as soon as this host actually starts, not from Diagnose.
Set-Content -LiteralPath $traceLog -Encoding UTF8 -Value 'Freedom Forge desktop host started.'
Remove-Item -LiteralPath $desktopLog -ErrorAction SilentlyContinue
function Write-DesktopTrace([string]$stage) {
    try { Add-Content -LiteralPath $traceLog -Encoding UTF8 -Value ((Get-Date).ToUniversalTime().ToString('o') + ' [host] ' + $stage) -ErrorAction SilentlyContinue } catch {}
}
Write-DesktopTrace 'PowerShell startup reached; assembly loading has not begun.'
try {
    Write-DesktopTrace 'Loading Windows Forms.'
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    Write-DesktopTrace 'Checking WebView2 runtime location.'
    $runtimeRoot = Join-Path $PSScriptRoot '../runtime/webview2'
    $runtime = Get-ChildItem -Path $runtimeRoot -Filter msedgewebview2.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $runtime) {
        # A complete offline release has the CAB; a compact release uses the
        # Windows-installed Microsoft Edge WebView2 Evergreen runtime.
        $cab = Join-Path $PSScriptRoot '../runtime/WebView2-x64.cab'
        if (Test-Path $cab) {
            New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null
            & "$env:SystemRoot\System32\expand.exe" '-F:*' $cab $runtimeRoot | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'The bundled desktop runtime could not be extracted.' }
            $runtime = Get-ChildItem -Path $runtimeRoot -Filter msedgewebview2.exe -Recurse | Select-Object -First 1
            if (-not $runtime) { throw 'The bundled desktop runtime is incomplete.' }
        }
    }
    $runtimeFolder = if ($runtime) { $runtime.DirectoryName } else { $null }
    $core = Join-Path $PSScriptRoot 'Microsoft.Web.WebView2.Core.dll'
    $forms = Join-Path $PSScriptRoot 'Microsoft.Web.WebView2.WinForms.dll'
    # Verify shipped assemblies and clear their Windows Internet-zone markers
    # before the .NET Framework attempts to load them.
    Write-DesktopTrace 'Verifying and repairing downloaded-file flags on bundled WebView2 assemblies.'
    & (Join-Path $PSScriptRoot 'Check_WebView2.ps1') -Repair | Out-Null
    Write-DesktopTrace 'WebView2 assembly checksum and download-marker preflight passed.'
    Write-DesktopTrace 'Loading WebView2 Core assembly.'
    Add-Type -Path $core
    Write-DesktopTrace 'Loading WebView2 WinForms assembly.'
    Add-Type -Path $forms
    Write-DesktopTrace 'WebView2 .NET assemblies loaded.'
    [Microsoft.Web.WebView2.Core.CoreWebView2Environment]::SetLoaderDllFolderPath((Join-Path $PSScriptRoot 'win-x64'))
    Write-DesktopTrace 'Preparing standalone Freedom Forge window executable.'
    $windowSource=Join-Path $PSScriptRoot 'ForgeWindow.cs'
    $entrySource=Join-Path $PSScriptRoot 'ForgeDesktopHost.cs'
    $sessionHost=![string]::IsNullOrEmpty($SessionId)
    $hostName=if($sessionHost){'Freedom Forge-session-'+$SessionId+'.exe'}else{'Freedom Forge.exe'}
    $hostExe=Join-Path $PSScriptRoot $hostName
    $requiresBuild=$sessionHost -or (!(Test-Path -LiteralPath $hostExe -PathType Leaf))
    if(-not $requiresBuild) {
        $built=(Get-Item -LiteralPath $hostExe).LastWriteTimeUtc
        foreach($source in @($windowSource,$entrySource,$core,$forms)) {
            if((Get-Item -LiteralPath $source).LastWriteTimeUtc -gt $built){$requiresBuild=$true;break}
        }
    }
    if($requiresBuild){
        # Compile the host to a *real* WindowsApplication EXE. The compiled
        # process has its own identity in Task Manager. No PowerShell process
        # remains running while the editor is open.
        $temporaryExe=$hostExe+'.build.exe'
        Remove-Item -LiteralPath $temporaryExe -Force -ErrorAction SilentlyContinue
        # Compile with the C# compiler directly so the Forge icon is embedded in
        # the EXE (Windows shows it on the taskbar instead of a blank page).
        $parameters=New-Object System.CodeDom.Compiler.CompilerParameters
        [void]$parameters.ReferencedAssemblies.AddRange([string[]]@('System.dll','System.Core.dll','System.Drawing.dll','System.Windows.Forms.dll',$core,$forms))
        $parameters.OutputAssembly=$temporaryExe;$parameters.GenerateExecutable=$true;$parameters.GenerateInMemory=$false;$parameters.WarningLevel=0
        $iconFile=[System.IO.Path]::GetFullPath((Join-Path (Split-Path $PSScriptRoot -Parent) 'resources\forge.ico'))
        $parameters.CompilerOptions='/target:winexe'+$(if(Test-Path -LiteralPath $iconFile -PathType Leaf){' /win32icon:"'+$iconFile+'"'}else{''})
        $compiled=(New-Object Microsoft.CSharp.CSharpCodeProvider).CompileAssemblyFromFile($parameters,[string[]]@($windowSource,$entrySource))
        $failures=@($compiled.Errors|Where-Object{-not $_.IsWarning})
        if($failures.Count){throw ('Desktop host compile failed: '+(($failures|Select-Object -First 5|ForEach-Object{$_.ToString()}) -join ' | '))}
        if($sessionHost){
            Remove-Item -LiteralPath $hostExe -Force -ErrorAction SilentlyContinue
            Move-Item -LiteralPath $temporaryExe -Destination $hostExe
        }elseif(Test-Path -LiteralPath $hostExe -PathType Leaf){
            # Move-Item -Force does not reliably replace an existing GUI EXE.
            # File.Replace requires a real backup path on Windows PowerShell.
            $backupExe=Join-Path $PSScriptRoot 'Freedom Forge.replace-backup.exe'
            Remove-Item -LiteralPath $backupExe -Force -ErrorAction SilentlyContinue
            [System.IO.File]::Replace($temporaryExe,$hostExe,$backupExe)
            Remove-Item -LiteralPath $backupExe -Force -ErrorAction SilentlyContinue
        }else{Move-Item -LiteralPath $temporaryExe -Destination $hostExe}
        Write-DesktopTrace 'Standalone Windows GUI host compiled successfully.'
    }else{Write-DesktopTrace 'Reusing existing compiled Windows GUI host.'}
    if($CompileOnly){Write-DesktopTrace 'Compile-only preflight completed.';exit 0}
    # Legacy direct-launch support. The Python launcher uses -CompileOnly and
    # then starts this EXE directly, leaving no persistent PowerShell process.
    $forgeRoot=[System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $psi=New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName=$hostExe
    $psi.WorkingDirectory=$PSScriptRoot
    $psi.UseShellExecute=$false
    $psi.Arguments='"'+$AppUrl+'" "'+($StoragePath -replace '"','\"')+'" "'+($forgeRoot -replace '"','\"')+'"'
    $child=[System.Diagnostics.Process]::Start($psi)
    if($null -eq $child){throw 'Windows was unable to launch the compiled Forge window.'}
    $child.WaitForExit()
    Write-DesktopTrace ('Standalone host exited with code '+$child.ExitCode)
    exit $child.ExitCode
} catch {
    Write-DesktopTrace ('FATAL: ' + $_.Exception.ToString())
    try {
        $detail = ($_ | Format-List * -Force | Out-String)
        Set-Content -LiteralPath $desktopLog -Encoding UTF8 -Value $detail -ErrorAction SilentlyContinue
    } catch { }
    $safeError = [regex]::Replace([string]$_.Exception.Message, '(?i)(https?://\S+|(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?|localhost(?::\d{1,5})?|\[::1\](?::\d{1,5})?)', 'the local Forge service')
    $message = "Forge could not open its desktop window.`n`n$safeError`n`nIf WebView2 is blocked, right-click the downloaded Forge ZIP > Properties > Unblock, then extract it again. The compact build also needs Microsoft's WebView2 Runtime installed.`n`nIf this continues, run Support\Diagnose_Freedom_Forge.bat and send Forge_Diagnostic.txt."
    [System.Windows.Forms.MessageBox]::Show($message,'Freedom Forge') | Out-Null
    exit 1
}
