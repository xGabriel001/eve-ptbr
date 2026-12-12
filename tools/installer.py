"""Interface Windows para o instalador local."""
import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from types import SimpleNamespace

import game_patch as game
import launcher_settings as launcher


def is_game_root(path):
    return ((path / "ResFiles").is_dir()
            and (path / "tq" / game.SRC_INDEX_NAME).is_file()
            and (path / "tq" / game.SRC_WINDOWS_NAME).is_file())


def detect_root():
    try:
        config = Path(launcher.EVE_DIR, "launcher-data.json")
        state = json.loads(config.read_text(encoding="utf-8-sig"))["state"]
        path = Path(state["shared-cache"]["eve-online"]["location"]["path"])
        if path.is_absolute() and is_game_root(path):
            return str(path)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return ""


def resolve_root(selection):
    """A Steam pode instalar só o launcher; o cache é escolhido pelo jogador."""
    selection = selection.strip().strip('"')
    if selection:
        folder = Path(selection)
        if not folder.is_absolute() or not folder.is_dir():
            raise ValueError("A pasta selecionada não existe. Use Procurar ou deixe o campo vazio.")
        if (folder / "eve-online.exe").is_file():
            configured = detect_root()
            if configured:
                return configured
        for candidate in (folder, folder / "SharedCache"):
            if is_game_root(candidate):
                return str(candidate)
        if not (folder / "eve-online.exe").is_file():
            raise ValueError("Selecione a pasta do EVE Online na Steam ou a pasta com tq e ResFiles.")
    else:
        configured = detect_root()
        if configured:
            return configured
    raise ValueError("Não encontrei os arquivos do jogo. Abra o launcher, aguarde a atualização "
                     "e feche-o. Se necessário, selecione a pasta com tq e ResFiles.")


def run():
    window = tk.Tk()
    window.title("EVE Online • Português do Brasil")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=24)
    frame.grid()
    ttk.Label(frame, text="EVE Online  |  PT-BR", font=("Segoe UI", 17, "bold")).grid(sticky="w", columnspan=2)
    ttk.Label(frame, text="Feche o jogo e o launcher antes de continuar.").grid(sticky="w", columnspan=2, pady=(6, 18))
    ttk.Label(frame, text="Pasta do EVE na Steam ou do jogo (opcional)").grid(sticky="w", columnspan=2)
    root = tk.StringVar()
    ttk.Entry(frame, textvariable=root, width=58).grid(row=3, column=0, pady=6)

    def browse():
        folder = filedialog.askdirectory(title="Selecione a pasta do EVE")
        if folder:
            root.set(folder)

    ttk.Button(frame, text="Procurar…", command=browse).grid(row=3, column=1, padx=(6, 0))
    status = tk.StringVar(value="Deixe em branco para localizar o jogo automaticamente.")
    ttk.Label(frame, textvariable=status, wraplength=430).grid(row=4, columnspan=2, sticky="w", pady=10)
    actions = ttk.Frame(frame)
    actions.grid(row=5, columnspan=2, sticky="ew")

    def apply(install):
        status.set("Verificando arquivos…" if install else "Restaurando inglês…")
        window.update_idletasks()
        try:
            if not Path(launcher.STATE).is_file():
                raise RuntimeError("Abra o launcher uma vez e feche-o antes de tentar novamente.")
            if install:
                game_root = resolve_root(root.get())
                payload = Path(getattr(sys, "_MEIPASS", Path(game.DEFAULT_PICKLE).parent), Path(game.DEFAULT_PICKLE).name)
                game.install(SimpleNamespace(root=game_root, pickle=str(payload), index_dir=game.DEFAULT_INDEX_DIR))
                result = "PT-BR instalado. Abra o EVE com o idioma English."
            else:
                game.restore(None)
                result = "Inglês restaurado. Abra o EVE normalmente."
        except (Exception, SystemExit) as exc:
            status.set("Operação não concluída.")
            messagebox.showerror("EVE PT-BR", str(exc) or "Não foi possível ler a configuração do launcher.")
            return
        status.set(result)
        messagebox.showinfo("EVE PT-BR", result)

    ttk.Button(actions, text="Instalar PT-BR", command=lambda: apply(True)).pack(side="left", fill="x", expand=True)
    ttk.Button(actions, text="Restaurar inglês", command=lambda: apply(False)).pack(side="left", fill="x", expand=True, padx=(8, 0))
    window.mainloop()


if __name__ == "__main__":
    run()
