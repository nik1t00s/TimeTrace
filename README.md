# TimeTrace

Локальный трекер продуктивности "Где мое время?".

Скрипт работает в фоне, отслеживает активное окно и пишет журнал в файл
`productivity_log.csv` рядом со скриптом.

## Установка

Windows:

```powershell
pip install pywin32 psutil
```

macOS:

```bash
pip install pyobjc-framework-Cocoa
```

## Запуск

Обычный запуск с консолью:

```powershell
python timetrace.py
```

Фоновый запуск на Windows без видимой консоли:

```powershell
pythonw timetrace.py
```

Также можно создать ярлык на `timetrace.py` или `.bat`/`.ps1`-обертку и поместить
его в папку автозагрузки Windows:

```powershell
shell:startup
```

## Настройки

В начале `timetrace.py` можно поменять:

- `CHECK_INTERVAL_SECONDS` — как часто проверять активное окно.
- `FORCE_LOG_EVERY_SECONDS` — как часто писать повторную запись, даже если окно не менялось.
- `LOG_FILE` — имя или путь CSV-журнала.

## Остановка

Если скрипт запущен в консоли, нажмите `Ctrl+C`.

Если скрипт запущен через `pythonw.exe`, остановите процесс `pythonw.exe` через
Диспетчер задач.
