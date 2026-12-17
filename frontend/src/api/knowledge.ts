import { uploadClient } from "./client";
import type {
  KnowledgeDocument,
  KnowledgeDocumentDetail,
  SearchResponse,
  Paginated,
} from "@/types";

export async function fetchDocuments(
  category?: string,
  status?: string,
): Promise<Paginated<KnowledgeDocument>> {
  const { data } = await uploadClient.get<Paginated<KnowledgeDocument>>(
    "/api/v1/knowledge/documents",
    { params: { category, status } },
  );
  return data;
}

export async function fetchDocument(id: string): Promise<KnowledgeDocumentDetail> {
  const { data } = await uploadClient.get<KnowledgeDocumentDetail>(
    `/api/v1/knowledge/documents/${id}`,
  );
  return data;
}

export async function uploadDocument(file: File): Promise<KnowledgeDocument> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await uploadClient.post<KnowledgeDocument>(
    "/api/v1/knowledge/upload",
    form,
  );
  return data;
}

export async function deleteDocument(id: string): Promise<void> {
  await uploadClient.delete(`/api/v1/knowledge/documents/${id}`);
}

export async function searchKnowledge(params: {
  query: string;
  top_k?: number;
  category?: string;
  use_reranker?: boolean;
}): Promise<SearchResponse> {
  const { data } = await uploadClient.get<SearchResponse>(
    "/api/v1/knowledge/search",
    { params },
  );
  return data;
}