const { test, expect, _electron: electron } = require("@playwright/test");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os"),
  { execFileSync } = require("node:child_process");
const root = path.resolve(__dirname, "../..");
let app, page, profile;
function localDay() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}
function seed() {
  const day = localDay();
  const rows = [
    ["08:00:00", "08:30:00", "Editor.exe", "Demo project", 1800],
    ["08:30:00", "08:50:00", "Browser.exe", "Documentation", 1200],
    ["09:00:00", "09:20:00", "Editor.exe", "Demo project", 1200],
    ["10:00:00", "10:10:00", "Terminal.exe", "Build output", 600],
    ["10:10:00", "10:15:00", "Notes.exe", "Ideas", 300],
  ];
  fs.writeFileSync(
    path.join(profile, "activity.csv"),
    "Start,End,Process Name,Window Title,Duration Seconds,Kind\n" +
      rows
        .map(([start, end, process, title, seconds]) =>
          [
            `${day}T${start}`,
            `${day}T${end}`,
            process,
            title,
            seconds,
            "active",
          ].join(","),
        )
        .join("\n") +
      "\n",
  );
}
async function launch() {
  app = await electron.launch({
    executablePath: process.env.TIMETRACE_EXECUTABLE || require("electron"),
    args: [
      ...(process.env.TIMETRACE_EXECUTABLE ? [] : [root]),
      `--profile-dir=${profile}`,
    ],
    env: {
      ...process.env,
      TIMETRACE_TEST_SAMPLE: JSON.stringify({
        process: "Editor.exe",
        title: "Demo verification window",
        kind: "active",
      }),
    },
    timeout: 30000,
  });
  page = await app.firstWindow();
  await page.getByRole("heading", { name: "Куда уходит время" }).waitFor();
}
test.beforeEach(async () => {
  profile = fs.mkdtempSync(path.join(os.tmpdir(), "timetrace-e2e-"));
  seed();
  await launch();
});
test.afterEach(async () => {
  if (app) {
    await app.evaluate(({ app }) => app.quit()).catch(() => {});
    await app.close().catch(() => {});
  }
  fs.rmSync(profile, {
    recursive: true,
    force: true,
    maxRetries: 10,
    retryDelay: 100,
  });
});
test("actual CSV statistics, history search and week", async () => {
  const data = await page.evaluate(() => window.timetrace.bootstrap());
  expect(data.snapshot.total_seconds).toBe(5100);
  expect(data.snapshot.applications[0].name).toBe("Editor.exe");
  expect(data.health.bundled).toBe(!!process.env.TIMETRACE_EXECUTABLE);
  await expect(page.locator(".total-value")).toContainText("1 ч 25 мин");
  await expect(page.locator(".app-row")).toHaveCount(4);
  await page.getByLabel("Поиск приложений").fill("Browser");
  await expect(page.locator(".app-row")).toHaveCount(1);
  await page.locator(".app-row").click();
  await expect(page.locator(".history-row")).toHaveCount(1);
  await expect(page.locator(".history-main")).toContainText("Documentation");
  await page.getByRole("button", { name: "7 дней", exact: true }).click();
  expect(
    (await page.evaluate(() => window.timetrace.snapshot())).days,
  ).toHaveLength(7);
  await page.getByLabel("Дата", { exact: true }).fill("2026-01-01");
  await expect(page.locator(".empty")).toContainText("Пока нет интервалов");
});
test("start pause flushes confirmed time and preserves historical samples", async () => {
  await page.evaluate(() =>
    window.timetrace.preferences({ check_interval: 5, store_titles: false }),
  );
  await page.getByRole("button", { name: "Начать учёт", exact: true }).click();
  await expect(page.locator(".tracking-status")).toContainText("Учёт включён");
  await expect
    .poll(
      async () =>
        (await page.evaluate(() => window.timetrace.snapshot())).total_seconds,
      { timeout: 15000 },
    )
    .toBeGreaterThan(5100);
  await page.getByRole("button", { name: "Пауза", exact: true }).click();
  await expect(page.locator(".tracking-status")).toContainText("На паузе");
  const source = fs.readFileSync(path.join(profile, "activity.csv"), "utf8");
  expect(source).toContain("Documentation");
  expect(source).not.toContain("Demo verification window");
  expect(source.split("\n").filter(Boolean).length).toBeGreaterThan(6);
  const before = (await page.evaluate(() => window.timetrace.snapshot()))
    .total_seconds;
  await page.waitForTimeout(2100);
  expect(
    (await page.evaluate(() => window.timetrace.snapshot())).total_seconds,
  ).toBe(before);
});
test("settings persist and reject invalid destination without overwriting", async () => {
  await page.getByRole("button", { name: "Настройки", exact: true }).click();
  await page.getByLabel("Проверять активное окно каждые").fill("0");
  await page.getByRole("button", { name: "Сохранить настройки" }).click();
  await expect(page.getByRole("alert")).toContainText("от 5");
  await page.getByLabel("Проверять активное окно каждые").fill("5");
  await page.getByLabel("Сохранять заголовки окон").uncheck();
  await page.getByRole("button", { name: "Сохранить настройки" }).click();
  await expect(page.getByRole("status")).toContainText("сохранены");
  const old = path.join(profile, "legacy.csv");
  fs.writeFileSync(old, "Timestamp,Process Name,Window Title\nkeep");
  await page.getByLabel("CSV новых интервалов").fill(old);
  await page.getByRole("button", { name: "Сохранить настройки" }).click();
  await expect(page.getByRole("alert")).toContainText("Старый журнал");
  expect(fs.readFileSync(old, "utf8")).toContain("keep");
  await page.getByRole("button", { name: "Тёмная тема" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await app.close();
  await launch();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  const data = await page.evaluate(() => window.timetrace.bootstrap());
  expect(data.preferences.check_interval).toBe(5);
  expect(data.preferences.store_titles).toBe(false);
  expect(data.snapshot.running).toBe(false);
});
test("safe CSV export, duplicate names and save-dialog cancellation", async () => {
  const output = path.join(profile, "export.csv");
  fs.writeFileSync(output, "keep original");
  await app.evaluate(({ dialog }, output) => {
    dialog.showSaveDialog = async () => ({ canceled: false, filePath: output });
  }, output);
  await page.getByRole("button", { name: "Экспорт CSV" }).click();
  await expect(page.getByRole("status")).toContainText("Экспорт сохранён");
  expect(fs.readFileSync(output, "utf8")).toBe("keep original");
  expect(
    fs.readFileSync(path.join(profile, "export (2).csv"), "utf8"),
  ).toContain("Editor.exe");
  await app.evaluate(({ dialog }) => {
    dialog.showSaveDialog = async () => ({ canceled: true });
  });
  await page.getByRole("button", { name: "Экспорт CSV" }).click();
  expect(
    fs.readdirSync(profile).filter((name) => name.startsWith("export")),
  ).toHaveLength(2);
});
test("renderer destroyed in tray, tracking continues, restored window and full exit", async () => {
  await page.evaluate(() =>
    window.timetrace.preferences({ check_interval: 5 }),
  );
  await page.getByRole("button", { name: "Начать учёт", exact: true }).click();
  await expect(page.locator(".tracking-status")).toContainText("Учёт включён");
  const backend = await app.evaluate(
    () =>
      process
        ._getActiveHandles()
        .find((handle) =>
          handle.spawnargs?.some((arg) =>
            /worker\.py|timetrace-backend\.exe/.test(arg),
          ),
        )?.pid,
  );
  expect(backend).toBeGreaterThan(0);
  await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].close(),
  );
  await expect
    .poll(() =>
      app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length),
    )
    .toBe(0);
  expect(
    await app.evaluate(({ app }) =>
      app.getAppMetrics().some((metric) => metric.type === "Tab"),
    ),
  ).toBe(false);
  await page.waitForTimeout(6100).catch(() => {});
  // Wait in the test runner; the window no longer exists.
  await new Promise((resolve) => setTimeout(resolve, 6100));
  const next = app.waitForEvent("window");
  await app.evaluate(({ app }) =>
    app.emit("second-instance", {}, [], process.cwd()),
  );
  page = await next;
  await page.getByRole("heading", { name: "Куда уходит время" }).waitFor();
  await expect(page.locator(".tracking-status")).toContainText("Учёт включён");
  expect(
    (await page.evaluate(() => window.timetrace.snapshot())).total_seconds,
  ).toBeGreaterThan(5100);
  const exited = app.waitForEvent("close");
  await page
    .getByRole("button", { name: "Выйти из TimeTrace", exact: true })
    .click();
  await exited;
  app = null;
  await expect
    .poll(() => {
      try {
        process.kill(backend, 0);
        return true;
      } catch {
        return false;
      }
    })
    .toBe(false);
});
test("both themes, three sizes, zoom, keyboard and settings layout", async () => {
  fs.mkdirSync(path.join(root, "docs/screenshots"), { recursive: true });
  for (const [width, height] of [
    [1200, 850],
    [1024, 720],
    [820, 620],
  ]) {
    await app.evaluate(
      ({ BrowserWindow }, size) =>
        BrowserWindow.getAllWindows()[0].setSize(...size),
      [width, height],
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    expect(
      await page.evaluate(() => {
        const boxes = [...document.querySelectorAll(".summary-grid>.card")].map(
          (node) => node.getBoundingClientRect(),
        );
        return (
          Math.max(
            0,
            Math.min(boxes[0].right, boxes[1].right) -
              Math.max(boxes[0].left, boxes[1].left),
          ) *
          Math.max(
            0,
            Math.min(boxes[0].bottom, boxes[1].bottom) -
              Math.max(boxes[0].top, boxes[1].top),
          )
        );
      }),
    ).toBe(0);
  }
  await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].setSize(1200, 850),
  );
  await page.waitForTimeout(300);
  await expect
    .poll(() => page.evaluate(() => innerWidth))
    .toBeGreaterThan(1100);
  expect(
    await page
      .locator(".bar.inactive")
      .evaluateAll((nodes) =>
        nodes.every((node) => node.getBoundingClientRect().height <= 3),
      ),
  ).toBe(true);
  await page.screenshot({
    path: path.join(root, "docs/screenshots/overview-light.png"),
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Тёмная тема" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(root, "docs/screenshots/overview-dark.png"),
    animations: "disabled",
  });
  await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].webContents.setZoomFactor(1.5),
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.keyboard.press("Tab");
  expect(
    await page.evaluate(
      () => getComputedStyle(document.activeElement).outlineStyle,
    ),
  ).toBe("solid");
  await page.getByRole("button", { name: "Настройки", exact: true }).click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].webContents.setZoomFactor(1),
  );
  await page.screenshot({
    path: path.join(root, "docs/screenshots/settings-dark.png"),
    animations: "disabled",
    style: ".settings-card.full input{color:transparent}",
  });
});
test("sandbox and actual restart without autostart or lost history", async () => {
  expect(await page.evaluate(() => typeof window.require)).toBe("undefined");
  const original = fs.readFileSync(path.join(profile, "activity.csv"), "utf8");
  await app.close();
  await launch();
  expect(
    (await page.evaluate(() => window.timetrace.snapshot())).total_seconds,
  ).toBe(5100);
  expect(fs.readFileSync(path.join(profile, "activity.csv"), "utf8")).toBe(
    original,
  );
});
test("background memory and CPU sampled only from this test process tree", async () => {
  await page.evaluate(async () => {
    await window.timetrace.preferences({ check_interval: 5 });
    await window.timetrace.toggle(true);
  });
  const mainPid = app.process().pid;
  await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].close(),
  );
  await expect
    .poll(() =>
      app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length),
    )
    .toBe(0);
  const python = path.join(root, ".build-env/Scripts/python.exe");
  const collect =
    "import psutil,json,sys; p=psutil.Process(int(sys.argv[1])); processes=[p]+p.children(recursive=True); print(json.dumps({'uss_bytes':sum(x.memory_full_info().uss for x in processes),'rss_bytes':sum(x.memory_info().rss for x in processes),'cpu_seconds':sum(x.cpu_times().user+x.cpu_times().system for x in processes),'processes':len(processes)}))";
  const first = JSON.parse(
    execFileSync(python, ["-c", collect, String(mainPid)], {
      encoding: "utf8",
    }),
  );
  await new Promise((resolve) => setTimeout(resolve, 10000));
  const last = JSON.parse(
    execFileSync(python, ["-c", collect, String(mainPid)], {
      encoding: "utf8",
    }),
  );
  const result = {
    uss_mib: Math.round(last.uss_bytes / 1048576),
    rss_mib: Math.round(last.rss_bytes / 1048576),
    cpu_seconds_over_10s: Number(
      (last.cpu_seconds - first.cpu_seconds).toFixed(3),
    ),
    processes: last.processes,
    renderer_count: await app.evaluate(
      ({ app }) =>
        app.getAppMetrics().filter((row) => row.type === "Tab").length,
    ),
  };
  fs.writeFileSync(
    path.join(root, "docs/background-metrics.json"),
    JSON.stringify(result, null, 2) + "\n",
  );
  expect(result.renderer_count).toBe(0);
  expect(result.cpu_seconds_over_10s).toBeLessThan(2);
});

