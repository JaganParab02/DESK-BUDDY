import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError, Client, explain } from "../api/client";
import type { components } from "../api/schema";
import { Button, Notice } from "../ui";
export type S = components["schemas"];
export type Device = {
  device_id: string;
  device_name: string;
  status: string;
  last_seen: string | null;
  revoked_at: string | null;
};
export type Flow = {
  phase: string;
  can_cancel: boolean;
  id: string;
  device_id: string;
  status: string;
  created_at: string;
  finished_at: string | null;
  error_code: string | null;
};
export type Detail = Flow & {
  steps: {
    id: number;
    sequence: number;
    action: string;
    status: string;
    error_code: string | null;
  }[];
};
export type Schedule = {
  id: string;
  state: string;
  next_at: string;
  remaining: number;
  specification: S["Specification"];
};
export type Occurrence = {
  id: string;
  due_at: string;
  outcome: string;
  pending_workflows: number | null;
  workflow: { workflow_id: string; workflow_status: string } | null;
};
export type Command = S["WorkflowPlan"]["steps"][number];
export type Submission = {
  workflow_id: string;
  workflow_status: string;
  result_context?: string;
};
export const categories = [
  "browser",
  "application",
  "device",
  "language",
  "length",
  "timezone",
  "fact",
  "task",
  "routine",
  "project",
  "correction",
  "decision",
  "lesson",
  "workflow",
] as const;
export async function devices(client: Client, signal: AbortSignal) {
  const items: Device[] = [];
  let after = 0;
  do {
    const page = (await client.request("get", "/devices", {
      signal,
      query: { after, limit: 100 },
    })) as { items: Device[]; next_after: number | null };
    items.push(...page.items);
    if (page.next_after === null) break;
    if (page.next_after <= after) throw Error("Invalid device cursor");
    after = page.next_after;
  } while (!signal.aborted);
  return items;
}
export const schedules = (c: Client, signal: AbortSignal) =>
  c.request("get", "/assistant/schedules", { signal }) as Promise<Schedule[]>;
export const policy = (c: Client, signal: AbortSignal) =>
  c.request("get", "/assistant/memory/settings", { signal }) as Promise<
    S["Policy"]
  >;
