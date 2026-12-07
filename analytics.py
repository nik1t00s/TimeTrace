"""Read legacy samples without modification and aggregate confirmed intervals."""
from __future__ import annotations
import heapq
import csv
from datetime import date, datetime, timedelta, time
import math
from pathlib import Path

def parse_time(value):
    parsed=datetime.fromisoformat(value)
    return parsed.astimezone()

def records(path,legacy=False):
    if not path or not Path(path).exists():return
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream);previous=None
        expected={'Timestamp','Process Name','Window Title'} if legacy else {'Start','End','Process Name','Window Title','Duration Seconds','Kind'}
        if not expected.issubset(set(reader.fieldnames or [])):raise ValueError('Неизвестный формат CSV.')
        for row in reader:
            try:
                if legacy:
                    current=dict(start=parse_time(row['Timestamp']),process=row['Process Name'] or 'Unknown',title=row['Window Title'] or '',seconds=0.0,kind='legacy')
                    if previous:
                        delta=(current['start']-previous['start']).total_seconds()
                        previous['seconds']=delta if 0<delta<=120 else 0
                        yield previous
                    previous=current
                else:
                    seconds=float(row['Duration Seconds']);start=parse_time(row['Start'])
                    if not math.isfinite(seconds) or seconds<0 or seconds>86400:continue
                    if row['Kind']!='active':continue
                    yield dict(start=start,seconds=seconds,process=row['Process Name'] or 'Unknown',title=row['Window Title'] or '',kind='active')
            except (ValueError,TypeError,KeyError):
                # A corrupt sample breaks a legacy interval; do not connect across it.
                if legacy and previous:yield previous;previous=None
                continue
        if legacy and previous:yield previous

def new_result(selected,period):
    selected=date.fromisoformat(selected)
    first=selected-timedelta(days=6) if period=='week' else selected
    return dict(date=selected.isoformat(),period=period,total_seconds=0.0,applications={},hours=[0.0]*24,days={ (first+timedelta(days=n)).isoformat():0.0 for n in range(7 if period=='week' else 1)},logs=[],sequence=0,warnings=[])

def add_record(result,row):
    start=row['start'].astimezone();end=start+timedelta(seconds=row['seconds'])
    # Split at hour boundaries so midnight and chart totals remain consistent.
    cursor=start
    while cursor<end:
        boundary=cursor.replace(minute=0,second=0,microsecond=0)+timedelta(hours=1)
        stop=min(end,boundary);seconds=(stop-cursor).total_seconds();day=cursor.date().isoformat()
        if day in result['days']:
            result['total_seconds']+=seconds;result['days'][day]+=seconds;result['hours'][cursor.hour]+=seconds
            result['applications'][row['process']]=result['applications'].get(row['process'],0)+seconds
        cursor=stop
    if start.date().isoformat() in result['days'] or any(start.date()<=date.fromisoformat(d)<=end.date() for d in result['days']):
        result['sequence']+=1
        entry=dict(start=start.isoformat(),process=row['process'],title=row['title'],seconds=round(row['seconds'],3),kind=row['kind'])
        heapq.heappush(result['logs'],(start.timestamp(),result['sequence'],entry))
        if len(result['logs'])>200:heapq.heappop(result['logs'])
        result['applications'].setdefault(row['process'],0)

def analyze(paths,selected,period='day'):
    result=new_result(selected,period)
    for path,legacy in paths:
        try:
            for row in records(path,legacy):add_record(result,row)
        except (OSError,ValueError,csv.Error) as error:result['warnings'].append(f'Не удалось прочитать {Path(path).name}: {error}')
    return result

def present(result):
    total=result['total_seconds']
    return dict(date=result['date'],period=result['period'],total_seconds=round(total,1),applications=[dict(name=name,seconds=round(seconds,1),share=round(seconds/total*100,1) if total else 0) for name,seconds in sorted(result['applications'].items(),key=lambda item:(-item[1],item[0]))],hours=[round(s,1) for s in result['hours']],days=[dict(date=key,seconds=round(value,1)) for key,value in result['days'].items()],logs=[item[2] for item in sorted(result['logs'],reverse=True)],warnings=result['warnings'])

def load_today_stats(path):
    return {row['name']:int(row['seconds']) for row in present(analyze([(path,True)],date.today().isoformat()))['applications']}
