import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Standardised error extraction from any thrown value. */
export function toApiError(error: unknown, fallback = "Something went wrong"): string {
  if (typeof error === "string") return error;
  if (error && typeof error === "object") {
    const anyError = error as {
      message?: unknown;
      response?: { data?: { error?: { message?: string } | string; detail?: string } };
    };
    const apiMessage = anyError.response?.data?.error;
    if (typeof apiMessage === "string" && apiMessage) return apiMessage;
    if (
      apiMessage &&
      typeof apiMessage === "object" &&
      typeof apiMessage.message === "string" &&
      apiMessage.message
    ) {
      return apiMessage.message;
    }
    const detail = anyError.response?.data?.detail;
    if (typeof detail === "string" && detail) return detail;
    if (typeof anyError.message === "string" && anyError.message) return anyError.message;
  }
  return fallback;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatRelative(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const diffMs = date.getTime() - Date.now();
  const absMs = Math.abs(diffMs);

  const MINUTE_MS = 60_000;
  const HOUR_MS = 3_600_000;
  const DAY_MS = 86_400_000;

  if (absMs < MINUTE_MS) return diffMs < 0 ? "just now" : "in a moment";
  if (absMs < HOUR_MS) return relative(diffMs, MINUTE_MS, "minute");
  if (absMs < DAY_MS) return relative(diffMs, HOUR_MS, "hour");
  return relative(diffMs, DAY_MS, "day");
}

function relative(diffMs: number, unitMs: number, unit: string) {
  const count = Math.round(Math.abs(diffMs) / unitMs);
  const plural = count === 1 ? unit : `${unit}s`;
  return diffMs < 0 ? `${count} ${plural} ago` : `in ${count} ${plural}`;
}

/** Convert seconds into a compact countdown string. */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  const abs = Math.abs(seconds);
  const days = Math.floor(abs / 86400);
  const hours = Math.floor((abs % 86400) / 3600);
  const minutes = Math.floor((abs % 3600) / 60);

  const parts: string[] = [];
  if (days > 0) parts.push(`${days}d`);
  if (hours > 0) parts.push(`${hours}h`);
  if (minutes > 0 && days === 0) parts.push(`${minutes}m`);
  if (parts.length === 0) parts.push("<1m");
  return parts.join(" ");
}

export function formatBytes(bytes: number | undefined): string {
  if (!bytes) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}