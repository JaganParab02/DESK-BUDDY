import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Client } from "../api/client";
import { Button, Card, Dialog, Field } from "../ui";
import {
  CommandFields,
  DeviceSelect,
  Resource,
  WorkflowRef,
  date,
  devices,
  label,
  receipt,
  schedules,
  useRead,
  useLiveRead,
  useTask,
  type S,
  type Schedule,
  type Occurrence,
  type Submission,
} from "./data";
import { ScheduleSummary } from "./Assistant";
import { preferences } from "./data";
const empty = (zone: string): S["Specification"] => ({
  kind: "reminder",
  label: "",
  start: "",
  zone,
  recurrence: "once",
  interval: 1,
  count: 1,
  device_id: null,
  command: null,
});
export function Schedules({ client }: { client: Client }) {
  const task = useTask(),
    list = useLiveRead((s) => schedules(client, s)),
    dev = useLiveRead((s) => devices(client, s)),
    prefs = useRead((s) => preferences(client, s));
  const [params, setParams] = useSearchParams(),
    id = params.get("id") || "",
    [offset, page] = useState(0);
  const inbox = useLiveRead(
    (s) =>
      client.request("get", "/assistant/schedules/inbox", {
        signal: s,
        query: { limit: 20, offset },
      }),
    String(offset),
  );
  const history = useLiveRead(
    (s) =>
      id
        ? (client.request("get", "/assistant/schedules/{identity}/history", {
            signal: s,
            params: { identity: id },
          }) as Promise<Occurrence[]>)
        : Promise.resolve([]),
    id,
  );
  const [form, setForm] = useState<S["Specification"] | null>(null),
    [edit, setEdit] = useState(""),
    [due, confirmDue] = useState<Occurrence | null>(null),
    [flow, setFlow] = useState("");
  const selected = list.data?.find((r) => r.id === id);
  function patch(change: Partial<S["Specification"]>) {
    setForm((f) => f && { ...f, ...change });
  }
  function refresh() {
    list.refresh();
    history.refresh();
    inbox.refresh();
  }
  function select(id: string) {
    setFlow("");
    setParams({ id });
  }
  function open(s?: Schedule) {
    setEdit(s?.id || "");
    setForm(
      s
        ? { ...s.specification }
        : empty(
            prefs.data?.notes.find((n) => n.category === "timezone")?.value ||
              Intl.DateTimeFormat().resolvedOptions().timeZone ||
              "UTC",
          ),
    );
  }
  return (
    <div className="workspace-stack">
      <Card>
        <div className="toolbar">
          <h2>Schedule agenda</h2>
          <Button onClick={() => open()}>New schedule</Button>
          <Button className="ghost" onClick={refresh}>
            Refresh agenda
          </Button>
        </div>
        <Resource state={list}>
          {(rows) => (
            <>
              {!rows.length && <p>No schedules yet.</p>}
              {[...rows]
                .sort((a, b) => a.next_at.localeCompare(b.next_at))
                .map((r) => (
                  <button
                    className="row"
                    key={r.id}
                    onClick={() => select(r.id)}
                  >
                    <strong>{r.specification.label}</strong>
                    <span>
                      {label(r.specification.kind)} · {r.state}
                      {r.state === "active" ? " · Next " + date(r.next_at) : ""}
                    </span>
                  </button>
                ))}
            </>
          )}
        </Resource>
      </Card>
      {selected && (
        <Card>
          <h2>{selected.specification.label}</h2>
          <ScheduleSummary spec={selected.specification} />
          <p>
            {selected.state} · {selected.remaining} remaining
          </p>
          <div className="toolbar">
            <Button onClick={() => open(selected)}>Edit schedule</Button>
            {selected.remaining > 0 && (
              <Button
                className="ghost"
                disabled={task.busy}
                onClick={() =>
                  void task.run(async () => {
                    await client.request(
                      "post",
                      "/assistant/schedules/{identity}/{operation}",
                      {
                        params: {
                          identity: id,
                          operation:
                            selected.state === "paused" ? "resume" : "pause",
                        },
                      },
                    );
                    refresh();
                  })
                }
              >
                {selected.state === "paused" ? "Resume" : "Pause"}
              </Button>
            )}
            <Button
              className="ghost"
              disabled={task.busy}
              onClick={() => {
                if (confirm("Delete this schedule and its occurrence history?"))
                  void task.run(async () => {
                    await client.request(
                      "delete",
                      "/assistant/schedules/{identity}",
                      { params: { identity: id } },
                    );
                    setParams({});
                    refresh();
                  });
              }}
            >
              Delete schedule
            </Button>
          </div>
          <h3>Occurrence history</h3>
          <Resource state={history}>
            {(rows) => (
              <>
                {!rows.length && <p>No occurrences recorded.</p>}
                {rows.map((r) => (
                  <div className="item" key={r.id}>
                    <p>
                      {date(r.due_at)} · {label(r.outcome)}{" "}
                      {r.pending_workflows !== null &&
                        " · Pending workflows: " + r.pending_workflows}
                    </p>
                    {r.workflow && <WorkflowRef id={r.workflow.workflow_id} />}{" "}
                    {r.outcome === "approval_requested" &&
                      selected.state !== "paused" && (
                        <Button
                          disabled={task.busy}
                          onClick={() => confirmDue(r)}
                        >
                          Review due proposal
                        </Button>
                      )}
                  </div>
                ))}
              </>
            )}
          </Resource>
          {flow && <WorkflowRef id={flow} />}
        </Card>
      )}
      <Card>
        <h2>Reminder inbox</h2>
        <Resource state={inbox}>
          {(rows) => (
            <>
              {!rows.length && <p>No due items on this page.</p>}
              {rows.map((r) => (
                <button
                  className="row"
                  key={r.schedule_id + r.due_at}
                  onClick={() => select(r.schedule_id)}
                >
                  {r.label}
                  <span>
                    {label(r.outcome)} · {date(r.due_at)}
                  </span>
                </button>
              ))}
              <div className="toolbar">
                <Button
                  className="ghost"
                  disabled={!offset}
                  onClick={() => page((v) => v - 20)}
                >
                  Previous inbox page
                </Button>
                <Button
                  className="ghost"
                  disabled={rows.length < 20}
                  onClick={() => page((v) => v + 20)}
                >
                  Next inbox page
                </Button>
              </div>
            </>
          )}
        </Resource>
      </Card>
      {task.feedback}
      {form && (
        <Dialog
          title={edit ? "Edit schedule" : "New schedule"}
          onClose={() => setForm(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void task.run(async () => {
                if (edit)
                  await client.request(
                    "put",
                    "/assistant/schedules/{identity}",
                    { params: { identity: edit }, body: form },
                  );
                else
                  await client.request("post", "/assistant/schedules", {
                    body: form,
                  });
                setForm(null);
                refresh();
                return "Schedule saved.";
              });
            }}
          >
            <Field
              label="Schedule name"
              value={form.label}
              maxLength={120}
              onChange={(e) => patch({ label: e.target.value })}
            />
            <label className="field">
              Schedule kind
              <select
                value={form.kind}
                onChange={(e) => {
                  const kind = e.target.value as S["Specification"]["kind"];
                  patch({
                    kind,
                    device_id: null,
                    command:
                      kind === "desktop"
                        ? { action: "get_system_status" }
                        : null,
                  });
                }}
              >
                {["reminder", "workflow_review", "desktop"].map((v) => (
                  <option value={v} key={v}>
                    {label(v)}
                  </option>
                ))}
              </select>
            </label>
            <Field
              label="First occurrence"
              type="datetime-local"
              value={form.start}
              onChange={(e) => patch({ start: e.target.value })}
            />
            <Field
              label="IANA timezone"
              value={form.zone}
              maxLength={80}
              onChange={(e) => patch({ zone: e.target.value })}
            />
            <label className="field">
              Recurrence
              <select
                value={form.recurrence}
                onChange={(e) =>
                  patch({
                    recurrence: e.target
                      .value as S["Specification"]["recurrence"],
                    count: 1,
                  })
                }
              >
                {["once", "daily", "weekly", "monthly"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
            {form.recurrence !== "once" && (
              <>
                <Field
                  label="Repeat interval"
                  type="number"
                  min={1}
                  max={31}
                  value={form.interval}
                  onChange={(e) => patch({ interval: Number(e.target.value) })}
                />
                <Field
                  label="Occurrence count"
                  type="number"
                  min={1}
                  max={366}
                  value={form.count}
                  onChange={(e) => patch({ count: Number(e.target.value) })}
                />
              </>
            )}
            {form.kind === "desktop" && form.command && (
              <>
                <Resource state={dev}>
                  {(items) => (
                    <DeviceSelect
                      items={items}
                      value={form.device_id || ""}
                      change={(v) => patch({ device_id: v })}
                    />
                  )}
                </Resource>
                <CommandFields
                  value={form.command}
                  change={(command) => patch({ command })}
                />
                <p>
                  Due desktop proposals require review and visible local
                  approval.
                </p>
              </>
            )}
            {task.feedback}
            <div className="toolbar">
              <Button
                type="button"
                className="ghost"
                onClick={() => setForm(null)}
              >
                Cancel
              </Button>
              <Button disabled={task.busy}>Save schedule</Button>
            </div>
          </form>
        </Dialog>
      )}
      {due && selected && (
        <Dialog
          title="Submit due desktop proposal?"
          onClose={() => confirmDue(null)}
        >
          <ScheduleSummary spec={selected.specification} />
          <p>
            Due {date(due.due_at)}. The agent must approve before execution.
          </p>
          <Button onClick={() => confirmDue(null)}>Cancel</Button>{" "}
          <Button
            disabled={task.busy}
            onClick={() => {
              const occurrence = due.id;
              confirmDue(null);
              void task.run(async () => {
                try {
                  const r = (await client.request(
                    "post",
                    "/assistant/schedules/{identity}/occurrences/{occurrence}/submit",
                    { params: { identity: id, occurrence }, timeoutMs: 65000 },
                  )) as Submission;
                  setFlow(r.workflow_id);
                  return "Workflow: " + label(r.workflow_status);
                } catch (e) {
                  const f = receipt(e);
                  setFlow(f.id || "");
                  return f.message;
                } finally {
                  refresh();
                }
              });
            }}
          >
            Confirm occurrence submission
          </Button>
        </Dialog>
      )}
    </div>
  );
}
