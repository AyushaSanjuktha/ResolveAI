import { apiClient } from "./client";
import type {
  ChatResponse,
  Conversation,
  ConversationDetail,
  Paginated,
} from "@/types";

export async function askQuestion(input: {
  question: string;
  conversation_id?: string;
  category?: string;
  top_k?: number;
  use_reranker?: boolean;
}): Promise<ChatResponse> {
  const { data } = await apiClient.post<ChatResponse>("/api/v1/chat", input);
  return data;
}

export async function createConversation(title?: string): Promise<Conversation> {
  const { data } = await apiClient.post<Conversation>("/api/v1/chat/conversations", {
    title: title ?? null,
  });
  return data;
}

export async function fetchConversations(
  page = 1,
  pageSize = 20,
): Promise<Paginated<Conversation>> {
  const { data } = await apiClient.get<Paginated<Conversation>>(
    "/api/v1/chat/conversations",
    { params: { page, page_size: pageSize } },
  );
  return data;
}

export async function fetchConversation(id: string): Promise<ConversationDetail> {
  const { data } = await apiClient.get<ConversationDetail>(
    `/api/v1/chat/conversations/${id}`,
  );
  return data;
}