import { apiClient } from "./client";
import type {
  Paginated,
  Ticket,
  TicketComment,
  TicketDetail,
  TicketPriority,
  TicketStatus,
  TicketStatusHistoryEntry,
} from "@/types";

export interface TicketFilters {
  page?: number;
  page_size?: number;
  priority?: TicketPriority;
  status?: TicketStatus;
  assignee_id?: string;
  category?: string;
  breached?: boolean;
  search?: string;
}

export async function fetchTickets(filters: TicketFilters): Promise<Paginated<Ticket>> {
  const { data } = await apiClient.get<Paginated<Ticket>>("/api/v1/tickets", {
    params: filters,
  });
  return data;
}

export async function fetchTicket(id: string): Promise<TicketDetail> {
  const { data } = await apiClient.get<TicketDetail>(`/api/v1/tickets/${id}`);
  return data;
}

export async function createTicket(input: {
  title: string;
  description: string;
  category: string;
  priority: TicketPriority;
}): Promise<Ticket> {
  const { data } = await apiClient.post<Ticket>("/api/v1/tickets", input);
  return data;
}

export async function updateTicket(
  id: string,
  input: {
    title?: string;
    description?: string;
    category?: string;
    priority?: TicketPriority;
  },
): Promise<Ticket> {
  const { data } = await apiClient.patch<Ticket>(`/api/v1/tickets/${id}`, input);
  return data;
}

export async function assignTicket(
  id: string,
  assigneeId: string | null,
): Promise<Ticket> {
  const { data } = await apiClient.patch<Ticket>(`/api/v1/tickets/${id}/assign`, {
    assignee_id: assigneeId,
  });
  return data;
}

export async function changeTicketStatus(
  id: string,
  input: { status: TicketStatus; reason?: string },
): Promise<Ticket> {
  const { data } = await apiClient.patch<Ticket>(`/api/v1/tickets/${id}/status`, input);
  return data;
}

export async function addComment(
  id: string,
  input: { body: string; is_internal: boolean },
): Promise<TicketComment> {
  const { data } = await apiClient.post<TicketComment>(
    `/api/v1/tickets/${id}/comments`,
    input,
  );
  return data;
}

export async function fetchTicketHistory(id: string): Promise<TicketStatusHistoryEntry[]> {
  const { data } = await apiClient.get<TicketStatusHistoryEntry[]>(
    `/api/v1/tickets/${id}/history`,
  );
  return data;
}