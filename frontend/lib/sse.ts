"use client";
/**
 * Lector SSE sobre fetch + ReadableStream.
 *
 * Por qué NO EventSource: EventSource no puede mandar un body en POST, así
 * que no podrías enviar los mensajes del chat ni los file_ids. fetch +
 * getReader() sí, y además permite cancelar el stream con AbortController.
 */
export type StreamEvent = {
  event: string;
  data: any;
};

export async function streamChat(
  body: unknown,
  onEvent: (e: StreamEvent) => void,
  signal?: AbortSignal,
  userId?: string,
): Promise<void> {
  const res = await fetch("/be/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-user-id": userId ?? "anonymous",
    },
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok || !res.body) {
    const detail = await res.text().catch(() => "");
    onEvent({ event: "error", data: { code: `http_${res.status}`, message: detail } });
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let currentEvent = "message";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    // Los eventos SSE terminan en doble salto de línea.
    const blocks = buf.split("\n\n");
    buf = blocks.pop() ?? "";

    for (const block of blocks) {
      let evt = "message";
      const dataLines: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) evt = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
        // ":comment" son keep-alives: se ignoran.
      }
      if (!dataLines.length) continue;
      try {
        onEvent({ event: evt, data: JSON.parse(dataLines.join("\n")) });
      } catch {
        /* payload parcial o keep-alive */
      }
    }
  }
}

export async function uploadFiles(files: File[], userId?: string) {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  const res = await fetch("/be/uploads", {
    method: "POST",
    headers: { "x-user-id": userId ?? "anonymous" },
    body: form,
  });
  if (!res.ok) throw new Error(`upload ${res.status}`);
  return res.json() as Promise<{
    files: { id?: string; name: string; size?: number; mime?: string; error?: string }[];
  }>;
}

export async function resolveApproval(id: string, grant: boolean, userId?: string) {
  await fetch(`/be/approvals/${id}?grant=${grant}`, {
    method: "POST",
    headers: { "x-user-id": userId ?? "anonymous" },
  });
}
