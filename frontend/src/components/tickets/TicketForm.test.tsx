import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { TicketForm } from "@/components/tickets/TicketForm";

describe("TicketForm", () => {
  it("renders with default create values", () => {
    render(<TicketForm submitLabel="Create ticket" onSubmit={vi.fn()} />);
    expect(screen.getByLabelText("Title")).toHaveValue("");
    expect(screen.getByLabelText("Priority")).toHaveValue("medium");
  });

  it("pre-fills fields when editing", () => {
    render(
      <TicketForm
        submitLabel="Save"
        onSubmit={vi.fn()}
        defaultValues={{
          title: "Existing issue",
          description: "A long enough description here.",
          category: "billing",
          priority: "critical",
        }}
      />,
    );
    expect(screen.getByLabelText("Title")).toHaveValue("Existing issue");
    expect(screen.getByLabelText("Priority")).toHaveValue("critical");
  });

  it("rejects a title shorter than three characters", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<TicketForm submitLabel="Create ticket" onSubmit={onSubmit} />);

    await user.type(screen.getByLabelText("Title"), "no");
    await user.type(screen.getByLabelText("Description"), "A sufficiently long description.");
    await user.click(screen.getByRole("button", { name: "Create ticket" }));

    expect(await screen.findByText(/at least 3 characters/i)).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("rejects a description shorter than five characters", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<TicketForm submitLabel="Create ticket" onSubmit={onSubmit} />);

    await user.type(screen.getByLabelText("Title"), "A valid title");
    await user.type(screen.getByLabelText("Description"), "abc");
    await user.click(screen.getByRole("button", { name: "Create ticket" }));

    expect(await screen.findByText(/at least 5 characters/i)).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits the selected priority and normalised fields", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(<TicketForm submitLabel="Create ticket" onSubmit={onSubmit} />);

    await user.type(screen.getByLabelText("Title"), "  Production outage  ");
    await user.type(screen.getByLabelText("Description"), "  API returns 503 for all users.  ");
    await user.selectOptions(screen.getByLabelText("Priority"), "critical");
    await user.selectOptions(screen.getByLabelText("Category"), "it_support");
    await user.click(screen.getByRole("button", { name: "Create ticket" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledWith({
        title: "Production outage",
        description: "API returns 503 for all users.",
        category: "it_support",
        priority: "critical",
      });
    });
  });

  it("disables the submit button while submitting", () => {
    render(
      <TicketForm submitLabel="Creating…" onSubmit={vi.fn()} isSubmitting />,
    );
    expect(screen.getByRole("button", { name: /creating/i })).toBeDisabled();
  });

  it("calls onCancel when cancel is pressed", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(
      <TicketForm submitLabel="Save" onSubmit={vi.fn()} onCancel={onCancel} />,
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
  });
});