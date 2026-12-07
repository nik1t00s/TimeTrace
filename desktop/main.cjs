const {
  app,
  BrowserWindow,
  ipcMain,
  Tray,
  Menu,
  dialog,
  shell,
  powerMonitor,
} = require("electron");
const fs = require("node:fs"),
  path = require("node:path");
const { pathToFileURL } = require("node:url");
const { BackendBridge } = require("./backend-bridge.cjs");
app.commandLine.appendSwitch("lang", "ru-RU");
const isolated = process.argv.find((arg) => arg.startsWith("--profile-dir="));
if (isolated) app.setPath("userData", path.resolve(isolated.slice(14)));
const root = path.resolve(__dirname, ".."),
  renderer = path.join(root, "renderer/index.html");
let window = null,
  tray = null,
  bridge = null,
  current = null,
  preferences = null,
  quitting = false,
  stopping = false,
  error = "";
const labels = {
  active: "Учёт включён",
  paused: "На паузе",
  idle: "Компьютер простаивает",
  locked: "Сеанс недоступен",
  suspended: "Сон / ожидание пробуждения",
  unavailable: "Нет активного приложения",
  error: "Ошибка учёта",
};
function updateTray() {
  if (!tray) return;
  tray.setImage(
    path.join(
      root,
      `assets/tray-${current?.running && !error ? "active" : "paused"}.ico`,
    ),
  );
  tray.setToolTip(
    `TimeTrace — ${error ? "Обработчик недоступен" : labels[current?.status] || "Подготовка"}`,
  );
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: "Показать TimeTrace", click: showWindow },
      {
        label: current?.running ? "Поставить на паузу" : "Начать учёт",
        enabled: !!bridge && !bridge.closed,
        click: () =>
          bridge
            .request("toggle", { enabled: !current?.running })
            .catch(showError),
      },
      { type: "separator" },
      { label: "Выйти из TimeTrace", click: quit },
    ]),
  );
}
function push(snapshot) {
  current = snapshot;
  error = "";
  updateTray();
  if (window && !window.isDestroyed())
    window.webContents.send("state:changed", snapshot);
}
function showError(value) {
  error = value.message || String(value);
  updateTray();
  if (window && !window.isDestroyed())
    window.webContents.send("backend:error", error);
}
function showWindow() {
  if (quitting) return;
  if (window && !window.isDestroyed()) {
    window.show();
    window.focus();
    return;
  }
  window = new BrowserWindow({
    width: 1200,
    height: 850,
    minWidth: 820,
    minHeight: 620,
    title: "TimeTrace",
    backgroundColor: "#f7f8fa",
    icon: path.join(root, "assets/icon.ico"),
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  window.setMenuBarVisibility(false);
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event) => event.preventDefault());
  window.on("close", (event) => {
    if (!quitting) {
      event.preventDefault();
      window.destroy();
    }
  });
  window.on("closed", () => {
    window = null;
  });
  window.loadFile(renderer).catch(showError);
}
function register(channel, handler) {
  ipcMain.handle(channel, (event, ...args) => {
    if (
      !window ||
      event.sender !== window.webContents ||
      event.senderFrame?.url !== pathToFileURL(renderer).href
    )
      throw new Error("Недопустимый источник команды.");
    return handler(...args);
  });
}
async function quit() {
  if (stopping) return;
  stopping = true;
  if (bridge && !(await bridge.dispose())) {
    stopping = false;
    showWindow();
    dialog.showErrorBox(
      "TimeTrace",
      "Не удалось завершить учёт. Повторите выход.",
    );
    return;
  }
  quitting = true;
  tray?.destroy();
  window?.destroy();
  app.quit();
}
function setup() {
  register("app:bootstrap", () => bridge.request("bootstrap"));
  register("preferences:save", async (patch) => {
    const result = await bridge.request("configure", patch);
    preferences = result.preferences;
    current = result.snapshot;
    updateTray();
    return result;
  });
  register("tracking:toggle", (enabled) =>
    bridge.request("toggle", { enabled }),
  );
  register("history:query", (params) => bridge.request("query", params));
  register("state:snapshot", () => bridge.request("snapshot"));
  register("log:pick", async () => {
    const picked = await dialog.showSaveDialog(window, {
      defaultPath: preferences.log_file,
      filters: [{ name: "CSV TimeTrace", extensions: ["csv"] }],
    });
    return picked.canceled ? null : picked.filePath;
  });
  register("log:reveal", async () => {
    const { preferences } = await bridge.request("bootstrap");
    if (!fs.existsSync(preferences.log_file))
      throw new Error("Журнал появится после запуска учёта.");
    shell.showItemInFolder(preferences.log_file);
    return true;
  });
  register("log:folder", async () => {
    const { preferences } = await bridge.request("bootstrap");
    const folder = path.dirname(preferences.log_file);
    if (!fs.existsSync(folder)) throw new Error("Папка пока не создана.");
    const error = await shell.openPath(folder);
    if (error) throw new Error(error);
    return true;
  });
  register("history:export", async () => {
    const state = await bridge.request("snapshot");
    const selected = await dialog.showSaveDialog(window, {
      defaultPath: path.join(
        app.getPath("downloads"),
        `TimeTrace-${state.date}-${state.period}.csv`,
      ),
      filters: [{ name: "CSV", extensions: ["csv"] }],
    });
    if (selected.canceled) return null;
    return bridge.request("export", { path: selected.filePath });
  });
  register("app:quit", async () => {
    setImmediate(quit);
    return true;
  });
}
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", showWindow);
  app
    .whenReady()
    .then(async () => {
      const legacy = isolated
        ? null
        : app.isPackaged
          ? path.resolve(
              path.dirname(app.getPath("exe")),
              "../..",
              "productivity_log.csv",
            )
          : path.join(root, "productivity_log.csv");
      bridge = new BackendBridge({
        packaged: app.isPackaged,
        root,
        resources: process.resourcesPath,
        profile: app.getPath("userData"),
        legacy: legacy && fs.existsSync(legacy) ? legacy : null,
        onJob: push,
        onError: showError,
      });
      const data = await bridge.request("bootstrap");
      preferences = data.preferences;
      current = data.snapshot;
      for (const [name, event] of [
        ["suspend", "suspend"],
        ["resume", "resume"],
        ["lock-screen", "lock"],
        ["unlock-screen", "unlock"],
      ])
        powerMonitor.on(name, () => {
          if (!quitting && !bridge.closed)
            bridge.request("system", { event }).catch(showError);
        });
      tray = new Tray(path.join(root, "assets/tray-paused.ico"));
      tray.on("double-click", showWindow);
      updateTray();
      setup();
      showWindow();
    })
    .catch((error) => {
      dialog.showErrorBox("TimeTrace", error.message);
      quit();
    });
  app.on("before-quit", (event) => {
    if (!quitting) {
      event.preventDefault();
      quit();
    }
  });
  app.on("window-all-closed", () => {});
}
