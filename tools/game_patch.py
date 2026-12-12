#!/usr/bin/env python3
"""Install/restore the pt-BR EVE localization through a private resfile index.

The EVE launcher rebuilds ``tq`` from its own manifest on every launch, so
patching ``tq/resfileindex*.txt`` is not durable.  Instead this tool uses the
client's ``/resfileserver`` argument:

  * the translated pickle is copied into ``ResFiles`` under its content hash;
  * ``index/resfileindex_ptbr.txt`` (+ the ``_Windows.txt`` companion the
    client derives) points the en-us entry at that pickle;
  * the launcher's customClientParameters setting starts the client with
    ``/resfileserver=https://clientresources.eveonline.com/,<index>``.

Restore removes the setting. The private index and pickle can
stay on disk; they are simply not used anymore.
"""

import argparse
import json
import hashlib
import os
import pickle
import re
import launcher_settings
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ROOT = r"C:\Fenris Creations\EVE"
DEFAULT_PICKLE = os.path.join(BASE_DIR, "work", "localization_fsd_en-us.pickle")
DEFAULT_INDEX_DIR = os.path.join(os.environ["LOCALAPPDATA"], "EVE-PTBR", "index")
DEFAULT_BACKUP = os.path.join(BASE_DIR, "backup")

INDEX_NAME = "resfileindex_ptbr.txt"
WINDOWS_INDEX_NAME = "resfileindex_ptbr_Windows.txt"
SRC_INDEX_NAME = "resfileindex.txt"
SRC_WINDOWS_NAME = "resfileindex_Windows.txt"
MANIFEST_NAME = "index_tranquility.txt"
ENUS_VPATH = b"res:/localizationfsd/localization_fsd_en-us.pickle,"


def log(msg):
    print(msg, flush=True)


def warn(msg):
    print("AVISO: " + msg, flush=True)


def md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def write_bytes_atomic(path, data):
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def split_line(line):
    cr = b"\r" if line.endswith(b"\r") else b""
    body = line[:-1] if cr else line
    return body.split(b","), cr


def find_line(lines, prefix):
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            return i
    raise KeyError(prefix)


def read_build(root):
    start_ini = os.path.join(root, "tq", "start.ini")
    build = "unknown"
    try:
        for line in read_bytes(start_ini).decode("utf-8", "replace").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                if key.strip().lower() == "build":
                    build = value.strip()
                    break
    except OSError:
        pass
    return build


def get_enus(index_path):
    lines = read_bytes(index_path).split(b"\n")
    i = find_line(lines, ENUS_VPATH)
    fields, _ = split_line(lines[i])
    if len(fields) < 5:
        raise ValueError("linha en-us inesperada em %s" % index_path)
    return {
        "rel": fields[1].decode("ascii"),
        "md5": fields[2].decode("ascii"),
        "size": int(fields[3]),
    }


def rel_path(res_root, rel):
    if not re.fullmatch(r"[a-f0-9]{2}/[a-f0-9]{16}_[a-f0-9]{32}", rel):
        raise ValueError("Caminho de recurso inesperado.")
    return os.path.join(res_root, rel.replace("/", "\\"))


def content_rel(old_rel, new_md5):
    folder, name = old_rel.split("/", 1)
    prefix = name.split("_", 1)[0]
    return "%s/%s_%s" % (folder, prefix, new_md5)


def copy_verified(src, dst, expected_md5=None):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    write_bytes_atomic(dst, read_bytes(src))
    got = md5_file(dst)
    if expected_md5 is not None and got != expected_md5:
        raise RuntimeError("hash nao confere apos copia: %s" % dst)
    return got


def build_custom_index(src, dst, new_rel, new_md5, new_size):
    lines = read_bytes(src).split(b"\n")
    i = find_line(lines, ENUS_VPATH)
    fields, cr = split_line(lines[i])
    if len(fields) < 5:
        raise ValueError("linha en-us inesperada em %s" % src)
    fields[1] = new_rel.encode("ascii")
    fields[2] = new_md5.encode("ascii")
    fields[3] = str(new_size).encode("ascii")
    fields[4] = b"0"
    lines[i] = b",".join(fields) + cr
    write_bytes_atomic(dst, b"\n".join(lines))