export function date(value: string | null) {
  if (!value) return "Unavailable";
  const iso = /[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + "Z";
  return new Date(iso).toLocaleString();
}
export function label(value: string) {
  return value.replaceAll("_", " ");
}
export function flowLink(id: string) {
  return "/workflows?id=" + encodeURIComponent(id);
}
export function useRead<T>(
  load: (signal: AbortSignal) => Promise<T>,
  key = "",
  live = false,
) {
  const fn = useRef(load);
  fn.current = load;
  const [revision, bump] = useState(0),
    [state, set] = useState<{
      key: string;
      data?: T;
      error?: string;
      stamp?: string;
    }>({ key });
  useEffect(() => {
    const ac = new AbortController();
    set({ key });
    let timer: ReturnType<typeof setTimeout>;
    let busy = false;
    let delay = 20000;
    function offline() {
      clearTimeout(timer);
      set((old) => ({
        ...old,
        key,
        error: "Offline. Reconnecting when the network returns.",
      }));
    }
    async function reconcile() {
      clearTimeout(timer);
      if (
        busy ||
        ac.signal.aborted ||
        (live && (document.hidden || !navigator.onLine))
      )
        return;
      busy = true;
      try {
        const data = await fn.current(ac.signal);
        if (!ac.signal.aborted)
          set({ key, data, stamp: new Date().toLocaleTimeString() });
        delay = 20000;
      } catch (e) {
        if (!ac.signal.aborted)
          set((old) => ({ ...old, key, error: explain(e) }));
        delay = Math.min(delay * 2, 120000);
      } finally {
        busy = false;
        if (live && !ac.signal.aborted) timer = setTimeout(reconcile, delay);
      }
    }
    if (live && !navigator.onLine) offline();
    else void reconcile();
    if (live) {
      document.addEventListener("visibilitychange", reconcile);
      window.addEventListener("online", reconcile);
      window.addEventListener("offline", offline);
    }
    return () => {
      ac.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", reconcile);
      window.removeEventListener("online", reconcile);
      window.removeEventListener("offline", offline);
    };
  }, [key, revision, live]);
  return {
    ...(state.key === key ? state : {}),
    refresh: () => bump((n) => n + 1),
  };
}
export function useLiveRead<T>(
  load: (signal: AbortSignal) => Promise<T>,
  key = "",
) {
  return useRead(load, key, true);
}
export function Resource<T>({
  state,
  children,
}: {
  state: { data?: T; error?: string; refresh: () => void };
  children: (value: T) => ReactNode;
}) {
  if (state.error)
    return (
      <Notice error>
        {state.error} <Button onClick={state.refresh}>Retry loading</Button>
      </Notice>
    );
  return state.data === undefined ? (
    <p role="status">Loading…</p>
  ) : (
    <>{children(state.data)}</>
  );
}
export function useTask() {
  const lock = useRef(false),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState(""),
    [error, setError] = useState(false);
  async function run(work: () => Promise<void | string>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setMessage("");
    setError(false);
    try {
      const result = await work();
      if (result) setMessage(result);
    } catch (e) {
      setError(true);
      setMessage(explain(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return {
    busy,
    run,
    feedback: message && <Notice error={error}>{message}</Notice>,
  };
}
export function DeviceSelect({
  items,
  value,
  change,
  optional = false,
}: {
  items: Device[];
  value: string;
  change: (v: string) => void;
  optional?: boolean;
}) {
  return (
    <label className="field">
      Target device
      <select
        value={value}
        required={!optional}
        onChange={(e) => change(e.target.value)}
      >
        <option value="">
          {optional ? "No device selected" : "Select a device"}
        </option>
        {items
          .filter((d) => !d.revoked_at)
          .map((d) => (
            <option key={d.device_id} value={d.device_id}>
              {d.device_name} · {d.status}
            </option>
          ))}
      </select>
    </label>
  );
}
export function commandText(c: Command) {
  switch (c.action) {
    case "get_system_status":
      return "Get system status";
    case "take_screenshot":
      return "Capture a screenshot locally";
    case "open_app":
      return "Open " + c.application;
    case "search_file":
      return "Search approved locations for “" + c.query + "”";
  }
}
export function CommandFields({
  value,
  change,
}: {
  value: Command;
  change: (command: Command) => void;
}) {
  return (
    <>
      <label className="field">
        Action
        <select
          value={value.action}
          onChange={(e) => {
            switch (e.target.value) {
              case "search_file":
                change({ action: "search_file", query: "" });
                break;
              case "open_app":
                change({ action: "open_app", application: "notepad" });
                break;
              case "take_screenshot":
                change({ action: "take_screenshot" });
                break;
              default:
                change({ action: "get_system_status" });
            }
          }}
        >
          <option value="get_system_status">Get system status</option>
          <option value="open_app">Open an approved application</option>
          <option value="search_file">Search filenames</option>
          <option value="take_screenshot">Capture locally</option>
        </select>
      </label>
      {value.action === "open_app" && (
        <label className="field">
          Application
          <select
            value={value.application}
            onChange={(e) =>
              change({
                ...value,
                application: e.target.value as S["OpenApp"]["application"],
              })
            }
          >
            {["notepad", "chrome", "explorer", "vscode"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
      )}
      {value.action === "search_file" && (
        <label className="field">
          Filename or partial name
          <input
            value={value.query}
            required
            maxLength={200}
            onChange={(e) => change({ ...value, query: e.target.value })}
          />
        </label>
      )}
    </>
  );
}
export function receipt(error: unknown) {
  return {
    message:
      "Submission could not be confirmed. Check workflow history before taking further action.",
    id: error instanceof ApiError ? error.workflowId : null,
  };
}
export function WorkflowRef({ id }: { id: string }) {
  return <Link to={flowLink(id)}>View workflow {id}</Link>;
}

export async function preferences(client: Client, signal: AbortSignal) {
  const settings = await policy(client, signal);
  const notes = settings.enabled
    ? await client.request("get", "/assistant/memory", { signal })
    : [];
  return {
    settings,
    notes: notes
      .filter((n) => !n.pending)
      .sort(
        (a, b) =>
          b.importance - a.importance ||
          b.updated_at.localeCompare(a.updated_at),
      ),
  };
}
