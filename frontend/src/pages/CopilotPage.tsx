import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Info, MessageSquarePlus, Send, Sparkles } from "lucide-react";

import { Button, Card, EmptyState, Select } from "@/components/ui";
import { useAuth } from "@/context/AuthContext";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { streamAnswer } from "@/hooks/useChat";
import { useConversation } from "@/hooks/useChat";
import { createConversation } from "@/api/chat";
import { toApiError } from "@/lib/utils";
import type { Message } from "@/types";

const CATEGORIES = ["", "hr", "leave", "it_support", "tickets", "company_policies"];

interface PendingTurn {
  question: string;
  status: string;
}

export default function CopilotPage() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [question, setQuestion] = useState("");
  const [category, setCategory] = useState("");
  const [conversationId, setConversationId] = useState<string | undefined>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [pending, setPending] = useState<PendingTurn | null>(null);
  const [error, setError] = useState<string | null>(null);

  const history = useConversation(conversationId);
  const endRef = useRef<HTMLDivElement>(null);

  // Load the persisted history once a conversation becomes active.
  useEffect(() => {
    if (history.data) {
      setMessages(history.data.messages);
    }
  }, [history.data]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [messages, pending]);

  function startNewConversation() {
    setConversationId(undefined);
    setMessages([]);
    setError(null);
    setPending(null);
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || pending) return;

    // Ensure a conversation exists so the exchange is persisted server-side.
    let activeId = conversationId;
    if (!activeId) {
      try {
        const conversation = await createConversation();
        activeId = conversation.id;
        setConversationId(activeId);
      } catch (err) {
        setError(toApiError(err, "Failed to start a conversation."));
        return;
      }
    }

    const optimistic: Message = {
      id: `pending-${Date.now()}`,
      role: "user",
      content: trimmed,
      outcome: null,
      refusal_reason: null,
      provider: null,
      model: null,
      retrieval_count: 0,
      faithfulness_score: null,
      workflow: [],
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((current) => [...current, optimistic]);
    setQuestion("");
    setError(null);
    setPending({ question: trimmed, status: "Thinking…" });

    try {
      const answer = await streamAnswer(
        {
          question: trimmed,
          conversation_id: activeId,
          ...(category ? { category } : {}),
        },
        {
          onStep: (step) => {
            if (typeof step.detail === "string") {
              setPending({ question: trimmed, status: step.detail });
            }
          },
        },
      );

      const assistant: Message = {
        id: answer.message_id,
        role: "assistant",
        content: answer.answer,
        outcome: answer.outcome,
        refusal_reason: answer.refusal_reason,
        provider: answer.provider,
        model: answer.model,
        retrieval_count: answer.retrieved_count,
        faithfulness_score: answer.faithfulness_score,
        workflow: answer.workflow,
        citations: answer.citations,
        created_at: new Date().toISOString(),
      };
      setMessages((current) => [...current, assistant]);
    } catch (err) {
      setError(toApiError(err, "The copilot could not answer. Try again."));
      setMessages((current) => current.filter((message) => message.id !== optimistic.id));
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="flex h-[calc(100vh-8rem)] flex-col gap-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">AI Copilot</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Answers are grounded in the knowledge base and always cite their sources.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" size="sm" onClick={startNewConversation}>
            <MessageSquarePlus className="h-4 w-4" aria-hidden />
            New chat
          </Button>
          <Button variant="secondary" size="sm" onClick={() => navigate("/conversations")}>
            History
          </Button>
        </div>
      </div>

      <Card className="flex min-h-0 flex-1 flex-col">
        <div className="flex-1 overflow-y-auto px-4 py-4">
          {messages.length === 0 ? (
            <EmptyState
              icon={Sparkles}
              title="Ask the support copilot"
              description="Questions about leave, IT policy, troubleshooting, or historical tickets. The copilot answers only from indexed documents and refuses when evidence is missing."
            />
          ) : (
            <div className="flex flex-col gap-6">
              {messages.map((message) => (
                <MessageBubble key={message.id} message={message} />
              ))}
              {pending ? (
                <div className="flex items-center gap-2 text-sm text-muted-foreground" aria-live="polite">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-primary" aria-hidden />
                  {pending.status}
                </div>
              ) : null}
              <div ref={endRef} />
            </div>
          )}
        </div>

        {error ? (
          <div
            className="mx-4 mb-2 flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
            role="alert"
          >
            <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            <span className="flex-1">{error}</span>
            <Button
              variant="ghost"
              size="sm"
              className="h-auto p-0 text-destructive"
              onClick={() => setError(null)}
            >
              Dismiss
            </Button>
          </div>
        ) : null}

        <form
          className="flex flex-col gap-3 border-t border-border px-4 py-4"
          onSubmit={handleSubmit}
        >
          <div className="flex flex-col gap-2 sm:flex-row">
            <label className="sr-only" htmlFor="question">
              Your question
            </label>
            <textarea
              id="question"
              rows={2}
              className="input resize-none"
              placeholder="Ask a question grounded in the knowledge base…"
              value={question}
              maxLength={2000}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void handleSubmit(event as unknown as React.FormEvent);
                }
              }}
            />
            <Button
              type="submit"
              className="sm:w-28"
              disabled={!question.trim() || Boolean(pending)}
              isLoading={Boolean(pending)}
            >
              <Send className="h-4 w-4" aria-hidden />
              Ask
            </Button>
          </div>

          <div className="flex items-center gap-3">
            <label className="text-xs text-muted-foreground" htmlFor="category">
              Limit to category
            </label>
            <Select
              id="category"
              className="h-8 w-48 text-xs"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              {CATEGORIES.map((option) => (
                <option key={option || "all"} value={option}>
                  {option || "All categories"}
                </option>
              ))}
            </Select>
            <p className="text-xs text-muted-foreground">
              Signed in as {user?.full_name}
            </p>
          </div>
        </form>
      </Card>
    </div>
  );
}