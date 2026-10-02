"""
TimeTrace GUI — интерфейс на tkinter.

Запускается автоматически из timetrace.py, если не указан флаг --no-gui.
"""

from __future__ import annotations

import csv
import os
import platform
import subprocess
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Tuple


# Цветовая схема (Catppuccin Mocha)
_C = {
    "bg": "#101722",
    "surface": "#182536",
    "surface2": "#2b4056",
    "overlay": "#6c7086",
    "text": "#e7edf7",
    "subtext": "#a6adc8",
    "blue": "#8abde5",
    "green": "#65d6bb",
    "red": "#f38ba8",
    "yellow": "#f9e2af",
    "mauve": "#cba6f7",
    "peach": "#fab387",
    "teal": "#94e2d5",
    "sky": "#89dceb",
}

_BAR_COLORS = [
    _C["blue"], _C["mauve"], _C["green"], _C["yellow"],
    _C["peach"], _C["teal"], _C["sky"], _C["red"],
]


def _format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}с"
    if seconds < 3600:
        return f"{seconds // 60}м {seconds % 60:02d}с"
    h = seconds // 3600
    m = (seconds % 3600) // 60
    return f"{h}ч {m:02d}м"


def _open_path(path: Path) -> None:
    """Открывает файл или папку в системном приложении."""
    system = platform.system()
    if system == "Windows":
        os.startfile(str(path))
    elif system == "Darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _load_today_stats(log_file: Path) -> Dict[str, int]:
    """
    Читает CSV и суммирует время по приложениям за сегодня.

    Время считается как разница между соседними записями (до 2 минут).
    """
    today = date.today().isoformat()
    stats: Dict[str, int] = {}

    if not log_file.exists():
        return stats

    try:
        with log_file.open("r", encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r.get("Timestamp", "").startswith(today)]

        for i, row in enumerate(rows):
            app = row.get("Process Name", "Unknown")
            if i + 1 < len(rows):
                try:
                    t1 = datetime.strptime(row["Timestamp"], "%Y-%m-%d %H:%M:%S")
                    t2 = datetime.strptime(rows[i + 1]["Timestamp"], "%Y-%m-%d %H:%M:%S")
                    delta = int((t2 - t1).total_seconds())
                    if 0 < delta <= 120:
                        stats[app] = stats.get(app, 0) + delta
                except ValueError:
                    pass
            else:
                stats.setdefault(app, 0)
    except Exception:
        pass

    return stats


def _load_recent_log(log_file: Path, limit: int = 200) -> List[Dict[str, str]]:
    """Читает последние `limit` записей из CSV."""
    if not log_file.exists():
        return []
    try:
        with log_file.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))[-limit:]
    except Exception:
        return []


class _StyledButton(tk.Button):
    def __init__(self, parent, **kwargs):
        bg = kwargs.pop("bg", _C["surface"])
        fg = kwargs.pop("fg", _C["text"])
        super().__init__(
            parent,
            bg=bg, fg=fg,
            activebackground=_C["surface2"],
            activeforeground=_C["text"],
            relief=tk.FLAT,
            cursor="hand2",
            borderwidth=0,
            **kwargs,
        )


