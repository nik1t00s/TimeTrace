export interface Preferences {
  theme: "light" | "dark";
  check_interval: number;
  force_log_interval: number;
  idle_threshold: number;
  store_titles: boolean;
  auto_start: boolean;
  log_file: string;
}
export interface Application {
  name: string;
  seconds: number;
  share: number;
}
export interface LogRow {
  start: string;
  process: string;
  title: string;
  seconds: number;
  kind: string;
}
export interface Snapshot {
  revision: number;
  date: string;
  period: "day" | "week";
  total_seconds: number;
  applications: Application[];
  hours: number[];
  days: { date: string; seconds: number }[];
  logs: LogRow[];
  warnings: string[];
  status: string;
  running: boolean;
  current: { process: string; title: string } | null;
  error: string;
  warning: string;
  legacy_available: boolean;
}
export interface Bootstrap {
  preferences: Preferences;
  snapshot: Snapshot;
  health: { platform: string; bundled: boolean; idle_detection: boolean };
}
declare global {
  interface Window {
    timetrace: {
      bootstrap(): Promise<Bootstrap>;
      preferences(patch: Partial<Preferences>): Promise<Bootstrap>;
      toggle(enabled: boolean): Promise<Snapshot>;
      query(params: {
        date?: string;
        period?: "day" | "week";
      }): Promise<Snapshot>;
      snapshot(): Promise<Snapshot>;
      pickLog(): Promise<string | null>;
      revealLog(): Promise<boolean>;
      openFolder(): Promise<boolean>;
      export(): Promise<string | null>;
      quit(): Promise<boolean>;
      onState(fn: (state: Snapshot) => void): () => void;
      onError(fn: (value: string) => void): () => void;
    };
  }
}