def prepare_index(root, pickle_path, index_dir):
    """Copy the pickle to ResFiles and write the private indexes."""
    root = os.path.abspath(root)
    tq = os.path.join(root, "tq")
    res_root = os.path.join(root, "ResFiles")
    src_index = os.path.join(tq, SRC_INDEX_NAME)
    src_windows = os.path.join(tq, SRC_WINDOWS_NAME)
    pickle_path = os.path.abspath(pickle_path)
    index_dir = os.path.abspath(index_dir)
    main_index = os.path.join(index_dir, INDEX_NAME)
    windows_index = os.path.join(index_dir, WINDOWS_INDEX_NAME)

    for path in (src_index, src_windows, pickle_path):
        if not os.path.exists(path):
            raise SystemExit("arquivo nao encontrado: %s" % path)
    if not os.path.isdir(res_root):
        raise SystemExit("pasta ResFiles nao encontrada: %s" % res_root)
    if os.path.getsize(pickle_path) < 1_000_000:
        raise SystemExit("pickle suspeito (muito pequeno): %s" % pickle_path)

    pickle_md5 = md5_file(pickle_path)
    pickle_size = os.path.getsize(pickle_path)
    log("Pickle traduzido: %d bytes, MD5 %s" % (pickle_size, pickle_md5))

    enus = get_enus(src_index)
    if enus["md5"] == pickle_md5:
        warn("o indice base ja aponta para este pickle; usando o mesmo caminho")

    new_rel = content_rel(enus["rel"], pickle_md5)
    res_path = rel_path(res_root, new_rel)
    copy_verified(pickle_path, res_path, pickle_md5)
    log("Recurso instalado: %s" % res_path)

    build_custom_index(src_index, main_index, new_rel, pickle_md5, pickle_size)
    copy_verified(src_windows, windows_index)
    log("Indice privado: %s" % main_index)
    log("Indice Windows: %s" % windows_index)

    return {
        "root": root,
        "pickle": pickle_path,
        "pickle_md5": pickle_md5,
        "pickle_size": pickle_size,
        "en_us_rel": enus["rel"],
        "en_us_md5": enus["md5"],
        "en_us_size": enus["size"],
        "new_rel": new_rel,
        "resource_path": res_path,
        "main_index": main_index,
        "windows_index": windows_index,
        "created": datetime.now(timezone.utc).isoformat(),
        "build": read_build(root),
    }


def check_not_running():
    try:
        out = subprocess.run(
            [os.path.join(os.environ["SystemRoot"], "System32", "tasklist.exe"), "/FO", "CSV", "/NH"],
            capture_output=True, check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW
        ).stdout.decode("ascii", "ignore").lower()
    except Exception as exc:
        raise RuntimeError("Não foi possível verificar se o jogo está fechado.") from exc
    names = []
    if "exefile.exe" in out:
        names.append("exefile.exe")
    if "eve-online.exe" in out:
        names.append("eve-online.exe")
    if names:
        raise SystemExit(
            "feche o EVE e o launcher antes de continuar (%s esta em execucao)." %
            ", ".join(names)
        )


