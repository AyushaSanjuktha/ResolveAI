import { AlertCircle, Bot, User as UserIcon } from "lucide-react";

import { CitationList } from "./CitationCard";
import { Badge } from "@/components/ui";
import { cn, formatDateTime } from "@/lib/utils";
import type { Message } from "@/types";

const OUTCOME_LABELS: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral" }> =
  {
    answered: { label: "Grounded answer", tone: "success" },
    refused: { label: "Insufficient context", tone: "warning" },
    guarded: { label: "Needs review", tone: "warning" },
    error: { label: "Error", tone: "danger" },
  };

export function MessageBubble({ message }: { message: Message }) {
  const isUser = message.role === "user";

  return (
    <article
      className={cn("flex gap-3", isUser && "flex-row-reverse")}
      aria-label={isUser ? "Your question" : "Assistant answer"}
    >
      <div
        className={cn(
          "flex h-8 w-8 shrink-0 items-center justify-center rounded-full",
          isUser ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground",
        )}
      >
        {isUser ? (
          <UserIcon className="h-4 w-4" aria-hidden />
        ) : (
          <Bot className="h-4 w-4" aria-hidden />
        )}
      </div>

      <div className={cn("min-w-0 flex-1", isUser && "flex flex-col items-end")}>
        <div
          className={cn(
            "max-w-2xl rounded-lg border px-4 py-3 text-sm",
            isUser ? "border-primary/20 bg-primary/5" : "border-border bg-card",
          )}
        >
          <p className="whitespace-pre-wrap break-words">{message.content}</p>
          {message.citations.length > 0 ? (
            <CitationList citations={message.citations} />
          ) : null}
        </div>

        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <time dateTime={message.created_at}>{formatDateTime(message.created_at)}</time>
          {message.outcome && !isUser ? (
            <Badge tone={OUTCOME_LABELS[message.outcome]?.tone ?? "neutral"}>
              {OUTCOME_LABELS[message.outcome]?.label ?? message.outcome}
            </Badge>
          ) : null}
          {message.faithfulness_score !== null && !isUser ? (
            <span>confidence {message.faithfulness_score.toFixed(2)}</span>
          ) : null}
        </div>

        {message.outcome === "error" ? (
          <p className="mt-2 flex items-center gap-1.5 text-xs text-destructive">
            <AlertCircle className="h-3.5 w-3.5" aria-hidden />
            The request failed. Try again.
          </p>
        ) : null}
      </div>
    </article>
  );
}