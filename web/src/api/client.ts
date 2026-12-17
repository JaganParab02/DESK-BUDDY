import type { components, paths } from "./schema";

export type Account = components["schemas"]["Account"];
export type UserCreate = components["schemas"]["UserCreate"];
type Token = components["schemas"]["TokenResponse"];
type Method = "get" | "post" | "put" | "delete";
type Endpoints<M extends Method> = {
  [P in keyof paths]: paths[P][M] extends undefined ? never : P;
}[keyof paths];
type Payload<O> = O extends { requestBody: { content: infer C } }
  ? C extends { "application/json": infer B }
    ? { body: B }
    : { body: URLSearchParams }
  : { body?: never };
type Options = {
  timeoutMs?: number;
  signal?: AbortSignal;
  query?: Record<string, string | number>;
  params?: Record<string, string>;
  idempotencyKey?: string;
  metadata?: (headers: {
    workflowId: string | null;
    requestId: string | null;
  }) => void;
};
type ResponseBody<O> = O extends { responses: infer R }
  ? {
      [K in keyof R]: K extends 200 | 201 | 202
        ? R[K] extends { content: { "application/json": infer T } }
          ? T
          : unknown
        : never;
    }[keyof R]
  : unknown;
const messages: Record<number, string> = {
  400: "Check your request.",
  401: "Sign in again or check your credentials.",
  403: "Your account cannot perform this operation.",
  404: "This resource is unavailable.",
  409: "This request conflicts with existing data.",
  422: "Check the values you entered.",
  429: "Too many requests. Please wait before trying again.",
  500: "The server could not complete this request.",
  503: "The backend is unavailable.",
};
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly retryAfter: string | null = null,
    readonly workflowId: string | null = null,
  ) {
    super(messages[status] ?? "The request could not be completed.");
  }
}
export class Client {
  private token = "";
  private scope = new AbortController();
  constructor(
    readonly base: string,
    private expired: () => void,
    private transport: typeof fetch = (...args) => fetch(...args),
  ) {
    const url = new URL(
      base,
      globalThis.location?.origin ?? "http://localhost",
    );
    if (
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      !(
        url.protocol === "https:" ||
        (url.protocol === "http:" &&
          ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))
      )
    )
      throw Error("Use HTTPS or a loopback development API.");
    this.base = url.href.replace(/\/$/, "");
  }
  reset() {
    this.scope.abort();
    this.scope = new AbortController();
    this.token = "";
  }
  async request<M extends Method, P extends Endpoints<M>>(
    method: M,
    path: P,
    ...args: NonNullable<paths[P][M]> extends { requestBody: unknown }
      ? [Options & Payload<NonNullable<paths[P][M]>>]
      : [(Options & { body?: never })?]
  ): Promise<ResponseBody<NonNullable<paths[P][M]>>> {
    const options: Options & { body?: unknown } = args[0] ?? {};
    const pathname = path.replace(/\{([^}]+)\}/g, (_, name: string) => {
      const v = options.params?.[name];
      if (!v || v === "." || v === "..")
        throw Error("Missing or invalid path parameter");
      return encodeURIComponent(v);
    });
    const url = new URL(this.base + pathname);
    for (const [key, value] of Object.entries(options.query ?? {}))
      url.searchParams.set(key, String(value));
    const scope = this.scope,
      token = this.token;
    const headers = new Headers({ Accept: "application/json" });
    if (token) headers.set("Authorization", "Bearer " + token);
    if (options.idempotencyKey)
      headers.set("Idempotency-Key", options.idempotencyKey);
    let body: BodyInit | undefined;
    if (options.body instanceof URLSearchParams) body = options.body;
    else if (options.body !== undefined) {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(options.body);
    }
    const signal = AbortSignal.any([
      scope.signal,
      AbortSignal.timeout(options.timeoutMs ?? 12000),
      ...(options.signal ? [options.signal] : []),
    ]);
    const response = await this.transport(url, {
      method: method.toUpperCase(),
      headers,
      body,
      signal,
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
      referrerPolicy: "no-referrer",
    });
    signal.throwIfAborted();
    options.metadata?.({
      workflowId: response.headers.get("X-Workflow-ID"),
      requestId: response.headers.get("X-Request-ID"),
    });
    if (!response.ok) {
      if (response.status === 401 && token && scope === this.scope) {
        this.reset();
        this.expired();
      }
      throw new ApiError(
        response.status,
        response.headers.get("Retry-After"),
        response.headers.get("X-Workflow-ID"),
      );
    }
    const data = response.status === 204 ? undefined : await response.json();
    signal.throwIfAborted();
    return data;
  }
  async signIn(username: string, password: string, signal: AbortSignal) {
    this.reset();
    const scope = this.scope;
    const reply: Token = await this.request("post", "/auth/login", {
      body: new URLSearchParams({ username, password }),
      signal,
    });
    if (
      typeof reply?.access_token !== "string" ||
      reply.token_type !== "bearer"
    )
      throw Error("Unexpected sign-in response");
    scope.signal.throwIfAborted();
    signal.throwIfAborted();
    this.token = reply.access_token;
    try {
      const account = await this.request("get", "/auth/me", { signal });
      const part = this.token
        .split(".")[1]
        .replace(/-/g, "+")
        .replace(/_/g, "/");
      const expires = Number(JSON.parse(atob(part)).exp) * 1000;
      if (
        !Number.isFinite(expires) ||
        expires <= Date.now() ||
        typeof account?.username !== "string"
      )
        throw Error("Session expired");
      return { account, expires };
    } catch (e) {
      if (scope === this.scope) this.reset();
      throw e;
    }
  }
  register(body: UserCreate, signal: AbortSignal) {
    return this.request("post", "/auth/register", { body, signal });
  }
  async logout() {
    const scope = this.scope;
    try {
      await this.request("post", "/auth/logout");
    } finally {
      if (scope === this.scope) this.reset();
    }
  }
}
export function explain(e: unknown) {
  if (e instanceof ApiError)
    return (
      e.message +
      (e.status === 429 && e.retryAfter && /^\d+$/.test(e.retryAfter)
        ? " Retry in " + e.retryAfter + " seconds."
        : "")
    );
  return e instanceof DOMException && e.name === "TimeoutError"
    ? "The request timed out."
    : "Could not reach DeskBuddy. Check your connection and try again.";
}
