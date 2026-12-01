import { useRef, useState } from "react";
import api, { API_BASE, clearApiCache, formatApiError } from "@/lib/api";
import { toast } from "sonner";
import { Download, UploadCloud, Loader2 } from "lucide-react";

const CHUNK = 5 * 1024 * 1024;

export function DatabaseBackup() {
  const [busy, setBusy] = useState("");
  const [progress, setProgress] = useState(0);
  const fileRef = useRef(null);

  const doExport = async () => {
    setBusy("export");
    try {
      const resp = await fetch(`${API_BASE}/admin/db-export`, { headers: { Authorization: `Bearer ${localStorage.getItem("ambiance_token")}` } });
      if (!resp.ok) throw new Error(`Export failed (${resp.status})`);
      const blob = await resp.blob();
      const name = (resp.headers.get("Content-Disposition") || "").split("filename=")[1] || "ambiance-db.jsonl.gz";
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      a.click();
      URL.revokeObjectURL(a.href);
      toast.success("Database exported");
    } catch (e) {
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  };

  const doImport = async (file) => {
    if (!file) return;
    if (!window.confirm(`Replace ALL data in this app with "${file.name}"? User accounts are kept. This cannot be undone.`)) return;
    setBusy("import");
    setProgress(0);
    const total = Math.max(1, Math.ceil(file.size / CHUNK));
    const uploadId = `imp_${Date.now()}`;
    try {
      let res;
      for (let i = 0; i < total; i++) {
        const fd = new FormData();
        fd.append("upload_id", uploadId);
        fd.append("index", i);
        fd.append("total", total);
        fd.append("confirm", "REPLACE");
        fd.append("chunk", file.slice(i * CHUNK, (i + 1) * CHUNK), "chunk");
        res = await api.post("/admin/db-import/chunk", fd, { timeout: 0 });
        setProgress(Math.round(((i + 1) / total) * 100));
      }
      while (res.data.state === "running") {
        await new Promise((r) => setTimeout(r, 2000));
        res = await api.get(`/admin/db-import/status/${uploadId}`, { noCache: true });
      }
      if (res.data.state !== "done") throw new Error(res.data.detail || "Import failed");
      clearApiCache();
      const n = Object.values(res.data.collections || {}).reduce((a, b) => a + b, 0);
      toast.success(`Import complete: ${n} records restored`);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || e.message);
    } finally {
      setBusy("");
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  return (
    <section className="px-8 pb-12" data-testid="db-backup-section">
      <div className="surface p-6">
        <div className="eyebrow">Backup</div>
        <h3 className="font-display text-xl font-semibold mt-1 mb-2">Full database export / import</h3>
        <p className="text-sm text-[#5E636E] mb-4 max-w-2xl">
          Export downloads every order, cost, setting, mapping and upload (with original files) as one file. User accounts are not included.
          Import replaces this app's data with an export file.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={doExport} disabled={!!busy} className="pill disabled:opacity-50" data-testid="db-export-btn">
            {busy === "export" ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} Export full database
          </button>
          <button type="button" onClick={() => fileRef.current?.click()} disabled={!!busy} className="pill disabled:opacity-50" data-testid="db-import-btn">
            {busy === "import" ? <Loader2 size={14} className="animate-spin" /> : <UploadCloud size={14} />} Import database
          </button>
          <input ref={fileRef} type="file" accept=".gz" className="hidden" onChange={(e) => doImport(e.target.files[0])} data-testid="db-import-input" />
          {busy === "import" && <span className="text-sm text-[#5E636E]" data-testid="db-import-progress">{progress < 100 ? `Uploading… ${progress}%` : "Restoring data…"}</span>}
        </div>
      </div>
    </section>
  );
}
