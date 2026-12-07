"""Local JSON service. Tracking stays alive independently of the renderer."""
from __future__ import annotations
import argparse, copy, csv, json, os, platform, sys, tempfile, threading
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tracking import IntervalTracer, ensure_interval_file
from analytics import analyze, add_record, present

DEFAULTS=dict(theme='light',check_interval=10,force_log_interval=60,idle_threshold=120,store_titles=True,auto_start=False)

def validate(patch):
    if not isinstance(patch,dict) or set(patch)-set(DEFAULTS)-{'log_file'}:raise ValueError('Неизвестная настройка.')
    if 'theme' in patch and patch['theme'] not in ['light','dark']:raise ValueError('Неизвестная тема.')
    for key,low,high in [('check_interval',5,300),('force_log_interval',30,3600),('idle_threshold',30,3600)]:
        if key in patch and (type(patch[key]) is not int or not low<=patch[key]<=high):raise ValueError(f'{key}: значение от {low} до {high} секунд.')
    for key in ['store_titles','auto_start']:
        if key in patch and type(patch[key]) is not bool:raise ValueError('Нужен переключатель.')
    if 'log_file' in patch and (not isinstance(patch['log_file'],str) or not Path(patch['log_file']).is_absolute() or Path(patch['log_file']).suffix.lower()!='.csv'):raise ValueError('Нужен полный путь CSV-файла.')
    return patch

def atomic_json(path,value):
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8');os.replace(temporary,path)

def safe_csv(value):
    value=str(value)
    return "'"+value if value.lstrip().startswith(('=','+','-','@','\t','\r')) else value

