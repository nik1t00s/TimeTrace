import csv
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
import threading
import time
import pytest
from tracking import IntervalEngine, IntervalTracer, Sample, ensure_interval_file
from analytics import analyze,present,load_today_stats
from backend.worker import Service,validate

@pytest.fixture
def engine():
    rows=[];return IntervalEngine(rows.append),rows

def step(engine,sample,tick):engine.step(sample,tick,datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(seconds=tick))

def test_full_window_intervals_with_sparse_writes(engine):
    core,rows=engine;core.force_interval=300
    for tick in range(0,610,10):step(core,Sample('Editor','project'),tick)
    core.stop();assert sum(row['seconds'] for row in rows)==600

def test_window_switch_attributes_previous_sample(engine):
    core,rows=engine
    for sample,tick in [(Sample('A'),0),(Sample('A'),10),(Sample('B'),20),(Sample('B'),30)]:step(core,sample,tick)
    core.stop();assert [(row['process'],row['seconds']) for row in rows]==[('A',20),('B',10)]

@pytest.mark.parametrize('kind',['idle','locked','unavailable'])
def test_inactive_boundaries_not_counted(engine,kind):
    core,rows=engine
    for sample,tick in [(Sample('A'),0),(Sample('A'),10),(Sample(kind=kind),20),(Sample(kind=kind),30),(Sample('B'),40),(Sample('B'),50)]:step(core,sample,tick)
    core.stop();assert sum(row['seconds'] for row in rows)==20

def test_sleep_gap_not_attributed(engine):
    core,rows=engine
    for tick in [0,10,10000,10010]:step(core,Sample('A'),tick)
    core.stop();assert sum(row['seconds'] for row in rows)==20

def test_pause_and_resume_no_gap(engine):
    core,rows=engine;step(core,Sample('A'),0);step(core,Sample('A'),10);core.stop();step(core,Sample('A'),1000);step(core,Sample('A'),1010);core.stop()
    assert sum(row['seconds'] for row in rows)==20

def test_clock_regression_does_not_create_negative_time(engine):
    core,rows=engine
    for tick in [10,20,0,10]:step(core,Sample('A'),tick)
    core.stop();assert sum(row['seconds'] for row in rows)==20

def test_titles_can_be_disabled(engine):
    core,rows=engine;core.store_titles=False;step(core,Sample('A','Private document'),0);step(core,Sample('A','Private document'),10);core.stop()
    assert rows[0]['title']==''

def test_unknown_csv_not_overwritten(tmp_path):
    file=tmp_path/'old.csv';file.write_text('Timestamp,Process Name,Window Title\n')
    with pytest.raises(ValueError):ensure_interval_file(file)
    assert file.read_text()=='Timestamp,Process Name,Window Title\n'

def test_stop_interrupts_long_wait_and_restart_is_single_thread(tmp_path):
    tracer=IntervalTracer(tmp_path/'activity.csv',check_interval=300,provider=lambda:Sample('Demo'))
    tracer.start();first=tracer.thread;tracer.start();assert tracer.thread is first
    before=time.monotonic();tracer.stop();tracer.join();assert time.monotonic()-before<1
    tracer.start();assert tracer.thread is not first;tracer.stop();tracer.join()

def test_capture_error_is_visible_not_counted(tmp_path):
    def fail():raise ValueError('Test probe error')
    tracer=IntervalTracer(tmp_path/'activity.csv',provider=fail)
    tracer.running=True;tracer.sample_once();assert tracer.snapshot()['status']=='error';assert 'Test probe' in tracer.snapshot()['error'];assert tracer.engine.pending is None

def test_new_records_cross_midnight_split_consistently(tmp_path):
    from tracking import FIELDS
    local=datetime(2026,1,1,23,59,30).astimezone();file=tmp_path/'activity.csv'
    with file.open('w',newline='',encoding='utf-8') as stream:
        writer=csv.writer(stream);writer.writerow(FIELDS);writer.writerow([local.isoformat(),(local+timedelta(seconds=90)).isoformat(),'Editor','project',90,'active'])
    first=present(analyze([(file,False)],'2026-01-01'));second=present(analyze([(file,False)],'2026-01-02'))
    assert first['total_seconds']==30 and second['total_seconds']==60
    assert sum(first['hours'])==first['total_seconds'] and sum(second['hours'])==second['total_seconds']

def test_legacy_midnight_and_last_row_no_invented_time(tmp_path):
    file=tmp_path/'legacy.csv';original='Timestamp,Process Name,Window Title\n2026-01-01 23:59:30,Editor,project\n2026-01-02 00:00:30,Browser,page\n';file.write_text(original)
    assert present(analyze([(file,True)],'2026-01-01'))['total_seconds']==30
    result=present(analyze([(file,True)],'2026-01-02'));assert result['total_seconds']==30;assert any(row['name']=='Browser' and row['seconds']==0 for row in result['applications'])
    assert file.read_text()==original

def test_bad_legacy_row_breaks_interval(tmp_path):
    file=tmp_path/'legacy.csv';file.write_text('Timestamp,Process Name,Window Title\n2026-01-01 10:00:00,A,a\nbad,B,b\n2026-01-01 10:01:00,C,c\n')
    assert present(analyze([(file,True)],'2026-01-01'))['total_seconds']==0

