import { useState } from "react";
import { Link } from "react-router-dom";
import { Client } from "../api/client";
import { Button, Card, Field, Select } from "../ui";
import {
  categories,
  date,
  devices,
  policy,
  preferences,
  useRead,
  Resource,
  useTask,
  type S,
} from "./data";
export function Memory({ client }: { client: Client }) {
  const task = useTask(),
    [query, setQuery] = useState(""),
    [search, find] = useState(""),
    [editing, edit] = useState<S["StoredNote"] | null>(null);
  const rules = useRead((s) => policy(client, s)),
    list = useRead(
      (s) =>
        query
          ? client.request("post", "/assistant/memory/search", {
              body: { text: query },
              signal: s,
            })
          : client.request("get", "/assistant/memory", { signal: s }),
      query,
    );
  function refresh() {
    list.refresh();
    rules.refresh();
  }
  return (
    <div className="workspace-stack">
      <Card>
        <h2>Memory policy</h2>
        <p>
          Conversation history lives in this tab. Saved memories belong to your
          account. Sharing selected memories with a provider requires your
          consent on each turn. Deleting a memory removes the active record.
          Backups and earlier provider copies have separate lifecycles.
        </p>
        <Resource state={rules}>
          {(r) => (
            <form
              key={String(r.enabled) + r.retention_days}
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void task.run(async () => {
                  await client.request("put", "/assistant/memory/settings", {
                    body: {
                      enabled: f.has("enabled"),
                      retention_days: Number(f.get("days")),
                    },
                  });
                  refresh();
                  return "Memory policy saved.";
                });
              }}
            >
              <label>
                <input
                  type="checkbox"
                  name="enabled"
                  defaultChecked={r.enabled}
                />{" "}
                Enable persistent memory
              </label>
              <Field
                label="Retention days"
                type="number"
                min={1}
                max={365}
                defaultValue={r.retention_days}
                name="days"
              />
              <Button disabled={task.busy}>Save memory policy</Button>
            </form>
          )}
        </Resource>
      </Card>
      <Card>
        <h2>{editing ? "Edit memory" : "Create memory"}</h2>
        <form
          key={editing?.id || "new"}
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget,
              f = new FormData(form),
              body = {
                category: f.get("category") as S["Note"]["category"],
                value: String(f.get("value")),
                importance: Number(f.get("importance")),
              };
            void task.run(async () => {
              if (editing)
                await client.request("put", "/assistant/memory/{identity}", {
                  params: { identity: editing.id },
                  body,
                });
              else await client.request("post", "/assistant/memory", { body });
              edit(null);
              form.reset();
              list.refresh();
              return "Memory saved.";
            });
          }}
        >
          <label className="field">
            Category
            <select name="category" defaultValue={editing?.category || "fact"}>
              {categories.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <Field
            label="Short descriptive label"
            name="value"
            maxLength={160}
            defaultValue={editing?.value}
          />
          <Field
            label="Importance"
            name="importance"
            type="number"
            min={1}
            max={5}
            defaultValue={editing?.importance || 3}
          />
          <div className="toolbar">
            <Button disabled={task.busy || (!editing && !rules.data?.enabled)}>
              Save memory
            </Button>
            {editing && (
              <Button
                type="button"
                className="ghost"
                onClick={() => edit(null)}
              >
                Cancel edit
              </Button>
            )}
          </div>
        </form>
      </Card>
      <Card>
        <h2>Saved memories and proposals</h2>
        <form
          className="toolbar"
          onSubmit={(e) => {
            e.preventDefault();
            setQuery(search.trim());
          }}
        >
          <label className="field">
            Search saved memories
            <input
              type="search"
              maxLength={256}
              value={search}
              onChange={(e) => find(e.target.value)}
            />
          </label>
          <Button>Search</Button>
          <Button
            type="button"
            className="ghost"
            onClick={() => {
              setQuery("");
              find("");
              list.refresh();
            }}
          >
            Show all
          </Button>
        </form>
        <Resource state={list}>
          {(rows) => (
            <>
              {!rows.length && <p>No matching memories.</p>}
              {rows.map((n) => (
                <article className="item" key={n.id}>
                  <h3>{n.value}</h3>
                  <p>
                    {n.category} · {n.pending ? "Pending review" : "Saved"} ·
                    Importance {n.importance}
                  </p>
                  <p>
                    Created {date(n.created_at)} · Updated {date(n.updated_at)}{" "}
                    · Expires {date(n.expires_at)}
                  </p>
                  <div className="toolbar">
                    <Button
                      className="ghost"
                      disabled={task.busy}
                      onClick={() => edit(n)}
                    >
                      Edit
                    </Button>
                    {n.pending && (
                      <Button
                        disabled={task.busy || !rules.data?.enabled}
                        onClick={() =>
                          void task.run(async () => {
                            await client.request(
                              "post",
                              "/assistant/memory/{identity}/accept",
                              { params: { identity: n.id } },
                            );
                            list.refresh();
                          })
                        }
                      >
                        Accept proposal
                      </Button>
                    )}
                    <Button
                      className="ghost"
                      disabled={task.busy}
                      onClick={() => {
                        if (confirm("Remove this memory from your account?"))
                          void task.run(async () => {
                            await client.request(
                              "delete",
                              "/assistant/memory/{identity}",
                              { params: { identity: n.id } },
                            );
                            edit(null);
                            list.refresh();
                          });
                      }}
                    >
                      {n.pending ? "Reject proposal" : "Delete memory"}
                    </Button>
                  </div>
                </article>
              ))}
            </>
          )}
        </Resource>
        <div className="toolbar">
          <Button
            className="ghost"
            disabled={task.busy}
            onClick={() =>
              void task.run(async () => {
                const notes = await client.request(
                  "get",
                  "/assistant/memory/export",
                );
                const url = URL.createObjectURL(
                  new Blob([JSON.stringify(notes, null, 2)], {
                    type: "application/json",
                  }),
                );
                const a = document.createElement("a");
                a.href = url;
                a.download = "deskbuddy-memories.json";
                a.click();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
                return "Export requested.";
              })
            }
          >
            Export memories
          </Button>
          <Button
            className="ghost"
            disabled={task.busy}
            onClick={() => {
              if (
                confirm(
                  "Clear all active memories and pending proposals from this account?",
                )
              )
                void task.run(async () => {
                  await client.request("delete", "/assistant/memory");
                  edit(null);
                  list.refresh();
                  return "Memories cleared.";
                });
            }}
          >
            Clear all memories
          </Button>
        </div>
      </Card>
      {task.feedback}
    </div>
  );
}
export function SettingsPage({
  client,
  name,
  theme,
  change,
}: {
  client: Client;
  name: string;
  theme: string;
  change: (v: string) => void;
}) {
  const task = useTask(),
    prefs = useRead((s) => preferences(client, s)),
    dev = useRead((s) => devices(client, s)),
    provider = useRead((s) =>
      client.request("get", "/assistant/status", { signal: s }),
    );
  return (
    <div className="workspace-grid">
      <Card>
        <h2>Account</h2>
        <p>Signed in as {name}</p>
        <Select value={theme} onChange={change} />
      </Card>
      <Card>
        <h2>Provider configuration</h2>
        <Resource state={provider}>
          {(p) => (
            <p>
              {p.provider} ·{" "}
              {p.configured ? "Configured" : "Configuration incomplete"}.
              Reachability is checked when you send a message.
            </p>
          )}
        </Resource>
      </Card>
      <Card>
        <h2>Saved preferences</h2>
        <p>
          These account memories follow your retention policy. Language and
          response preferences can be shared with the provider on an individual
          turn.
        </p>
        <Resource state={prefs}>
          {({ settings, notes }) => (
            <>
              {!settings.enabled && <p>Enable memory to save preferences.</p>}
              {(["language", "length", "timezone", "device"] as const).map(
                (category) => {
                  const current = notes.find((n) => n.category === category),
                    title = {
                      language: "Language",
                      length: "Response length",
                      timezone: "Timezone",
                      device: "Default device",
                    }[category];
                  return (
                    <form
                      className="toolbar"
                      key={category + (current?.updated_at || "")}
                      onSubmit={(e) => {
                        e.preventDefault();
                        const value = String(
                          new FormData(e.currentTarget).get("value"),
                        ).trim();
                        void task.run(async () => {
                          const body = { category, value, importance: 5 };
                          if (current)
                            await client.request(
                              "put",
                              "/assistant/memory/{identity}",
                              { params: { identity: current.id }, body },
                            );
                          else
                            await client.request("post", "/assistant/memory", {
                              body,
                            });
                          prefs.refresh();
                          return title + " saved.";
                        });
                      }}
                    >
                      {category === "device" ? (
                        <label className="field">
                          {title}
                          <select
                            name="value"
                            defaultValue={current?.value || ""}
                            required
                          >
                            <option value="">Choose device</option>
                            {dev.data
                              ?.filter((d) => !d.revoked_at)
                              .map((d) => (
                                <option value={d.device_id} key={d.device_id}>
                                  {d.device_name}
                                </option>
                              ))}
                          </select>
                        </label>
                      ) : (
                        <Field
                          label={title}
                          name="value"
                          defaultValue={current?.value}
                          maxLength={160}
                        />
                      )}
                      <Button disabled={!settings.enabled || task.busy}>
                        Save {title.toLowerCase()}
                      </Button>
                    </form>
                  );
                },
              )}
            </>
          )}
        </Resource>
      </Card>
      <Card>
        <h2>Memory and privacy</h2>
        <p>
          Chats clear when the session ends. Provider memory sharing starts off
          for every turn. Review, export or erase saved memories in your
          account.
        </p>
        <Link to="/memory">Manage memory and retention</Link>
      </Card>
      {task.feedback}
    </div>
  );
}
