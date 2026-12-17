import { describe, expect, it } from "vitest";

import { formatBytes, formatDuration, formatRelative, toApiError } from "@/lib/utils";

describe("toApiError", () => {
  it("extracts the structured API error message", () => {
    const error = {
      response: { data: { error: { message: "Question must not be empty." } } },
    };
    expect(toApiError(error)).toBe("Question must not be empty.");
  });

  it("supports a plain string error field", () => {
    const error = { response: { data: { error: "Ticket not found." } } };
    expect(toApiError(error)).toBe("Ticket not found.");
  });

  it("falls back to a FastAPI detail string", () => {
    const error = { response: { data: { detail: "Could not validate credentials" } } };
    expect(toApiError(error)).toBe("Could not validate credentials");
  });

  it("falls back to the error message", () => {
    expect(toApiError(new Error("Network Error"))).toBe("Network Error");
  });

  it("uses the provided fallback for unknown shapes", () => {
    expect(toApiError({}, "Upload failed.")).toBe("Upload failed.");
    expect(toApiError(null, "Upload failed.")).toBe("Upload failed.");
  });
});

describe("formatters", () => {
  it("formats bytes across units", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(formatBytes(0)).toBe("—");
  });

  it("formats a duration into compact units", () => {
    expect(formatDuration(45)).toBe("<1m");
    expect(formatDuration(300)).toBe("5m");
    expect(formatDuration(5400)).toBe("1h 30m");
    expect(formatDuration(90000)).toBe("1d 1h");
    expect(formatDuration(null)).toBe("—");
  });

  it("describes past and future timestamps relatively", () => {
    const past = new Date(Date.now() - 5 * 60_000).toISOString();
    expect(formatRelative(past)).toBe("5 minutes ago");

    const future = new Date(Date.now() + 2 * 3600_000).toISOString();
    expect(formatRelative(future)).toBe("in 2 hours");

    expect(formatRelative(null)).toBe("—");
    expect(formatRelative("not-a-date")).toBe("—");
  });
});