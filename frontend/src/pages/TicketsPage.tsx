import { useState } from "react";
import { Link } from "react-router-dom";
import { Plus, Search, Ticket as TicketIcon } from "lucide-react";

import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Modal,
  Select,
  Spinner,
} from "@/components/ui";
import { useAuth } from "@/context/AuthContext";
import { useCreateTicket, useTickets } from "@/hooks/useTickets";
import { TicketForm, type TicketFormValues } from "@/components/tickets/TicketForm";
import { PriorityBadge, SLABadge, StatusBadge } from "@/components/tickets/badges";
import { formatRelative } from "@/lib/utils";
import type { TicketPriority, TicketStatus } from "@/types";

const PRIORITIES: TicketPriority[] = ["low", "medium", "high", "critical"];
const STATUSES: TicketStatus[] = [
  "open",
  "in_progress",
  "waiting_on_customer",
  "resolved",
  "closed",
];

export default function TicketsPage() {
  const { isStaff } = useAuth();
  const [page, setPage] = useState(1);
  const [priority, setPriority] = useState<TicketPriority | "">("");
  const [status, setStatus] = useState<TicketStatus | "">("");
  const [search, setSearch] = useState("");
  const [breachedOnly, setBreachedOnly] = useState(false);
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  const tickets = useTickets({
    page,
    page_size: 20,
    ...(priority ? { priority } : {}),
    ...(status ? { status } : {}),
    ...(search.trim() ? { search: search.trim() } : {}),
    ...(breachedOnly ? { breached: true } : {}),
  });
  const createTicket = useCreateTicket();

  const data = tickets.data;
  const totalPages = data?.total_pages ?? 0;

  function resetPage() {
    setPage(1);
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Tickets</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {isStaff ? "All tickets in the system." : "Tickets you have raised."}
          </p>
        </div>
        <Button onClick={() => setIsCreateOpen(true)}>
          <Plus className="h-4 w-4" aria-hidden />
          New ticket
        </Button>
      </div>

      <Card>
        <div className="flex flex-wrap gap-3 border-b border-border px-5 py-4">
          <div className="relative min-w-[16rem] flex-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <label className="sr-only" htmlFor="ticket-search">
              Search tickets
            </label>
            <input
              id="ticket-search"
              className="input pl-9"
              placeholder="Search by title or ticket number"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                resetPage();
              }}
            />
          </div>

          <Select
            aria-label="Filter by priority"
            className="w-40"
            value={priority}
            onChange={(event) => {
              setPriority(event.target.value as TicketPriority | "");
              resetPage();
            }}
          >
            <option value="">All priorities</option>
            {PRIORITIES.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </Select>

          <Select
            aria-label="Filter by status"
            className="w-48"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value as TicketStatus | "");
              resetPage();
            }}
          >
            <option value="">All statuses</option>
            {STATUSES.map((option) => (
              <option key={option} value={option}>
                {option.replace("_", " ")}
              </option>
            ))}
          </Select>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-input"
              checked={breachedOnly}
              onChange={(event) => {
                setBreachedOnly(event.target.checked);
                resetPage();
              }}
            />
            SLA breached only
          </label>
        </div>

        {tickets.isLoading ? (
          <Spinner label="Loading tickets…" />
        ) : tickets.isError ? (
          <ErrorState
            message="Failed to load tickets."
            onRetry={() => void tickets.refetch()}
          />
        ) : (data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={TicketIcon}
            title="No tickets found"
            description="Adjust the filters or create a new ticket."
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-border">
                  <tr>
                    <th className="th">Ticket</th>
                    <th className="th">Priority</th>
                    <th className="th">Status</th>
                    <th className="th">SLA</th>
                    <th className="th">Assignee</th>
                    <th className="th">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data?.items.map((ticket) => (
                    <tr key={ticket.id} className="hover:bg-muted/40">
                      <td className="td">
                        <Link
                          to={`/tickets/${ticket.id}`}
                          className="font-medium text-primary hover:underline"
                        >
                          {ticket.ticket_number}
                        </Link>
                        <p className="mt-0.5 max-w-md truncate text-xs text-muted-foreground">
                          {ticket.title}
                        </p>
                      </td>
                      <td className="td">
                        <PriorityBadge priority={ticket.priority} />
                      </td>
                      <td className="td">
                        <StatusBadge status={ticket.status} />
                      </td>
                      <td className="td">
                        <SLABadge status={ticket.sla.sla_status} />
                      </td>
                      <td className="td text-muted-foreground">
                        {ticket.assignee?.full_name ?? "Unassigned"}
                      </td>
                      <td className="td text-muted-foreground">
                        {formatRelative(ticket.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-border px-5 py-3">
              <p className="text-sm text-muted-foreground">
                {data?.total ?? 0} ticket{(data?.total ?? 0) === 1 ? "" : "s"}
                {totalPages > 1 ? ` · page ${page} of ${totalPages}` : ""}
              </p>
              {totalPages > 1 ? (
                <div className="flex gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={page <= 1}
                    onClick={() => setPage((current) => current - 1)}
                  >
                    Previous
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={page >= totalPages}
                    onClick={() => setPage((current) => current + 1)}
                  >
                    Next
                  </Button>
                </div>
              ) : null}
            </div>
          </>
        )}
      </Card>

      <Modal
        open={isCreateOpen}
        title="New ticket"
        description="Describe the issue so it can be triaged and tracked against SLA."
        onClose={() => setIsCreateOpen(false)}
      >
        <TicketForm
          submitLabel="Create ticket"
          isSubmitting={createTicket.isPending}
          onCancel={() => setIsCreateOpen(false)}
          onSubmit={async (values: TicketFormValues) => {
            await createTicket.mutateAsync(values);
            setIsCreateOpen(false);
          }}
        />
      </Modal>
    </div>
  );
}