import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { MessageBubble } from "@/components/chat/MessageBubble";
import { makeMessage } from "@/test/fixtures";

describe("MessageBubble", () => {
  it("renders the message content", () => {
    render(<MessageBubble message={makeMessage({ content: "12 days of casual leave." })} />);
    expect(screen.getByText("12 days of casual leave.")).toBeInTheDocument();
  });

  it("labels user and assistant turns differently", () => {
    const { unmount } = render(
      <MessageBubble message={makeMessage({ role: "user", content: "How many leave days?" })} />,
    );
    expect(screen.getByLabelText("Your question")).toBeInTheDocument();
    unmount();

    render(<MessageBubble message={makeMessage({ content: "Twelve days." })} />);
    expect(screen.getByLabelText("Assistant answer")).toBeInTheDocument();
  });

  it("shows citations on assistant messages", () => {
    render(<MessageBubble message={makeMessage()} />);
    expect(screen.getByText(/Sources \(/)).toBeInTheDocument();
  });

  it("does not claim a source when there are none", () => {
    render(<MessageBubble message={makeMessage({ citations: [] })} />);
    expect(screen.queryByText(/Sources \(/)).not.toBeInTheDocument();
  });

  it("labels a refusal as insufficient context", () => {
    render(
      <MessageBubble
        message={makeMessage({
          outcome: "refused",
          refusal_reason: "no_relevant_sources",
          content: "The knowledge base does not contain sufficient information to answer this question.",
          citations: [],
        })}
      />,
    );
    expect(screen.getByText(/Insufficient context/i)).toBeInTheDocument();
    expect(
      screen.getByText(/does not contain sufficient information/i),
    ).toBeInTheDocument();
  });

  it("labels a guarded outcome as needing review", () => {
    render(<MessageBubble message={makeMessage({ outcome: "guarded" })} />);
    expect(screen.getByText(/Needs review/i)).toBeInTheDocument();
  });

  it("labels a failed turn as an error", () => {
    render(<MessageBubble message={makeMessage({ outcome: "error" })} />);
    expect(screen.getByText(/Error/i)).toBeInTheDocument();
    expect(screen.getByText(/the request failed/i)).toBeInTheDocument();
  });

  it("hides outcome badges for user turns", () => {
    render(<MessageBubble message={makeMessage({ role: "user", outcome: null })} />);
    expect(screen.queryByText(/Grounded answer/i)).not.toBeInTheDocument();
  });
});