import { describe, it, expect, vi } from "vitest";
import { Client, ApiError, explain } from "./client";
const json = (body: unknown) => Response.json(body);
function setup() {
  const fetcher = vi.fn<typeof fetch>(),
    expired = vi.fn(),
    client = new Client("http://localhost/api", expired, fetcher);
  return { fetcher, expired, client };
}
async function login(s: ReturnType<typeof setup>, name: string) {
  const token =
    "test." +
    btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 600 })) +
    ".test";
  s.fetcher
    .mockResolvedValueOnce(json({ access_token: token, token_type: "bearer" }))
    .mockResolvedValueOnce(json({ username: name }));
  const session = await s.client.signIn(
    name,
    "synthetic",
    new AbortController().signal,
  );
  expect(session.account.username).toBe(name);
  const calls = s.fetcher.mock.calls.slice(-2);
  expect(calls[0][1]?.body).toBeInstanceOf(URLSearchParams);
  expect(new Headers(calls[1][1]?.headers).get("Authorization")).toBe(
    "Bearer " + token,
  );
}
describe("API transport", () => {
  it.each([400, 401, 403, 404, 409, 422, 429, 500, 503])(
    "normalizes HTTP %s without echoing private responses",
    async (code) => {
      const s = setup();
      s.fetcher.mockResolvedValueOnce(
        new Response("private response", {
          status: code,
          headers: { "Retry-After": "9", "X-Workflow-ID": "flow" },
        }),
      );
      const err = await s.client.request("get", "/workflows").catch((e) => e);
      expect(err).toBeInstanceOf(ApiError);
      if (!(err instanceof ApiError)) throw Error("Unexpected error type");
      expect(err.status).toBe(code);
      expect(err.workflowId).toBe("flow");
      expect(explain(err)).not.toContain("private");
      if (code === 429) expect(explain(err)).toContain("9 seconds");
    },
  );
  it("carries pagination, encoded identifiers and correlation headers", async () => {
    const s = setup(),
      metadata = vi.fn();
    s.fetcher.mockResolvedValueOnce(
      new Response("{}", {
        headers: { "X-Workflow-ID": "flow", "X-Request-ID": "req" },
      }),
    );
    await s.client.request("get", "/workflows/{workflow_id}", {
      params: { workflow_id: "x/y" },
      query: { offset: 5, limit: 3 },
      metadata,
    });
    expect(String(s.fetcher.mock.calls[0][0])).toBe(
      "http://localhost/api/workflows/x%2Fy?offset=5&limit=3",
    );
    expect(metadata).toHaveBeenCalledWith({
      workflowId: "flow",
      requestId: "req",
    });
  });
  it("submits an uncertain mutation once", async () => {
    const s = setup();
    s.fetcher.mockRejectedValueOnce(new TypeError("network"));
    await expect(
      s.client.request("post", "/command/natural", {
        body: {
          device_id: "demo",
          text: "synthetic",
          continue_on_error: false,
        },
        idempotencyKey: "key",
      }),
    ).rejects.toThrow();
    expect(s.fetcher).toHaveBeenCalledTimes(1);
    expect(
      new Headers(s.fetcher.mock.calls[0][1]?.headers).get("Idempotency-Key"),
    ).toBe("key");
  });
  it("expires the active session and drops its authorization header", async () => {
    const s = setup();
    await login(s, "first");
    s.fetcher.mockResolvedValueOnce(new Response(null, { status: 401 }));
    await expect(s.client.request("get", "/auth/me")).rejects.toThrow();
    expect(s.expired).toHaveBeenCalledTimes(1);
    s.fetcher.mockResolvedValueOnce(json({}));
    await s.client.request("get", "/auth/policy");
    expect(
      new Headers(s.fetcher.mock.calls.at(-1)?.[1]?.headers).has(
        "Authorization",
      ),
    ).toBe(false);
  });
  it("discards late responses from an earlier account", async () => {
    const s = setup();
    await login(s, "first");
    let finish!: (r: Response) => void;
    s.fetcher.mockImplementationOnce(
      () =>
        new Promise((r) => {
          finish = r;
        }),
    );
    const old = s.client.request("get", "/auth/me");
    await login(s, "second");
    finish(new Response(null, { status: 401 }));
    await expect(old).rejects.toMatchObject({ name: "AbortError" });
    expect(s.expired).not.toHaveBeenCalled();
  });
  it("handles caller cancellation and deadlines", async () => {
    const s = setup();
    const ac = new AbortController();
    ac.abort();
    s.fetcher.mockResolvedValueOnce(json({}));
    await expect(
      s.client.request("get", "/auth/me", { signal: ac.signal }),
    ).rejects.toMatchObject({ name: "AbortError" });
    const spy = vi
      .spyOn(AbortSignal, "timeout")
      .mockReturnValue(
        AbortSignal.abort(new DOMException("deadline", "TimeoutError")),
      );
    try {
      s.fetcher.mockResolvedValueOnce(json({}));
      const error = await s.client.request("get", "/auth/me").catch((e) => e);
      expect(explain(error)).toContain("timed out");
    } finally {
      spy.mockRestore();
    }
  });
  it("rejects plaintext remote APIs and embedded credentials", () => {
    for (const base of ["http://example.com", "https://user:pass@example.com"])
      expect(() => new Client(base, vi.fn())).toThrow();
  });
});
