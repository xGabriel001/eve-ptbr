"""Read/write the EVE launcher's secure state (Chromium OSCrypt v10 + DPAPI).

Used to set the launcher's built-in customClientParameters option, which the
launcher passes to the game client.  This replaces the old app.asar patch.
"""

import base64
import ctypes
import ctypes.wintypes
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

APPDATA = os.environ["APPDATA"]
EVE_DIR = os.path.join(APPDATA, "EVE Online")
LOCAL_STATE = os.path.join(EVE_DIR, "Local State")
STATE = os.path.join(EVE_DIR, "state.json")
BACKUP = Path(EVE_DIR) / "state.before-ptbr.json"
PREFIX = "/resfileserver=https://clientresources.eveonline.com/,"
FIELD = "customClientParameters"


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_unprotect(data):
    buf = ctypes.create_string_buffer(data)
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def get_key():
    with open(LOCAL_STATE, "r", encoding="utf-8") as f:
        ls = json.load(f)
    blob = base64.b64decode(ls["os_crypt"]["encrypted_key"])
    if not blob.startswith(b"DPAPI"):
        raise SystemExit("chave do launcher nao usa DPAPI")
    return dpapi_unprotect(blob[5:])


def load_state():
    with open(STATE, "r", encoding="utf-8-sig") as f:
        wrapper = json.load(f)
    blob = base64.b64decode(wrapper["state"])
    if blob[:3] != b"v10":
        raise SystemExit("estado do launcher nao usa OSCrypt v10")
    key = get_key()
    data = json.loads(AESGCM(key).decrypt(blob[3:15], blob[15:], None))
    return wrapper, key, data


def save_state(wrapper, key, data, original):
    from game_patch import write_bytes_atomic, check_not_running
    plain = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    nonce = os.urandom(12)
    blob = b"v10" + nonce + AESGCM(key).encrypt(nonce, plain, None)
    wrapper["state"] = base64.b64encode(blob).decode("ascii")
    check_not_running()
    if Path(STATE).read_bytes() != original:
        raise RuntimeError("O launcher alterou as configurações. Feche-o e tente novamente.")
    if not BACKUP.exists():
        write_bytes_atomic(str(BACKUP), original)
    write_bytes_atomic(STATE, json.dumps(wrapper, ensure_ascii=False).encode())


def settings(data):
    return data.setdefault("v2/internal-settings", {}).setdefault(
        "eve-online",
        {
            "customClientPath": "",
            "customClientParameters": "",
            "customBackgroundImagePath": "",
            "servers": [],
            "customPlayAreaImagePath": "",
            "overrideBuildNumber": "",
            "isBuildNumberOverrideInvalid": False,
            "isOverridingMotd": False,
        },
    )


def argument(index):
    return PREFIX + Path(index).absolute().as_posix() if index else ""


def current(index):
    return settings(load_state()[2]).get(FIELD, "") == argument(index)


def configure(index=None):
    original = Path(STATE).read_bytes()
    wrapper, key, data = load_state()
    eve = settings(data)
    old = eve.get(FIELD, "")
    new = argument(index)
    if old == new:
        return
    if old and not (old.startswith(PREFIX) and old.endswith("/resfileindex_ptbr.txt")
                    and " /" not in old and old.count(",") == 1):
        raise RuntimeError("Há parâmetros personalizados no launcher. Foram preservados.")
    eve[FIELD] = new
    save_state(wrapper, key, data, original)
    if not current(index):
        raise RuntimeError("Não foi possível confirmar a configuração.")
