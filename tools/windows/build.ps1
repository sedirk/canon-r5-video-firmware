# SPDX-License-Identifier: GPL-2.0-or-later
# Windows PowerShell 5.1 or PowerShell 7. No SDK downloads or browser launch.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$OutPath)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$name = 'Canon-R5-221-Video-Patcher.html'
$html = Join-Path $root $name
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutPath)
if ([IO.Path]::GetExtension($target) -ne '.exe' -or (Test-Path -LiteralPath $target)) {
    throw 'Choose a new .exe path in an existing directory.'
}
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$options = @('/nologo','/codepage:65001','/target:winexe','/platform:anycpu','/optimize+','/warnaserror+')
& $csc @options /r:System.Windows.Forms.dll "/resource:$html,$name" "/out:$target" (Join-Path $PSScriptRoot 'Launcher.cs')
if ($LASTEXITCODE -ne 0) { throw 'C# compilation failed.' }
$check = Start-Process -FilePath $target -ArgumentList '--verify-only' -WindowStyle Hidden -Wait -PassThru
if ($check.ExitCode -ne 0) { throw 'The embedded HTML failed validation.' }
Get-FileHash -Algorithm SHA256 -LiteralPath $html, $target
