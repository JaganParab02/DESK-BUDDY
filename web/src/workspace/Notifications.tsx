import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Client } from "../api/client";
import { Button, Card } from "../ui";
import { type S, date, Resource, useLiveRead, useTask } from "./data";

const groups = ["workflow", "device", "credential", "schedule"] as const;
type Entry = S["NotificationEntry"];
function load(client: Client, offset: number, signal: AbortSignal) {
  return client.request("get", "/notifications", {
    query: { offset },
    signal,
  });
}
function destination(n: Entry) {
  const group = n.category.split(".")[0];
  const route =
    group === "workflow"
      ? "workflows"
      : group === "schedule"
        ? "schedules"
        : "devices";
  return "/" + route + "?id=" + encodeURIComponent(n.resource);
}
export function useNotifications(client: Client) {
  const feed = useLiveRead((s) => load(client, 0, s));
  const [enabled, setEnabled] = useState(false);
  const previous = useRef<Set<string> | null>(null);
  const native = useRef<Notification | null>(null);
  useEffect(() => {
    if (!enabled || !feed.data) return;
    const entries = feed.data.items;
    const unseen =
      previous.current &&
      entries.filter((n) => !n.read && !previous.current!.has(n.id));
    previous.current = new Set(
      [...(previous.current || []), ...entries.map((n) => n.id)].slice(-128),
    );
    if (!unseen?.length || Notification.permission !== "granted") return;
    try {
      native.current?.close();
      native.current = new Notification(
        unseen.length === 1 ? unseen[0].title : "New DeskBuddy notifications",
        {
          body: "Open the notification center to review.",
          tag: "deskbuddy-activity",
        },
      );
    } catch {
      setEnabled(false);
    }
  }, [enabled, feed.data]);
  useEffect(
    () => () => {
      native.current?.close();
    },
    [],
  );
  async function toggle() {
    if (enabled) {
      native.current?.close();
      setEnabled(false);
      return;
    }
    if (!("Notification" in window) || !window.isSecureContext)
      return "Browser alerts are unavailable here. Use the notification center.";
    if ((await Notification.requestPermission()) !== "granted")
      return "Browser alerts are unavailable. In-app notifications remain available.";
    previous.current = null;
    setEnabled(true);
    return "Browser alerts enabled for this signed-in tab.";
  }
  return { feed, enabled, toggle };
}
export function NotificationCenter({
  client,
  state,
}: {
  client: Client;
  state: ReturnType<typeof useNotifications>;
}) {
  const [offset, page] = useState(0),
    task = useTask();
  const older = useLiveRead(
    (s) => (offset ? load(client, offset, s) : Promise.resolve(null)),
    String(offset),
  );
  const current = offset ? older : state.feed;
  function refresh() {
    state.feed.refresh();
    if (offset) older.refresh();
  }
  return (
    <div className="workspace-stack">
      <Card>
        <h2>Recent notifications</h2>
        <p>Retained for 30 days. Updates refresh while this tab is open.</p>
        <div className="toolbar">
          <Button className="ghost" onClick={refresh}>
            Refresh notifications
          </Button>
          <Button
            disabled={task.busy || !state.feed.data?.unread}
            onClick={() =>
              void task.run(async () => {
                await client.request("post", "/notifications/read-all");
                refresh();
              })
            }
          >
            Mark all as read
          </Button>
        </div>
        <Resource state={current}>
          {(data) =>
            data && (
              <>
                <p>{data.unread} unread</p>
                {!data.items.length && <p>No notifications on this page.</p>}
                {data.items.map((n) => (
                  <article className="item" key={n.id}>
                    <h3>{n.title}</h3>
                    <p>
                      {date(n.timestamp)} · {n.read ? "Read" : "Unread"}
                    </p>
                    <p>{n.description}</p>
                    <div className="toolbar">
                      <Link to={destination(n)}>Open related resource</Link>
                      {!n.read && (
                        <Button
                          className="ghost"
                          disabled={task.busy}
                          onClick={() =>
                            void task.run(async () => {
                              await client.request(
                                "post",
                                "/notifications/{identity}/read",
                                { params: { identity: n.id } },
                              );
                              refresh();
                            })
                          }
                        >
                          Mark as read
                        </Button>
                      )}
                    </div>
                  </article>
                ))}
                <div className="toolbar">
                  <Button disabled={!offset} onClick={() => page(offset - 20)}>
                    Previous page
                  </Button>
                  <Button
                    disabled={!data.more}
                    onClick={() => page(offset + 20)}
                  >
                    Next page
                  </Button>
                </div>
              </>
            )
          }
        </Resource>
      </Card>
      <Card>
        <h2>Notification preferences</h2>
        <p>Choose which future events appear in your center.</p>
        <Resource state={state.feed}>
          {(f) => (
            <form
              key={f.muted.slice().sort().join(",")}
              onSubmit={(e) => {
                e.preventDefault();
                const data = new FormData(e.currentTarget);
                void task.run(async () => {
                  await client.request("put", "/notifications/preferences", {
                    body: { muted: groups.filter((g) => !data.has(g)) },
                  });
                  refresh();
                  return "Notification preferences saved.";
                });
              }}
            >
              {groups.map((g) => (
                <label key={g}>
                  <input
                    type="checkbox"
                    name={g}
                    defaultChecked={!f.muted.includes(g)}
                  />{" "}
                  {g}
                </label>
              ))}
              <Button disabled={task.busy}>
                Save notification preferences
              </Button>
            </form>
          )}
        </Resource>
        <Button
          className="ghost"
          disabled={task.busy}
          onClick={() => void task.run(state.toggle)}
        >
          {state.enabled ? "Disable browser alerts" : "Enable browser alerts"}
        </Button>
      </Card>
      {task.feedback}
    </div>
  );
}
