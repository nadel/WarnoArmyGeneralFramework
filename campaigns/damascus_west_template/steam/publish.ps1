param(
    [string]$BuildResult,
    [string]$Stage,
    [string]$SteamLogin,
    [string]$PublicationReceipt,
    [string]$ChangeNote = 'Private campaign update'
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$python = Join-Path $repo '.venv/Scripts/python.exe'
$runner = Join-Path $repo 'scripts/Run-PrivateWorkshopUpload.ps1'
$helper = Join-Path $repo 'scripts/private_workshop_release.py'
$cover = Join-Path $PSScriptRoot 'cover.png'
$description = Join-Path $PSScriptRoot 'workshop-description.txt'

function Invoke-Python([string[]]$Arguments) {
    & $python -B @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code $LASTEXITCODE."
    }
}

function Invoke-Upload([string]$Phase) {
    $script:steamCmdStarted = $true
    $logPath = Join-Path $repo 'artifacts/steamcmd/logs/workshop_log.txt'
    $before = if (Test-Path -LiteralPath $logPath -PathType Leaf) {
        Get-Content -LiteralPath $logPath -Raw -Encoding UTF8
    } else { '' }
    try {
        & $runner -Stage $Stage -SteamLogin $SteamLogin -Phase $Phase
        return
    } catch {
        if ($_.Exception.Message -notlike 'SteamCMD did not complete the private Workshop phase*') {
            throw
        }
        $after = if (Test-Path -LiteralPath $logPath -PathType Leaf) {
            Get-Content -LiteralPath $logPath -Raw -Encoding UTF8
        } else { '' }
        $newLog = if ($after.StartsWith($before, [StringComparison]::Ordinal)) {
            $after.Substring($before.Length)
        } else { $after }
        $vdf = if ($Phase -eq 'create') {
            Join-Path $Stage 'steamcmd-private/create.vdf'
        } else {
            Join-Path $Stage 'steamcmd-private/full.vdf'
        }
        $itemId = Get-ItemId $vdf
        if ($Phase -eq 'download') {
            $download = Join-Path $repo "artifacts/steamcmd/steamapps/workshop/content/1611600/$itemId"
            if (-not (Test-Path -LiteralPath $download -PathType Container)) { throw }
            Write-Warning 'SteamCMD returned an error after download; the content verification will decide whether it completed.'
        } elseif ($newLog -and $newLog -match "Upload finished for workshop item $itemId\s*:\s*OK") {
            Write-Warning "SteamCMD returned an error after Steam confirmed the $Phase upload for item $itemId."
        } else {
            throw
        }
    }
}

function Get-ItemId([string]$VdfPath) {
    $text = Get-Content -LiteralPath $VdfPath -Raw -Encoding UTF8
    $ids = [regex]::Matches($text, '"publishedfileid"\s+"([0-9]+)"')
    if ($ids.Count -ne 1 -or [long]$ids[0].Groups[1].Value -le 0) {
        throw "Steam has not assigned a valid Workshop item ID in $VdfPath."
    }
    return $ids[0].Groups[1].Value
}

foreach ($path in @($python, $runner, $helper, $cover, $description,
                  (Join-Path $repo 'artifacts/steamcmd/steamcmd.exe'))) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required file is missing: $path"
    }
}
if ((Get-Item -LiteralPath $cover).Length -ge 1000000) {
    throw "Workshop cover must be smaller than 1,000,000 bytes: $cover"
}

if (-not $BuildResult) {
    $answer = Read-Host 'Build result [artifacts/temp-build3/build-result.json]'
    $BuildResult = if ($answer) { $answer } else { 'artifacts/temp-build3/build-result.json' }
}
if (-not [IO.Path]::IsPathRooted($BuildResult)) {
    $BuildResult = Join-Path $repo $BuildResult
}
if (-not (Test-Path -LiteralPath $BuildResult -PathType Leaf)) {
    throw "Build result is missing: $BuildResult"
}

if (-not $Stage) {
    $answer = Read-Host 'Workshop stage [artifacts/temp-build3-workshop-01]'
    $Stage = if ($answer) { $answer } else { 'artifacts/temp-build3-workshop-01' }
}
if (-not [IO.Path]::IsPathRooted($Stage)) {
    $Stage = Join-Path $repo $Stage
}
$Stage = [IO.Path]::GetFullPath($Stage)

if (-not $SteamLogin) {
    $SteamLogin = Read-Host 'Steam login name (password and Guard code stay in SteamCMD)'
}
if ([string]::IsNullOrWhiteSpace($SteamLogin)) {
    throw 'A Steam login name is required.'
}

