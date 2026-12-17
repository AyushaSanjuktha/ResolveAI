import { apiClient } from "./client";
import type { TokenResponse, UserRead } from "@/types";

export async function login(email: string, password: string): Promise<TokenResponse> {
  const { data } = await apiClient.post<TokenResponse>("/api/v1/auth/login", {
    email,
    password,
  });
  return data;
}

export async function register(input: {
  email: string;
  full_name: string;
  password: string;
}): Promise<UserRead> {
  const { data } = await apiClient.post<UserRead>("/api/v1/auth/register", input);
  return data;
}

export async function fetchCurrentUser(): Promise<UserRead> {
  const { data } = await apiClient.get<UserRead>("/api/v1/auth/me");
  return data;
}