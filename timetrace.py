"""
TimeTrace: локальный трекер продуктивности "Где мое время?"

Скрипт работает в фоне, периодически определяет активное окно пользователя
и пишет данные в CSV-файл рядом с этим файлом.

Поддержка:
- Windows: полноценно, через pywin32 и psutil.
- macOS: базовая поддержка через pyobjc-framework-Cocoa.

Важно: скрипт хранит данные только локально и никуда их не отправляет.
"""

from __future__ import annotations

import csv
import os
import platform
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional


# Интервал проверки активного окна в секундах.
# 10 секунд дают довольно точный журнал, 30 секунд меньше нагружают диск.
CHECK_INTERVAL_SECONDS = 10

# Даже если окно не менялось, запись будет добавлена раз в это количество секунд.
# Это помогает видеть длительные сессии в одной программе.
FORCE_LOG_EVERY_SECONDS = 60

# CSV-файл создается в той же папке, где лежит скрипт.
SCRIPT_DIR = Path(__file__).resolve().parent
LOG_FILE = SCRIPT_DIR / "productivity_log.csv"


@dataclass(frozen=True)
class ActiveWindow:
    """Состояние активного окна в момент проверки."""

    process_name: str
    window_title: str


def ensure_log_file_exists() -> None:
    """Создает CSV-файл с заголовками, если файл еще не существует."""

    if LOG_FILE.exists():
        return

    with LOG_FILE.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["Timestamp", "Process Name", "Window Title"])


def append_log_entry(active_window: ActiveWindow) -> None:
    """Добавляет одну строку в CSV-журнал в режиме append."""

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with LOG_FILE.open("a", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                timestamp,
                active_window.process_name,
                active_window.window_title,
            ]
        )


def normalize_text(value: Optional[str], fallback: str) -> str:
    """Возвращает безопасную строку, если ОС отдала None или пустое значение."""

    if value is None:
        return fallback

    value = str(value).strip()
    return value if value else fallback


def get_active_window_windows() -> ActiveWindow:
    """
    Получает активное окно в Windows.

    Требуемые пакеты:
    - pywin32
    - psutil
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
            # Процесс мог завершиться между получением ID и чтением имени.
            process_name = "Unknown"

    return ActiveWindow(process_name, window_title)


def get_active_window_macos() -> ActiveWindow:
    """
    Получает активное приложение в macOS.

    macOS не всегда дает заголовок активного окна без дополнительных разрешений
    Accessibility. Поэтому здесь надежно фиксируется имя активного приложения,
    а заголовок окна оставлен как понятная заглушка.

    Требуемый пакет:
    - pyobjc-framework-Cocoa
    """

    from AppKit import NSWorkspace

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    process_name = normalize_text(app.localizedName() if app else None, "Unknown")

    return ActiveWindow(process_name, "Window title unavailable on macOS")


def get_active_window() -> ActiveWindow:
    """Выбирает способ определения активного окна под текущую ОС."""

    system_name = platform.system()

    if system_name == "Windows":
        return get_active_window_windows()

    if system_name == "Darwin":
        return get_active_window_macos()

    return ActiveWindow("Unsupported OS", f"Unsupported platform: {system_name}")


def should_write_log(
    current_window: ActiveWindow,
    previous_window: Optional[ActiveWindow],
    last_log_time: float,
) -> bool:
    """
    Определяет, нужна ли новая запись.

    Пишем запись, если:
    - это первая проверка;
    - изменилось имя процесса;
    - изменился заголовок окна;
    - прошло FORCE_LOG_EVERY_SECONDS с последней записи.
    """

    if previous_window is None:
        return True

    if current_window != previous_window:
        return True

    return (time.monotonic() - last_log_time) >= FORCE_LOG_EVERY_SECONDS


def main() -> None:
    """Основной бесконечный цикл фонового трекера."""

    ensure_log_file_exists()

    previous_window: Optional[ActiveWindow] = None
    last_log_time = 0.0

    print("TimeTrace запущен. Для остановки нажмите Ctrl+C.")
    print(f"Журнал: {LOG_FILE}")

    while True:
        try:
            current_window = get_active_window()

            if should_write_log(current_window, previous_window, last_log_time):
                append_log_entry(current_window)
                previous_window = current_window
                last_log_time = time.monotonic()

        except KeyboardInterrupt:
            print("\nTimeTrace остановлен пользователем.")
            break
        except Exception as error:
            # Любая ошибка одной проверки не должна ронять весь трекер.
            # Например, активное окно могло закрыться ровно в момент чтения.
            fallback_window = ActiveWindow("Error", f"{type(error).__name__}: {error}")
            append_log_entry(fallback_window)
            previous_window = fallback_window
            last_log_time = time.monotonic()

        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":
    # На Windows при запуске через pythonw.exe консоль не показывается,
    # но код ниже продолжает работать точно так же.
    main()