class Service:
    def __init__(self,profile,legacy,send,tracer_factory=IntervalTracer):
        self.profile=Path(profile).resolve();self.profile.mkdir(parents=True,exist_ok=True);self.legacy=Path(legacy).resolve() if legacy else None;self.send=send;self.tracer_factory=tracer_factory
        self.preferences={**DEFAULTS,'log_file':str(self.profile/'activity.csv')};self.settings_file=self.profile/'preferences.json';self.warning=''
        if self.settings_file.exists():
            try:self.preferences.update(validate(json.loads(self.settings_file.read_text(encoding='utf-8'))))
            except (ValueError,OSError):self.warning='Не удалось прочитать настройки. Используются значения по умолчанию.'
        self.lock=threading.RLock();self.revision=0;self.selected=date.today().isoformat();self.period='day';self.follow_today=True;self.cache=None;self.cache_key=None;self.stop_event=threading.Event();self.system_flags=set();self.resume_tracking=False
        self.tracer=self.make_tracer(self.preferences)
        if self.preferences['auto_start']:
            try:self.tracer.start()
            except Exception as error:self.warning=f'Не удалось начать учёт: {error}'
        self.timer=threading.Thread(target=self.publish,daemon=True);self.timer.start()
    def make_tracer(self,settings):return self.tracer_factory(settings['log_file'],check_interval=settings['check_interval'],force_log_interval=settings['force_log_interval'],idle_threshold=settings['idle_threshold'],store_titles=settings['store_titles'])
    def publish(self):
        while not self.stop_event.wait(2):
            try:self.emit()
            except Exception as error:self.send({'event':'error','payload':str(error)})
    def snapshot(self):
        with self.lock:
            if self.follow_today:self.selected=date.today().isoformat()
            live=self.tracer.snapshot();paths=[(Path(self.preferences['log_file']),False)]
            if self.legacy and self.legacy.exists():paths.insert(0,(self.legacy,True))
            signatures=[]
            for path,legacy in paths:
                try:stat=path.stat();signatures.append((str(path),stat.st_mtime_ns,stat.st_size))
                except OSError:signatures.append((str(path),0,0))
            key=(self.selected,self.period,tuple(signatures))
            if key!=self.cache_key:self.cache=analyze(paths,self.selected,self.period);self.cache_key=key
            if self.system_flags:
                live['status']='suspended' if 'suspend' in self.system_flags else 'locked';live['running']=self.resume_tracking;live['current']=None
            result=copy.deepcopy(self.cache)
            if live['pending']:add_record(result,live['pending'])
            return {**present(result),'revision':self.revision,'status':live['status'],'running':live['running'],'current':live['current'],'error':live['error'],'warning':self.warning,'legacy_available':bool(self.legacy and self.legacy.exists())}
    def emit(self):
        with self.lock:self.revision+=1;value=self.snapshot()
        self.send({'event':'snapshot','payload':value})
    def bootstrap(self):return dict(preferences=dict(self.preferences),snapshot=self.snapshot(),health=dict(platform=platform.system(),bundled=bool(getattr(sys,'frozen',False)),idle_detection=platform.system()=='Windows'))
    def configure(self,patch):
        with self.lock:
            candidate={**self.preferences,**validate(patch)}
            if candidate['force_log_interval']<candidate['check_interval']:raise ValueError('Интервал записи должен быть не меньше интервала проверки.')
            if self.legacy and Path(candidate['log_file']).resolve()==self.legacy:raise ValueError('Старый CSV используется только для чтения; выберите другой файл для новых интервалов.')
            changed=any(candidate[key]!=self.preferences[key] for key in ['check_interval','force_log_interval','idle_threshold','store_titles','log_file'])
            if not changed:
                atomic_json(self.settings_file,candidate);self.preferences=candidate;return self.bootstrap()
            # Validate destination before stopping the current tracer. This never overwrites data.
            ensure_interval_file(candidate['log_file'])
            old=self.tracer;was_running=old.is_running;old.stop();old.join()
            replacement=self.make_tracer(candidate)
            try:
                if was_running:replacement.start()
                atomic_json(self.settings_file,candidate)
            except BaseException:
                replacement.stop();replacement.join()
                if was_running:old.start()
                raise
            self.tracer=replacement;self.preferences=candidate;self.cache_key=None
        self.emit();return self.bootstrap()
    def query(self,params):
        selected=params.get('date',self.selected);period=params.get('period',self.period)
        if not isinstance(selected,str):raise ValueError('Некорректная дата.')
        try:parsed=date.fromisoformat(selected)
        except ValueError:raise ValueError('Некорректная дата.')
        if parsed>date.today() or parsed.year<2000:raise ValueError('Выберите прошедший или текущий день.')
        if period not in ['day','week']:raise ValueError('Неизвестный период.')
        with self.lock:self.selected=selected;self.period=period;self.follow_today=selected==date.today().isoformat()
        self.emit();return self.snapshot()
    def toggle(self,enabled):
        if type(enabled) is not bool:raise ValueError('Нужен переключатель.')
        with self.lock:
            if self.system_flags:self.resume_tracking=enabled
            elif enabled:self.tracer.start()
            else:self.tracer.stop();self.tracer.join()
        self.emit();return self.snapshot()
    def system_event(self,event):
        if event not in ['suspend','resume','lock','unlock']:raise ValueError('Неизвестное системное событие.')
        with self.lock:
            if event in ['suspend','lock']:
                if not self.system_flags:self.resume_tracking=self.tracer.is_running
                self.system_flags.add(event);self.tracer.stop();self.tracer.join()
            else:
                self.system_flags.discard('suspend' if event=='resume' else 'lock')
                if not self.system_flags and self.resume_tracking:self.tracer.start();self.resume_tracking=False
        self.emit();return self.snapshot()
    def export(self,params):
        path=params.get('path')
        if not isinstance(path,str) or not Path(path).is_absolute() or Path(path).suffix.lower()!='.csv':raise ValueError('Нужен полный путь CSV-файла.')
        target=Path(path);target.parent.mkdir(parents=True,exist_ok=True);snapshot=self.snapshot()
        for index in range(10000):
            final=target if not index else target.with_name(f'{target.stem} ({index+1}){target.suffix}')
            try:descriptor=os.open(final,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            except FileExistsError:continue
            break
        else:raise ValueError('Не удалось подобрать свободное имя.')
        os.close(descriptor)
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',prefix='.timetrace-',suffix='.csv',dir=target.parent,delete=False) as stream:
                temporary=Path(stream.name);writer=csv.writer(stream);writer.writerow(['Application','Seconds','Share %'])
                for row in snapshot['applications']:writer.writerow([safe_csv(row['name']),row['seconds'],row['share']])
            os.replace(temporary,final)
        except BaseException:
            final.unlink(missing_ok=True)
            if 'temporary' in locals():temporary.unlink(missing_ok=True)
            raise
        return str(final)
    def shutdown(self):
        self.stop_event.set();self.tracer.stop();self.tracer.join();self.timer.join(3);return True
    def handle(self,method,params):
        if method=='bootstrap':return self.bootstrap()
        if method=='snapshot':return self.snapshot()
        if method=='configure':return self.configure(params)
        if method=='query':return self.query(params)
        if method=='toggle':return self.toggle(params.get('enabled'))
        if method=='system':return self.system_event(params.get('event'))
        if method=='export':return self.export(params)
        if method=='shutdown':return self.shutdown()
        raise ValueError('Неизвестная команда.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--profile-dir');parser.add_argument('--verify-native',action='store_true');parser.add_argument('--legacy-dir');args=parser.parse_args()
    if args.verify_native:
        import win32gui,win32con,psutil
        from timetrace import get_active_window_windows
        from tracking import windows_input_state
        title='TimeTrace verification window'
        handle=win32gui.CreateWindowEx(0,'STATIC',title,win32con.WS_OVERLAPPED,0,0,100,50,0,0,0,None)
        original=win32gui.GetForegroundWindow
        try:
            win32gui.GetForegroundWindow=lambda:handle
            window=get_active_window_windows();idle,locked=windows_input_state()
            assert window.window_title==title and window.process_name==psutil.Process(os.getpid()).name()
            assert idle>=0 and isinstance(locked,bool)
            print(json.dumps({'native_window':True,'input_state_api':True,'bundled':bool(getattr(sys,'frozen',False))}))
        finally:win32gui.GetForegroundWindow=original;win32gui.DestroyWindow(handle)
        return
    if not args.profile_dir:parser.error('Нужна папка профиля.')
    sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');lock=threading.Lock()
    def send(value):
        with lock:
            try:print(json.dumps(value,ensure_ascii=False,allow_nan=False),flush=True)
            except (OSError,BrokenPipeError):pass
    service=Service(args.profile_dir,args.legacy_dir,send)
    try:
        for line in sys.stdin:
            request=None
            try:
                request=json.loads(line);result=service.handle(request['method'],request.get('params') or {});send({'id':request['id'],'result':result})
                if request['method']=='shutdown':break
            except Exception as error:send({'id':request.get('id') if isinstance(request,dict) else None,'error':str(error)})
    finally:service.shutdown()
if __name__=='__main__':main()
