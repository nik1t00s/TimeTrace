"""Compatibility launch and legacy analytics; no Tk dependency."""
from pathlib import Path
import subprocess
from analytics import load_today_stats as _load_today_stats

def main():
    executable=Path(__file__).resolve().parent/'dist/win-unpacked/TimeTrace.exe'
    if not executable.is_file():raise SystemExit('Сборка TimeTrace.exe не найдена. Соберите приложение по README.')
    subprocess.Popen([str(executable)],cwd=executable.parent)

class TimeTraceGUI:
    def run(self):main()
