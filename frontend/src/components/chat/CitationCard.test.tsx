import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { CitationList } from "@/components/chat/CitationCard";
import { makeCitation } from "@/test/fixtures";

describe("CitationList", () => {
  it("renders nothing when there are no citations", () => {
    const { container } = render(<CitationList citations={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the document title and location for each cited source", () => {
    render(
      <CitationList
        citations={[makeCitation(), makeCitation({ source_index: 2, document_title: "IT_Support_Policy.txt", location: "page 3" })]}
      />,
    );

    expect(screen.getByText(/Sources \(2\)/)).toBeInTheDocument();
    expect(screen.getByText("Day6_Leave_Policy.txt")).toBeInTheDocument();
    expect(screen.getByText(/IT_Support_Policy\.txt/)).toBeInTheDocument();
    expect(screen.getByText("page 1")).toBeInTheDocument();
    expect(screen.getByText("page 3")).toBeInTheDocument();
  });

  it("prefers cited sources when some citations were not used", () => {
    render(
      <CitationList
        citations={[
          makeCitation({ is_cited: false, document_title: "Unused.txt" }),
          makeCitation({ is_cited: true, document_title: "Used.txt" }),
        ]}
      />,
    );

    expect(screen.getByText(/Sources \(1\)/)).toBeInTheDocument();
    expect(screen.getByText(/Used\.txt/)).toBeInTheDocument();
    expect(screen.queryByText(/Unused\.txt/)).not.toBeInTheDocument();
  });

  it("shows the relevance score", () => {
    render(<CitationList citations={[makeCitation({ relevance_score: 7.214 })]} />);
    expect(screen.getByText("7.21")).toBeInTheDocument();
  });
});