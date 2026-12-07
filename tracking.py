"""Sampled activity intervals. Time comes from monotonic clocks, not CSV gaps."""
from __future__ import annotations
import csv
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import threading
import time
from timetrace import ActiveWindow, get_active_window

FIELDS=['Start','End','Process Name','Window Title','Duration Seconds','Kind']

@dataclass(frozen=True)
class Sample:
    process: str=''
    title: str=''
    kind: str='active'

def windows_input_state():
    user32=ctypes.WinDLL('user32',use_last_error=True)
    kernel32=ctypes.WinDLL('kernel32',use_last_error=True)
    class LastInput(ctypes.Structure):_fields_=[('cbSize',wintypes.UINT),('dwTime',wintypes.DWORD)]
    user32.GetLastInputInfo.argtypes=[ctypes.POINTER(LastInput)];user32.GetLastInputInfo.restype=wintypes.BOOL
    user32.GetThreadDesktop.argtypes=[wintypes.DWORD];user32.GetThreadDesktop.restype=wintypes.HANDLE
    user32.GetUserObjectInformationW.argtypes=[wintypes.HANDLE,ctypes.c_int,wintypes.LPVOID,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)];user32.GetUserObjectInformationW.restype=wintypes.BOOL
    kernel32.GetCurrentThreadId.restype=wintypes.DWORD;kernel32.GetTickCount.restype=wintypes.DWORD
    info=LastInput(ctypes.sizeof(LastInput),0)
    if not user32.GetLastInputInfo(ctypes.byref(info)):raise ctypes.WinError(ctypes.get_last_error())
    receives_input=wintypes.BOOL();needed=wintypes.DWORD()
    desktop=user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
    if not desktop or not user32.GetUserObjectInformationW(desktop,6,ctypes.byref(receives_input),ctypes.sizeof(receives_input),ctypes.byref(needed)):
        raise ctypes.WinError(ctypes.get_last_error())
    return ((kernel32.GetTickCount()-info.dwTime)&0xffffffff)/1000,not bool(receives_input.value)

def capture(idle_threshold):
    # Explicit isolated test fixture; never sample the user's desktop in GUI tests.
    fixture=os.environ.get('TIMETRACE_TEST_SAMPLE')
    if fixture:
        value=json.loads(fixture)
        return Sample(value.get('process','Editor.exe'),value.get('title','Demo project'),value.get('kind','active'))
    if platform.system()=='Windows':
        idle,locked=windows_input_state()
        if locked:return Sample(kind='locked')
        if idle>=idle_threshold:return Sample(kind='idle')
    window=get_active_window()
    if window.process_name in ['Unknown','Error','Unsupported OS']:return Sample(kind='unavailable')
    return Sample(window.process_name,window.window_title)

def ensure_interval_file(path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and path.stat().st_size:
        with path.open(encoding='utf-8-sig',newline='') as stream:
            if next(csv.reader(stream),[])!=FIELDS:raise ValueError('Нужен CSV TimeTrace нового формата. Старый журнал сохраните как источник истории.')
        return
    with path.open('w',encoding='utf-8-sig',newline='') as stream:csv.writer(stream).writerow(FIELDS)

class IntervalEngine:
    def __init__(self,write,check_interval=10,force_interval=60,store_titles=True):
        self.write=write;self.check_interval=check_interval;self.force_interval=force_interval;self.store_titles=store_titles
        self.previous=None;self.last_tick=None;self.last_wall=None;self.pending=None;self.status='paused';self.error=''
    def flush(self):
        if self.pending and self.pending['seconds']>0:
            self.write(dict(self.pending))
        self.pending=None
    def step(self,sample,tick,wall):
        elapsed=None if self.last_tick is None else tick-self.last_tick
        if elapsed is not None and (elapsed<0 or elapsed>max(30,self.check_interval*3)):
            self.flush();self.previous=None
        if self.previous and self.previous.kind=='active' and sample.kind=='active' and elapsed is not None and elapsed>0:
            if self.pending is None:self.pending=dict(start=self.last_wall,seconds=0.0,process=self.previous.process,title=self.previous.title if self.store_titles else '',kind='active')
            self.pending['seconds']+=elapsed
        if self.previous and (sample!=self.previous or sample.kind!='active'):self.flush()
        if self.pending and self.pending['seconds']>=self.force_interval:self.flush()
        self.previous=sample;self.last_tick=tick;self.last_wall=wall;self.status=sample.kind;self.error=''
    def stop(self):
        # Do not invent time after the last confirmed sample or across a pause.
        self.flush();self.previous=None;self.last_tick=None;self.last_wall=None;self.status='paused'

class IntervalTracer:
    def __init__(self,log_file,check_interval=10,force_log_interval=60,idle_threshold=120,store_titles=True,provider=None,clock=time.monotonic,wall_clock=None):
        self.log_file=Path(log_file);self.check_interval=check_interval;self.force_log_interval=force_log_interval;self.idle_threshold=idle_threshold
        self.provider=provider or (lambda:capture(self.idle_threshold));self.clock=clock;self.wall_clock=wall_clock or (lambda:datetime.now(timezone.utc))
        self.lock=threading.RLock();self.event=threading.Event();self.thread=None;self.running=False;self.engine=IntervalEngine(self.write,check_interval,force_log_interval,store_titles)
    def write(self,row):
        end=row['start']+timedelta(seconds=row['seconds'])
        with self.log_file.open('a',encoding='utf-8',newline='') as stream:
            csv.writer(stream).writerow([row['start'].isoformat(),end.isoformat(),row['process'],row['title'],f"{row['seconds']:.3f}",row['kind']])
    @property
    def is_running(self):return self.running
    def start(self):
        if self.thread and self.thread.is_alive():
            if self.running:return
            raise RuntimeError('Предыдущий поток ещё завершается.')
        ensure_interval_file(self.log_file);self.event.clear();self.running=True
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def sample_once(self):
        try:
            sample=self.provider()
            with self.lock:self.engine.step(sample,self.clock(),self.wall_clock())
        except Exception as error:
            with self.lock:
                try:self.engine.flush()
                except OSError:pass
                self.engine.previous=None;self.engine.last_tick=None;self.engine.status='error';self.engine.error=f'{type(error).__name__}: {error}'[:1000]
    def run(self):
        try:
            while not self.event.is_set():
                self.sample_once();self.event.wait(self.check_interval)
        finally:
            with self.lock:
                try:self.engine.stop()
                except Exception as error:self.engine.status='error';self.engine.error=f'Не удалось записать последний интервал: {error}'
                self.running=False
    def stop(self):self.event.set()
    def join(self,timeout=3):
        if self.thread and self.thread.is_alive():self.thread.join(timeout)
        if self.thread and self.thread.is_alive():raise RuntimeError('Сборщик активности ещё завершается; повторите позже.')
    def snapshot(self):
        with self.lock:
            pending=dict(self.engine.pending) if self.engine.pending else None
            current=self.engine.previous
            return dict(running=self.running,status=self.engine.status if self.running or self.engine.error else 'paused',error=self.engine.error,pending=pending,current=dict(process=current.process,title=current.title if self.engine.store_titles else '') if self.running and current and current.kind=='active' else None)
