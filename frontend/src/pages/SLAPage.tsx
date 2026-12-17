import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Clock } from "lucide-react";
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
  Spinner,
  StatCard,
} from "@/components/ui";
import { useAuth } from "@/context/AuthContext";
import { useBreachedTickets, useSLAConfigs, useSLASummary, useUpsertSLAConfig } from "@/hooks/useSLA";
import { formatDuration } from "@/lib/utils";
import type { SLAConfiguration, TicketPriority } from "@/types";

const PRIORITIES: TicketPriority[] = ["critical", "high", "medium", "low"];

const slaSchema = z.object({
  response_time_minutes: z.coerce
    .number()
    .int("Must be a whole number")
    .min(1, "At least 1 minute")
    .max(43200, "Too large"),
  resolution_time_minutes: z.coerce
    .number()
    .int("Must be a whole number")
    .min(1, "At least 1 minute")
    .max(129600, "Too large"),
  is_active: z.boolean(),
});

export default function SLAPage() {
  const { isStaff } = useAuth();
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<SLAConfiguration | null>(null);

  const configs = useSLASummary();
  const breached = useBreachedTickets(page, 10);
  const saveConfig = useUpsertSLAConfig();

  const summary = configs.data;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">SLA management</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Response and resolution targets, deadlines, and breach detection.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="On track" value={summary?.on_track ?? 0} tone="success" />
        <StatCard label="At risk" value={summary?.at_risk ?? 0} tone="warning" />
        <StatCard label="Breached" value={summary?.breached ?? 0} tone="danger" icon={AlertTriangle} />
        <StatCard label="Met" value={summary?.met ?? 0} icon={Clock} />
      </div>

      <SLAConfigTable onEdit={setEditing} canEdit={isStaff} />

      <Card>
        <CardHeader
          title="Breached tickets"
          description="Tickets that missed a response or resolution deadline"
        />
        {breached.isLoading ? (
          <Spinner label="Loading breached tickets…" />
        ) : breached.isError ? (
          <ErrorState
            message="Failed to load breached tickets."
            onRetry={() => void breached.refetch()}
          />
        ) : (breached.data?.items.length ?? 0) === 0 ? (
          <p className="px-5 py-6 text-center text-sm text-muted-foreground">
            No breaches. Every ticket is within its SLA.
          </p>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-border">
                  <tr>
                    <th className="th">Ticket</th>
                    <th className="th">Priority</th>
                    <th className="th">Breach</th>
                    <th className="th">Response due</th>
                    <th className="th">Resolution due</th>
                    <th className="th">Remaining</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {breached.data?.items.map((item) => (
                    <tr key={item.ticket_id} className="hover:bg-muted/40">
                      <td className="td">
                        <Link
                          to={`/tickets/${item.ticket_id}`}
                          className="font-medium text-primary hover:underline"
                        >
                          {item.priority} SLA
                        </Link>
                      </td>
                      <td className="td">
                        <Badge tone="neutral">{item.priority}</Badge>
                      </td>
                      <td className="td">
                        {item.is_response_breached ? (
                          <Badge tone="danger">Response</Badge>
                        ) : (
                          <Badge tone="danger">Resolution</Badge>
                        )}
                      </td>
                      <td className="td text-muted-foreground">
                        {item.first_response_due_at
                          ? new Date(item.first_response_due_at).toLocaleString()
                          : "—"}
                      </td>
                      <td className="td text-muted-foreground">
                        {item.resolution_due_at
                          ? new Date(item.resolution_due_at).toLocaleString()
                          : "—"}
                      </td>
                      <td className="td text-muted-foreground">
                        {item.response_remaining_seconds !== null
                          ? formatDuration(item.response_remaining_seconds)
                          : formatDuration(item.resolution_remaining_seconds)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {(breached.data?.total_pages ?? 0) > 1 ? (
              <div className="flex justify-end gap-2 border-t border-border px-5 py-3">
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
                  disabled={page >= (breached.data?.total_pages ?? 1)}
                  onClick={() => setPage((current) => current + 1)}
                >
                  Next
                </Button>
              </div>
            ) : null}
          </>
        )}
      </Card>

      {editing ? (
        <SLAEditModal
          config={editing}
          onClose={() => setEditing(null)}
          onSubmit={async (values) => {
            await saveConfig.mutateAsync({
              priority: editing.priority,
              input: {
                response_time_minutes: values.response_time_minutes,
                resolution_time_minutes: values.resolution_time_minutes,
                is_active: values.is_active,
              },
            });
            setEditing(null);
          }}
          isSaving={saveConfig.isPending}
        />
      ) : null}
    </div>
  );
}

function SLAConfigTable({
  onEdit,
  canEdit,
}: {
  onEdit: (config: SLAConfiguration) => void;
  canEdit: boolean;
}) {
  const configs = useSLAConfigs();
  const ordered = [...(configs.data ?? [])].sort(
    (a, b) => PRIORITIES.indexOf(a.priority) - PRIORITIES.indexOf(b.priority),
  );

  return (
    <Card>
      <CardHeader title="SLA targets" description="Configured per ticket priority" />
      {configs.isLoading ? (
        <Spinner label="Loading SLA targets…" />
      ) : configs.isError ? (
        <ErrorState
          message="Failed to load SLA targets."
          onRetry={() => void configs.refetch()}
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="border-b border-border">
              <tr>
                <th className="th">Priority</th>
                <th className="th">Response target</th>
                <th className="th">Resolution target</th>
                <th className="th">Active</th>
                {canEdit ? <th className="th text-right">Actions</th> : null}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {ordered.map((config) => (
                <tr key={config.id} className="hover:bg-muted/40">
                  <td className="td">
                    <Badge tone="neutral">{config.priority}</Badge>
                  </td>
                  <td className="td">{formatDuration(config.response_time_minutes * 60)}</td>
                  <td className="td">{formatDuration(config.resolution_time_minutes * 60)}</td>
                  <td className="td">
                    {config.is_active ? (
                      <Badge tone="success">Active</Badge>
                    ) : (
                      <Badge tone="neutral">Disabled</Badge>
                    )}
                  </td>
                  {canEdit ? (
                    <td className="td text-right">
                      <Button variant="secondary" size="sm" onClick={() => onEdit(config)}>
                        Edit
                      </Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function SLAEditModal({
  config,
  onClose,
  onSubmit,
  isSaving,
}: {
  config: SLAConfiguration;
  onClose: () => void;
  onSubmit: (values: z.infer<typeof slaSchema>) => Promise<unknown>;
  isSaving: boolean;
}) {
  const {
    register,
    handleSubmit,
    setValue,
    watch,
    formState: { errors },
  } = useForm<z.infer<typeof slaSchema>>({
    resolver: zodResolver(slaSchema),
    defaultValues: {
      response_time_minutes: config.response_time_minutes,
      resolution_time_minutes: config.resolution_time_minutes,
      is_active: config.is_active,
    },
  });

  const isActive = watch("is_active");

  return (
    <Modal
      open
      title={`SLA target — ${config.priority}`}
      description="Resolution time must be greater than or equal to response time."
      onClose={onClose}
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={handleSubmit(async (values) => {
          await onSubmit(values);
        })}
      >
        <Field
          label="Response time (minutes)"
          htmlFor="response-minutes"
          error={errors.response_time_minutes?.message}
        >
          <input
            id="response-minutes"
            type="number"
            className="input"
            {...register("response_time_minutes")}
          />
        </Field>

        <Field
          label="Resolution time (minutes)"
          htmlFor="resolution-minutes"
          error={errors.resolution_time_minutes?.message}
        >
          <input
            id="resolution-minutes"
            type="number"
            className="input"
            {...register("resolution_time_minutes")}
          />
        </Field>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-input"
            checked={isActive}
            onChange={(event) => setValue("is_active", event.target.checked)}
          />
          Active
        </label>

        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" isLoading={isSaving}>
            Save target
          </Button>
        </div>
      </form>
    </Modal>
  );
}
