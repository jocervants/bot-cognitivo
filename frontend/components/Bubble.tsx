"use client";
import clsx from "clsx";
import type { Msg } from "@/lib/store";
import { resolveApproval } from "@/lib/sse";

/** Render mínimo de markdown: negritas, inline code y bloques ```code```. */
function renderText(text: string) {
  const parts = text.split(/(```[\s\S]*?```)/g);
  return parts.map((p, i) => {
    if (p.startsWith("```") && p.endsWith("```")) {
      const body = p.slice(3, -3).replace(/^\w*\n/, "");
      return (
        <pre key={i}>
          <code>{body}</code>
        </pre>
      );
    }
    const html = p
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\n/g, "<br/>");
    return <span key={i} dangerouslySetInnerHTML={{ __html: html }} />;
  });
}

export default function Bubble({ m }: { m: Msg }) {
  const mine = m.role === "user";

  return (
    <div className={clsx("flex animate-fade-up", mine ? "justify-end" : "justify-start")}>
      <div
        className={clsx(
          "max-w-[80%] rounded-2xl px-3.5 py-2 shadow-lg text-[15px] leading-relaxed",
          mine
            ? "bg-cog-600 text-white rounded-br-md"
            : "bg-ink-800 text-zinc-100 rounded-bl-md border border-ink-700",
        )}
      >
        {/* Adjuntos */}
        {m.files && m.files.length > 0 && (
          <div className="mb-2 space-y-1">
            {m.files.map((f, i) => (
              <div key={i} className="flex items-center gap-2 text-xs bg-black/25 rounded-lg px-2 py-1">
                <span>📎</span>
                <span className="truncate">{f.name}</span>
                <span className="ml-auto opacity-60">{(f.size / 1024).toFixed(0)} KB</span>
              </div>
            ))}
          </div>
        )}

        {/* Trazas de subagentes */}
        {m.tools && m.tools.length > 0 && (
          <div className="mb-2 space-y-1 border-l-2 border-cog-500/40 pl-2">
            {m.tools.map((t, i) => (
              <div key={i} className="text-[11px] font-mono text-cog-400/90 flex gap-1.5">
                <span>{t.state === "run" ? (
                  <span className="inline-block w-2 h-2 rounded-full bg-cog-400 animate-pulse-dot" />
                ) : "✓"}</span>
                <span className="truncate">{t.label}</span>
                {t.summary && <span className="opacity-60 shrink-0">· {t.summary}</span>}
              </div>
            ))}
          </div>
        )}

        <div className="prose-chat break-words">{renderText(m.text)}</div>

        {m.error && (
          <div className="mt-2 text-xs text-red-400 bg-red-500/10 rounded-lg px-2 py-1">
            ⚠ {m.error}
          </div>
        )}

        {/* Gates de aprobación humana */}
        {m.approvals?.map((a) => (
          <div key={a.id} className="mt-2 rounded-xl border border-amber-500/40 bg-amber-500/10 p-2.5">
            <p className="text-xs text-amber-200">
              El agente <b>{a.agent}</b> quiere ejecutar{" "}
              <b>{a.action}</b>
              {a.domain ? <> en <b>{a.domain}</b></> : null}. ¿Permitir?
            </p>
            {a.resolved === undefined ? (
              <div className="flex gap-2 mt-2">
                <button
                  onClick={() => resolveApproval(a.id, true)}
                  className="flex-1 text-xs bg-cog-600 hover:bg-cog-500 rounded-lg py-1.5 font-medium"
                >
                  Permitir
                </button>
                <button
                  onClick={() => resolveApproval(a.id, false)}
                  className="flex-1 text-xs bg-ink-700 hover:bg-ink-600 rounded-lg py-1.5"
                >
                  Rechazar
                </button>
              </div>
            ) : (
              <p className="text-xs mt-1.5 opacity-70">{a.resolved ? "✓ permitido" : "✗ rechazado"}</p>
            )}
          </div>
        ))}

        <div className="mt-1 text-[10px] opacity-50 text-right select-none">
          {new Date(m.ts).toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })}
          {mine && <span className="ml-1">✓✓</span>}
        </div>
      </div>
    </div>
  );
}
