import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Client } from "../api/client";
import { Button, Card, Dialog, Field } from "../ui";
import {
  devices,
  date,
  label,
  useLiveRead,
  Resource,
  useTask,
  CommandFields,
  commandText,
  receipt,
  WorkflowRef,
  type Command,
  type Detail,
  type Flow,
  type S,
  type Submission,
} from "./data";

export function Devices({ client }: { client: Client }) {
  const list = useLiveRead((s) => devices(client, s)),
    task = useTask();
  const [deviceParams] = useSearchParams();
  const [id, select] = useState(deviceParams.get("id") || ""),
    [secret, setSecret] = useState<S["DeviceRegisterResponse"] | null>(null),
    [command, change] = useState<Command>({ action: "get_system_status" }),
    [review, setReview] = useState(false),
    [flow, setFlow] = useState("");
  const device = list.data?.find((d) => d.device_id === id);
  function update() {
    list.refresh();
  }
  return (
    <div className="workspace-grid">
      <Card>
        <h2>Registered devices</h2>
        <Resource state={list}>
          {(rows) => (
            <>
              {!rows.length && <p>No devices enrolled.</p>}
              {rows.map((d) => (
                <button
                  className="row"
                  key={d.device_id}
                  onClick={() => {
                    select(d.device_id);
                    setFlow("");
                  }}
                >
                  {d.device_name}
                  <span>{d.status}</span>
                </button>
              ))}
            </>
          )}
        </Resource>
        <Button className="ghost" onClick={update}>
          Refresh devices
        </Button>
      </Card>
      <Card>
        <h2>Enroll a device</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const name = String(new FormData(form).get("name")).trim();
            void task.run(async () => {
              const result = await client.request("post", "/devices/register", {
                body: { device_name: name },
              });
              setSecret(result);
              select(result.device_id);
              form.reset();
              update();
            });
          }}
        >
          <Field label="Device name" name="name" maxLength={200} />
          <Button disabled={task.busy}>Enroll device</Button>
        </form>
      </Card>
      {device && (
        <Card>
          <h2>{device.device_name}</h2>
          <p>
            {device.device_id} · {device.status}
          </p>
          <p>Last seen {date(device.last_seen)}</p>
          <Link to={"/workflows?device=" + encodeURIComponent(id)}>
            Device workflow history
          </Link>
          {!device.revoked_at && (
            <>
              <div className="toolbar">
                <Button
                  className="ghost"
                  disabled={task.busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Rotate the credential and disconnect this device?",
                      )
                    )
                      void task.run(async () => {
                        setSecret(
                          await client.request(
                            "post",
                            "/devices/{device_id}/rotate",
                            { params: { device_id: id } },
                          ),
                        );
                        update();
                      });
                  }}
                >
                  Rotate credential
                </Button>
                <Button
                  className="ghost"
                  disabled={task.busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Revoke this device permanently and disconnect its agent?",
                      )
                    )
                      void task.run(async () => {
                        await client.request("delete", "/devices/{device_id}", {
                          params: { device_id: id },
                        });
                        update();
                        return "Device revoked.";
                      });
                  }}
                >
                  Revoke device
                </Button>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setReview(true);
                }}
              >
                <CommandFields value={command} change={change} />
                <Button disabled={task.busy || device.status !== "online"}>
                  Review action
                </Button>
              </form>
            </>
          )}
          {flow && <WorkflowRef id={flow} />}
        </Card>
      )}
      <Card>
        <h2>Connect a Windows agent</h2>
        <p>
          On the enrolled computer, open a visible terminal in{" "}
          <code>desktop_agent</code> and run{" "}
          <code>python main.py --server DEVICE_ID</code> with the enrollment ID.
          Enter the credential at the hidden prompt. For a remote backend set{" "}
          <code>DESKBUDDY_WS_URL</code> to its trusted <code>wss://</code> agent
          endpoint. Each action needs visible local approval.
        </p>
      </Card>
      {task.feedback}
      {secret && (
        <Dialog title="Device credential" onClose={() => setSecret(null)}>
          <p>
            Enter this credential at the Windows agent’s hidden prompt. Closing
            this dialog clears it from this page.
          </p>
          <dl>
            <dt>Device ID</dt>
            <dd>{secret.device_id}</dd>
            <dt>One-time credential</dt>
            <dd>
              <code>{secret.device_token}</code>
            </dd>
          </dl>
          <Button onClick={() => setSecret(null)}>Done</Button>
        </Dialog>
      )}
      {review && device && (
        <Dialog title="Review device action" onClose={() => setReview(false)}>
          <p>
            {device.device_name} · {id}
          </p>
          <p>{commandText(command)}</p>
          <p>
            The agent must approve locally before execution. Screenshots stay on
            the device.
          </p>
          <Button onClick={() => setReview(false)}>Cancel</Button>{" "}
          <Button
            disabled={task.busy}
            onClick={() => {
              setReview(false);
              setFlow("");
              void task.run(async () => {
                try {
                  const r = (await client.request("post", "/command", {
                    body: { device_id: id, command },
                    idempotencyKey: crypto.randomUUID(),
                    timeoutMs: 65000,
                  })) as Submission;
                  setFlow(r.workflow_id);
                  return "Workflow status: " + label(r.workflow_status);
                } catch (e) {
                  const failure = receipt(e);
                  setFlow(failure.id || "");
                  return failure.message;
                }
              });
            }}
          >
            Submit action
          </Button>
        </Dialog>
      )}
    </div>
  );
}
const states = [
  "planning",
  "queued",
  "running",
  "succeeded",
  "failed",
  "denied",
  "cancelled",
  "interrupted",
  "outcome_unknown",
];
export function Workflows({ client }: { client: Client }) {
  const [params, set] = useSearchParams(),
    id = params.get("id") || "",
    target = params.get("device") || "",
    status = params.get("status") || "",
    offset = Math.max(0, Math.min(100000, Number(params.get("offset")) || 0));
  const list = useLiveRead(
    (s) =>
      client.request("get", "/workflows", {
        signal: s,
        query: {
          limit: 20,
          offset,
          ...(target ? { device_id: target } : {}),
          ...(status === "planning"
            ? { planning_only: "true" }
            : status
              ? { status }
              : {}),
        },
      }) as Promise<Flow[]>,
    params.toString(),
  );
  const detail = useLiveRead(
    (s) =>
      id
        ? (client.request("get", "/workflows/{workflow_id}", {
            params: { workflow_id: id },
            signal: s,
          }) as Promise<Detail>)
        : Promise.resolve(null),
    id,
  );
  const task = useTask();
  function filter(key: string, v: string) {
    const p = new URLSearchParams(params);
    if (key !== "offset") p.delete("offset");
    if (v) p.set(key, v);
    else p.delete(key);
    set(p);
  }
  return (
    <div className="workspace-stack">
      <Card>
        <div className="toolbar">
          <label className="field">
            Workflow status
            <select
              value={status}
              onChange={(e) => filter("status", e.target.value)}
            >
              <option value="">All statuses</option>
              {states.map((v) => (
                <option key={v} value={v}>
                  {label(v)}
                </option>
              ))}
            </select>
          </label>
          <Button
            className="ghost"
            onClick={() => {
              list.refresh();
              detail.refresh();
            }}
          >
            Refresh history
          </Button>
          {target && (
            <Button onClick={() => filter("device", "")}>
              Clear device filter
            </Button>
          )}
        </div>
        <Resource state={list}>
          {(rows) => (
            <>
              {rows.length === 0 && <p>No workflows match these filters.</p>}
              {rows.map((f) => (
                <button
                  className="row"
                  key={f.id}
                  onClick={() => filter("id", f.id)}
                >
                  <strong>{label(f.phase)}</strong> {date(f.created_at)}{" "}
                  <small>{f.id}</small>
                </button>
              ))}
              <div className="toolbar">
                <Button
                  className="ghost"
                  disabled={!offset}
                  onClick={() =>
                    filter("offset", String(Math.max(0, offset - 20)))
                  }
                >
                  Previous
                </Button>
                <Button
                  className="ghost"
                  disabled={rows.length < 20 || offset >= 100000}
                  onClick={() => filter("offset", String(offset + 20))}
                >
                  Next
                </Button>
              </div>
            </>
          )}
        </Resource>
      </Card>
      {id && (
        <Resource state={detail}>
          {(f) =>
            f && (
              <Card>
                <h2>Workflow details</h2>
                <p>
                  {f.id} · {label(f.phase)}
                </p>
                <p>Device {f.device_id}</p>
                <p>
                  Created {date(f.created_at)}
                  {f.finished_at && " · Finished " + date(f.finished_at)}
                </p>
                {f.error_code && <p>{label(f.error_code)}</p>}
                <h3>Step timeline</h3>
                {!f.steps.length && <p>No steps recorded.</p>}
                <ol>
                  {f.steps.map((s) => (
                    <li key={s.id}>
                      {label(s.action)} · {label(s.status)}{" "}
                      {s.error_code && label(s.error_code)}
                    </li>
                  ))}
                </ol>
                {f.can_cancel && (
                  <Button
                    disabled={task.busy}
                    onClick={() => {
                      if (
                        confirm("Cancel this workflow if it is still queued?")
                      )
                        void task.run(async () => {
                          try {
                            await client.request(
                              "delete",
                              "/workflows/{workflow_id}",
                              { params: { workflow_id: id } },
                            );
                          } finally {
                            detail.refresh();
                            list.refresh();
                          }
                        });
                    }}
                  >
                    Cancel queued workflow
                  </Button>
                )}
              </Card>
            )
          }
        </Resource>
      )}
      {task.feedback}
    </div>
  );
}
