const { contextBridge, ipcRenderer } = require("electron");
const call = (channel, ...args) => ipcRenderer.invoke(channel, ...args);
const listen = (channel, fn) => {
  const handler = (_, value) => fn(value);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
};
contextBridge.exposeInMainWorld("timetrace", {
  bootstrap: () => call("app:bootstrap"),
  preferences: (patch) => call("preferences:save", patch),
  toggle: (enabled) => call("tracking:toggle", enabled),
  query: (params) => call("history:query", params),
  snapshot: () => call("state:snapshot"),
  pickLog: () => call("log:pick"),
  revealLog: () => call("log:reveal"),
  openFolder: () => call("log:folder"),
  export: () => call("history:export"),
  quit: () => call("app:quit"),
  onState: (fn) => listen("state:changed", fn),
  onError: (fn) => listen("backend:error", fn),
});
