import { Badge } from "@/components/ui";
import type { SLAStatus, TicketPriority, TicketStatus } from "@/types";

const PRIORITY_TONES: Record<
  TicketPriority,
  "neutral" | "primary" | "success" | "warning" | "danger"
> = {
  low: "neutral",
  medium: "primary",
  high: "warning",
  critical: "danger",
};

const STATUS_TONES: Record<TicketStatus, "neutral" | "primary" | "success" | "warning"> = {
  open: "neutral",
  in_progress: "primary",
  waiting_on_customer: "warning",
  resolved: "success",
  closed: "success",
};

const SLA_TONES: Record<SLAStatus, "success" | "warning" | "danger" | "neutral"> = {
  on_track: "success",
  at_risk: "warning",
  breached: "danger",
  met: "neutral",
};

const STATUS_LABELS: Record<TicketStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  waiting_on_customer: "Waiting on customer",
  resolved: "Resolved",
  closed: "Closed",
};

const SLA_LABELS: Record<SLAStatus, string> = {
  on_track: "On track",
  at_risk: "At risk",
  breached: "Breached",
  met: "Met",
};

export function PriorityBadge({ priority }: { priority: TicketPriority }) {
  return <Badge tone={PRIORITY_TONES[priority]}>{priority}</Badge>;
}

export function StatusBadge({ status }: { status: TicketStatus }) {
  return <Badge tone={STATUS_TONES[status]}>{STATUS_LABELS[status]}</Badge>;
}

export function SLABadge({ status }: { status: SLAStatus }) {
  return <Badge tone={SLA_TONES[status]}>{SLA_LABELS[status]}</Badge>;
}

export { STATUS_LABELS, SLA_LABELS };