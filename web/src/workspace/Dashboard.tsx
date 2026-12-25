import {
  AudioLines,
  Monitor,
  ListTree,
  CalendarDays,
  Bell,
  Brain,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Client } from "../api/client";
import { Button, Card } from "../ui";
import {
  date,
  devices,
  flowLink,
  label,
  policy,
  Resource,
  schedules,
  useLiveRead,
  type Flow,
} from "./data";
export function Dashboard({ client }: { client: Client }) {
  const dev = useLiveRead((s) => devices(client, s)),
    flows = useLiveRead(
      (s) =>
        client.request("get", "/workflows", {
          signal: s,
          query: { limit: 5 },
        }) as Promise<Flow[]>,
    ),
    agenda = useLiveRead((s) => schedules(client, s)),
    inbox = useLiveRead((s) =>
      client.request("get", "/assistant/schedules/inbox", {
        signal: s,
        query: { limit: 5 },
      }),
    ),
    mem = useLiveRead((s) => policy(client, s)),
    notes = useLiveRead((s) =>
      client.request("get", "/assistant/memory", { signal: s }),
    ),
    provider = useLiveRead((s) =>
      client.request("get", "/assistant/status", { signal: s }),
    );
  function refresh() {
    for (const resource of [dev, flows, agenda, inbox, mem, notes, provider])
      resource.refresh();
  }
  return (
    <section>
      <div className="toolbar">
        <h2>Dashboard</h2>
        <Button className="ghost" onClick={refresh}>
          Refresh dashboard
        </Button>
      </div>
      <p>Snapshot {dev.stamp || "loading"}. Refresh for current activity.</p>
      <div className="workspace-grid">
        <Card>
          <h3 className="dashboard-title">
            <AudioLines size={20} />
            Assistant
          </h3>
          <Resource state={provider}>
            {(v) => (
              <p>
                {v.provider} ·{" "}
                {v.configured
                  ? "Provider configured"
                  : "Provider configuration incomplete"}
                . Live inference is checked on a turn.
              </p>
            )}
          </Resource>
          <Link to="/assistant">Open assistant</Link>
        </Card>
        <Card>
          <h3 className="dashboard-title">
            <Monitor size={20} />
            Registered devices
          </h3>
          <Resource state={dev}>
            {(rows) => (
              <p>
                {rows.length} enrolled ·{" "}
                {rows.filter((d) => d.status === "online").length} online ·{" "}
                {rows.filter((d) => d.status === "offline").length} offline ·{" "}
                {rows.filter((d) => d.revoked_at).length} revoked
              </p>
            )}
          </Resource>
          <Link to="/devices">Manage devices</Link>
        </Card>
        <Card>
          <h3 className="dashboard-title">
            <ListTree size={20} />
            Recent workflows
          </h3>
          <Resource state={flows}>
            {(rows) =>
              rows.length ? (
                <ul>
                  {rows.map((f) => (
                    <li key={f.id}>
                      <Link to={flowLink(f.id)}>
                        {label(f.phase)} · {date(f.created_at)}
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No workflows recorded.</p>
              )
            }
          </Resource>
          <Link to="/workflows">View workflows</Link>
        </Card>
        <Card>
          <h3 className="dashboard-title">
            <CalendarDays size={20} />
            Upcoming schedules
          </h3>
          <Resource state={agenda}>
            {(rows) => {
              const upcoming = rows
                .filter((s) => s.state === "active")
                .sort((a, b) => a.next_at.localeCompare(b.next_at))
                .slice(0, 5);
              return upcoming.length ? (
                <ul>
                  {upcoming.map((s) => (
                    <li key={s.id}>
                      <Link to={"/schedules?id=" + s.id}>
                        {s.specification.label} · {date(s.next_at)}
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No active schedules.</p>
              );
            }}
          </Resource>
          <Link to="/schedules">Open agenda</Link>
        </Card>
        <Card>
          <h3 className="dashboard-title">
            <Bell size={20} />
            Needs attention
          </h3>
          <Resource state={notes}>
            {(rows) => (
              <Link to="/memory">
                {rows.filter((n) => n.pending).length} memory proposals to
                review
              </Link>
            )}
          </Resource>
          <Resource state={inbox}>
            {(rows) => (
              <>
                {rows.map((r) => (
                  <p key={r.schedule_id + r.due_at}>
                    <Link to={"/schedules?id=" + r.schedule_id}>
                      {r.label} · {label(r.outcome)}
                    </Link>
                  </p>
                ))}
                {!rows.length && <p>Your reminder inbox is empty.</p>}
              </>
            )}
          </Resource>
        </Card>
        <Card>
          <h3 className="dashboard-title">
            <Brain size={20} />
            Memory status
          </h3>
          <Resource state={mem}>
            {(v) => (
              <p>
                {v.enabled ? "Enabled" : "Disabled"} · {v.retention_days}-day
                retention
              </p>
            )}
          </Resource>
          <Link to="/memory">Manage memories</Link>
        </Card>
      </div>
    </section>
  );
}
