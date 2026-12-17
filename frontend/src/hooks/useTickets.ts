import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import * as ticketsApi from "@/api/tickets";
import { toApiError } from "@/lib/utils";
import type {
  Paginated,
  Ticket,
  TicketDetail,
  TicketPriority,
  TicketStatus,
  TicketStatusHistoryEntry,
} from "@/types";

export interface TicketFilters {
  page: number;
  page_size: number;
  priority?: TicketPriority;
  status?: TicketStatus;
  assignee_id?: string;
  category?: string;
  breached?: boolean;
  search?: string;
}

export function useTickets(filters: TicketFilters) {
  return useQuery<Paginated<Ticket>, Error>({
    queryKey: ["tickets", filters],
    queryFn: () => ticketsApi.fetchTickets(filters),
  });
}

export function useTicket(id: string | undefined) {
  return useQuery<TicketDetail, Error>({
    queryKey: ["ticket", id],
    queryFn: () => ticketsApi.fetchTicket(id as string),
    enabled: Boolean(id),
  });
}

export function useCreateTicket(onSuccess?: (ticket: Ticket) => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ticketsApi.createTicket,
    onSuccess: (ticket) => {
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
      toast.success(`Ticket ${ticket.ticket_number} created`);
      onSuccess?.(ticket);
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to create ticket")),
  });
}

export function useUpdateTicket(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof ticketsApi.updateTicket>[1]) =>
      ticketsApi.updateTicket(id, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["ticket", id] });
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
      toast.success("Ticket updated");
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to update ticket")),
  });
}

export function useAssignTicket(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (assigneeId: string | null) => ticketsApi.assignTicket(id, assigneeId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["ticket", id] });
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
      toast.success("Assignment updated");
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to assign ticket")),
  });
}

export function useChangeTicketStatus(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { status: TicketStatus; reason?: string }) =>
      ticketsApi.changeTicketStatus(id, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["ticket", id] });
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
      toast.success("Status updated");
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to change status")),
  });
}

export function useAddComment(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { body: string; is_internal: boolean }) =>
      ticketsApi.addComment(id, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["ticket", id] });
      toast.success("Comment added");
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to add comment")),
  });
}

export function useTicketHistory(id: string | undefined) {
  return useQuery<TicketStatusHistoryEntry[], Error>({
    queryKey: ["ticket-history", id],
    queryFn: () => ticketsApi.fetchTicketHistory(id as string),
    enabled: Boolean(id),
  });
}