$result = Get-Content -LiteralPath $BuildResult -Raw -Encoding UTF8 | ConvertFrom-Json
$bundle = $result.package.bundle
$config = $result.package.config
if (-not $bundle -or -not $config -or
    -not (Test-Path -LiteralPath $bundle -PathType Container) -or
    -not (Test-Path -LiteralPath $config -PathType Leaf)) {
    throw 'Build result must reference an existing bundle and compiled config.'
}
$compiled = Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $compiled.build_version -or [int]$compiled.build_version.build -lt 1) {
    throw 'Publish a numbered build from Run-TestBuild.ps1.'
}
$buildVersion = '{0}.{1}.{2:D3}' -f [int]$compiled.build_version.major,
    [int]$compiled.build_version.minor, [int]$compiled.build_version.build

Push-Location $repo
$steamCmdStarted = $false
try {
    if (Test-Path -LiteralPath $Stage) {
        if (-not (Test-Path -LiteralPath (Join-Path $Stage 'stage.json') -PathType Leaf)) {
            throw "Stage exists but has no stage.json; choose a new stage: $Stage"
        }
    } else {
        $exportArgs = @('-m', 'warno_ag', 'workshop-export', $bundle, $config,
                        $Stage, '--preview', $cover)
        if ($PublicationReceipt) {
            $exportArgs += @('--publication-receipt', $PublicationReceipt)
        }
        Invoke-Python -Arguments $exportArgs
    }
    Invoke-Python -Arguments @('-m', 'warno_ag', 'workshop-verify', $Stage, $bundle, $config)

    $private = Join-Path $Stage 'steamcmd-private'
    $fullVdf = Join-Path $private 'full.vdf'
    if (Test-Path -LiteralPath (Join-Path $Stage 'previous-publication.json') -PathType Leaf) {
        if (-not (Test-Path -LiteralPath $fullVdf -PathType Leaf)) {
            Invoke-Python -Arguments @($helper, 'prepare-update', $Stage, $bundle, $config,
                                       $description, '--change-note', $ChangeNote)
        }
        $itemId = Get-ItemId $fullVdf
    } else {
        $createVdf = Join-Path $private 'create.vdf'
        if (-not (Test-Path -LiteralPath $createVdf -PathType Leaf)) {
            Invoke-Python -Arguments @($helper, 'prepare-create', $Stage, $bundle, $config, $description)
        }
        $createText = Get-Content -LiteralPath $createVdf -Raw -Encoding UTF8
        if ($createText -match '"publishedfileid"\s+"0"') {
            Invoke-Upload -Phase 'create'
        }
        $itemId = Get-ItemId $createVdf
        if (-not (Test-Path -LiteralPath $fullVdf -PathType Leaf)) {
            Invoke-Python -Arguments @($helper, 'prepare-full', $Stage, $bundle, $config, $description)
        }
    }
    if ((Get-ItemId $fullVdf) -ne $itemId) {
        throw 'Complete upload does not target the reserved Workshop item.'
    }
    $fullText = Get-Content -LiteralPath $fullVdf -Raw -Encoding UTF8
    if (-not $fullText.Contains("Build ${buildVersion}:")) {
        throw "Workshop change notes do not identify build $buildVersion. Choose a new stage."
    }
    Write-Host "Workshop build version: $buildVersion"

    $publication = Join-Path $Stage 'publication.json'
    if (-not (Test-Path -LiteralPath $publication -PathType Leaf)) {
        Invoke-Upload -Phase 'full'
        Invoke-Upload -Phase 'download'
        $download = Join-Path $repo "artifacts/steamcmd/steamapps/workshop/content/1611600/$itemId"
        if (-not (Test-Path -LiteralPath $download -PathType Container)) {
            throw "SteamCMD download is missing: $download"
        }
        Invoke-Python -Arguments @($helper, 'capture-download', $Stage, $bundle, $config, $download)
    }

    Write-Host "Verified Workshop item: https://steamcommunity.com/sharedfiles/filedetails/?id=$itemId"
    Write-Host "Receipt: $publication"
    Write-Host 'In Steam, change item visibility from Private to Friends Only, then have your friend subscribe.'
    Write-Host 'Activate the Workshop mod on both machines and start a new Army General multiplayer campaign.'
} finally {
    if ($steamCmdStarted) {
        Write-Host 'SteamCMD has closed its session. If Steam Friends & Chat is offline, set your desktop status to Online or restart the Steam client and sign in.'
    }
    Pop-Location
}
