import axios from "axios";

export const API_BASE = `${process.env.REACT_APP_BACKEND_URL}/api`;

const api = axios.create({
  baseURL: API_BASE,
  withCredentials: true,
});

// Short-lived GET cache + in-flight dedupe; any write request clears it.
const CACHE_TTL_MS = 60000;
const getCache = new Map();
export const clearApiCache = () => getCache.clear();
// Bumped on every filter Apply; filtered responses from an older Apply are dropped.
let filterVersion = 0;
export const bumpFilterVersion = () => { filterVersion += 1; };
const isFiltered = (p = {}) => "date_from" in p || "delivery_from" in p;
const rawGet = api.get.bind(api);
api.get = (url, config = {}) => {
  if (config.responseType === "blob" || config.noCache) return rawGet(url, config);
  const params = Object.entries(config.params || {}).sort(([a], [b]) => a.localeCompare(b));
  const key = `${localStorage.getItem("ambiance_token") || ""}|${url}|${JSON.stringify(params)}`;
  const v = filterVersion;
  const stale = () => !config.noStaleGuard && isFiltered(config.params) && v !== filterVersion;
  const deliver = (p) =>
    p.then(
      (r) => (stale() ? new Promise(() => {}) : { ...r, data: structuredClone(r.data) }),
      (e) => (stale() ? new Promise(() => {}) : Promise.reject(e))
    );
  const hit = getCache.get(key);
  if (hit && Date.now() - hit.t < CACHE_TTL_MS) return deliver(hit.p);
  const p = rawGet(url, config).catch((e) => {
    getCache.delete(key);
    throw e;
  });
  getCache.set(key, { t: Date.now(), p });
  return deliver(p);
};

api.interceptors.request.use((cfg) => {
  if ((cfg.method || "get").toLowerCase() !== "get") clearApiCache();
  const token = localStorage.getItem("ambiance_token");
  if (token) {
    cfg.headers = cfg.headers || {};
    cfg.headers.Authorization = `Bearer ${token}`;
  }
  return cfg;
});

api.interceptors.response.use(
  (r) => {
    if ((r.config?.method || "get").toLowerCase() !== "get") clearApiCache();
    return r;
  },
  (err) => {
    if ((err.config?.method || "get").toLowerCase() !== "get") clearApiCache();
    if (err.response?.status === 401 && !window.location.pathname.startsWith("/login")) {
      localStorage.removeItem("ambiance_token");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

export default api;

export function formatApiError(detail) {
  if (detail == null) return "Something went wrong.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail.map((e) => (e && typeof e.msg === "string" ? e.msg : JSON.stringify(e))).join(" ");
  if (detail && typeof detail.msg === "string") return detail.msg;
  return String(detail);
}
