"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import clsx from "clsx";
import Bubble from "./Bubble";
import { streamChat, uploadFiles } from "@/lib/sse";
import { useChat, type Msg } from "@/lib/store";

const USER_ID =
  typeof window !== "undefined"
    ? localStorage.getItem("bc:user") ??
      (() => {
        const id = Math.random().toString(36).slice(2, 10);
        localStorage.setItem("bc:user", id);
        return id;
      })()
    : "anonymous";

const SUGERENCIAS = [
  "Clona este repo, instala dependencias y corre los tests",
  "Descomprime el .zip que subí y explícame la arquitectura",
  "Busca la CVE de la versión de FastAPI que uso y dime si debo actualizar",
  "Perfiliza el CSV que subí y dime qué columnas tienen datos sucios",
];

export default function Chat() {
  const { msgs, busy, queuePos, push, patchLast, setBusy, setQueuePos, reset } = useChat();
  const [input, setInput] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [health, setHealth] = useState<any>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, queuePos]);

  useEffect(() => {
    const t = setInterval(async () => {
      try {
        const r = await fetch("/be/health");
        setHealth(await r.json());
      } catch {
        setHealth({ ok: false });
      }
    }, 8000);
    return () => clearInterval(t);
  }, []);

  const send = useCallback(async () => {
    const text = input.trim();
    if ((!text && !files.length) || busy) return;
    setInput("");
    if (taRef.current) taRef.current.style.height = "auto";
    setBusy(true);

    const attached = files.map((f) => ({ name: f.name, size: f.size }));
    push({ role: "user", text, ts: Date.now(), files: attached });

    // 1. Subir archivos primero; el backend devuelve file_ids usables por los agentes.
    let fileIds: string[] = [];
    if (files.length) {
      try {
        const up = await uploadFiles(files, USER_ID);
        fileIds = up.files.filter((f) => f.id).map((f) => f.id!) as string[];
        const bad = up.files.filter((f) => f.error);
        if (bad.length) {
          push({ role: "assistant", ts: Date.now(),
                 text: "⚠ No se pudieron subir: " + bad.map((b) => `${b.name} (${b.error})`).join(", ") });
        }
      } catch (e: any) {
        push({ role: "assistant", ts: Date.now(), text: `⚠ Falló la subida: ${e.message}` });
      }
    }
    setFiles([]);

    push({ role: "assistant", text: "", ts: Date.now(), tools: [] });
    const controller = new AbortController();
    abortRef.current = controller;

    const history = [...msgs, { role: "user" as const, content: text }];

    await streamChat(
      { messages: history, file_ids: fileIds },
      ({ event, data }) => {
        if (event === "token") {
          patchLast((m) => ({ ...m, text: m.text + (data.text ?? "") }));
        } else if (event === "tool_start") {
          patchLast((m) => ({
            ...m,
            tools: [...(m.tools ?? []), { label: data.label ?? data.agent, state: "run" }],
          }));
        } else if (event === "tool_done") {
          patchLast((m) => {
            const tools = [...(m.tools ?? [])];
            const i = tools.findIndex((t) => t.state === "run");
            if (i >= 0) tools[i] = { ...tools[i], summary: data.summary, state: "done" };
            return { ...m, tools };
          });
        } else if (event === "approval") {
          patchLast((m) => ({
            ...m,
            approvals: [...(m.approvals ?? []),
                        { id: data.approval_id, agent: data.agent,
                          action: data.action, domain: data.domain }],
          }));
        } else if (event === "queue") {
          setQueuePos(data.position ?? 0);
        } else if (event === "error") {
          patchLast((m) => ({ ...m, error: `${data.code}: ${data.message}` }));
        } else if (event === "done") {
          setQueuePos(null);
        }
      },
      controller.signal,
      USER_ID,
    );

    setBusy(false);
    setQueuePos(null);
  }, [input, files, busy, msgs, push, patchLast, setBusy, setQueuePos]);

  return (
    <div className="h-dvh flex flex-col">
      {/* Header */}
      <header className="shrink-0 px-4 py-2.5 bg-ink-900 border-b border-ink-700 flex items-center gap-3">
        <div className="w-10 h-10 rounded-full bg-cog-500/15 border border-cog-500/30 grid place-items-center text-cog-400 font-bold">
          BC
        </div>
        <div className="min-w-0">
          <h1 className="font-semibold leading-tight">Bot Cognitivo</h1>
          <p className="text-[11px] text-zinc-400 truncate">
            {busy ? "procesando…" : queuePos !== null ? `en cola · ${queuePos} por delante` : "en línea"}
            {health ? ` · ${health.agents?.length ?? 0} subagentes` : ""}
            {health?.ok === false ? " · ⚠ Ollama caído" : ""}
          </p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {health?.queue && (
            <span
              className="hidden sm:block text-[10px] font-mono text-zinc-500 bg-ink-850 px-2 py-1 rounded"
              title="estado de la cola de trabajo"
            >
              q:{health.queue.queued} · vuelo:{health.queue.inflight} ·{" "}
              {Math.round(health.queue.avg_wait_ms)}ms
            </span>
          )}
          <button
            onClick={reset}
            className="text-xs text-zinc-400 hover:text-zinc-100 px-2.5 py-1.5 rounded-lg hover:bg-ink-800"
          >
            Limpiar
          </button>
        </div>
      </header>

      {/* Mensajes */}
      <main
        className="chat-canvas flex-1 overflow-y-auto px-3 sm:px-6 py-4 space-y-2.5"
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          setFiles((f) => [...f, ...Array.from(e.dataTransfer.files)]);
        }}
      >
        {msgs.length === 0 && (
          <div className="h-full grid place-items-center px-4">
            <div className="max-w-lg text-center space-y-4">
              <div className="w-14 h-14 mx-auto rounded-2xl bg-cog-500/15 border border-cog-500/30 grid place-items-center text-2xl">
                🧠
              </div>
              <div>
                <h2 className="text-lg font-semibold">Agente autónomo, 100% local</h2>
                <p className="text-sm text-zinc-400 mt-1">
                  Ollama en tu máquina. Sin API keys, sin cuotas, sin login.
                  10 subagentes ejecutan en el navegador y el filesystem en tiempo real.
                </p>
              </div>
              <div className="grid sm:grid-cols-2 gap-2">
                {SUGERENCIAS.map((s) => (
                  <button
                    key={s}
                    onClick={() => setInput(s)}
                    className="text-left text-xs bg-ink-850 hover:bg-ink-800 border border-ink-700 rounded-xl px-3 py-2.5 text-zinc-300"
                  >
                    {s}
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-zinc-500">
                Arrastra fotos, videos, PDFs o <code className="text-cog-400">.zip</code> a cualquier parte.
              </p>
            </div>
          </div>
        )}

        {msgs.map((m, i) => <Bubble key={i} m={m} />)}

        {queuePos !== null && (
          <div className="text-center text-xs text-zinc-400 animate-pulse-dot">
            ⏳ {queuePos} tareas por delante en la cola
          </div>
        )}
        <div ref={endRef} />
      </main>

      {/* Drop overlay */}
      {drag && (
        <div className="fixed inset-0 z-50 bg-cog-500/10 backdrop-blur-sm border-4 border-dashed border-cog-400 grid place-items-center pointer-events-none">
          <p className="text-cog-300 text-lg font-medium">
            Suelta para subir · fotos, video, PDF, .zip — cualquier formato
          </p>
        </div>
      )}

      {/* Composer */}
      <footer className="shrink-0 px-3 sm:px-6 py-3 bg-ink-900 border-t border-ink-700">
        {files.length > 0 && (
          <div className="flex flex-wrap gap-2 mb-2">
            {files.map((f, i) => (
              <span key={i} className="flex items-center gap-1.5 text-[11px] bg-ink-800 border border-ink-700 px-2 py-1 rounded-full max-w-[220px]">
                <span className="truncate">{f.name}</span>
                <span className="opacity-50 shrink-0">{(f.size / 1024).toFixed(0)}K</span>
                <button
                  onClick={() => setFiles((x) => x.filter((_, j) => j !== i))}
                  className="opacity-60 hover:opacity-100 shrink-0"
                >
                  ✕
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="flex items-end gap-2">
          <input
            ref={fileRef}
            type="file"
            multiple
            hidden
            onChange={(e) => {
              setFiles((f) => [...f, ...Array.from(e.target.files ?? [])]);
              e.target.value = "";
            }}
          />
          <button
            onClick={() => fileRef.current?.click()}
            title="Adjuntar cualquier archivo"
            className="p-2.5 rounded-full text-zinc-400 hover:text-cog-400 hover:bg-ink-800 shrink-0"
          >
            📎
          </button>

          <textarea
            ref={taRef}
            value={input}
            rows={1}
            placeholder="Escribe un mensaje…"
            onChange={(e) => {
              setInput(e.target.value);
              e.target.style.height = "auto";
              e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
            }}
            className="flex-1 resize-none bg-ink-800 border border-ink-700 rounded-3xl px-4 py-2.5 text-[15px] outline-none focus:border-cog-500/60 max-h-40"
          />

          {busy ? (
            <button
              onClick={() => abortRef.current?.abort()}
              title="Detener generación"
              className="p-2.5 rounded-full bg-ink-700 hover:bg-ink-600 shrink-0"
            >
              ■
            </button>
          ) : (
            <button
              onClick={send}
              disabled={!input.trim() && !files.length}
              className="p-2.5 rounded-full bg-cog-600 hover:bg-cog-500 disabled:opacity-35 disabled:cursor-not-allowed shrink-0"
            >
              ➤
            </button>
          )}
        </div>
      </footer>
    </div>
  );
}