test("system suspend and lock events do not override an explicit pause", async () => {
  await page.getByRole("button", { name: "Начать учёт", exact: true }).click();
  await app.evaluate(({ powerMonitor }) => powerMonitor.emit("lock-screen"));
  await expect(page.locator(".tracking-status")).toContainText(
    "Сеанс недоступен",
  );
  await app.evaluate(({ powerMonitor }) => powerMonitor.emit("suspend"));
  await expect(page.locator(".tracking-status")).toContainText("Сон");
  await app.evaluate(({ powerMonitor }) => powerMonitor.emit("resume"));
  await expect(page.locator(".tracking-status")).toContainText(
    "Сеанс недоступен",
  );
  await page.getByRole("button", { name: "Пауза", exact: true }).click();
  await app.evaluate(({ powerMonitor }) => powerMonitor.emit("unlock-screen"));
  await expect(page.locator(".tracking-status")).toContainText("На паузе");
});

test("native Windows adapter uses only its own hidden verification window", async () => {
  const packaged = !!process.env.TIMETRACE_EXECUTABLE;
  const executable = packaged
    ? path.join(
        root,
        "dist/win-unpacked/resources/backend/timetrace-backend.exe",
      )
    : path.join(root, ".build-env/Scripts/python.exe");
  const args = [
    ...(packaged ? [] : [path.join(root, "backend/worker.py")]),
    "--verify-native",
  ];
  const result = JSON.parse(
    execFileSync(executable, args, { encoding: "utf8", windowsHide: true }),
  );
  expect(result.native_window).toBe(true);
  expect(result.input_state_api).toBe(true);
  expect(result.bundled).toBe(packaged);
});

test("explicit autostart preference resumes tracking after app restart", async () => {
  await page.getByRole("button", { name: "Настройки", exact: true }).click();
  await page.getByLabel("Начинать учёт при запуске").check();
  await page.getByRole("button", { name: "Сохранить настройки" }).click();
  await expect(page.getByRole("status")).toContainText("сохранены");
  await app.close();
  await launch();
  await expect(page.locator(".tracking-status")).toContainText("Учёт включён");
  const data = await page.evaluate(() => window.timetrace.bootstrap());
  expect(data.preferences.auto_start).toBe(true);
  expect(data.snapshot.running).toBe(true);
});
