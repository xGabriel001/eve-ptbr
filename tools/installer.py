"""Interface Windows para o instalador local."""
import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from types import SimpleNamespace

import game_patch as game
import launcher_settings as launcher


def detect_root():
    try:
        config = Path(launcher.EVE_DIR, "launcher-data.json")
        state = json.loads(config.read_text(encoding="utf-8-sig"))["state"]
        path = state["shared-cache"]["eve-online"]["location"]["path"]
        if path and Path(path, "tq", game.SRC_INDEX_NAME).is_file():
            return path
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return game.DEFAULT_ROOT if Path(game.DEFAULT_ROOT, "tq").is_dir() else ""


def run():
    window = tk.Tk()
    window.title("EVE Online • Português do Brasil")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=24)
    frame.grid()
    ttk.Label(frame, text="EVE Online  |  PT-BR", font=("Segoe UI", 17, "bold")).grid(sticky="w", columnspan=2)
    ttk.Label(frame, text="Feche o jogo e o launcher antes de continuar.").grid(sticky="w", columnspan=2, pady=(6, 18))
    ttk.Label(frame, text="Pasta do jogo (contém tq e ResFiles)").grid(sticky="w", columnspan=2)
    root = tk.StringVar(value=detect_root())
    ttk.Entry(frame, textvariable=root, width=58).grid(row=3, column=0, pady=6)

    def browse():
        folder = filedialog.askdirectory(title="Selecione a pasta do EVE")
        if folder:
            root.set(folder)

    ttk.Button(frame, text="Procurar…", command=browse).grid(row=3, column=1, padx=(6, 0))
    status = tk.StringVar(value="Tradução não oficial • Substitui o idioma English.")
    ttk.Label(frame, textvariable=status).grid(row=4, columnspan=2, sticky="w", pady=10)
    actions = ttk.Frame(frame)
    actions.grid(row=5, columnspan=2, sticky="ew")

    def apply(install):
        status.set("Verificando arquivos…" if install else "Restaurando inglês…")
        window.update_idletasks()
        try:
            if not Path(launcher.STATE).is_file():
                raise RuntimeError("Abra o launcher uma vez e feche-o antes de tentar novamente.")
            if install:
                if not root.get() or not Path(root.get(), "tq", game.SRC_INDEX_NAME).is_file():
                    raise RuntimeError("Selecione a pasta que contém tq e ResFiles.")
                payload = Path(getattr(sys, "_MEIPASS", Path(game.DEFAULT_PICKLE).parent), Path(game.DEFAULT_PICKLE).name)
                game.install(SimpleNamespace(root=root.get(), pickle=str(payload), index_dir=game.DEFAULT_INDEX_DIR))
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
