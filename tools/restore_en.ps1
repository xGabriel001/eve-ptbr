param(
    [string]$GameRoot = "C:\Fenris Creations\EVE",
    [string]$Backup = (Join-Path $PSScriptRoot "..\backup")
)

$ErrorActionPreference = "Stop"

$running = Get-Process -Name exefile, eve-online -ErrorAction SilentlyContinue
if ($running) {
    throw "Feche o EVE Online e o launcher antes de restaurar o ingles."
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

& $python (Join-Path $PSScriptRoot "game_patch.py") restore --root $GameRoot --backup $Backup
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao restaurar o ingles (codigo $LASTEXITCODE)."
}