def install(args):
    check_not_running()
    with open(args.pickle + ".source.json", encoding="utf-8-sig") as f:
        source = json.load(f)
    if source["partial"] or source["pickle_md5"] != md5_file(args.pickle):
        raise RuntimeError("Tradução incompleta ou corrompida.")
    if source["en_md5"] != get_enus(os.path.join(args.root, "tq", SRC_INDEX_NAME))["md5"]:
        raise RuntimeError("O jogo mudou. Restaure o inglês e baixe uma tradução compatível.")
    info = prepare_index(args.root, args.pickle, args.index_dir)
    info["translation_source"] = source

    meta_path = os.path.join(os.path.dirname(info["main_index"]), "install.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    log("Registro: %s" % meta_path)

    verify_state(args.root, args.index_dir, args.pickle, check_launcher=False)
    launcher_settings.configure(info["main_index"])
    log("")
    log("Traducao pt-BR instalada com sucesso.")
    log("Abra o EVE pelo launcher normalmente.")
    log("Para voltar ao ingles: .\\tools\\restore_en.ps1")


def verify_state(root, index_dir, pickle_path=None, check_launcher=True):
    root = os.path.abspath(root)
    res_root = os.path.join(root, "ResFiles")
    main_index = os.path.join(os.path.abspath(index_dir), INDEX_NAME)
    windows_index = os.path.join(os.path.abspath(index_dir), WINDOWS_INDEX_NAME)

    if not os.path.exists(main_index):
        raise RuntimeError("indice privado ausente: %s" % main_index)
    if not os.path.exists(windows_index):
        raise RuntimeError("indice Windows ausente: %s" % windows_index)

    enus = get_enus(main_index)
    res_path = rel_path(res_root, enus["rel"])
    if not os.path.exists(res_path):
        raise RuntimeError("pickle en-us ausente: %s" % res_path)
    got_md5 = md5_file(res_path)
    got_size = os.path.getsize(res_path)
    if got_md5 != enus["md5"] or got_size != enus["size"]:
        raise RuntimeError("pickle en-us nao confere com o indice: %s" % res_path)
    if pickle_path is not None:
        expected = md5_file(pickle_path)
        if got_md5 != expected:
            raise RuntimeError("pickle instalado difere do pickle traduzido")

    ok, reason = private_index_current(root, index_dir)
    if not ok:
        raise RuntimeError(reason)
    if check_launcher and not launcher_settings.current(main_index):
        raise RuntimeError("O launcher não está configurado para este índice.")
    log("Verificacao OK.")


def verify(args):
    verify_state(args.root, args.index_dir, args.pickle)


def restore_legacy_tq(root, backup_root):
    """Undo indexes/manifest patched by the old installer, if still present."""
    build = read_build(root)
    backup_dir = os.path.join(os.path.abspath(backup_root), "build_%s" % build)
    meta_path = os.path.join(backup_dir, "meta.json")
    if not os.path.exists(meta_path):
        return
    with open(meta_path, "r", encoding="utf-8-sig") as f:
        meta = json.load(f)

    pairs = []
    for name in (SRC_INDEX_NAME, "resfileindex_prefetch.txt"):
        src = os.path.join(backup_dir, name)
        dst = os.path.join(root, "tq", name)
        if os.path.exists(src) and os.path.exists(dst):
            pairs.append((src, dst))
    manifest_backup = os.path.join(backup_dir, MANIFEST_NAME)
    if os.path.exists(manifest_backup):
        pairs.append((manifest_backup, os.path.join(root, MANIFEST_NAME)))
    manifest_dat = os.path.join(backup_dir, "manifest.dat.orig")
    manifest_dat_dst = os.path.join(root, "tq", "manifest.dat")
    if os.path.exists(manifest_dat) and os.path.exists(manifest_dat_dst):
        pairs.append((manifest_dat, manifest_dat_dst))

    for src, dst in pairs:
        if md5_file(src) != md5_file(dst):
            copy_verified(src, dst)
            log("Restaurado (instalador antigo): %s" % dst)


def restore(args):
    check_not_running()
    launcher_settings.configure()

    log("")
    log("Ingles original restaurado.")
    log("Abra o EVE pelo launcher normalmente.")
    log("O indice privado e o pickle pt-BR continuam em disco, mas nao sao usados.")


def private_index_current(root, index_dir):
    """Return (ok, message) for the private index against the current tq."""
    root = os.path.abspath(root)
    index_dir = os.path.abspath(index_dir)
    src_index = os.path.join(root, "tq", SRC_INDEX_NAME)
    src_windows = os.path.join(root, "tq", SRC_WINDOWS_NAME)
    main_index = os.path.join(index_dir, INDEX_NAME)
    windows_index = os.path.join(index_dir, WINDOWS_INDEX_NAME)

    if not os.path.exists(main_index) or not os.path.exists(windows_index):
        return False, "ausente"
    try:
        src_lines = read_bytes(src_index).split(b"\n")
        dst_lines = read_bytes(main_index).split(b"\n")
    except OSError as exc:
        return False, "erro ao ler indice: %s" % exc
    if len(src_lines) != len(dst_lines):
        return False, "o indice do jogo mudou (%d -> %d linhas)" % (len(dst_lines), len(src_lines))
    diff = [i for i, (a, b) in enumerate(zip(src_lines, dst_lines)) if a != b]
    if len(diff) != 1 or not src_lines[diff[0]].startswith(ENUS_VPATH):
        return False, "o indice do jogo mudou desde a instalacao"
    if md5_file(src_windows) != md5_file(windows_index):
        return False, "o indice Windows do jogo mudou"

    enus = get_enus(main_index)
    res_path = rel_path(os.path.join(root, "ResFiles"), enus["rel"])
    if not os.path.exists(res_path):
        return False, "pickle traduzido ausente"
    if md5_file(res_path) != enus["md5"] or os.path.getsize(res_path) != enus["size"]:
        return False, "pickle traduzido nao confere com o indice"
    return True, "OK"


def check_update(args):
    root = os.path.abspath(args.root)
    index_dir = os.path.abspath(args.index_dir)
    pt_path = os.path.abspath(args.pickle)
    tq_index = os.path.join(root, "tq", SRC_INDEX_NAME)
    current = get_enus(tq_index)
    current_build = read_build(root)
    en_path = rel_path(os.path.join(root, "ResFiles"), current["rel"])
    main_index = os.path.join(index_dir, INDEX_NAME)

    print("Build atual:", current_build)
    print("en-us atual:", current["rel"], "(%d bytes, MD5 %s)" % (current["size"], current["md5"]))
    print("pickle pt-BR:", pt_path)

    text_reasons = []
    if not os.path.exists(en_path):
        text_reasons.append("pickle en-us ausente; abra o launcher uma vez para baixar os arquivos novos")
    if not os.path.exists(pt_path):
        text_reasons.append("pickle pt-BR ausente; rode o pipeline de traducao")

    if os.path.exists(en_path) and os.path.exists(pt_path):
        source_meta = None
        source_path = pt_path + ".source.json"
        if os.path.exists(source_path):
            with open(source_path, "r", encoding="utf-8-sig") as f:
                source_meta = json.load(f)
            print("fonte da traducao:", source_meta.get("en_rel"), source_meta.get("en_md5"))
            if source_meta.get("en_md5") != current["md5"]:
                text_reasons.append("o pickle en-us mudou desde a ultima traducao")
            if source_meta.get("partial"):
                text_reasons.append("o pickle pt-BR atual foi gerado com --mids (patch parcial)")
        else:
            install_meta_path = os.path.join(index_dir, "install.json")
            installed = {}
            if os.path.exists(install_meta_path):
                try:
                    with open(install_meta_path, "r", encoding="utf-8-sig") as f:
                        installed = json.load(f)
                except (OSError, ValueError):
                    installed = {}
            ts = installed.get("translation_source") or {}
            if ts.get("en_md5") and ts["en_md5"] != current["md5"]:
                text_reasons.append("o pickle en-us mudou desde a ultima traducao")
            else:
                print("comparando estrutura dos pickles (pode levar alguns segundos)...")
                try:
                    with open(en_path, "rb") as f:
                        _en_lang, en = pickle.load(f)
                    with open(pt_path, "rb") as f:
                        _pt_lang, pt = pickle.load(f)
                    if set(en) != set(pt):
                        text_reasons.append("o cliente tem IDs de mensagem novos ou removidos")
                    else:
                        changed_meta = next((m for m in en if pt[m][2] != en[m][2]), None)
                        if changed_meta is not None:
                            text_reasons.append("os metadados de localizacao mudaram (mid %d)" % changed_meta)
                except Exception as exc:
                    text_reasons.append("nao foi possivel comparar os pickles: %s" % exc)

    index_ok, index_message = private_index_current(root, index_dir)
    print("indice privado:", index_message)

    launcher_ok = False
    try:
        launcher_ok = launcher_settings.current(main_index)
        print("launcher:", "OK" if launcher_ok else "configuracao ausente/desatualizada")
    except Exception as exc:
        print("launcher: nao foi possivel verificar (%s)" % exc)

    print("")
    if text_reasons:
        print("A traducao precisa ser regerada:")
        for reason in dict.fromkeys(text_reasons):
            print(" -", reason)
        print("")
        print("Rode, nesta ordem:")
        print("  python tools\\extract_new.py")
        print("  python tools\\run_translation.py --workers 3")
        print("  python tools\\build_pickle.py")
        print("  python tools\\patch_pickle_texts.py")
        print("  .\\tools\\install_ptbr.ps1")
    elif not index_ok or not launcher_ok:
        print("Os textos estao atualizados; so falta reaplicar o indice/launcher:")
        print("  .\\tools\\install_ptbr.ps1")
    else:
        print("Tudo atualizado: textos, indice privado e launcher.")
    return 0


def status(args):
    root = os.path.abspath(args.root)
    main_index = os.path.join(os.path.abspath(args.index_dir), INDEX_NAME)
    if not os.path.exists(main_index):
        print("indice privado: ausente (%s)" % main_index)
    else:
        enus = get_enus(main_index)
        res_path = rel_path(os.path.join(root, "ResFiles"), enus["rel"])
        ok = os.path.exists(res_path) and md5_file(res_path) == enus["md5"] and \
            os.path.getsize(res_path) == enus["size"]
        print("indice privado:", main_index)
        print("pickle:", res_path)
        print("recurso:", "OK" if ok else "AUSENTE/DIVERGENTE")
    print("PT-BR configurado:", launcher_settings.current(main_index))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Instala/restaura a traducao pt-BR do EVE.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_install = sub.add_parser("install", help="instala a traducao")
    p_install.add_argument("--root", default=DEFAULT_ROOT)
    p_install.add_argument("--pickle", default=DEFAULT_PICKLE)
    p_install.add_argument("--index-dir", default=DEFAULT_INDEX_DIR)
    p_install.set_defaults(func=install)

    p_restore = sub.add_parser("restore", help="restaura o ingles")
    p_restore.add_argument("--root", default=DEFAULT_ROOT)
    p_restore.add_argument("--backup", default=DEFAULT_BACKUP)
    p_restore.set_defaults(func=restore)

    p_verify = sub.add_parser("verify", help="verifica a consistencia")
    p_verify.add_argument("--root", default=DEFAULT_ROOT)
    p_verify.add_argument("--index-dir", default=DEFAULT_INDEX_DIR)
    p_verify.add_argument("--pickle", default=None)
    p_verify.set_defaults(func=verify)

    p_check = sub.add_parser("check-update", help="verifica se uma atualizacao mudou os textos")
    p_check.add_argument("--root", default=DEFAULT_ROOT)
    p_check.add_argument("--index-dir", default=DEFAULT_INDEX_DIR)
    p_check.add_argument("--pickle", default=DEFAULT_PICKLE)
    p_check.set_defaults(func=check_update)

    p_status = sub.add_parser("status", help="mostra o estado atual")
    p_status.add_argument("--root", default=DEFAULT_ROOT)
    p_status.add_argument("--index-dir", default=DEFAULT_INDEX_DIR)
    p_status.set_defaults(func=status)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except Exception as exc:
        print("ERRO: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
