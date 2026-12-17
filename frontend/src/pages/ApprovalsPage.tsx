import { useState } from "react";
import { Link } from "react-router-dom";
import { Check, ShieldCheck, X } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Modal,
  Spinner,
} from "@/components/ui";
import { useApprovals, useDecideApproval, type ApprovalFilter } from "@/hooks/useApprovals";
import { formatDateTime } from "@/lib/utils";
import type { Approval } from "@/types";

const FILTERS: { value: ApprovalFilter; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: undefined, label: "All" },
];

const STATUS_TONES = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
} as const;

export default function ApprovalsPage() {
  const [filter, setFilter] = useState<ApprovalFilter>("pending");
  const [deciding, setDeciding] = useState<Approval | null>(null);
  const [note, setNote] = useState("");
  const [shouldApprove, setShouldApprove] = useState(true);

  const approvals = useApprovals(filter);
  const decide = useDecideApproval();

  const items = approvals.data ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Approvals</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Ticket-changing actions raised by the copilot or agents. Each request
          is recorded with the action, payload, and requester.
        </p>
      </div>

      <Card>
        <CardHeader
          title="Requests"
          description={`${items.length} shown`}
          action={
            <div className="flex gap-2">
              {FILTERS.map((option) => (
                <Button
                  key={option.label}
                  variant={filter === option.value ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => setFilter(option.value)}
                >
                  {option.label}
                </Button>
              ))}
            </div>
          }
        />

        {approvals.isLoading ? (
          <Spinner label="Loading requests…" />
        ) : approvals.isError ? (
          <ErrorState
            message="Failed to load approval requests."
            onRetry={() => void approvals.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={ShieldCheck}
            title="Nothing to review"
            description={
              filter === "pending"
                ? "No pending approval requests. Ticket-changing actions appear here for review."
                : "No requests match this filter."
            }
          />
        ) : (
          <ul className="divide-y divide-border">
            {items.map((approval) => (
              <li key={approval.id} className="px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">{approval.action}</span>
                      <Badge tone={STATUS_TONES[approval.status]}>{approval.status}</Badge>
                    </div>
                    <p className="mt-1 text-sm text-muted-foreground">{approval.reason}</p>
                    <dl className="mt-2 grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
                      <div>
                        <dt className="inline">Resource: </dt>
                        <dd className="inline">
                          {approval.resource_type} · {approval.resource_id.slice(0, 8)}
                        </dd>
                      </div>
                      <div>
                        <dt className="inline">Requested by: </dt>
                        <dd className="inline">
                          {approval.requested_by?.full_name ?? "Unknown"}
                        </dd>
                      </div>
                      <div>
                        <dt className="inline">Raised: </dt>
                        <dd className="inline">{formatDateTime(approval.created_at)}</dd>
                      </div>
                      {approval.decided_at ? (
                        <div>
                          <dt className="inline">Decided: </dt>
                          <dd className="inline">{formatDateTime(approval.decided_at)}</dd>
                        </div>
                      ) : null}
                    </dl>
                    {approval.decision_note ? (
                      <p className="mt-2 text-xs italic text-muted-foreground">
                        “{approval.decision_note}”
                      </p>
                    ) : null}
                    <details className="mt-2">
                      <summary className="cursor-pointer text-xs text-primary">
                        View payload
                      </summary>
                      <pre className="mt-1 overflow-x-auto rounded-md bg-muted p-2 text-xs">
                        {formatPayload(approval.payload_json)}
                      </pre>
                    </details>
                  </div>

                  {approval.status === "pending" ? (
                    <div className="flex shrink-0 gap-2">
                      <Button
                        size="sm"
                        onClick={() => {
                          setDeciding(approval);
                          setShouldApprove(true);
                          setNote("");
                        }}
                      >
                        <Check className="h-4 w-4" aria-hidden />
                        Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() => {
                          setDeciding(approval);
                          setShouldApprove(false);
                          setNote("");
                        }}
                      >
                        <X className="h-4 w-4" aria-hidden />
                        Reject
                      </Button>
                    </div>
                  ) : (
                    <span className="shrink-0 text-xs text-muted-foreground">
                      reviewed by {approval.reviewed_by?.full_name ?? "—"}
                    </span>
                  )}
                </div>

                {approval.resource_type === "ticket" ? (
                  <Link
                    to={`/tickets/${approval.resource_id}`}
                    className="mt-2 inline-block text-xs font-medium text-primary hover:underline"
                  >
                    Open ticket →
                  </Link>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Modal
        open={Boolean(deciding)}
        title={shouldApprove ? "Approve request" : "Reject request"}
        description="The decision is final and recorded in the audit trail."
        onClose={() => setDeciding(null)}
      >
        <div className="flex flex-col gap-4">
          <p className="text-sm">
            {shouldApprove ? "Approve" : "Reject"} <span className="font-medium">{deciding?.action}</span>
            {" "}raised by {deciding?.requested_by?.full_name}?
          </p>
          <div>
            <label className="label" htmlFor="decision-note">
              Decision note (optional)
            </label>
            <textarea
              id="decision-note"
              rows={3}
              className="input resize-y"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDeciding(null)}>
              Cancel
            </Button>
            <Button
              variant={shouldApprove ? "primary" : "destructive"}
              isLoading={decide.isPending}
              onClick={async () => {
                if (!deciding) return;
                await decide.mutateAsync({
                  id: deciding.id,
                  approve: shouldApprove,
                  ...(note.trim() ? { decision_note: note.trim() } : {}),
                });
                setDeciding(null);
                setNote("");
              }}
            >
              {shouldApprove ? "Approve" : "Reject"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function formatPayload(payload: string): string {
  try {
    return JSON.stringify(JSON.parse(payload), null, 2);
  } catch {
    return payload;
  }
}