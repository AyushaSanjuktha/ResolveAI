import { apiClient } from "./client";
import type { Approval } from "@/types";

export async function fetchApprovals(
  status?: "pending" | "approved" | "rejected",
): Promise<Approval[]> {
  const { data } = await apiClient.get<Approval[]>("/api/v1/approvals", {
    params: { status },
  });
  return data;
}

export async function decideApproval(
  id: string,
  input: { approve: boolean; decision_note?: string },
): Promise<Approval> {
  const { data } = await apiClient.post<Approval>(
    `/api/v1/approvals/${id}/decision`,
    input,
  );
  return data;
}