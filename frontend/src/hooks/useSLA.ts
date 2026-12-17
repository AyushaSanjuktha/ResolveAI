import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import * as slaApi from "@/api/sla";
import { toApiError } from "@/lib/utils";
import type {
  Paginated,
  SLAConfiguration,
  SLASummary,
  TicketPriority,
  TicketSLA,
} from "@/types";

export function useSLAConfigs() {
  return useQuery<SLAConfiguration[], Error>({
    queryKey: ["sla-configs"],
    queryFn: slaApi.fetchSLAConfigs,
  });
}

export function useSLASummary() {
  return useQuery<SLASummary, Error>({
    queryKey: ["sla-summary"],
    queryFn: slaApi.fetchSLASummary,
  });
}

export function useBreachedTickets(page = 1, pageSize = 20) {
  return useQuery<Paginated<TicketSLA>, Error>({
    queryKey: ["sla-breached", page, pageSize],
    queryFn: () => slaApi.fetchBreachedTickets(page, pageSize),
  });
}

export function useUpsertSLAConfig() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      priority,
      input,
    }: {
      priority: TicketPriority;
      input: {
        response_time_minutes: number;
        resolution_time_minutes: number;
        is_active: boolean;
      };
    }) => slaApi.upsertSLAConfig(priority, input),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: ["sla-configs"] });
      toast.success(`SLA target updated for ${variables.priority}`);
    },
    onError: (error: Error) => toast.error(toApiError(error, "Failed to save SLA target")),
  });
}