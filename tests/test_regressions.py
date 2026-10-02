import csv
from datetime import datetime
from gui import _load_today_stats
from timetrace import ensure_log_file_exists

def test_last_log_row_does_not_invent_time(tmp_path):
    path=tmp_path/"activity.csv"
    path.write_text("Timestamp,Process Name,Window Title\n"+datetime.now().strftime("%Y-%m-%d %H:%M:%S")+",editor,project\n",encoding="utf-8")
    assert _load_today_stats(path)=={"editor":0}

def test_logging_creates_parent_and_repairs_empty_file(tmp_path):
    path=tmp_path/"nested"/"activity.csv"
    ensure_log_file_exists(path)
    assert path.read_text(encoding="utf-8-sig").startswith("Timestamp")
    path.write_text("")
    ensure_log_file_exists(path)
    assert path.stat().st_size>0
