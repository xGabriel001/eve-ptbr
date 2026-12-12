"""Empacota exclusivamente o instalador, a tradução e hashes sem caminhos locais."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

base = Path(__file__).resolve().parent
payload = base / "work/localization_fsd_en-us.pickle"
source = json.loads(payload.with_suffix(".pickle.source.json").read_text(encoding="utf-8-sig"))
if (source["partial"] is not False
        or payload.stat().st_size != source["pickle_size"]
        or hashlib.md5(payload.read_bytes()).hexdigest() != source["pickle_md5"]):
    raise SystemExit("Tradução incompleta ou divergente.")
meta = base / "build" / (payload.name + ".source.json")
meta.parent.mkdir(exist_ok=True)
meta.write_text(json.dumps({k: source[k] for k in ("en_md5", "pickle_md5", "partial")}), encoding="utf-8")
subprocess.run([
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
    "--name", "EVE-PTBR", "--add-data", f"{payload};.", "--add-data", f"{meta};.",
    "tools/installer.py",
], cwd=base, check=True)
exe = base / "dist/EVE-PTBR.exe"
digest = hashlib.sha256(exe.read_bytes()).hexdigest()
exe.with_suffix(".exe.sha256").write_text(f"{digest}  {exe.name}\n", encoding="ascii", newline="\n")
print(digest)
