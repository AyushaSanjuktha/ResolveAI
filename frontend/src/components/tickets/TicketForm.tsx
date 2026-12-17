import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";

import { Button, Field, Select } from "@/components/ui";
import type { Ticket, TicketPriority } from "@/types";

const CATEGORIES = [
  "it_support",
  "hr",
  "facilities",
  "billing",
  "technical",
  "general",
];

export const ticketSchema = z.object({
  title: z
    .string()
    .trim()
    .min(3, "At least 3 characters")
    .max(255),
  description: z
    .string()
    .trim()
    .min(5, "At least 5 characters")
    .max(10000),
  category: z.string().trim().min(2, "Category is required").max(64),
  priority: z.enum(["low", "medium", "high", "critical"]),
});

export type TicketFormValues = z.infer<typeof ticketSchema>;

interface TicketFormProps {
  defaultValues?: Partial<Ticket>;
  onSubmit: (values: TicketFormValues) => Promise<unknown> | void;
  onCancel?: () => void;
  submitLabel: string;
  isSubmitting?: boolean;
}

export function TicketForm({
  defaultValues,
  onSubmit,
  onCancel,
  submitLabel,
  isSubmitting = false,
}: TicketFormProps) {
  const {
    register,
    handleSubmit,
    setValue,
    watch,
    formState: { errors },
  } = useForm<TicketFormValues>({
    resolver: zodResolver(ticketSchema),
    defaultValues: {
      title: defaultValues?.title ?? "",
      description: defaultValues?.description ?? "",
      category: defaultValues?.category ?? "it_support",
      priority: defaultValues?.priority ?? "medium",
    },
  });

  const priority = watch("priority");
  const category = watch("category");

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={handleSubmit(async (values) => {
        // Callers receive validated values only, never the synthetic event.
        await onSubmit(values);
      })}
      noValidate
    >
      <Field label="Title" htmlFor="title" error={errors.title?.message}>
        <input id="title" className="input" {...register("title")} />
      </Field>

      <Field label="Description" htmlFor="description" error={errors.description?.message}>
        <textarea
          id="description"
          rows={5}
          className="input resize-y"
          {...register("description")}
        />
      </Field>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Category" htmlFor="category" error={errors.category?.message}>
          <Select
            id="category"
            value={category}
            onChange={(event) => setValue("category", event.target.value)}
          >
            {CATEGORIES.map((option) => (
              <option key={option} value={option}>
                {option.replace("_", " ")}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Priority" htmlFor="priority" error={errors.priority?.message}>
          <Select
            id="priority"
            value={priority}
            onChange={(event) =>
              setValue("priority", event.target.value as TicketPriority)
            }
          >
            {(["low", "medium", "high", "critical"] as const).map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      <div className="flex justify-end gap-2">
        {onCancel ? (
          <Button type="button" variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
        <Button type="submit" isLoading={isSubmitting}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}