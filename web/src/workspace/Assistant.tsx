import { useState } from "react";
import { Link } from "react-router-dom";
import { Client } from "../api/client";
import { Button, Card, Dialog, Notice } from "../ui";
import {
  commandText,
  devices,
  DeviceSelect,
  preferences,
  label,
  useRead,
  useTask,
  Resource,
  receipt,
  WorkflowRef,
  type S,
  type Submission,
} from "./data";
type Message = {
  id: string;
  role: "You" | "DeskBuddy";
  text: string;
  reply?: S["TurnResponse"];
  submitted?: string;
  workflow?: string;
};
type Thread = {
  id: string;
  title: string;
  messages: Message[];
  device: string;
  deviceChosen?: boolean;
  context?: string;
  proof?: string;
  proofUntil?: number;
};
function fresh(): Thread {
  return {
    id: crypto.randomUUID(),
    title: "New conversation",
    messages: [],
    device: "",
  };
}
export function recent(messages: Message[]) {
  let remaining = 2400;
  const window: string[] = [];
  for (const m of messages.slice(-6).reverse()) {
    if (!remaining) break;
    const text = m.text.slice(-remaining);
    window.unshift(text);
    remaining -= text.length;
  }
  return window;
}
export function Assistant({
  client,
  active,
}: {
  client: Client;
  active: boolean;
}) {
  const [threads, setThreads] = useState<Thread[]>(() => [fresh()]),
    [selected, select] = useState(""),
    [search, find] = useState(""),
    [draft, write] = useState(""),
    [share, setShare] = useState(false),
    [include, setInclude] = useState(false);
  const thread = threads.find((t) => t.id === selected) || threads[0],
    task = useTask(),
    [review, setReview] = useState<Message | null>(null);
  const list = useRead(
    (s) => (active ? devices(client, s) : Promise.resolve([])),
    String(active),
  );
  const defaults = useRead(
    async (signal) =>
      active
        ? (await preferences(client, signal)).notes.find(
            (n) => n.category === "device",
          )?.value || ""
        : "",
    String(active),
  );
  const matchingDevices = (list.data || []).filter(
    (d) =>
      !d.revoked_at &&
      (d.device_id === defaults.data || d.device_name === defaults.data),
  );
  const defaultDevice =
    matchingDevices.length === 1 ? matchingDevices[0].device_id : "";
  const target =
    thread.deviceChosen || thread.context ? thread.device : defaultDevice;
  function edit(fn: (t: Thread) => Thread, id = thread.id) {
    setThreads((rows) => rows.map((t) => (t.id === id ? fn(t) : t)));
  }
  function switchTo(id: string) {
    select(id);
    write("");
    setShare(false);
    setInclude(false);
    setReview(null);
  }
  function mark(id: string, status: string, workflow?: string, proof?: string) {
    edit((t) => ({
      ...t,
      proof: proof || t.proof,
      proofUntil: proof ? Date.now() + 295000 : t.proofUntil,
      messages: t.messages.map((m) =>
        m.id === id
          ? {
              ...m,
              submitted: status,
              workflow,
              reply: m.reply
                ? { ...m.reply, plan: null, schedule: null }
                : undefined,
            }
          : m,
      ),
    }));
  }
  async function send() {
    const message = draft.trim();
    if (!message) return;
    const id = thread.id;
    write("");
    setShare(false);
    setInclude(false);
    edit((t) => ({
      ...t,
      title: t.messages.length ? t.title : message.slice(0, 55),
      messages: [
        ...t.messages,
        { id: crypto.randomUUID(), role: "You", text: message },
      ],
    }));
    const reply = await client.request("post", "/assistant/turn", {
      body: {
        message,
        context: thread.context,
        device_id: target || null,
        result_context:
          thread.proof && thread.proofUntil && Date.now() < thread.proofUntil
            ? thread.proof
            : null,
        share_relevant_memories: share,
        recent_messages: include ? recent(thread.messages) : [],
      },
      timeoutMs: 65000,
    });
    edit(
      (t) => ({
        ...t,
        context: reply.context,
        device: reply.device_id || "",
        messages: [
          ...t.messages,
          {
            id: crypto.randomUUID(),
            role: "DeskBuddy",
            text: reply.answer,
            reply: { ...reply, context: "" },
          },
        ],
      }),
      id,
    );
  }
  async function submit(m: Message) {
    const r = m.reply;
    if (!r) return;
    setReview(null);
    mark(m.id, "Submitting");
    try {
      if (r.plan && r.device_id) {
        const result = (await client.request(
          "post",
          "/assistant/plans/submit",
          {
            body: { device_id: r.device_id, plan: r.plan },
            idempotencyKey: crypto.randomUUID(),
            timeoutMs: 300000,
          },
        )) as Submission;
        mark(
          m.id,
          "Workflow: " + label(result.workflow_status),
          result.workflow_id,
          result.result_context,
        );
      } else if (r.schedule) {
        await client.request("post", "/assistant/schedules", {
          body: r.schedule,
        });
        mark(m.id, "Schedule created");
      }
    } catch (e) {
      const f = receipt(e);
      mark(
        m.id,
        r.schedule
          ? "Check the agenda to verify whether this schedule was saved."
          : f.message,
        f.id || undefined,
      );
    }
  }
  return (
    <div className="chat-layout">
      <Card>
        <h2>Conversations</h2>
        <p>Only in this signed-in tab.</p>
        <Button
          disabled={task.busy}
          onClick={() => {
            const t = fresh();
            setThreads((v) => [t, ...v]);
            switchTo(t.id);
          }}
        >
          New conversation
        </Button>
        <label className="field">
          Search conversations
          <input
            type="search"
            value={search}
            onChange={(e) => find(e.target.value)}
          />
        </label>
        {threads
          .filter((t) =>
            (t.title + " " + t.messages.map((m) => m.text).join(" "))
              .toLowerCase()
              .includes(search.toLowerCase()),
          )
          .map((t) => (
            <button
              className="row"
              key={t.id}
              aria-current={t.id === thread.id ? "true" : undefined}
              disabled={task.busy}
              onClick={() => switchTo(t.id)}
            >
              {t.title}
            </button>
          ))}
      </Card>
      <Card>
        <h2>{thread.title}</h2>
        <div className="toolbar">
          <Button
            className="ghost"
            disabled={task.busy}
            onClick={() => {
              const name = prompt("Conversation title", thread.title)?.trim();
              if (name) edit((t) => ({ ...t, title: name.slice(0, 100) }));
            }}
          >
            Rename
          </Button>
          <Button
            className="ghost"
            disabled={task.busy}
            onClick={() => {
              if (!confirm("Delete this conversation from this tab?")) return;
              const remaining = threads.filter((t) => t.id !== thread.id);
              if (!remaining.length) remaining.push(fresh());
              setThreads(remaining);
              switchTo(remaining[0].id);
            }}
          >
            Delete conversation
          </Button>
        </div>
        {thread.context && (
          <button
            className="text-button"
            disabled={task.busy}
            onClick={() =>
              edit((t) => ({
                ...t,
                context: undefined,
                proof: undefined,
                deviceChosen: true,
              }))
            }
          >
            Reset conversation context
          </button>
        )}
        <div className="messages" aria-label="Conversation history">
          {thread.messages.map((m) => (
            <article key={m.id}>
              <strong>{m.role}</strong>
              <p>{m.text}</p>
              {m.role === "DeskBuddy" && (
                <button
                  className="text-button"
                  onClick={() =>
                    void task.run(async () => {
                      await navigator.clipboard.writeText(m.text);
                      return "Response copied.";
                    })
                  }
                >
                  Copy response
                </button>
              )}
              {m.reply?.memory_proposal && (
                <Link to="/memory">Review memory proposal</Link>
              )}
              {(m.reply?.plan || m.reply?.schedule) && !m.submitted && (
                <Button
                  disabled={
                    task.busy ||
                    !!(m.reply.plan && target !== m.reply.device_id)
                  }
                  onClick={() => setReview(m)}
                >
                  {m.reply.plan
                    ? "Review proposed plan"
                    : "Review proposed schedule"}
                </Button>
              )}
              {m.submitted && <Notice>{m.submitted}</Notice>}
              {m.workflow && <WorkflowRef id={m.workflow} />}
            </article>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void task.run(send);
          }}
        >
          <fieldset disabled={task.busy}>
            <Resource state={list}>
              {(items) => (
                <DeviceSelect
                  optional
                  items={items}
                  value={target}
                  change={(device) =>
                    edit((t) => ({
                      ...t,
                      device,
                      deviceChosen: true,
                      context: undefined,
                      proof: undefined,
                    }))
                  }
                />
              )}
            </Resource>
            <label className="field">
              Message
              <textarea
                required
                maxLength={2000}
                value={draft}
                onChange={(e) => write(e.target.value)}
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={share}
                onChange={(e) => setShare(e.target.checked)}
              />{" "}
              Share relevant saved memories with the provider for this turn
            </label>
            <label>
              <input
                type="checkbox"
                checked={include}
                onChange={(e) => setInclude(e.target.checked)}
              />{" "}
              Include recent conversation text for this turn
            </label>
            <Button disabled={task.busy || !draft.trim()}>
              {task.busy ? "Processing…" : "Send message"}
            </Button>
          </fieldset>
        </form>
        {task.feedback}
      </Card>
      {review?.reply && (
        <Dialog
          title={
            review.reply.plan
              ? "Review proposed plan"
              : "Review proposed schedule"
          }
          onClose={() => setReview(null)}
        >
          {review.reply.plan && (
            <>
              <p>
                Target:{" "}
                {
                  list.data?.find(
                    (d) => d.device_id === review.reply?.device_id,
                  )?.device_name
                }{" "}
                · {review.reply.device_id}
              </p>
              <ol>
                {review.reply.plan.steps.map((c, i) => (
                  <li key={i}>{commandText(c)}</li>
                ))}
              </ol>
              <p>
                Each step requires visible approval on this device. Search is
                limited to approved locations and screenshots stay local.
              </p>
            </>
          )}
          {review.reply.schedule && (
            <ScheduleSummary spec={review.reply.schedule} />
          )}
          <Button onClick={() => setReview(null)}>Cancel</Button>{" "}
          <Button
            disabled={task.busy}
            onClick={() => void task.run(() => submit(review))}
          >
            {review.reply.plan ? "Confirm plan submission" : "Create schedule"}
          </Button>
        </Dialog>
      )}
    </div>
  );
}
export function ScheduleSummary({ spec }: { spec: S["Specification"] }) {
  return (
    <>
      <p>
        {spec.label} · {label(spec.kind)}
      </p>
      <p>
        {spec.start} · {spec.zone} · {spec.recurrence} · interval{" "}
        {spec.interval}, {spec.count} occurrence(s)
      </p>
      {spec.command && (
        <p>
          {spec.device_id} · {commandText(spec.command)}. A due proposal needs a
          separate submission and local approval.
        </p>
      )}
    </>
  );
}
