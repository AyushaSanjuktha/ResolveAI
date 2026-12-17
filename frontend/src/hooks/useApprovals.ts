import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import * as approvalsApi from "@/api/approvals";
import { toApiError } from "@/lib/utils";
import type { Approval } from "@/types";

export type ApprovalFilter = "pending" | "approved" | "rejected" | undefined;

export function useApprovals(status: ApprovalFilter = "pending") {
  return useQuery<Approval[], Error>({
    queryKey: ["approvals", status],
    queryFn: () => approvalsApi.fetchApprovals(status),
  });
}

export function useDecideApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { id: string; approve: boolean; decision_note?: string }) => {
      const { id, ...body } = input;
      return approvalsApi.decideApproval(id, body);
    },
    onSuccess: (approval) => {
      void queryClient.invalidateQueries({ queryKey: ["approvals"] });
      toast.success(
        `Request ${approval.status === "approved" ? "approved" : "rejected"}`,
      );
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to record decision")),
  });
}