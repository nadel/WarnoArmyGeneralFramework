<#
.SYNOPSIS
Build a campaign and its pawn reference, then prompt before installing it.
.EXAMPLE
.\scripts\Run-TestBuild.ps1 .\campaigns\dcs_template\ artifacts/dcs-abkhazia-manual-4

Relative paths are resolved from the repository root. The output folder is deleted
before building. Press Ctrl+C at the prompt to keep the build without installing.
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateNotNullOrEmpty()][string]$path_to_campaign,
    [Parameter(Mandatory = $true, Position = 1)]
    [ValidateNotNullOrEmpty()][string]$output_folder
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$game = 'D:\SteamLibrary\steamapps\common\WARNO'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv/Scripts/python.exe'

Push-Location $repo
try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw "Python environment is missing: $python"
    }
    $campaignPath = (Resolve-Path -LiteralPath $path_to_campaign).ProviderPath
    $outputPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($output_folder)
    $outputPrefix = $outputPath.TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
    foreach ($protectedPath in @($repo, $campaignPath)) {
        $protectedPrefix = $protectedPath.TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
        if ($protectedPrefix.StartsWith($outputPrefix, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'The output folder must not contain the repository or campaign source.'
        }
    }
    if (Test-Path -LiteralPath $outputPath) {
        Remove-Item -LiteralPath $outputPath -Recurse -Force
    }

    $buildVersion = & $python -B scripts/build_version.py $campaignPath
    if ($LASTEXITCODE -ne 0) {
        throw "Build version reservation failed with exit code $LASTEXITCODE."
    }
    Write-Host "Campaign build version: $buildVersion"

    & $python -B scripts/campaign.py build $campaignPath --game $game --output $outputPath
    if ($LASTEXITCODE -ne 0) {
        throw "Campaign build failed with exit code $LASTEXITCODE."
    }

    Write-Host "Pawn reference: $(Join-Path $outputPath 'campaign_pawn_reference.json')"

    Read-Host 'Ctrl+c to abort install, otherwise, ensure warno is closed and press enter' | Out-Null

    $result = Get-Content -LiteralPath (Join-Path $outputPath 'build-result.json') -Raw | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace($result.package.config) -or
        [string]::IsNullOrWhiteSpace($result.package.bundle)) {
        throw 'build-result.json must contain package.config and package.bundle.'
    }

    & $python -B -m warno_ag full-uninstall $result.package.config
    if ($LASTEXITCODE -ne 0) {
        throw "Campaign uninstall failed with exit code $LASTEXITCODE."
    }
    & $python -B -m warno_ag full-install $result.package.bundle $result.package.config
    if ($LASTEXITCODE -ne 0) {
        throw "Campaign install failed with exit code $LASTEXITCODE."
    }
    & $python -B -m warno_ag full-status $result.package.config
    if ($LASTEXITCODE -ne 0) {
        throw "Campaign status failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
