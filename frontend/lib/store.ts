"use client";
import { create } from "zustand";

export type ToolTrace = { label: string; summary?: string; state: "run" | "done" };
export type Approval = {
  id: string; agent: string; action: string; domain: string; resolved?: boolean;
};
export type Msg = {
  role: "user" | "assistant";
  text: string;
  ts: number;
  tools?: ToolTrace[];
  approvals?: Approval[];
  files?: { name: string; size: number }[];
  error?: string;
};

type State = {
  msgs: Msg[];
  busy: boolean;
  queuePos: number | null;
  push: (m: Msg) => void;
  patchLast: (fn: (m: Msg) => Msg) => void;
  setBusy: (b: boolean) => void;
  setQueuePos: (n: number | null) => void;
  reset: () => void;
};

export const useChat = create<State>((set) => ({
  msgs: [],
  busy: false,
  queuePos: null,
  push: (m) => set((s) => ({ msgs: [...s.msgs, m] })),
  patchLast: (fn) =>
    set((s) => ({ msgs: [...s.msgs.slice(0, -1), fn(s.msgs[s.msgs.length - 1])] })),
  setBusy: (b) => set({ busy: b }),
  setQueuePos: (n) => set({ queuePos: n }),
  reset: () => set({ msgs: [], busy: false, queuePos: null }),
}));
