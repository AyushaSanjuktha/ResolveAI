import { apiClient } from "./client";
import type { Paginated, SLAConfiguration, SLASummary, TicketSLA } from "@/types";

export async function fetchSLAConfigs(): Promise<SLAConfiguration[]> {
  const { data } = await apiClient.get<SLAConfiguration[]>("/api/v1/sla/configs");
  return data;
}

export async function upsertSLAConfig(
  priority: string,
  input: {
    response_time_minutes: number;
    resolution_time_minutes: number;
    is_active: boolean;
  },
): Promise<SLAConfiguration> {
  const { data } = await apiClient.put<SLAConfiguration>(
    `/api/v1/sla/configs/${priority}`,
    input,
  );
  return data;
}

export async function fetchSLASummary(): Promise<SLASummary> {
  const { data } = await apiClient.get<SLASummary>("/api/v1/sla/summary");
  return data;
}

export async function fetchBreachedTickets(
  page = 1,
  pageSize = 20,
): Promise<Paginated<TicketSLA>> {
  const { data } = await apiClient.get<Paginated<TicketSLA>>(
    "/api/v1/sla/breached",
    { params: { page, page_size: pageSize } },
  );
  return data;
}