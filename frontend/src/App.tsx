import { useEffect, useState } from "react";
import {
  Activity,
  ArrowDownToLine,
  BarChart3,
  CalendarDays,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock3,
  FolderOpen,
  History,
  LockKeyhole,
  Moon,
  Pause,
  Play,
  Power,
  Search,
  Settings2,
  ShieldCheck,
  Sun,
  X,
} from "lucide-react";
import type { Bootstrap, Preferences, Snapshot } from "./types";
const api = window.timetrace;
const colors = [
  "#588de5",
  "#9273d2",
  "#5aa89a",
  "#dcaa5c",
  "#cf7d99",
  "#71889f",
  "#a79676",
];
const labels: Record<string, string> = {
  active: "Учёт включён",
  idle: "Простой",
  locked: "Сеанс недоступен",
  suspended: "Сон / ожидание пробуждения",
  paused: "На паузе",
  unavailable: "Нет активного приложения",
  error: "Ошибка учёта",
};
function duration(value: number) {
  const total = Math.floor(value);
  if (total < 60) return `${total} с`;
  if (total < 3600) return `${Math.floor(total / 60)} мин`;
  return `${Math.floor(total / 3600)} ч ${String(Math.floor(total / 60) % 60).padStart(2, "0")} мин`;
}
function today() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}
function dateLabel(value: string) {
  return new Date(value + "T12:00:00").toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
  });
}
function appName(value: string) {
  return value.replace(/\.exe$/i, "");
}
export default function App() {
  const [boot, setBoot] = useState<Bootstrap | null>(null),
    [state, setState] = useState<Snapshot | null>(null),
    [draft, setDraft] = useState<Preferences | null>(null),
    [page, setPage] = useState<"overview" | "history" | "settings">("overview"),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [pending, setPending] = useState(false),
    [search, setSearch] = useState(""),
    [filter, setFilter] = useState("");
  const update = (next: Snapshot) =>
    setState((previous) =>
      !previous || next.revision >= previous.revision ? next : previous,
    );
  useEffect(() => {
    const stop = api.onState(update),
      fail = api.onError(setError);
    api
      .bootstrap()
      .then((value) => {
        setBoot(value);
        setDraft(value.preferences);
        update(value.snapshot);
        document.documentElement.dataset.theme = value.preferences.theme;
      })
      .catch((e) => setError(String(e)));
    return () => {
      stop();
      fail();
    };
  }, []);
  async function act<T>(
    operation: () => Promise<T>,
    apply?: (value: T) => void,
  ) {
    setPending(true);
    setError("");
    setNotice("");
    try {
      const result = await operation();
      apply?.(result);
      return result;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPending(false);
    }
  }
  async function configure(patch: Partial<Preferences>) {
    await act(
      () => api.preferences(patch),
      (value) => {
        setBoot(value);
        setDraft((current) =>
          current ? { ...current, ...patch } : value.preferences,
        );
        update(value.snapshot);
        document.documentElement.dataset.theme = value.preferences.theme;
        setNotice("Настройки сохранены");
      },
    );
  }
  function change<K extends keyof Preferences>(key: K, value: Preferences[K]) {
    setDraft((current) => (current ? { ...current, [key]: value } : current));
  }
  function query(value: { date?: string; period?: "day" | "week" }) {
    act(() => api.query(value), update);
  }
  function shift(delta: number) {
    if (!state) return;
    const next = new Date(state.date + "T12:00:00");
    next.setDate(next.getDate() + delta);
    query({
      date: `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}-${String(next.getDate()).padStart(2, "0")}`,
    });
  }
  const apps =
    state?.applications.filter((app) =>
      app.name.toLowerCase().includes(search.toLowerCase()),
    ) ?? [];
  const rows =
    state?.logs.filter(
      (row) =>
        (!filter || row.process === filter) &&
        `${row.process} ${row.title}`
          .toLowerCase()
          .includes(search.toLowerCase()),
    ) ?? [];
  const displayed = state?.applications.slice(0, 6) ?? [],
    others = Math.max(
      0,
      (state?.total_seconds ?? 0) -
        displayed.reduce((sum, row) => sum + row.seconds, 0),
    );
  let angle = 0;
  const slices = [
    ...displayed.map((row, i) => ({ seconds: row.seconds, color: colors[i] })),
    { seconds: others, color: "#b6bdc8" },
  ]
    .filter((row) => row.seconds > 0)
    .map((row) => {
      const start = angle;
      angle += (row.seconds / (state?.total_seconds || 1)) * 360;
      return `${row.color} ${start}deg ${angle}deg`;
    })
    .join(",");
  const maximum = Math.max(
    1,
    ...(state?.period === "week"
      ? state.days.map((day) => day.seconds)
      : (state?.hours ?? [])),
  );
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-icon">
            <Clock3 size={24} />
          </span>
          <div>
            <strong>TimeTrace</strong>
            <small>Ваш день в фокусе</small>
          </div>
        </div>
        <nav aria-label="Навигация">
          {[
            { key: "overview", title: "Обзор", icon: BarChart3 },
            { key: "history", title: "История", icon: History },
            { key: "settings", title: "Настройки", icon: Settings2 },
          ].map((item) => (
            <button
              key={item.key}
              className={page === item.key ? "nav-item active" : "nav-item"}
              onClick={() => {
                setPage(item.key as typeof page);
                setSearch("");
                setFilter("");
              }}
            >
              <item.icon size={18} />
              {item.title}
            </button>
          ))}
        </nav>
        <div className="privacy-note">
          <ShieldCheck size={20} />
          <strong>Только на вашем компьютере</strong>
          <p>
            История активности хранится локально. Без аккаунта и отправки
            данных.
          </p>
        </div>
        <button
          className="theme-button"
          disabled={pending || !boot}
          onClick={() =>
            configure({
              theme: boot?.preferences.theme === "dark" ? "light" : "dark",
            })
          }
        >
          {boot?.preferences.theme === "dark" ? (
            <Sun size={16} />
          ) : (
            <Moon size={16} />
          )}{" "}
          {boot?.preferences.theme === "dark" ? "Светлая тема" : "Тёмная тема"}
        </button>
        <button className="exit-button" onClick={() => api.quit()}>
          <Power size={13} />
          Выйти из TimeTrace
        </button>
      </aside>
      <main className="workspace">
        <header className="topbar">
          <span>
            TimeTrace <ChevronRight size={14} />{" "}
            {page === "overview"
              ? "Обзор"
              : page === "history"
                ? "История"
                : "Настройки"}
          </span>
          <span className={`tracking-status ${state?.running ? "on" : ""}`}>
            <i />
            {labels[state?.status ?? "paused"] ?? state?.status}
          </span>
        </header>
        {(error ||
          state?.error ||
          state?.warning ||
          !!state?.warnings.length) && (
          <div className="banner error" role="alert">
            {error ||
              state?.error ||
              state?.warning ||
              state?.warnings.join(" · ")}
            <button aria-label="Закрыть сообщение" onClick={() => setError("")}>
              <X size={16} />
            </button>
          </div>
        )}
        {notice && (
          <div className="banner" role="status">
            <Check size={15} />
            {notice}
          </div>
        )}
        {!boot || !state || !draft ? (
          <div className="loading">Подготавливаем статистику…</div>
        ) : (
          <div className="content-scroll">
            <div className="page-heading">
              <div>
                <span className="eyebrow">
                  {page === "settings"
                    ? "ВАШ ЛИЧНЫЙ РИТМ"
                    : "ВРЕМЯ, КОТОРОЕ ВЫ ВИДИТЕ"}
                </span>
                <h1>
                  {page === "settings"
                    ? "Учёт под вашим контролем"
                    : page === "history"
                      ? "Детали вашего дня"
                      : "Куда уходит время"}
                </h1>
                <p>
                  {page === "settings"
                    ? "Настройте точность, приватность и фоновую работу."
                    : page === "history"
                      ? "Подтверждённые интервалы работы в приложениях."
                      : "Спокойный взгляд на вашу активность за день."}
                </p>
              </div>
              {page !== "settings" && (
                <button
                  className={
                    state.running
                      ? "secondary tracking-button"
                      : "primary tracking-button"
                  }
                  disabled={pending}
                  onClick={() => act(() => api.toggle(!state.running), update)}
                >
                  {state.running ? <Pause size={17} /> : <Play size={17} />}{" "}
                  {state.running ? "Пауза" : "Начать учёт"}
                </button>
              )}
            </div>
            {page === "settings" ? (
              <>
                <div className="settings-grid">
                  <section className="card settings-card">
                    <h2>
                      <Activity size={19} />
                      Точность и интервалы
                    </h2>
                    <label>
                      Проверять активное окно каждые
                      <input
                        type="number"
                        min={5}
                        max={300}
                        value={draft.check_interval}
                        onChange={(e) =>
                          change("check_interval", Number(e.target.value))
                        }
                      />
                      <span className="unit">секунд · от 5 до 300</span>
                    </label>
                    <label>
                      Записывать накопленный интервал каждые
                      <input
                        type="number"
                        min={30}
                        max={3600}
                        value={draft.force_log_interval}
                        onChange={(e) =>
                          change("force_log_interval", Number(e.target.value))
                        }
                      />
                      <span className="unit">секунд · от 30 до 3600</span>
                    </label>
                    <p className="hint">
                      При смене окна и паузе накопленное время сохраняется
                      сразу. После сна большой промежуток не засчитывается.
                    </p>
                    <label>
                      Считать простоем отсутствие ввода более
                      <input
                        type="number"
                        min={30}
                        max={3600}
                        value={draft.idle_threshold}
                        onChange={(e) =>
                          change("idle_threshold", Number(e.target.value))
                        }
                      />
                      <span className="unit">секунд · от 30 до 3600</span>
                    </label>
                    {!boot.health.idle_detection && (
                      <p className="hint warning-text">
                        Определение простоя и недоступного сеанса реализовано
                        для Windows.
                      </p>
                    )}
                  </section>
                  <section className="card settings-card">
                    <h2>
                      <LockKeyhole size={19} />
                      Приватность и запуск
                    </h2>
                    <label className="toggle-row">
                      <span>
                        Сохранять заголовки окон
                        <input
                          type="checkbox"
                          checked={draft.store_titles}
                          onChange={(e) =>
                            change("store_titles", e.target.checked)
                          }
                        />
                      </span>
                      <small>
                        Заголовки могут содержать названия документов и вкладок.
                        Отключение действует на новые записи; старые
                        сохраняются.
                      </small>
                    </label>
                    <label className="toggle-row">
                      <span>
                        Начинать учёт при запуске
                        <input
                          type="checkbox"
                          checked={draft.auto_start}
                          onChange={(e) =>
                            change("auto_start", e.target.checked)
                          }
                        />
                      </span>
                      <small>
                        Относится к запуску приложения. Автозапуск Windows
                        отдельно не настраивается.
                      </small>
                    </label>
                    <div className="background-note">
                      <Clock3 size={23} />
                      <strong>Продолжает работу в трее</strong>
                      <p>
                        Закрытие окна освобождает экран интерфейса. Поставить
                        учёт на паузу и полностью выйти можно через значок
                        TimeTrace.
                      </p>
                    </div>
                  </section>
                  <section className="card settings-card full">
                    <h2>
                      <FolderOpen size={19} />
                      Хранение истории
                    </h2>
                    <label>
                      CSV новых интервалов
                      <input
                        value={draft.log_file}
                        onChange={(e) => change("log_file", e.target.value)}
                      />
                    </label>
                    <div className="file-actions">
                      <button
                        className="secondary"
                        disabled={pending}
                        onClick={() =>
                          act(
                            () => api.pickLog(),
                            (value) => {
                              if (value) change("log_file", value);
                            },
                          )
                        }
                      >
                        Выбрать файл
                      </button>
                      <button
                        disabled={pending}
                        onClick={() => act(() => api.revealLog())}
                      >
                        Показать журнал
                      </button>
                      <button
                        disabled={pending}
                        onClick={() => act(() => api.openFolder())}
                      >
                        Открыть папку
                      </button>
                    </div>
                    <p className="hint">
                      {state.legacy_available
                        ? "Прежний productivity_log.csv подключён для чтения. Он не изменяется."
                        : "Настройки и новый журнал находятся в локальном профиле приложения."}{" "}
                      Пустой файл создаётся при применении нового пути.
                      Существующий CSV с другим форматом не перезаписывается.
                    </p>
                  </section>
                </div>
                <div className="settings-actions">
                  <button
                    className="primary"
                    disabled={pending}
                    onClick={() => configure(draft)}
                  >
                    <Check size={16} />
                    Сохранить настройки
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="period-toolbar">
                  <div className="date-control">
                    <button
                      aria-label="Предыдущий день"
                      disabled={pending}
                      onClick={() => shift(-1)}
                    >
                      <ChevronLeft size={16} />
                    </button>
                    <label>
                      <CalendarDays size={15} />
                      <input
                        type="date"
                        aria-label="Дата"
                        max={today()}
                        min="2000-01-01"
                        value={state.date}
                        onChange={(e) =>
                          e.target.value && query({ date: e.target.value })
                        }
                      />
                    </label>
                    <button
                      aria-label="Следующий день"
                      disabled={pending || state.date >= today()}
                      onClick={() => shift(1)}
                    >
                      <ChevronRight size={16} />
                    </button>
                  </div>
                  <div className="segmented">
                    <button
                      className={state.period === "day" ? "active" : ""}
                      disabled={pending}
                      onClick={() => query({ period: "day" })}
                    >
                      День
                    </button>
                    <button
                      className={state.period === "week" ? "active" : ""}
                      disabled={pending}
                      onClick={() => query({ period: "week" })}
                    >
                      7 дней
                    </button>
                  </div>
                  <button
                    className="export-button"
                    disabled={pending || !state.applications.length}
                    onClick={() =>
                      act(
                        () => api.export(),
                        (value) => {
                          if (value) setNotice(`Экспорт сохранён: ${value}`);
                        },
                      )
                    }
                  >
                    <ArrowDownToLine size={16} />
                    Экспорт CSV
                  </button>
                </div>
                {page === "overview" ? (
                  <>
                    <div className="summary-grid">
                      <section className="card total-card">
                        <span className="card-label">
                          УЧТЕНО{" "}
                          {state.period === "day" ? "ЗА ДЕНЬ" : "ЗА 7 ДНЕЙ"}
                        </span>
                        <div className="total-value">
                          {duration(state.total_seconds)}
                        </div>
                        <div className="date-caption">
                          {state.period === "day"
                            ? dateLabel(state.date)
                            : `${dateLabel(state.days[0].date)} — ${dateLabel(state.date)}`}
                        </div>
                        <div className="current-activity">
                          <span
                            className={
                              state.running
                                ? "activity-icon active"
                                : "activity-icon"
                            }
                          >
                            <Activity size={17} />
                          </span>
                          <div>
                            <strong>
                              {state.current
                                ? appName(state.current.process)
                                : labels[state.status]}
                            </strong>
                            <small>
                              {state.current?.title ||
                                (state.running
                                  ? "Неактивное время не учитывается"
                                  : "Начните учёт, когда будете готовы")}
                            </small>
                          </div>
                        </div>
                      </section>
                      <section className="card distribution-card">
                        <div className="card-header">
                          <h2>Распределение времени</h2>
                          <span>
                            {
                              state.applications.filter(
                                (row) => row.seconds > 0,
                              ).length
                            }{" "}
                            приложений
                          </span>
                        </div>
                        <div className="distribution-body">
                          <div
                            className="donut"
                            style={{
                              background: slices
                                ? `conic-gradient(${slices})`
                                : "var(--line)",
                            }}
                          >
                            <div>
                              <strong>
                                {state.total_seconds
                                  ? Math.round(
                                      state.applications[0]?.share ?? 0,
                                    ) + "%"
                                  : "—"}
                              </strong>
                              <small>
                                {state.total_seconds
                                  ? appName(state.applications[0].name)
                                  : "нет данных"}
                              </small>
                            </div>
                          </div>
                          <div className="legend">
                            {displayed
                              .filter((row) => row.seconds > 0)
                              .map((row, i) => (
                                <button
                                  key={row.name}
                                  onClick={() => {
                                    setPage("history");
                                    setFilter(row.name);
                                    setSearch("");
                                  }}
                                >
                                  <i style={{ background: colors[i] }} />
                                  <span>{appName(row.name)}</span>
                                  <strong>{row.share}%</strong>
                                </button>
                              ))}
                            {others > 0 && (
                              <div className="others">
                                <i />
                                Остальные<span>{duration(others)}</span>
                              </div>
                            )}
                            {!state.total_seconds && (
                              <p>
                                Добавим картину дня,
                                <br />
                                когда появятся интервалы.
                              </p>
                            )}
                          </div>
                        </div>
                      </section>
                    </div>
                    <section className="card rhythm-card">
                      <div className="card-header">
                        <h2>
                          {state.period === "day"
                            ? "Ритм дня"
                            : "Активность за неделю"}
                        </h2>
                        <span>
                          {state.period === "day"
                            ? "Активное время по часам"
                            : "Активное время по дням"}
                        </span>
                      </div>
                      <div
                        className={`chart ${state.period === "week" ? "weekly" : ""}`}
                        role="img"
                        aria-label="Диаграмма активности"
                      >
                        {(state.period === "week"
                          ? state.days.map((day) => day.seconds)
                          : state.hours
                        ).map((seconds, index) => (
                          <div
                            className="chart-column"
                            key={index}
                            title={`${state.period === "week" ? state.days[index].date : index + ":00"} · ${duration(seconds)}`}
                          >
                            <div className="bar-track">
                              <div
                                style={{
                                  height:
                                    seconds > 0
                                      ? `${Math.max(2, (seconds / maximum) * 100)}%`
                                      : "2px",
                                }}
                                className={seconds > 0 ? "bar" : "bar inactive"}
                              />
                            </div>
                            <span>
                              {state.period === "week"
                                ? new Date(
                                    state.days[index].date + "T12:00:00",
                                  ).toLocaleDateString("ru-RU", {
                                    weekday: "short",
                                  })
                                : index % 3 === 0
                                  ? String(index).padStart(2, "0")
                                  : ""}
                            </span>
                          </div>
                        ))}
                      </div>
                    </section>
                    <section className="card applications-card">
                      <div className="card-header">
                        <h2>Приложения</h2>
                        <div className="search">
                          <Search size={14} />
                          <input
                            aria-label="Поиск приложений"
                            placeholder="Найти приложение"
                            value={search}
                            onChange={(e) => setSearch(e.target.value)}
                          />
                        </div>
                      </div>
                      {apps.length ? (
                        <div className="apps-table">
                          <div className="table-heading">
                            <span>ПРИЛОЖЕНИЕ</span>
                            <span>ВРЕМЯ</span>
                            <span>ДОЛЯ</span>
                          </div>
                          {apps.map((row, i) => (
                            <button
                              className="app-row"
                              key={row.name}
                              onClick={() => {
                                setPage("history");
                                setFilter(row.name);
                                setSearch("");
                              }}
                            >
                              <span className="app-label">
                                <span
                                  className="app-initial"
                                  style={{
                                    color: colors[i % colors.length],
                                    background:
                                      colors[i % colors.length] + "15",
                                  }}
                                >
                                  {appName(row.name)[0]?.toUpperCase()}
                                </span>
                                <strong>{appName(row.name)}</strong>
                              </span>
                              <span>{duration(row.seconds)}</span>
                              <span className="share-cell">
                                <span className="share-track">
                                  <i
                                    style={{
                                      width: `${row.share}%`,
                                      background: colors[i % colors.length],
                                    }}
                                  />
                                </span>
                                {row.share}%<ChevronRight size={13} />
                              </span>
                            </button>
                          ))}
                        </div>
                      ) : (
                        <div className="empty">
                          <Clock3 size={26} />
                          <strong>
                            {search
                              ? "Приложения не найдены"
                              : "Ваш день ещё впереди"}
                          </strong>
                          <p>
                            {search
                              ? "Попробуйте другое название."
                              : "Запустите учёт — статистика появится после нескольких проверок активного окна."}
                          </p>
                        </div>
                      )}
                    </section>
                    <p className="method-note">
                      Время считается по проверкам активного окна. Простой,
                      недоступный сеанс и большие промежутки после сна не
                      засчитываются. Старый журнал даёт приблизительную оценку.
                    </p>
                  </>
                ) : (
                  <section className="card history-card">
                    <div className="card-header">
                      <h2>Последние интервалы</h2>
                      <span>До 200 записей за выбранный период</span>
                    </div>
                    <div className="history-controls">
                      <div className="search">
                        <Search size={15} />
                        <input
                          aria-label="Поиск истории"
                          placeholder="Приложение или заголовок окна"
                          value={search}
                          onChange={(e) => setSearch(e.target.value)}
                        />
                      </div>
                      <select
                        aria-label="Приложение в истории"
                        value={filter}
                        onChange={(e) => setFilter(e.target.value)}
                      >
                        <option value="">Все приложения</option>
                        {state.applications.map((row) => (
                          <option key={row.name} value={row.name}>
                            {appName(row.name)}
                          </option>
                        ))}
                      </select>
                    </div>
                    {rows.length ? (
                      <div className="history-list">
                        {rows.map((row, index) => (
                          <article className="history-row" key={index}>
                            <div className="history-time">
                              <strong>
                                {new Date(row.start).toLocaleTimeString(
                                  "ru-RU",
                                  {
                                    hour: "2-digit",
                                    minute: "2-digit",
                                    second: "2-digit",
                                  },
                                )}
                              </strong>
                              <small>{dateLabel(row.start.slice(0, 10))}</small>
                            </div>
                            <div className="history-main">
                              <strong>{appName(row.process)}</strong>
                              <p>{row.title || "Заголовок не записан"}</p>
                              <small>
                                {row.kind === "legacy"
                                  ? "Прежний журнал · оценка"
                                  : "Подтверждённый интервал"}
                              </small>
                            </div>
                            <span className="history-duration">
                              {duration(row.seconds)}
                            </span>
                          </article>
                        ))}
                      </div>
                    ) : (
                      <div className="empty">
                        <History size={27} />
                        <strong>Пока нет интервалов</strong>
                        <p>
                          Выберите другой период или начните учёт активности.
                        </p>
                      </div>
                    )}
                  </section>
                )}
              </>
            )}
          </div>
        )}
        <footer className="footer">
          <span>
            <ShieldCheck size={12} />
            Данные остаются локально
          </span>
          <span>Закрытие окна → работа в трее</span>
        </footer>
      </main>
    </div>
  );
}
