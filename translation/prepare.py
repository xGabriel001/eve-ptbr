"""Exporta apenas os dados da tradução ou prepara uma compilação limpa."""
import hashlib
import json
import lzma
import re
import sys
from pathlib import Path

folder = Path(__file__).resolve().parent
work = folder.parent / "work"
payload = work / "localization_fsd_en-us.pickle"
source = payload.with_suffix(".pickle.source.json")
archive = folder / "pt-BR.pickle.xz"
manifest = folder / "manifest.json"


def validate(data, meta):
    if (meta["partial"] is not False or not re.fullmatch("[a-f0-9]{32}", meta["en_md5"])
            or meta["pickle_md5"] != hashlib.md5(data).hexdigest()
            or meta["pickle_size"] != len(data) or len(data) < 1_000_000):
        raise SystemExit("Tradução parcial, corrompida ou incompatível.")


def export():
    data = payload.read_bytes()
    original = json.loads(source.read_text(encoding="utf-8-sig"))
    validate(data, original)
    meta = {k: original[k] for k in ("en_md5", "pickle_md5", "pickle_size", "partial")}
    meta["sha256"] = hashlib.sha256(data).hexdigest()
    archive.write_bytes(lzma.compress(data, preset=7))
    manifest.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")


def prepare():
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    with lzma.open(archive) as f:
        data = f.read(100_000_001)
    if len(data) > 100_000_000 or hashlib.sha256(data).hexdigest() != meta["sha256"]:
        raise SystemExit("SHA-256 da tradução inválido ou tamanho excessivo.")
    validate(data, meta)
    if source.exists() or payload.exists():
        raise SystemExit("Use uma cópia limpa para não substituir o trabalho local.")
    work.mkdir(exist_ok=True)
    payload.write_bytes(data)
    source.write_text(json.dumps(meta), encoding="utf-8")


def verify():
    from PyInstaller.archive.readers import CArchiveReader
    exe = folder.parent / "dist" / "EVE-PTBR.exe"
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if exe.with_suffix(".exe.sha256").read_text().split() != [digest, exe.name]:
        raise SystemExit("SHA-256 do instalador não confere.")
    bundle = CArchiveReader(str(exe))
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if hashlib.sha256(bundle.extract(payload.name)).hexdigest() != meta["sha256"]:
        raise SystemExit("Tradução incorreta dentro do instalador.")
    if json.loads(bundle.extract(source.name)) != {k: meta[k] for k in ("en_md5", "pickle_md5", "partial")}:
        raise SystemExit("Metadados inesperados no instalador.")
    print(f"Pacote verificado: {digest}")


if __name__ == "__main__":
    commands = {"export": export, "prepare": prepare, "verify": verify}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit("Uso: python translation/prepare.py export|prepare|verify")
    commands[sys.argv[1]]()
