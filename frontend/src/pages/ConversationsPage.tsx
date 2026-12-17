import { useState } from "react";
import { MessagesSquare } from "lucide-react";

import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Modal,
  Spinner,
} from "@/components/ui";
import { Link } from "react-router-dom";
import { useConversations, useConversation, useCreateConversation } from "@/hooks/useChat";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { formatRelative } from "@/lib/utils";

export default function ConversationsPage() {
  const [openId, setOpenId] = useState<string | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [isCreatingOpen, setIsCreatingOpen] = useState(false);

  const conversations = useConversations();
  const detail = useConversation(openId ?? undefined);
  const createMutation = useCreateConversation();

  if (conversations.isLoading) return <Spinner label="Loading conversations…" />;
  if (conversations.isError) {
    return (
      <ErrorState
        message="Failed to load your conversations."
        onRetry={() => void conversations.refetch()}
      />
    );
  }

  const items = conversations.data?.items ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Conversation history</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Every copilot exchange is stored with its citations.
          </p>
        </div>
        <Button
          onClick={() => {
            setNewTitle("");
            setIsCreatingOpen(true);
          }}
        >
          New conversation
        </Button>
      </div>

      <Card>
        {items.length === 0 ? (
          <EmptyState
            icon={MessagesSquare}
            title="No conversations yet"
            description="Start a chat in the AI Copilot to build history."
            action={
              <Link
                to="/copilot"
                className="inline-flex h-8 items-center rounded-md border border-input bg-card px-3 text-xs font-medium hover:bg-muted"
              >
                Open AI Copilot
              </Link>
            }
          />
        ) : (
          <ul className="divide-y divide-border">
            {items.map((conversation) => (
              <li key={conversation.id}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left hover:bg-muted/40"
                  onClick={() => setOpenId(conversation.id)}
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{conversation.title}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {conversation.message_count} message
                      {conversation.message_count === 1 ? "" : "s"}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {formatRelative(conversation.updated_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Modal
        open={Boolean(openId)}
        title={detail.data?.title ?? "Conversation"}
        description="Messages and their cited sources"
        onClose={() => setOpenId(null)}
      >
        {detail.isLoading ? (
          <Spinner label="Loading messages…" />
        ) : detail.isError ? (
          <ErrorState
            message="Failed to load this conversation."
            onRetry={() => void detail.refetch()}
          />
        ) : (
          <div className="flex max-h-[60vh] flex-col gap-4 overflow-y-auto">
            {(detail.data?.messages ?? []).map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))}
          </div>
        )}
      </Modal>

      <Modal
        open={isCreatingOpen}
        title="New conversation"
        description="Create an empty conversation to organise later questions."
        onClose={() => setIsCreatingOpen(false)}
      >
        <div className="flex flex-col gap-4">
          <div>
            <label className="label" htmlFor="conversation-title">
              Title
            </label>
            <input
              id="conversation-title"
              className="input"
              placeholder="e.g. VPN troubleshooting"
              value={newTitle}
              onChange={(event) => setNewTitle(event.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setIsCreatingOpen(false)}>
              Cancel
            </Button>
            <Button
              isLoading={createMutation.isPending}
              onClick={async () => {
                await createMutation.mutateAsync(newTitle || undefined);
                setIsCreatingOpen(false);
                setNewTitle("");
              }}
            >
              Create
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}