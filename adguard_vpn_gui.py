#!/usr/bin/env python3
"""GUI для управления AdGuard VPN на Ubuntu.

Использует adguardvpn-cli. Запрашивает пароль sudo через GUI,
после чего передаёт его через stdin в sudo -S.
"""

import re
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk


CLI = "adguardvpn-cli"


class VpnApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("AdGuard VPN")
        self.root.geometry("520x420")
        self.root.minsize(480, 380)

        self.sudo_password: str | None = None
        self.locations: list[tuple[str, str, str]] = []

        self._build_ui()

        if shutil.which(CLI) is None:
            messagebox.showerror(
                "Ошибка",
                f"Не найдена команда '{CLI}'. Установите AdGuard VPN CLI и повторите попытку.",
            )
            self.connect_btn.config(state=tk.DISABLED)
            self.disconnect_btn.config(state=tk.DISABLED)
            self.refresh_btn.config(state=tk.DISABLED)
            return

        self.root.after(200, self.ensure_password)
        self.root.after(400, self.refresh_status)
        self.root.after(600, self.load_locations_async)

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        top = ttk.Frame(self.root)
        top.pack(fill=tk.X, **pad)

        ttk.Label(top, text="Статус:").pack(side=tk.LEFT)
        self.status_var = tk.StringVar(value="неизвестно")
        self.status_lbl = ttk.Label(top, textvariable=self.status_var, foreground="gray")
        self.status_lbl.pack(side=tk.LEFT, padx=(6, 0))

        loc_frame = ttk.LabelFrame(self.root, text="Сервер AdGuard VPN")
        loc_frame.pack(fill=tk.X, **pad)

        self.location_var = tk.StringVar()
        self.location_combo = ttk.Combobox(
            loc_frame, textvariable=self.location_var, state="readonly", width=50
        )
        self.location_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8, pady=8)

        self.refresh_btn = ttk.Button(
            loc_frame, text="Обновить список", command=self.load_locations_async
        )
        self.refresh_btn.pack(side=tk.LEFT, padx=(0, 8), pady=8)

        btns = ttk.Frame(self.root)
        btns.pack(fill=tk.X, **pad)

        self.connect_btn = ttk.Button(btns, text="Подключить", command=self.on_connect)
        self.connect_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.disconnect_btn = ttk.Button(btns, text="Отключить", command=self.on_disconnect)
        self.disconnect_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.password_btn = ttk.Button(
            btns, text="Сменить пароль sudo", command=self.prompt_password
        )
        self.password_btn.pack(side=tk.RIGHT)

        log_frame = ttk.LabelFrame(self.root, text="Журнал")
        log_frame.pack(fill=tk.BOTH, expand=True, **pad)

        self.log = tk.Text(log_frame, height=10, wrap=tk.WORD, state=tk.DISABLED)
        self.log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)

        sb = ttk.Scrollbar(log_frame, command=self.log.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y, pady=8, padx=(0, 8))
        self.log.config(yscrollcommand=sb.set)

    def log_write(self, text: str) -> None:
        def append() -> None:
            self.log.config(state=tk.NORMAL)
            self.log.insert(tk.END, text.rstrip() + "\n")
            self.log.see(tk.END)
            self.log.config(state=tk.DISABLED)

        self.root.after(0, append)

    def set_status(self, text: str, color: str = "gray") -> None:
        def apply() -> None:
            self.status_var.set(text)
            self.status_lbl.config(foreground=color)

        self.root.after(0, apply)

    def ensure_password(self) -> bool:
        if self.sudo_password is None:
            return self.prompt_password()
        return True

    def prompt_password(self) -> bool:
        dlg = tk.Toplevel(self.root)
        dlg.title("Пароль суперпользователя")
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)

        ttk.Label(
            dlg,
            text="Для управления AdGuard VPN требуется пароль sudo.",
            wraplength=320,
        ).pack(padx=14, pady=(14, 6))

        entry_var = tk.StringVar()
        entry = ttk.Entry(dlg, textvariable=entry_var, show="*", width=32)
        entry.pack(padx=14, pady=6)
        entry.focus_set()

        result = {"ok": False}

        def submit() -> None:
            result["ok"] = True
            dlg.destroy()

        def cancel() -> None:
            dlg.destroy()

        btns = ttk.Frame(dlg)
        btns.pack(pady=(6, 14))
        ttk.Button(btns, text="OK", command=submit).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Отмена", command=cancel).pack(side=tk.LEFT, padx=6)

        dlg.bind("<Return>", lambda _e: submit())
        dlg.bind("<Escape>", lambda _e: cancel())

        self.root.wait_window(dlg)

        if not result["ok"]:
            return False

        password = entry_var.get()
        if not password:
            messagebox.showwarning("Пароль", "Пароль не введён.")
            return False

        if not self._verify_password(password):
            messagebox.showerror("Пароль", "Неверный пароль sudo.")
            return False

        self.sudo_password = password
        self.log_write("Пароль sudo сохранён в памяти процесса.")
        return True

    def _verify_password(self, password: str) -> bool:
        try:
            proc = subprocess.run(
                ["sudo", "-S", "-p", "", "-k", "true"],
                input=password + "\n",
                capture_output=True,
                text=True,
                timeout=10,
            )
            return proc.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    def _run_sudo(self, args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
        if self.sudo_password is None:
            raise RuntimeError("Пароль sudo не задан")
        cmd = ["sudo", "-S", "-p", "", *args]
        return subprocess.run(
            cmd,
            input=self.sudo_password + "\n",
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def _run_plain(self, args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)

    def load_locations_async(self) -> None:
        threading.Thread(target=self._load_locations, daemon=True).start()

    def _load_locations(self) -> None:
        self.log_write("Загрузка списка серверов...")
        try:
            proc = self._run_plain([CLI, "list-locations"])
        except Exception as exc:  # noqa: BLE001
            self.log_write(f"Ошибка получения серверов: {exc}")
            return

        if proc.returncode != 0:
            self.log_write(f"Не удалось получить серверы: {proc.stderr or proc.stdout}")
            return

        locations = self._parse_locations(proc.stdout)
        if not locations:
            self.log_write("Список серверов пуст или не распознан.")
            return

        self.locations = locations
        labels = [f"{code} — {city}, {country}" for code, city, country in locations]

        def apply() -> None:
            self.location_combo["values"] = labels
            if labels and not self.location_var.get():
                self.location_combo.current(0)

        self.root.after(0, apply)
        self.log_write(f"Загружено серверов: {len(locations)}.")

    @staticmethod
    def _parse_locations(text: str) -> list[tuple[str, str, str]]:
        results: list[tuple[str, str, str]] = []
        for raw in text.splitlines():
            line = raw.rstrip()
            if not line.strip():
                continue
            low = line.lower()
            if low.lstrip().startswith(("iso", "code", "country", "city")):
                continue
            parts = re.split(r"\s{2,}|\t+", line.strip())
            parts = [p.strip() for p in parts if p.strip()]
            if len(parts) >= 3:
                code, country, city = parts[0], parts[1], parts[2]
                if re.fullmatch(r"[A-Za-z]{2,5}", code):
                    results.append((code, city, country))
                    continue
            if len(parts) == 2 and re.fullmatch(r"[A-Za-z]{2,5}", parts[0]):
                results.append((parts[0], parts[1], ""))
        # store locations as (code, city, country) but UI expects this triple
        return results  # type: ignore[return-value]

    def selected_location_code(self) -> str | None:
        idx = self.location_combo.current()
        if idx < 0 or idx >= len(self.locations):
            return None
        return self.locations[idx][0]

    def on_connect(self) -> None:
        if not self.ensure_password():
            return
        code = self.selected_location_code()
        if not code:
            messagebox.showwarning("Сервер", "Выберите сервер из списка.")
            return
        threading.Thread(target=self._do_connect, args=(code,), daemon=True).start()

    def _do_connect(self, code: str) -> None:
        self.set_status("подключение...", "orange")
        self.log_write(f"Подключение к серверу: {code}")
        try:
            proc = self._run_sudo([CLI, "connect", "-l", code], timeout=120)
        except Exception as exc:  # noqa: BLE001
            self.log_write(f"Ошибка: {exc}")
            self.set_status("ошибка", "red")
            return
        if proc.stdout:
            self.log_write(proc.stdout)
        if proc.stderr:
            self.log_write(proc.stderr)
        if proc.returncode == 0:
            self.set_status(f"подключено ({code})", "green")
        else:
            self.set_status("не удалось подключиться", "red")
        self.refresh_status()

    def on_disconnect(self) -> None:
        if not self.ensure_password():
            return
        threading.Thread(target=self._do_disconnect, daemon=True).start()

    def _do_disconnect(self) -> None:
        self.set_status("отключение...", "orange")
        self.log_write("Отключение от VPN...")
        try:
            proc = self._run_sudo([CLI, "disconnect"], timeout=60)
        except Exception as exc:  # noqa: BLE001
            self.log_write(f"Ошибка: {exc}")
            self.set_status("ошибка", "red")
            return
        if proc.stdout:
            self.log_write(proc.stdout)
        if proc.stderr:
            self.log_write(proc.stderr)
        if proc.returncode == 0:
            self.set_status("отключено", "gray")
        else:
            self.set_status("ошибка отключения", "red")
        self.refresh_status()

    def refresh_status(self) -> None:
        threading.Thread(target=self._refresh_status, daemon=True).start()

    def _refresh_status(self) -> None:
        try:
            proc = self._run_plain([CLI, "status"])
        except Exception:  # noqa: BLE001
            return
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        low = out.lower()
        if "connected" in low and "not" not in low.split("connected")[0][-12:]:
            self.set_status("подключено", "green")
        elif "disconnected" in low or "not connected" in low:
            self.set_status("отключено", "gray")
        else:
            short = out.strip().splitlines()[0] if out.strip() else "неизвестно"
            self.set_status(short[:60], "gray")


def main() -> None:
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except tk.TclError:
        pass
    VpnApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