@pytest.mark.parametrize('duration',['nan','inf','-5','90000'])
def test_bad_durations_ignored(tmp_path,duration):
    file=tmp_path/'activity.csv';file.write_text('Start,End,Process Name,Window Title,Duration Seconds,Kind\n2026-01-01T10:00:00,2026-01-01T10:01:00,A,a,'+duration+',active\n')
    assert present(analyze([(file,False)],'2026-01-01'))['total_seconds']==0

@pytest.mark.parametrize('patch',[{'check_interval':0},{'check_interval':True},{'idle_threshold':29},{'force_log_interval':3601},{'store_titles':1},{'theme':'auto'},{'log_file':'relative.csv'},{'unknown':1}])
def test_settings_validation(patch):
    with pytest.raises(ValueError):validate(patch)

@pytest.fixture
def service(tmp_path):
    item=Service(tmp_path/'profile',None,lambda event:None)
    yield item
    item.shutdown()

def test_launch_does_not_capture_or_create_log(service):
    assert not service.tracer.is_running;assert not Path(service.preferences['log_file']).exists()

def test_rejected_settings_leave_tracker_unchanged(service,tmp_path):
    old=service.tracer;path=tmp_path/'old.csv';path.write_text('Timestamp,Process Name,Window Title\n')
    with pytest.raises(ValueError):service.configure({'log_file':str(path)})
    assert service.tracer is old and not old.is_running

def test_settings_restart_running_tracker_and_preserve_pause(service,monkeypatch):
    monkeypatch.setattr('tracking.capture',lambda threshold:Sample('Demo'))
    service.toggle(True);old=service.tracer;service.configure({'check_interval':5});assert old.thread and not old.thread.is_alive();assert service.tracer.is_running
    service.toggle(False);service.configure({'force_log_interval':120});assert not service.tracer.is_running

def test_settings_persist_without_auto_tracking(service):
    service.configure({'theme':'dark','store_titles':False});new=Service(service.profile,None,lambda e:None)
    try:assert new.preferences['theme']=='dark';assert not new.preferences['store_titles'];assert not new.tracer.is_running
    finally:new.shutdown()

def test_live_intervals_not_double_counted_after_flush(service):
    ensure_interval_file(service.preferences['log_file']);core=service.tracer.engine
    wall=datetime.now().astimezone().replace(hour=10,minute=0,second=0,microsecond=0)
    core.step(Sample('Demo'),0,wall);core.step(Sample('Demo'),10,wall+timedelta(seconds=10));assert service.snapshot()['total_seconds']==10
    core.flush();assert service.snapshot()['total_seconds']==10

def test_export_protects_existing_file_and_formula(service,tmp_path):
    ensure_interval_file(service.preferences['log_file']);core=service.tracer.engine;wall=datetime.now().astimezone().replace(hour=10,minute=0,second=0)
    core.step(Sample('=formula'),0,wall);core.step(Sample('=formula'),10,wall+timedelta(seconds=10));core.flush()
    target=tmp_path/'export.csv';target.write_text('keep')
    exported=Path(service.export({'path':str(target)}));assert exported!=target;assert target.read_text()=='keep';assert "'=formula" in exported.read_text(encoding='utf-8-sig')

def test_history_query_keeps_sampling_date_independent(service):
    result=service.query({'date':'2026-01-01','period':'week'});assert len(result['days'])==7;assert result['date']=='2026-01-01'
    with pytest.raises(ValueError):service.query({'date':'2099-01-01'})

def test_real_windows_adapter_on_owned_hidden_window(monkeypatch):
    import win32gui,win32con,psutil,os
    from timetrace import get_active_window_windows
    handle=win32gui.CreateWindowEx(0,'STATIC','TimeTrace verification window',win32con.WS_OVERLAPPED,0,0,100,50,0,0,0,None)
    try:
        monkeypatch.setattr(win32gui,'GetForegroundWindow',lambda:handle)
        value=get_active_window_windows();assert value.window_title=='TimeTrace verification window';assert value.process_name==psutil.Process(os.getpid()).name()
    finally:win32gui.DestroyWindow(handle)

def test_system_events_resume_only_when_armed(service,monkeypatch):
    monkeypatch.setattr('tracking.capture',lambda threshold:Sample('Demo'))
    service.toggle(True);service.system_event('lock');service.system_event('suspend')
    assert not service.tracer.is_running and service.snapshot()['running']
    service.system_event('resume');assert not service.tracer.is_running
    service.toggle(False);service.system_event('unlock');assert not service.tracer.is_running
    service.toggle(True);service.system_event('suspend');service.system_event('resume');assert service.tracer.is_running

def test_newest_logs_selected_across_sources(tmp_path):
    from tracking import FIELDS
    paths=[]
    for index,hour in enumerate([15,10]):
        file=tmp_path/f'{index}.csv';paths.append((file,False))
        with file.open('w',newline='',encoding='utf-8') as stream:
            writer=csv.writer(stream);writer.writerow(FIELDS)
            for minute in range(300):
                stamp=datetime(2026,1,1,hour)+timedelta(seconds=minute)
                writer.writerow([stamp.isoformat(),stamp.isoformat(),f'App{index}','Demo',1,'active'])
    result=present(analyze(paths,'2026-01-01'))
    assert len(result['logs'])==200 and all(row['process']=='App0' for row in result['logs'])
