"""
TimeTrace: локальный трекер продуктивности "Где моё время?"

Поддержка:
- Windows: полноценно, через pywin32 и psutil.
- macOS: базовая поддержка через pyobjc-framework-Cocoa.
- Linux: базовая поддержка через xdotool и psutil.

Данные хранятся только локально и никуда не отправляются.
"""

from __future__ import annotations

import csv
import platform
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional


CHECK_INTERVAL_SECONDS = 10
FORCE_LOG_EVERY_SECONDS = 60

SCRIPT_DIR = Path(__file__).resolve().parent
LOG_FILE = SCRIPT_DIR / "productivity_log.csv"


@dataclass(frozen=True)
class ActiveWindow:
    """Состояние активного окна в момент проверки."""

    process_name: str
    window_title: str


def ensure_log_file_exists(log_file: Path = LOG_FILE) -> None:
    """Создаёт CSV-файл с заголовками, если он ещё не существует."""

    if log_file.exists() and log_file.stat().st_size:
        return

    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Timestamp", "Process Name", "Window Title"])


def append_log_entry(active_window: ActiveWindow, log_file: Path = LOG_FILE) -> None:
    """Добавляет одну строку в CSV-журнал в режиме append."""

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with log_file.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([timestamp, active_window.process_name, active_window.window_title])


def normalize_text(value: Optional[str], fallback: str) -> str:
    """Возвращает безопасную строку, если ОС отдала None или пустое значение."""

    if value is None:
        return fallback
    value = str(value).strip()
    return value if value else fallback


def get_active_window_windows() -> ActiveWindow:
    """
    Получает активное окно в Windows.

    Требуемые пакеты: pywin32, psutil
    """

    import psutil
    import win32gui
    import win32process

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return ActiveWindow("Unknown", "No active window")

    window_title = normalize_text(win32gui.GetWindowText(hwnd), "Untitled window")
    _, process_id = win32process.GetWindowThreadProcessId(hwnd)
    process_name = "Unknown"

    if process_id:
        try:
            process_name = normalize_text(psutil.Process(process_id).name(), "Unknown")
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            process_name = "Unknown"

    return ActiveWindow(process_name, window_title)


def get_active_window_macos() -> ActiveWindow:
    """
    Получает активное приложение в macOS.

    Требуемый пакет: pyobjc-framework-Cocoa
    """

    from AppKit import NSWorkspace

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    process_name = normalize_text(app.localizedName() if app else None, "Unknown")
    return ActiveWindow(process_name, "Window title unavailable on macOS")


def get_active_window_linux() -> ActiveWindow:
    """
    Получает активное окно в Linux через xdotool + psutil.

    Требуемые пакеты: xdotool (системный), psutil
    """

    import subprocess

    try:
        window_id = subprocess.check_output(
            ["xdotool", "getactivewindow"], stderr=subprocess.DEVNULL
        ).decode().strip()

        window_title = subprocess.check_output(
            ["xdotool", "getwindowname", window_id], stderr=subprocess.DEVNULL
        ).decode().strip()

        pid_str = subprocess.check_output(
            ["xdotool", "getwindowpid", window_id], stderr=subprocess.DEVNULL
        ).decode().strip()

        process_name = "Unknown"
        if pid_str:
            try:
                import psutil
                process_name = psutil.Process(int(pid_str)).name()
            except Exception:
                pass

        return ActiveWindow(
            normalize_text(process_name, "Unknown"),
            normalize_text(window_title, "Untitled window"),
        )
    except FileNotFoundError:
        return ActiveWindow("Unknown", "xdotool не найден — установите: sudo apt install xdotool")
    except subprocess.CalledProcessError:
        return ActiveWindow("Unknown", "No active window")


def get_active_window() -> ActiveWindow:
    """Выбирает способ определения активного окна под текущую ОС."""

    system = platform.system()

    if system == "Windows":
        return get_active_window_windows()
    if system == "Darwin":
        return get_active_window_macos()
    if system == "Linux":
        return get_active_window_linux()

    return ActiveWindow("Unsupported OS", f"Unsupported platform: {system}")


def should_write_log(
    current_window: ActiveWindow,
    previous_window: Optional[ActiveWindow],
    last_log_time: float,
    force_log_interval: int = FORCE_LOG_EVERY_SECONDS,
) -> bool:
    """
    Определяет, нужна ли новая запись.

    Пишем запись, если:
    - это первая проверка;
    - изменилось имя процесса или заголовок окна;
    - прошло force_log_interval с последней записи.
    """

    if previous_window is None:
        return True
    if current_window != previous_window:
        return True
    return (time.monotonic() - last_log_time) >= force_log_interval


class TimeTracer:
    """Трекер активности, работающий в фоновом потоке."""

    def __init__(
        self,
        log_file: Path = LOG_FILE,
        check_interval: int = CHECK_INTERVAL_SECONDS,
        force_log_interval: int = FORCE_LOG_EVERY_SECONDS,
        on_update: Optional[Callable[[ActiveWindow], None]] = None,
    ):
        self.log_file = log_file
        self.check_interval = check_interval
        self.force_log_interval = force_log_interval
        self.on_update = on_update

        self._running = False
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._current_window: Optional[ActiveWindow] = None
        self._lock = threading.Lock()

    @property
    def current_window(self) -> Optional[ActiveWindow]:
        with self._lock:
            return self._current_window

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        ensure_log_file_exists(self.log_file)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
            if self._thread.is_alive():
                raise RuntimeError("Предыдущий поток ещё завершается. Повторите запуск позже.")
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()

    def join(self, timeout: float = 2.0) -> None:
        """Ждёт завершения фонового потока (для корректного перезапуска)."""
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _run(self) -> None:
        previous_window: Optional[ActiveWindow] = None
        last_log_time = 0.0

        while self._running:
            try:
                current_window = get_active_window()

                with self._lock:
                    self._current_window = current_window

                if should_write_log(
                    current_window, previous_window, last_log_time, self.force_log_interval
                ):
                    append_log_entry(current_window, self.log_file)
                    previous_window = current_window
                    last_log_time = time.monotonic()

                if self.on_update:
                    self.on_update(current_window)

            except Exception as error:
                fallback = ActiveWindow("Error", f"{type(error).__name__}: {error}")
                try:
                    append_log_entry(fallback, self.log_file)
                except Exception:
                    pass
                with self._lock:
                    self._current_window = fallback
                previous_window = fallback
                last_log_time = time.monotonic()

            self._stop_event.wait(timeout=self.check_interval)


def run_headless(
    log_file: Path = LOG_FILE,
    check_interval: int = CHECK_INTERVAL_SECONDS,
    force_log_interval: int = FORCE_LOG_EVERY_SECONDS,
) -> None:
    """Запуск без GUI — оригинальный консольный режим."""

    tracer = TimeTracer(log_file, check_interval, force_log_interval)
    tracer.start()

    print("TimeTrace запущен. Для остановки нажмите Ctrl+C.")
    print(f"Журнал: {log_file}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nTimeTrace остановлен пользователем.")
        tracer.stop()


if __name__ == "__main__":
    import sys

    if "--no-gui" in sys.argv or "--headless" in sys.argv:
        run_headless()
    else:
        try:
            from gui import TimeTraceGUI

            app = TimeTraceGUI()
            app.run()
        except ImportError:
            run_headless()
        except Exception as e:
            print(f"GUI недоступен ({e}), запуск в консольном режиме.")
            run_headless()