class _BarChart(tk.Canvas):
    """Простая горизонтальная столбчатая диаграмма на Canvas."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg=_C["surface"], highlightthickness=0, **kwargs)
        self._data: List[Tuple[str, int]] = []
        self.bind("<Configure>", lambda _: self._draw())

    def update_data(self, data: List[Tuple[str, int]]) -> None:
        self._data = data[:8]
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()

        if not self._data or w < 10 or h < 10:
            return

        max_val = self._data[0][1]
        if max_val == 0:
            return

        n = len(self._data)
        pad_x, pad_y = 8, 24
        bar_area_h = h - pad_y - 16
        if bar_area_h <= 0:
            return
        bar_w = (w - pad_x * (n + 1)) / n
        if bar_w <= 0:
            return

        for i, (app, seconds) in enumerate(self._data):
            color = _BAR_COLORS[i % len(_BAR_COLORS)]
            x0 = pad_x + i * (bar_w + pad_x)
            bar_h = (seconds / max_val) * bar_area_h
            y0 = pad_y + bar_area_h - bar_h
            y1 = pad_y + bar_area_h

            self.create_rectangle(x0, y0, x0 + bar_w, y1, fill=color, outline="")

            label = (app[:7] + "…") if len(app) > 8 else app
            self.create_text(
                x0 + bar_w / 2, h - 6,
                text=label, fill=_C["subtext"],
                font=("Segoe UI", 7), anchor=tk.S,
            )

            if bar_h > 18:
                self.create_text(
                    x0 + bar_w / 2, y0 - 2,
                    text=_format_duration(seconds),
                    fill=_C["text"], font=("Segoe UI", 7), anchor=tk.S,
                )


def _configure_treeview_style(name: str, row_height: int = 26) -> None:
    style = ttk.Style()
    style.configure(
        f"{name}.Treeview",
        background=_C["surface"],
        foreground=_C["text"],
        fieldbackground=_C["surface"],
        rowheight=row_height,
        font=("Segoe UI", 10),
        borderwidth=0,
    )
    style.configure(
        f"{name}.Treeview.Heading",
        background=_C["surface2"],
        foreground=_C["subtext"],
        font=("Segoe UI", 9, "bold"),
        relief=tk.FLAT,
    )
    style.map(f"{name}.Treeview", background=[("selected", _C["surface2"])])


class TimeTraceGUI:
    """Главное окно TimeTrace."""

    def __init__(self) -> None:
        from timetrace import (
            CHECK_INTERVAL_SECONDS,
            FORCE_LOG_EVERY_SECONDS,
            LOG_FILE,
            TimeTracer,
        )

        self._log_file = LOG_FILE
        self._check_interval = CHECK_INTERVAL_SECONDS
        self._force_log_interval = FORCE_LOG_EVERY_SECONDS

        self._tracer = TimeTracer(
            log_file=self._log_file,
            check_interval=self._check_interval,
            force_log_interval=self._force_log_interval,
        )

        self._root = tk.Tk()
        self._setup_window()
        self._build_ui()

    # ------------------------------------------------------------------ #
    # Window setup                                                         #
    # ------------------------------------------------------------------ #

    def _setup_window(self) -> None:
        self._root.title("TimeTrace — Где моё время?")
        self._root.geometry("1000x820")
        self._root.minsize(640, 480)
        self._root.configure(bg=_C["bg"])

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background=_C["bg"], borderwidth=0, tabmargins=0)
        style.configure(
            "TNotebook.Tab",
            background=_C["surface"],
            foreground=_C["subtext"],
            padding=[14, 7],
            font=("Segoe UI", 10),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", _C["surface2"])],
            foreground=[("selected", _C["text"])],
        )

    # ------------------------------------------------------------------ #
    # UI construction                                                      #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        self._build_header()
        self._build_current_window_panel()
        self._build_notebook()
        self._build_footer()

    def _build_header(self) -> None:
        header = tk.Frame(self._root, bg=_C["surface"], height=72)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header, text="TimeTrace  /  ваш день в фокусе",
            font=("Segoe UI", 15, "bold"),
            bg=_C["surface"], fg=_C["blue"],
        ).pack(side=tk.LEFT, padx=18, pady=10)

        self._toggle_btn = _StyledButton(
            header, text="▶  Старт",
            font=("Segoe UI", 10, "bold"),
            bg=_C["green"], fg=_C["bg"],
            padx=14, pady=5,
            command=self._toggle_tracking,
        )
        self._toggle_btn.pack(side=tk.RIGHT, padx=18, pady=12)

        self._status_label = tk.Label(
            header, text="Остановлен",
            font=("Segoe UI", 9),
            bg=_C["surface"], fg=_C["subtext"],
        )
        self._status_label.pack(side=tk.RIGHT, padx=(0, 4))

        self._status_dot = tk.Label(
            header, text="●",
            font=("Segoe UI", 13),
            bg=_C["surface"], fg=_C["red"],
        )
        self._status_dot.pack(side=tk.RIGHT, padx=(8, 0))

    def _build_current_window_panel(self) -> None:
        panel = tk.Frame(self._root, bg=_C["surface"], pady=10)
        panel.pack(fill=tk.X, padx=10, pady=(8, 0))

        tk.Label(
            panel, text="Активное окно",
            font=("Segoe UI", 8),
            bg=_C["surface"], fg=_C["overlay"],
        ).pack(anchor=tk.W, padx=14)

        self._app_name_label = tk.Label(
            panel, text="—",
            font=("Segoe UI", 13, "bold"),
            bg=_C["surface"], fg=_C["text"],
        )
        self._app_name_label.pack(anchor=tk.W, padx=14)

        self._win_title_label = tk.Label(
            panel, text="",
            font=("Segoe UI", 9),
            bg=_C["surface"], fg=_C["subtext"],
        )
        self._win_title_label.pack(anchor=tk.W, padx=14, pady=(0, 4))

    def _build_notebook(self) -> None:
        self._notebook = ttk.Notebook(self._root)
        self._notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        stats_tab = tk.Frame(self._notebook, bg=_C["bg"])
        self._notebook.add(stats_tab, text="  Сегодня  ")
        self._build_stats_tab(stats_tab)

        log_tab = tk.Frame(self._notebook, bg=_C["bg"])
        self._notebook.add(log_tab, text="  Журнал  ")
        self._build_log_tab(log_tab)

        settings_tab = tk.Frame(self._notebook, bg=_C["bg"])
        self._notebook.add(settings_tab, text="  Настройки  ")
        self._build_settings_tab(settings_tab)

    def _build_stats_tab(self, parent: tk.Frame) -> None:
        # Top bar
        top = tk.Frame(parent, bg=_C["bg"])
        top.pack(fill=tk.X, padx=10, pady=(8, 4))

        self._total_label = tk.Label(
            top, text="Всего сегодня: —",
            font=("Segoe UI", 11),
            bg=_C["bg"], fg=_C["text"],
        )
        self._total_label.pack(side=tk.LEFT)

        _StyledButton(
            top, text="↻  Обновить",
            font=("Segoe UI", 9),
            bg=_C["surface"], fg=_C["blue"],
            padx=8, pady=3,
            command=self._refresh_stats,
        ).pack(side=tk.RIGHT)

        # Chart
        chart_wrap = tk.Frame(parent, bg=_C["surface"], padx=10, pady=8)
        chart_wrap.pack(fill=tk.X, padx=10, pady=(0, 6))

        tk.Label(
            chart_wrap, text="Использование приложений (сегодня)",
            font=("Segoe UI", 9),
            bg=_C["surface"], fg=_C["subtext"],
        ).pack(anchor=tk.W)

        self._chart = _BarChart(chart_wrap, height=130)
        self._chart.pack(fill=tk.X, pady=(6, 0))

        # Stats table
        frame = tk.Frame(parent, bg=_C["bg"])
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        _configure_treeview_style("Stats", row_height=28)

        self._stats_tree = ttk.Treeview(
            frame,
            columns=("rank", "app", "duration", "pct"),
            show="headings",
            style="Stats.Treeview",
        )
        self._stats_tree.heading("rank", text="#")
        self._stats_tree.heading("app", text="Приложение")
        self._stats_tree.heading("duration", text="Время")
        self._stats_tree.heading("pct", text="Доля")
        self._stats_tree.column("rank", width=36, anchor=tk.CENTER)
        self._stats_tree.column("app", width=300)
        self._stats_tree.column("duration", width=120, anchor=tk.CENTER)
        self._stats_tree.column("pct", width=80, anchor=tk.CENTER)

        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self._stats_tree.yview)
        self._stats_tree.configure(yscrollcommand=sb.set)
        self._stats_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_log_tab(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=_C["bg"])
        top.pack(fill=tk.X, padx=10, pady=(8, 4))

        tk.Label(
            top, text="Последние записи (до 200)",
            font=("Segoe UI", 9),
            bg=_C["bg"], fg=_C["subtext"],
        ).pack(side=tk.LEFT)

        _StyledButton(
            top, text="↻  Обновить",
            font=("Segoe UI", 9),
            bg=_C["surface"], fg=_C["blue"],
            padx=8, pady=3,
            command=self._refresh_log,
        ).pack(side=tk.RIGHT)

        frame = tk.Frame(parent, bg=_C["bg"])
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)

        _configure_treeview_style("Log", row_height=24)

        self._log_tree = ttk.Treeview(
            frame,
            columns=("time", "app", "title"),
            show="headings",
            style="Log.Treeview",
        )
        self._log_tree.heading("time", text="Время")
        self._log_tree.heading("app", text="Приложение")
        self._log_tree.heading("title", text="Заголовок окна")
        self._log_tree.column("time", width=145, anchor=tk.CENTER)
        self._log_tree.column("app", width=170)
        self._log_tree.column("title", width=450)

        vsb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self._log_tree.yview)
        hsb = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=self._log_tree.xview)
        self._log_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._log_tree.grid(row=0, column=0, sticky=tk.NSEW)
        vsb.grid(row=0, column=1, sticky=tk.NS)
        hsb.grid(row=1, column=0, sticky=tk.EW)

    def _build_settings_tab(self, parent: tk.Frame) -> None:
        tk.Label(
            parent, text="Параметры трекера",
            font=("Segoe UI", 13, "bold"),
            bg=_C["bg"], fg=_C["text"],
        ).pack(anchor=tk.W, padx=24, pady=(18, 10))

        self._check_interval_var = tk.IntVar(value=self._check_interval)
        self._force_log_var = tk.IntVar(value=self._force_log_interval)
        self._log_path_var = tk.StringVar(value=str(self._log_file))

        self._add_setting_row(parent, "Интервал проверки активного окна:",
                              self._check_interval_var, 5, 300, "сек")
        self._add_setting_row(parent, "Принудительная запись каждые:",
                              self._force_log_var, 30, 3600, "сек")

        # Log file path
        path_row = tk.Frame(parent, bg=_C["bg"])
        path_row.pack(fill=tk.X, padx=24, pady=6)

        tk.Label(
            path_row, text="Файл журнала:",
            font=("Segoe UI", 10),
            bg=_C["bg"], fg=_C["text"],
            width=34, anchor=tk.W,
        ).pack(side=tk.LEFT)

        entry = tk.Entry(
            path_row, textvariable=self._log_path_var,
            font=("Segoe UI", 9), width=32,
            bg=_C["surface"], fg=_C["text"],
            insertbackground=_C["text"],
            highlightthickness=1, highlightcolor=_C["blue"],
            relief=tk.FLAT,
        )
        entry.pack(side=tk.LEFT, padx=(0, 6), ipady=4)

        _StyledButton(
            path_row, text="…",
            font=("Segoe UI", 10),
            bg=_C["surface2"], fg=_C["text"],
            padx=6,
            command=self._browse_log_file,
        ).pack(side=tk.LEFT)

        # Apply
        _StyledButton(
            parent, text="Применить",
            font=("Segoe UI", 10, "bold"),
            bg=_C["blue"], fg=_C["bg"],
            padx=18, pady=7,
            command=self._apply_settings,
        ).pack(anchor=tk.W, padx=24, pady=(18, 6))

        tk.Label(
            parent,
            text="Изменения применяются немедленно; трекер перезапускается автоматически.",
            font=("Segoe UI", 9),
            bg=_C["bg"], fg=_C["overlay"],
        ).pack(anchor=tk.W, padx=24)

    def _add_setting_row(
        self, parent: tk.Frame, label: str, var: tk.IntVar, from_: int, to: int, unit: str
    ) -> None:
        row = tk.Frame(parent, bg=_C["bg"])
        row.pack(fill=tk.X, padx=24, pady=6)

        tk.Label(row, text=label, font=("Segoe UI", 10),
                 bg=_C["bg"], fg=_C["text"], width=34, anchor=tk.W).pack(side=tk.LEFT)

        tk.Spinbox(
            row, textvariable=var, from_=from_, to=to, width=7,
            font=("Segoe UI", 10),
            bg=_C["surface"], fg=_C["text"],
            buttonbackground=_C["surface2"],
            highlightthickness=1, highlightcolor=_C["blue"],
            relief=tk.FLAT,
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Label(row, text=unit, font=("Segoe UI", 9),
                 bg=_C["bg"], fg=_C["subtext"]).pack(side=tk.LEFT)

    def _build_footer(self) -> None:
        footer = tk.Frame(self._root, bg=_C["surface"], height=28)
        footer.pack(fill=tk.X)
        footer.pack_propagate(False)

        self._footer_path_label = tk.Label(
            footer, text=f"Журнал: {self._log_file}",
            font=("Segoe UI", 8),
            bg=_C["surface"], fg=_C["overlay"],
        )
        self._footer_path_label.pack(side=tk.LEFT, padx=10, pady=5)

        _StyledButton(
            footer, text="Открыть файл",
            font=("Segoe UI", 8),
            bg=_C["surface2"], fg=_C["subtext"],
            padx=8, pady=2,
            command=self._open_log_file,
        ).pack(side=tk.RIGHT, padx=10, pady=4)

        _StyledButton(
            footer, text="Открыть папку",
            font=("Segoe UI", 8),
            bg=_C["surface2"], fg=_C["subtext"],
            padx=8, pady=2,
            command=lambda: _open_path(self._log_file.parent),
        ).pack(side=tk.RIGHT, padx=(0, 4), pady=4)

    # ------------------------------------------------------------------ #
    # Actions                                                              #
    # ------------------------------------------------------------------ #

    def _toggle_tracking(self) -> None:
        if self._tracer.is_running:
            self._tracer.stop()
            self._toggle_btn.config(text="▶  Старт", bg=_C["green"], fg=_C["bg"])
            self._status_label.config(text="Остановлен")
            self._status_dot.config(fg=_C["red"])
        else:
            self._tracer.start()
            self._toggle_btn.config(text="■  Стоп", bg=_C["red"], fg=_C["bg"])
            self._status_label.config(text="Отслеживает")
            self._status_dot.config(fg=_C["green"])

    def _open_log_file(self) -> None:
        if not self._log_file.exists():
            messagebox.showinfo("TimeTrace", "Файл журнала ещё не создан.\nЗапустите трекер.")
            return
        _open_path(self._log_file)

    def _browse_log_file(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialdir=str(self._log_file.parent),
            initialfile=self._log_file.name,
        )
        if path:
            self._log_path_var.set(path)

    def _apply_settings(self) -> None:
        from timetrace import TimeTracer

        try:
            check_interval = self._check_interval_var.get()
            force_log_interval = self._force_log_var.get()
        except tk.TclError:
            messagebox.showerror("TimeTrace", "Введите корректные числовые значения.")
            return

        log_path = self._log_path_var.get().strip()
        if not log_path:
            messagebox.showerror("TimeTrace", "Путь к файлу журнала не может быть пустым.")
            return

        was_running = self._tracer.is_running
        self._tracer.stop()
        self._tracer.join(timeout=2.0)

        self._log_file = Path(log_path)
        self._check_interval = check_interval
        self._force_log_interval = force_log_interval

        self._tracer = TimeTracer(
            log_file=self._log_file,
            check_interval=self._check_interval,
            force_log_interval=self._force_log_interval,
        )
        self._footer_path_label.config(text=f"Журнал: {self._log_file}")

        if was_running:
            self._tracer.start()

        messagebox.showinfo("TimeTrace", "Настройки применены.")

    # ------------------------------------------------------------------ #
    # Data refresh                                                         #
    # ------------------------------------------------------------------ #

    def _refresh_stats(self) -> None:
        stats = _load_today_stats(self._log_file)
        total = sum(stats.values())

        self._total_label.config(
            text=f"Всего сегодня: {_format_duration(total)}" if total else "Нет данных за сегодня"
        )

        for item in self._stats_tree.get_children():
            self._stats_tree.delete(item)

        sorted_apps = sorted(stats.items(), key=lambda x: x[1], reverse=True)
        for rank, (app, seconds) in enumerate(sorted_apps, 1):
            pct = f"{seconds / total * 100:.1f}%" if total else "—"
            self._stats_tree.insert(
                "", tk.END,
                values=(rank, app, _format_duration(seconds), pct),
            )

        self._chart.update_data(sorted_apps)

    def _refresh_log(self) -> None:
        for item in self._log_tree.get_children():
            self._log_tree.delete(item)

        rows = _load_recent_log(self._log_file)
        for row in reversed(rows):
            self._log_tree.insert(
                "", tk.END,
                values=(
                    row.get("Timestamp", ""),
                    row.get("Process Name", ""),
                    row.get("Window Title", ""),
                ),
            )

    def _tick_current_window(self) -> None:
        """Обновляет отображение активного окна каждые 2 секунды."""
        if self._tracer.is_running:
            w = self._tracer.current_window
            if w:
                self._app_name_label.config(text=w.process_name)
                title = w.window_title
                if len(title) > 90:
                    title = title[:87] + "…"
                self._win_title_label.config(text=title)
        else:
            self._app_name_label.config(text="—")
            self._win_title_label.config(text="")
        self._root.after(2000, self._tick_current_window)

    def _tick_stats(self) -> None:
        """Обновляет статистику каждые 30 секунд."""
        self._refresh_stats()
        self._root.after(30_000, self._tick_stats)

    def _tick_log(self) -> None:
        """Обновляет журнал каждые 15 секунд."""
        self._refresh_log()
        self._root.after(15_000, self._tick_log)

    # ------------------------------------------------------------------ #
    # Entry point                                                          #
    # ------------------------------------------------------------------ #

    def run(self) -> None:
        # Автостарт трекинга
        self._toggle_tracking()

        # Первоначальная загрузка данных
        self._refresh_stats()
        self._refresh_log()

        # Запуск циклических обновлений
        self._root.after(2000, self._tick_current_window)
        self._root.after(30_000, self._tick_stats)
        self._root.after(15_000, self._tick_log)

        self._root.mainloop()
