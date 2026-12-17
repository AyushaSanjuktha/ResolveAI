import { Link } from "react-router-dom";
import { BookOpen, AlertTriangle, Clock, Ticket as TicketIcon, Users } from "lucide-react";

import { useAuth } from "@/context/AuthContext";
import {
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Spinner,
  StatCard,
} from "@/components/ui";
import { useTickets } from "@/hooks/useTickets";
import { useSLASummary } from "@/hooks/useSLA";
import { useDocuments } from "@/hooks/useKnowledge";
import { PriorityBadge, SLABadge, StatusBadge } from "@/components/tickets/badges";
import { formatRelative } from "@/lib/utils";
import type { TicketPriority } from "@/types";

const PRIORITY_ORDER: TicketPriority[] = ["critical", "high", "medium", "low"];

export default function DashboardPage() {
  const { user, isStaff } = useAuth();

  const tickets = useTickets({ page: 1, page_size: 500 });
  const slaSummary = useSLASummary();
  const documents = useDocuments();

  // Employees only ever see their own tickets through this list.
  const items = tickets.data?.items ?? [];

  const byPriority = PRIORITY_ORDER.map((priority) => ({
    priority,
    count: items.filter((ticket) => ticket.priority === priority).length,
  }));

  const byStatus = [
    { status: "open" as const, label: "Open" },
    { status: "in_progress" as const, label: "In progress" },
    { status: "resolved" as const, label: "Resolved" },
    { status: "closed" as const, label: "Closed" },
  ].map((entry) => ({
    ...entry,
    count: items.filter((ticket) => ticket.status === entry.status).length,
  }));

  const recent = [...items]
    .sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime())
    .slice(0, 6);

  const unassigned = items.filter((ticket) => !ticket.assignee_id).length;

  if (tickets.isLoading) return <Spinner label="Loading dashboard…" />;
  if (tickets.isError) {
    return <ErrorState message="Failed to load dashboard data." onRetry={() => void tickets.refetch()} />;
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Dashboard</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {user?.role === "employee"
            ? "Your tickets and knowledge-base activity."
            : "Organisation-wide ticket, SLA, and knowledge-base activity."}
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Total tickets"
          value={tickets.data?.total ?? 0}
          icon={TicketIcon}
        />
        <StatCard
          label="Unassigned"
          value={unassigned}
          tone={unassigned > 0 ? "warning" : "neutral"}
          icon={Users}
        />
        <StatCard
          label="SLA breached"
          value={slaSummary.data?.breached ?? 0}
          tone={slaSummary.data && slaSummary.data.breached > 0 ? "danger" : "neutral"}
          icon={AlertTriangle}
        />
        <StatCard
          label="At risk"
          value={slaSummary.data?.at_risk ?? 0}
          tone={slaSummary.data && slaSummary.data.at_risk > 0 ? "warning" : "success"}
          icon={Clock}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Priority distribution" description="Tickets by configured priority" />
          <ul className="divide-y divide-border">
            {byPriority.map((entry) => (
              <li key={entry.priority} className="flex items-center justify-between px-5 py-3">
                <PriorityBadge priority={entry.priority} />
                <span className="text-sm font-medium tabular-nums">{entry.count}</span>
              </li>
            ))}
          </ul>
        </Card>

        <Card>
          <CardHeader title="Status distribution" description="Tickets by workflow status" />
          <ul className="divide-y divide-border">
            {byStatus.map((entry) => (
              <li key={entry.status} className="flex items-center justify-between px-5 py-3">
                <span className="text-sm">{entry.label}</span>
                <span className="text-sm font-medium tabular-nums">{entry.count}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      {isStaff ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="On track" value={slaSummary.data?.on_track ?? 0} tone="success" />
          <StatCard label="Met" value={slaSummary.data?.met ?? 0} />
          <StatCard label="Knowledge documents" value={documents.data?.total ?? 0} icon={BookOpen} />
          <StatCard
            label="Indexed chunks"
            value={documents.data?.items.reduce((sum, doc) => sum + doc.chunk_count, 0) ?? 0}
            icon={BookOpen}
          />
        </div>
      ) : null}

      <Card>
        <CardHeader
          title="Recent tickets"
          description="Most recently updated"
          action={
            <Link to="/tickets" className="text-sm font-medium text-primary hover:underline">
              View all
            </Link>
          }
        />
        {recent.length === 0 ? (
          <EmptyState
            icon={TicketIcon}
            title="No tickets yet"
            description="Create a ticket to see it here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-border">
                <tr>
                  <th className="th">Ticket</th>
                  <th className="th">Priority</th>
                  <th className="th">Status</th>
                  <th className="th">SLA</th>
                  <th className="th">Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {recent.map((ticket) => (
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
                      {formatRelative(ticket.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}