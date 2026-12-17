import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import * as knowledgeApi from "@/api/knowledge";
import { toApiError } from "@/lib/utils";
import type {
  KnowledgeDocument,
  KnowledgeDocumentDetail,
  SearchResponse,
} from "@/types";

export const SUPPORTED_EXTENSIONS = [".pdf", ".docx", ".txt", ".csv"] as const;
export const ACCEPT_ATTRIBUTE = SUPPORTED_EXTENSIONS.join(",");

export function useDocuments(category?: string, status?: string, enabled = true) {
  return useQuery<{ total: number; items: KnowledgeDocument[] }, Error>({
    queryKey: ["documents", category, status],
    queryFn: () => knowledgeApi.fetchDocuments(category, status),
    enabled,
  });
}

export function useDocument(id: string | undefined) {
  return useQuery<KnowledgeDocumentDetail, Error>({
    queryKey: ["document", id],
    queryFn: () => knowledgeApi.fetchDocument(id as string),
    enabled: Boolean(id),
  });
}

export function useUploadDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: knowledgeApi.uploadDocument,
    onSuccess: (document) => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      if (document.status === "failed") {
        toast.error(`${document.original_filename} failed to process`);
      } else {
        toast.success(`${document.original_filename} indexed (${document.chunk_count} chunks)`);
      }
    },
    onError: (error: Error) => toast.error(toApiError(error, "Upload failed")),
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: knowledgeApi.deleteDocument,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      toast.success("Document deleted");
    },
    onError: (error: Error) => toast.error(toApiError(error, "Delete failed")),
  });
}

export function useKnowledgeSearch(params: {
  query: string;
  top_k?: number;
  category?: string;
}) {
  return useQuery<SearchResponse, Error>({
    queryKey: ["knowledge-search", params],
    queryFn: () => knowledgeApi.searchKnowledge(params),
    enabled: params.query.trim().length > 0,
    retry: false,
  });
}

export function validateUploadFile(file: File): string | null {
  const extension = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
  if (!(SUPPORTED_EXTENSIONS as readonly string[]).includes(extension)) {
    return `Unsupported file type. Allowed: ${SUPPORTED_EXTENSIONS.join(", ")}`;
  }
  const maxBytes = 100 * 1024 * 1024;
  if (file.size > maxBytes) {
    return "File exceeds the 100 MB limit.";
  }
  return null;
}