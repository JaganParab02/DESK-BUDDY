import { describe, expect, it } from "vitest";
import { recent } from "./Assistant";
import { commandText, date } from "./data";
const messages = Array.from({ length: 8 }, (_, i) => ({
  id: String(i),
  role: "You" as const,
  text: "message " + i,
}));
describe("conversation context", () => {
  it("includes only the six most recent messages in order", () =>
    expect(recent(messages)).toEqual(messages.slice(-6).map((m) => m.text)));
  it("bounds the recent text window independently of the number of messages", () => {
    const window = recent(
      messages.map((m) => ({ ...m, text: m.id.repeat(1000) })),
    );
    expect(window.join("").length).toBe(2400);
    expect(window.map((t) => t.length)).toEqual([400, 1000, 1000]);
    expect(window[2]).toBe("7".repeat(1000));
  });
  it("describes file search arguments as plain text", () =>
    expect(commandText({ action: "search_file", query: "<report>" })).toContain(
      "<report>",
    ));
  it("treats naive server last-seen timestamps as UTC", () =>
    expect(date("2026-12-16T12:00:00")).toBe(date("2026-12-16T12:00:00Z")));
});
