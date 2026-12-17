import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import * as chatApi from "@/api/chat";
import { getToken } from "@/api/client";
import { toApiError } from "@/lib/utils";
import type { ChatResponse, Conversation, ConversationDetail } from "@/types";

export function useConversations() {
  return useQuery<{ total: number; items: Conversation[] }, Error>({
    queryKey: ["conversations"],
    queryFn: () => chatApi.fetchConversations(),
  });
}

export function useConversation(id: string | undefined) {
  return useQuery<ConversationDetail, Error>({
    queryKey: ["conversation", id],
    queryFn: () => chatApi.fetchConversation(id as string),
    enabled: Boolean(id),
  });
}

export function useCreateConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (title?: string) => chatApi.createConversation(title),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to create conversation")),
  });
}

export interface StreamHandlers {
  onStart?: (payload: Record<string, unknown>) => void;
  onStep?: (step: Record<string, unknown>) => void;
}

/**
 * Streams the SSE response from `POST /api/v1/chat/stream`.
 *
 * The server emits `start`, one `step` per workflow node, then a single `answer`
 * event with the fully validated payload, so citations are only rendered once
 * they have been checked.
 */
export async function streamAnswer(
  input: { question: string; conversation_id?: string; category?: string },
  handlers: StreamHandlers = {},
): Promise<ChatResponse> {
  const baseURL = import.meta.env.VITE_API_BASE_URL || "";
  const response = await fetch(`${baseURL}/api/v1/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
    },
    body: JSON.stringify(input),
  });

  if (!response.ok || !response.body) {
    throw new Error(`Request failed with status ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let answer: ChatResponse | null = null;

  let streaming = true;
  while (streaming) {
    const { done, value } = await reader.read();
    if (done) {
      streaming = false;
      break;
    }
    buffer += decoder.decode(value, { stream: true });

    const events = buffer.split("\n\n");
    buffer = events.pop() ?? "";

    for (const event of events) {
      const line = event.trim();
      if (!line.startsWith("data:")) continue;
      const payload = JSON.parse(line.slice(5).trim());
      if (payload?.type === "start") handlers.onStart?.(payload);
      else if (payload?.type === "step") {
        // Normalise to the inner step so consumers read `step.node`/`detail`.
        handlers.onStep?.(payload.data ?? payload);
      } else if (payload?.type === "answer") {
        answer = payload.data as ChatResponse;
      } else if (payload?.type === "error") {
        throw new Error(payload.detail ?? "Stream failed");
      }
    }
  }

  if (!answer) {
    throw new Error("The stream ended without an answer.");
  }
  return answer;
}