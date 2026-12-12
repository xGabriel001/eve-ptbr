param(
    [string]$GameRoot = "C:\Fenris Creations\EVE",
    [string]$Pickle = (Join-Path $PSScriptRoot "..\work\localization_fsd_en-us.pickle"),
    [string]$IndexDir = (Join-Path $env:LOCALAPPDATA "EVE-PTBR\index")
)

$ErrorActionPreference = "Stop"

$running = Get-Process -Name exefile, eve-online -ErrorAction SilentlyContinue
if ($running) {
    throw "Feche o EVE Online e o launcher antes de instalar a traducao."
}

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) {
    $py = (Get-Command py -ErrorAction SilentlyContinue).Source
    if ($py) {
        $python = $py
    } else {
        throw "Python nao encontrado no PATH."
    }
}

if (-not (Test-Path $Pickle)) {
    throw "Pickle traduzido nao encontrado: $Pickle"
}

& $python (Join-Path $PSScriptRoot "game_patch.py") install --root $GameRoot --pickle $Pickle --index-dir $IndexDir
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao instalar a traducao (codigo $LASTEXITCODE)."
}
