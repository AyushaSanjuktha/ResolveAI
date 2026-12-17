import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { PriorityBadge, SLABadge, SLA_LABELS, STATUS_LABELS, StatusBadge } from "@/components/tickets/badges";

describe("ticket badges", () => {
  it("renders the priority verbatim", () => {
    render(<PriorityBadge priority="critical" />);
    expect(screen.getByText("critical")).toBeInTheDocument();
  });

  it("renders friendly status labels", () => {
    render(<StatusBadge status="waiting_on_customer" />);
    expect(screen.getByText("Waiting on customer")).toBeInTheDocument();
  });

  it("renders friendly SLA labels", () => {
    render(<SLABadge status="at_risk" />);
    expect(screen.getByText("At risk")).toBeInTheDocument();
  });

  it("maps every status to a label", () => {
    const statuses = ["open", "in_progress", "waiting_on_customer", "resolved", "closed"] as const;
    for (const status of statuses) {
      expect(STATUS_LABELS[status]).toBeTruthy();
    }
  });

  it("maps every SLA status to a label", () => {
    const statuses = ["on_track", "at_risk", "breached", "met"] as const;
    for (const status of statuses) {
      expect(SLA_LABELS[status]).toBeTruthy();
    }
  });
});