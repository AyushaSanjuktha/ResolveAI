import { FileText } from "lucide-react";

import { Badge } from "@/components/ui";
import type { Citation } from "@/types";

export function CitationList({ citations }: { citations: Citation[] }) {
  if (citations.length === 0) return null;

  const cited = citations.filter((citation) => citation.is_cited);

  return (
    <div className="mt-3 border-t border-border pt-3">
      <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        Sources ({cited.length > 0 ? cited.length : citations.length})
      </p>
      <ul className="flex flex-col gap-1.5">
        {(cited.length > 0 ? cited : citations).map((citation) => (
          <li key={`${citation.chunk_id}-${citation.source_index}`}>
            <CitationCard citation={citation} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function CitationCard({ citation }: { citation: Citation }) {
  return (
    <div className="flex items-start gap-2 rounded-md border border-border bg-muted/40 px-3 py-2">
      <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium">
          <span className="text-muted-foreground">[{citation.source_index}]</span>{" "}
          {citation.document_title}
        </p>
        <p className="mt-0.5 text-xs text-muted-foreground">{citation.location}</p>
      </div>
      <Badge tone="neutral" className="shrink-0">
        {citation.relevance_score.toFixed(2)}
      </Badge>
    </div>
  );
}