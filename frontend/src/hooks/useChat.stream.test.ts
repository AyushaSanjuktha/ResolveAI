import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";

import { streamAnswer } from "@/hooks/useChat";
import { setToken } from "@/api/client";

/** Builds a ReadableStream of SSE bytes from a list of event objects. */
function sseStream(events: unknown[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  const payload = events
    .map((event) => `data: ${JSON.stringify(event)}\n\n`)
    .join("");
  return new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(payload));
      controller.close();
    },
  });
}

describe("streamAnswer", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    setToken("a.b.c");
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    localStorage.clear();
  });

  it("parses start, step, and answer events", async () => {
    const answer = {
      conversation_id: "conv-1",
      message_id: "msg-1",
      answer: "Twelve days of casual leave [1].",
      outcome: "answered",
      citations: [{ document_title: "Policy.txt" }],
    };
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      body: sseStream([
        { type: "start", conversation_id: "conv-1" },
        { type: "step", data: { node: "retrieve", status: "ok" } },
        { type: "answer", data: answer },
      ]),
    }) as unknown as typeof fetch;

    const steps: unknown[] = [];
    const result = await streamAnswer(
      { question: "How many casual leave days?" },
      { onStep: (step) => steps.push(step) },
    );

    expect(result).toEqual(answer);
    expect(steps).toEqual([{ node: "retrieve", status: "ok" }]);
  });

  it("sends the token in the Authorization header", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      body: sseStream([{ type: "answer", data: { answer: "ok" } }]),
    }) as unknown as typeof fetch;

    await streamAnswer({ question: "hi" });

    const call = (globalThis.fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(call[1].headers.Authorization).toBe("Bearer a.b.c");
    expect(JSON.parse(call[1].body)).toEqual({ question: "hi" });
  });

  it("throws when the server responds with an error status", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      body: null,
    }) as unknown as typeof fetch;

    await expect(streamAnswer({ question: "hi" })).rejects.toThrow(/status 500/);
  });

  it("throws when an error event arrives mid-stream", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      body: sseStream([{ type: "error", detail: "Retrieval failed" }]),
    }) as unknown as typeof fetch;

    await expect(streamAnswer({ question: "hi" })).rejects.toThrow("Retrieval failed");
  });

  it("throws when the stream ends without an answer", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      body: sseStream([{ type: "start" }, { type: "step", data: {} }]),
    }) as unknown as typeof fetch;

    await expect(streamAnswer({ question: "hi" })).rejects.toThrow(/without an answer/);
  });

  it("handles events split across network chunks", async () => {
    const encoder = new TextEncoder();
    const full = [
      { type: "start", conversation_id: "c" },
      { type: "answer", data: { answer: "split test" } },
    ]
      .map((event) => `data: ${JSON.stringify(event)}\n\n`)
      .join("");
    const cut = Math.floor(full.length / 2);

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      body: new ReadableStream({
        start(controller) {
          controller.enqueue(encoder.encode(full.slice(0, cut)));
          controller.enqueue(encoder.encode(full.slice(cut)));
          controller.close();
        },
      }),
    }) as unknown as typeof fetch;

    const result = await streamAnswer({ question: "hi" });
    expect(result).toEqual({ answer: "split test" });
  });
});