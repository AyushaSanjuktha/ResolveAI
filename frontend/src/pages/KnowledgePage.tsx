import { useRef, useState } from "react";
import { BookOpen, Search, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";

import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Modal,
  Select,
  Spinner,
} from "@/components/ui";
import { useAuth } from "@/context/AuthContext";
import {
  ACCEPT_ATTRIBUTE,
  useDeleteDocument,
  useDocuments,
  useKnowledgeSearch,
  useUploadDocument,
  validateUploadFile,
} from "@/hooks/useKnowledge";
import { formatBytes, formatDateTime } from "@/lib/utils";
import type { IngestionStatus, KnowledgeDocument } from "@/types";

const CATEGORIES = ["", "hr", "leave", "it_support", "tickets", "company_policies", "general"];

const STATUS_TONES: Record<
  IngestionStatus,
  "neutral" | "primary" | "success" | "warning" | "danger"
> = {
  completed: "success",
  pending: "neutral",
  processing: "primary",
  failed: "danger",
};

export default function KnowledgePage() {
  const { isStaff } = useAuth();
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [pendingDelete, setPendingDelete] = useState<KnowledgeDocument | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const documents = useDocuments(category || undefined, status || undefined, isStaff);
  const upload = useUploadDocument();
  const remove = useDeleteDocument();
  const search = useKnowledgeSearch({
    query: searchQuery,
    top_k: 5,
    ...(category ? { category } : {}),
  });

  const items = documents.data?.items ?? [];

  function handleFiles(files: FileList | null) {
    if (!files) return;
    for (const file of Array.from(files)) {
      const validationError = validateUploadFile(file);
      if (validationError) {
        // Invalid files are reported immediately; valid ones toast from the
        // upload hook once the server confirms indexing.
        toast.error(`${file.name}: ${validationError}`);
        continue;
      }
      upload.mutate(file);
    }
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Knowledge base</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Ingested documents, their indexing status, and hybrid search.
          </p>
        </div>
        {isStaff ? (
          <>
            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPT_ATTRIBUTE}
              multiple
              className="hidden"
              onChange={(event) => handleFiles(event.target.files)}
              aria-label="Upload documents"
            />
            <Button
              onClick={() => fileInputRef.current?.click()}
              isLoading={upload.isPending}
            >
              <Upload className="h-4 w-4" aria-hidden />
              Upload documents
            </Button>
          </>
        ) : null}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {isStaff ? (
          <Card>
            <CardHeader
              title="Documents"
              description={`${documents.data?.total ?? 0} indexed`}
            />
            <div className="flex flex-wrap gap-3 border-b border-border px-5 py-3">
              <Select
                aria-label="Filter by category"
                className="h-9 w-44"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              >
                {CATEGORIES.map((option) => (
                  <option key={option || "all"} value={option}>
                    {option || "All categories"}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Filter by status"
                className="h-9 w-40"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                <option value="">All statuses</option>
                <option value="completed">Completed</option>
                <option value="failed">Failed</option>
                <option value="pending">Pending</option>
              </Select>
            </div>

            {documents.isLoading ? (
              <Spinner label="Loading documents…" />
            ) : documents.isError ? (
              <ErrorState
                message="Failed to load documents."
                onRetry={() => void documents.refetch()}
              />
            ) : items.length === 0 ? (
              <EmptyState
                icon={BookOpen}
                title="No documents"
                description={
                  isStaff
                    ? "Upload a PDF, DOCX, TXT or CSV file to index it."
                    : "No documents have been indexed yet."
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead className="border-b border-border">
                    <tr>
                      <th className="th">Document</th>
                      <th className="th">Category</th>
                      <th className="th">Status</th>
                      <th className="th">Chunks</th>
                      <th className="th">Size</th>
                      <th className="th">Indexed</th>
                      {isStaff ? <th className="th text-right">Actions</th> : null}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {items.map((document) => (
                      <tr key={document.id} className="hover:bg-muted/40">
                        <td className="td">
                          <p className="font-medium">{document.title}</p>
                          <p className="text-xs text-muted-foreground">
                            {document.original_filename} · {document.file_type}
                          </p>
                        </td>
                        <td className="td text-muted-foreground">{document.category}</td>
                        <td className="td">
                          <Badge tone={STATUS_TONES[document.status]}>
                            {document.status}
                          </Badge>
                        </td>
                        <td className="td tabular-nums">{document.chunk_count}</td>
                        <td className="td text-muted-foreground">
                          {formatBytes(document.size_bytes)}
                        </td>
                        <td className="td text-muted-foreground">
                          {formatDateTime(document.created_at)}
                        </td>
                        {isStaff ? (
                          <td className="td text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Delete ${document.original_filename}`}
                              onClick={() => setPendingDelete(document)}
                            >
                              <Trash2 className="h-4 w-4 text-destructive" aria-hidden />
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
        ) : null}

        <Card className={!isStaff ? "lg:col-span-2" : ""}>
          <CardHeader
            title="Knowledge search"
            description="Hybrid BM25 + dense retrieval with reranking"
          />
          <div className="flex gap-2 border-b border-border px-5 py-3">
            <label className="sr-only" htmlFor="kb-search">
              Search the knowledge base
            </label>
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden
              />
              <input
                id="kb-search"
                className="input pl-9"
                placeholder="Search indexed documents…"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
              />
            </div>
          </div>

          {searchQuery.trim().length === 0 ? (
            <EmptyState
              icon={Search}
              title="Search the knowledge base"
              description="Results include document name, location, and relevance score."
            />
          ) : search.isFetching ? (
            <Spinner label="Searching…" />
          ) : search.isError ? (
            <ErrorState message="Search failed." onRetry={() => void search.refetch()} />
          ) : (search.data?.results.length ?? 0) === 0 ? (
            <EmptyState
              icon={Search}
              title="No matches"
              description="No indexed chunk matched this query."
            />
          ) : (
            <ul className="divide-y divide-border">
              {search.data?.results.map((result) => (
                <li key={result.chunk_id} className="px-5 py-4">
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-sm font-medium">
                      [{result.rank}] {result.document_title}
                    </p>
                    <Badge tone="neutral">{result.score.toFixed(3)}</Badge>
                  </div>
                  <p className="mt-1 line-clamp-3 text-sm text-muted-foreground">
                    {result.content}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Modal
        open={Boolean(pendingDelete)}
        title="Delete document"
        description="The document and all of its indexed chunks will be removed. This cannot be undone."
        onClose={() => setPendingDelete(null)}
      >
        <div className="flex flex-col gap-4">
          <p className="text-sm">
            Delete <span className="font-medium">{pendingDelete?.original_filename}</span>?
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setPendingDelete(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              isLoading={remove.isPending}
              onClick={async () => {
                if (!pendingDelete) return;
                await remove.mutateAsync(pendingDelete.id);
                setPendingDelete(null);
              }}
            >
              Delete
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}