import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, MessageSquarePlus, Send, UserPlus } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";

import {
  Badge,
  Button,
  Card,
  CardHeader,
  ErrorState,
  Field,
  Modal,
  Select,
  Spinner,
} from "@/components/ui";
import { useAuth } from "@/context/AuthContext";
import {
  useAddComment,
  useAssignTicket,
  useChangeTicketStatus,
  useTicket,
  useUpdateTicket,
} from "@/hooks/useTickets";
import { PriorityBadge, SLABadge, StatusBadge } from "@/components/tickets/badges";
import {
  formatDateTime,
  formatDuration,
  formatRelative,
} from "@/lib/utils";
import type { TicketStatus } from "@/types";

const STATUS_OPTIONS: TicketStatus[] = [
  "open",
  "in_progress",
  "waiting_on_customer",
  "resolved",
  "closed",
];

const commentSchema = z.object({
  body: z.string().min(1, "Comment cannot be empty").max(5000),
  is_internal: z.boolean(),
});

export default function TicketDetailPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const { user, isStaff } = useAuth();

  const ticket = useTicket(ticketId);
  const update = useUpdateTicket(ticketId ?? "");
  const assign = useAssignTicket(ticketId ?? "");
  const changeStatus = useChangeTicketStatus(ticketId ?? "");
  const addComment = useAddComment(ticketId ?? "");

  const [statusValue, setStatusValue] = useState<TicketStatus | "">("");
  const [statusReason, setStatusReason] = useState("");
  const [isAssignOpen, setIsAssignOpen] = useState(false);
  const [assigneeId, setAssigneeId] = useState("");

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<z.infer<typeof commentSchema>>({
    resolver: zodResolver(commentSchema),
    defaultValues: { body: "", is_internal: false },
  });

  if (ticket.isLoading) return <Spinner label="Loading ticket…" />;
  if (ticket.isError) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        <ErrorState
          message="Failed to load this ticket."
          onRetry={() => void ticket.refetch()}
        />
      </div>
    );
  }

  const detail = ticket.data;
  if (!detail) {
    return (
      <div className="flex flex-col gap-4">
        <BackLink />
        <ErrorState message="Ticket not found." />
      </div>
    );
  }

  const canModify = isStaff || (user?.id === detail.created_by_id && detail.status === "open");
  const sla = detail.sla;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <BackLink />
      </div>

      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{detail.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-muted-foreground">
              {detail.ticket_number}
            </span>
            <PriorityBadge priority={detail.priority} />
            <StatusBadge status={detail.status} />
            <SLABadge status={sla.sla_status} />
            {detail.rag_context_used ? <Badge tone="primary">RAG assisted</Badge> : null}
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <Card>
            <CardHeader title="Description" />
            <p className="whitespace-pre-wrap px-5 py-4 text-sm">{detail.description}</p>
          </Card>

          <Card>
            <CardHeader
              title={`Comments (${detail.comments.length})`}
              description="Public replies and internal notes"
            />
            {detail.comments.length === 0 ? (
              <p className="px-5 py-6 text-center text-sm text-muted-foreground">
                No comments yet.
              </p>
            ) : (
              <ul className="divide-y divide-border">
                {detail.comments.map((comment) => (
                  <li key={comment.id} className="px-5 py-4">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium">{comment.author.full_name}</span>
                      {comment.is_internal ? <Badge tone="warning">Internal</Badge> : null}
                      <span className="text-xs text-muted-foreground">
                        {formatRelative(comment.created_at)}
                      </span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-sm">{comment.body}</p>
                  </li>
                ))}
              </ul>
            )}

            <form
              className="flex flex-col gap-3 border-t border-border px-5 py-4"
              onSubmit={handleSubmit(async (values) => {
                await addComment.mutateAsync({
                  body: values.body,
                  is_internal: values.is_internal,
                });
                reset();
              })}
            >
              <Field label="Add a comment" htmlFor="comment-body" error={errors.body?.message}>
                <textarea
                  id="comment-body"
                  rows={3}
                  className="input resize-y"
                  {...register("body")}
                />
              </Field>
              {isStaff ? (
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" className="h-4 w-4 rounded border-input" {...register("is_internal")} />
                  Internal note (staff only)
                </label>
              ) : null}
              <div className="flex justify-end">
                <Button
                  type="submit"
                  size="sm"
                  isLoading={addComment.isPending}
                  disabled={!detail.status || detail.status === "closed"}
                >
                  <MessageSquarePlus className="h-4 w-4" aria-hidden />
                  Add comment
                </Button>
              </div>
            </form>
          </Card>

          <Card>
            <CardHeader title="Status history" description="Immutable audit trail" />
            <ol className="divide-y divide-border">
              {detail.status_history.map((entry) => (
                <li key={entry.id} className="flex items-start gap-3 px-5 py-3 text-sm">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-primary" aria-hidden />
                  <div>
                    <p>
                      {entry.from_status ? (
                        <>
                          <span className="text-muted-foreground">
                            {entry.from_status.replace("_", " ")}
                          </span>{" "}
                          →{" "}
                        </>
                      ) : null}
                      <span className="font-medium">{entry.to_status.replace("_", " ")}</span>
                    </p>
                    {entry.reason ? (
                      <p className="text-xs text-muted-foreground">{entry.reason}</p>
                    ) : null}
                    <p className="text-xs text-muted-foreground">
                      {entry.changed_by.full_name} · {formatDateTime(entry.created_at)}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </Card>
        </div>

        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title="SLA" />
            <dl className="divide-y divide-border text-sm">
              <Row
                label="First response due"
                value={formatDateTime(sla.first_response_due_at)}
              />
              <Row
                label="Resolution due"
                value={formatDateTime(sla.resolution_due_at)}
              />
              <Row
                label="Response remaining"
                value={formatDuration(sla.response_remaining_seconds)}
              />
              <Row
                label="Resolution remaining"
                value={formatDuration(sla.resolution_remaining_seconds)}
              />
              <Row
                label="Responded"
                value={formatDateTime(sla.first_responded_at)}
              />
              <Row label="Resolved" value={formatDateTime(sla.resolved_at)} />
              <div className="flex items-center justify-between px-5 py-3">
                <dt className="text-muted-foreground">Breached</dt>
                <dd>
                  {sla.is_breached ? (
                    <Badge tone="danger">
                      {sla.is_response_breached ? "Response" : "Resolution"}
                    </Badge>
                  ) : (
                    <Badge tone="success">No</Badge>
                  )}
                </dd>
              </div>
            </dl>
          </Card>

          <Card>
            <CardHeader title="Details" />
            <dl className="divide-y divide-border text-sm">
              <Row label="Category" value={detail.category} />
              <Row label="Raised by" value={detail.creator.full_name} />
              <Row
                label="Assignee"
                value={detail.assignee?.full_name ?? "Unassigned"}
              />
              <Row label="Created" value={formatDateTime(detail.created_at)} />
              <Row label="Last updated" value={formatDateTime(detail.updated_at)} />
            </dl>
          </Card>

          {canModify ? (
            <Card>
              <CardHeader title="Update ticket" description="Priority, category, and description" />
              <form
                className="flex flex-col gap-3 px-5 py-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  const form = event.currentTarget as HTMLFormElement;
                  const formData = new FormData(form);
                  void update.mutateAsync({
                    title: String(formData.get("title") || detail.title),
                    description: String(formData.get("description") || detail.description),
                    category: String(formData.get("category") || detail.category),
                    priority: String(formData.get("priority") || detail.priority) as never,
                  });
                }}
              >
                <Field label="Title" htmlFor="edit-title">
                  <input id="edit-title" name="title" className="input" defaultValue={detail.title} />
                </Field>
                <Field label="Category" htmlFor="edit-category">
                  <input
                    id="edit-category"
                    name="category"
                    className="input"
                    defaultValue={detail.category}
                  />
                </Field>
                <Field label="Priority" htmlFor="edit-priority">
                  <Select id="edit-priority" name="priority" defaultValue={detail.priority}>
                    {(["low", "medium", "high", "critical"] as const).map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Description" htmlFor="edit-description">
                  <textarea
                    id="edit-description"
                    name="description"
                    rows={4}
                    className="input resize-y"
                    defaultValue={detail.description}
                  />
                </Field>
                <Button type="submit" size="sm" isLoading={update.isPending}>
                  Save changes
                </Button>
              </form>
            </Card>
          ) : null}

          {isStaff ? (
            <>
              <Card>
                <CardHeader title="Assignment" description="Assign to support staff" />
                <div className="px-5 py-4">
                  <Button variant="secondary" size="sm" onClick={() => setIsAssignOpen(true)}>
                    <UserPlus className="h-4 w-4" aria-hidden />
                    {detail.assignee_id ? "Reassign" : "Assign ticket"}
                  </Button>
                </div>
              </Card>

              <Card>
                <CardHeader title="Change status" description="Validated workflow transitions" />
                <div className="flex flex-col gap-3 px-5 py-4">
                  <Field label="New status" htmlFor="new-status">
                    <Select
                      id="new-status"
                      value={statusValue}
                      onChange={(event) => setStatusValue(event.target.value as TicketStatus | "")}
                    >
                      <option value="">Select a status…</option>
                      {STATUS_OPTIONS.map((option) => (
                        <option key={option} value={option}>
                          {option.replace("_", " ")}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Reason" htmlFor="status-reason" hint="Optional, recorded in history">
                    <input
                      id="status-reason"
                      className="input"
                      value={statusReason}
                      onChange={(event) => setStatusReason(event.target.value)}
                    />
                  </Field>
                  <Button
                    size="sm"
                    disabled={!statusValue || statusValue === detail.status}
                    isLoading={changeStatus.isPending}
                    onClick={async () => {
                      if (!statusValue) return;
                      await changeStatus.mutateAsync({
                        status: statusValue,
                        ...(statusReason ? { reason: statusReason } : {}),
                      });
                      setStatusValue("");
                      setStatusReason("");
                    }}
                  >
                    <Send className="h-4 w-4" aria-hidden />
                    Apply
                  </Button>
                </div>
              </Card>
            </>
          ) : null}
        </div>
      </div>

      <Modal
        open={isAssignOpen}
        title="Assign ticket"
        description="Enter the UUID of a support agent, manager, or admin."
        onClose={() => setIsAssignOpen(false)}
      >
        <div className="flex flex-col gap-4">
          <Field label="Assignee ID" htmlFor="assignee-id">
            <input
              id="assignee-id"
              className="input"
              placeholder="e.g. 3f2c…"
              value={assigneeId}
              onChange={(event) => setAssigneeId(event.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setIsAssignOpen(false)}>
              Cancel
            </Button>
            <Button
              isLoading={assign.isPending}
              onClick={async () => {
                await assign.mutateAsync(assigneeId || null);
                setIsAssignOpen(false);
                setAssigneeId("");
              }}
            >
              {detail.assignee_id ? "Reassign" : "Assign"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function BackLink() {
  return (
    <Link
      to="/tickets"
      className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="h-4 w-4" aria-hidden />
      Back to tickets
    </Link>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between px-5 py-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium">{value}</dd>
    </div>
  );
}