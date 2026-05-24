#!/usr/bin/env python3
"""GUI для управления AdGuard VPN на Ubuntu.

Возможности:
- Подключение и отключение VPN.
- Выбор сервера из списка `adguardvpn-cli list-locations`.
- Запрос пароля суперпользователя в графическом окне (sudo -S),
  без него adguardvpn-cli возвращает ошибку при подключении.
"""

import re
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk


CLI = "adguardvpn-cli"


def run_cli(args, sudo_password=None, timeout=60):
    """Запускает adguardvpn-cli. Если передан пароль — через sudo -S."""
    if sudo_password is not None:
        cmd = ["sudo", "-S", "-p", "", CLI, *args]
        proc = subprocess.run(
            cmd,
            input=sudo_password + "\n",
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    else:
        cmd = [CLI, *args]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    return proc.returncode, proc.stdout, proc.stderr


def parse_locations(output):
    """Парсит вывод `adguardvpn-cli list-locations`.

    Возвращает список словарей с полями iso/country/city.
    Формат вывода — таблица с колонками ISO, COUNTRY, CITY, PING.
    """
    locations = []
    lines = [ln for ln in output.splitlines() if ln.strip()]
    if not lines:
        return locations

    header_idx = None
    for i, ln in enumerate(lines):
        upper = ln.upper()
        if "ISO" in upper and "COUNTRY" in upper and "CITY" in upper:
            header_idx = i
            break
    data_lines = lines[header_idx + 1:] if header_idx is not None else lines

    for ln in data_lines:
        if re.match(r"^[-=]+$", ln.strip()):
            continue
        parts = re.split(r"\s{2,}|\t+", ln.strip())
        if len(parts) < 3:
            parts = ln.split()
            if len(parts) < 3:
                continue
        iso = parts[0]
        country = parts[1]
        city = parts[2]
        locations.append({"iso": iso, "country": country, "city": city})
    return locations


class PasswordDialog(tk.Toplevel):
    """Модальное окно для ввода пароля sudo."""

    def __init__(self, master):
        super().__init__(master)
        self.title("Пароль суперпользователя")
        self.resizable(False, False)
        self.password = None

        ttk.Label(
            self,
            text="Введите пароль sudo для подключения к VPN:",
        ).grid(row=0, column=0, columnspan=2, padx=12, pady=(12, 6), sticky="w")

        self.entry = ttk.Entry(self, show="*", width=32)
        self.entry.grid(row=1, column=0, columnspan=2, padx=12, pady=6)
        self.entry.focus_set()

        ttk.Button(self, text="ОК", command=self._ok).grid(
            row=2, column=0, padx=12, pady=(6, 12), sticky="e"
        )
        ttk.Button(self, text="Отмена", command=self._cancel).grid(
            row=2, column=1, padx=12, pady=(6, 12), sticky="w"
        )

        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self._cancel())

        self.transient(master)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._cancel)

    def _ok(self):
        self.password = self.entry.get()
        self.destroy()

    def _cancel(self):
        self.password = None
        self.destroy()


def ask_sudo_password(master):
    dlg = PasswordDialog(master)
    master.wait_window(dlg)
    return dlg.password


class AdGuardVPNApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AdGuard VPN")
        self.geometry("460x260")
        self.resizable(False, False)

        self.locations = []
        self.location_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Статус: неизвестно")

        self._build_ui()
        self.after(100, self.refresh_status)

    def _build_ui(self):
        pad = {"padx": 12, "pady": 6}

        ttk.Label(self, text="Сервер AdGuard VPN:").grid(
            row=0, column=0, sticky="w", **pad
        )
        self.location_combo = ttk.Combobox(
            self, textvariable=self.location_var, state="readonly", width=40
        )
        self.location_combo.grid(row=1, column=0, columnspan=2, sticky="we", **pad)

        self.locations_btn = ttk.Button(
            self, text="Загрузить список серверов", command=self.load_locations
        )
        self.locations_btn.grid(row=2, column=0, columnspan=2, sticky="we", **pad)

        self.connect_btn = ttk.Button(
            self, text="Подключить", command=self.connect_vpn
        )
        self.connect_btn.grid(row=3, column=0, sticky="we", **pad)

        self.disconnect_btn = ttk.Button(
            self, text="Отключить", command=self.disconnect_vpn
        )
        self.disconnect_btn.grid(row=3, column=1, sticky="we", **pad)

        ttk.Label(self, textvariable=self.status_var).grid(
            row=4, column=0, columnspan=2, sticky="w", **pad
        )

        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

    def set_busy(self, busy, message=None):
        state = "disabled" if busy else "normal"
        for btn in (self.connect_btn, self.disconnect_btn, self.locations_btn):
            btn.config(state=state)
        self.location_combo.config(state="disabled" if busy else "readonly")
        if message:
            self.status_var.set(message)

    def load_locations(self):
        self.set_busy(True, "Загрузка списка серверов…")

        def work():
            try:
                code, out, err = run_cli(["list-locations"])
            except FileNotFoundError:
                self.after(0, self._cli_missing)
                return
            except Exception as e:
                self.after(0, lambda: self._finish_load(False, str(e), []))
                return

            if code != 0:
                self.after(0, lambda: self._finish_load(False, err or out, []))
                return
            locs = parse_locations(out)
            self.after(0, lambda: self._finish_load(True, None, locs))

        threading.Thread(target=work, daemon=True).start()

    def _finish_load(self, ok, error, locs):
        self.set_busy(False)
        if not ok:
            self.status_var.set("Не удалось получить список серверов")
            messagebox.showerror("Ошибка", error or "Неизвестная ошибка")
            return
        self.locations = locs
        labels = [
            f"{loc['iso']} — {loc['country']}, {loc['city']}" for loc in locs
        ]
        self.location_combo["values"] = labels
        if labels:
            self.location_combo.current(0)
            self.status_var.set(f"Загружено серверов: {len(labels)}")
        else:
            self.status_var.set("Серверы не найдены")

    def _selected_location_iso(self):
        idx = self.location_combo.current()
        if idx < 0 or idx >= len(self.locations):
            return None
        return self.locations[idx]["iso"]

    def connect_vpn(self):
        iso = self._selected_location_iso()
        if not iso:
            messagebox.showwarning(
                "Сервер не выбран",
                "Сначала загрузите список и выберите сервер.",
            )
            return

        password = ask_sudo_password(self)
        if password is None:
            return

        self.set_busy(True, f"Подключение к {iso}…")

        def work():
            try:
                code, out, err = run_cli(
                    ["connect", "-l", iso], sudo_password=password, timeout=120
                )
            except FileNotFoundError:
                self.after(0, self._cli_missing)
                return
            except Exception as e:
                self.after(0, lambda: self._finish_action(False, str(e)))
                return
            if code != 0:
                self.after(0, lambda: self._finish_action(False, err or out))
                return
            self.after(0, lambda: self._finish_action(True, "VPN подключен"))

        threading.Thread(target=work, daemon=True).start()

    def disconnect_vpn(self):
        password = ask_sudo_password(self)
        if password is None:
            return

        self.set_busy(True, "Отключение…")

        def work():
            try:
                code, out, err = run_cli(
                    ["disconnect"], sudo_password=password, timeout=60
                )
            except FileNotFoundError:
                self.after(0, self._cli_missing)
                return
            except Exception as e:
                self.after(0, lambda: self._finish_action(False, str(e)))
                return
            if code != 0:
                self.after(0, lambda: self._finish_action(False, err or out))
                return
            self.after(0, lambda: self._finish_action(True, "VPN отключен"))

        threading.Thread(target=work, daemon=True).start()

    def _finish_action(self, ok, message):
        self.set_busy(False)
        if ok:
            self.status_var.set(f"Статус: {message}")
        else:
            self.status_var.set("Ошибка")
            messagebox.showerror("Ошибка", message or "Неизвестная ошибка")
        self.refresh_status()

    def refresh_status(self):
        def work():
            try:
                code, out, err = run_cli(["status"], timeout=15)
            except FileNotFoundError:
                self.after(0, self._cli_missing)
                return
            except Exception:
                return
            text = (out or err or "").strip().splitlines()
            line = text[0] if text else "статус неизвестен"
            self.after(0, lambda: self.status_var.set(f"Статус: {line}"))

        threading.Thread(target=work, daemon=True).start()

    def _cli_missing(self):
        self.set_busy(False)
        self.status_var.set("adguardvpn-cli не найден")
        messagebox.showerror(
            "AdGuard VPN CLI не найден",
            "Утилита adguardvpn-cli не установлена или недоступна в PATH.\n"
            "Установите её по инструкции AdGuard.",
        )


def main():
    app = AdGuardVPNApp()
    app.mainloop()


if __name__ == "__main__":
    main()
