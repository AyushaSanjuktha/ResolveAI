import axios, { type AxiosError, type AxiosInstance } from "axios";

/**
 * Centralised API client.
 *
 * - Base URL comes from `VITE_API_BASE_URL` (empty by default, which makes
 *   requests relative so the Vite dev proxy forwards them to the backend).
 * - The JWT is attached from localStorage on every request.
 * - A 401 clears the session and redirects to login, so expired tokens never
 *   leave the app in a broken state.
 */

export const TOKEN_STORAGE_KEY = "resolveai.access_token";

const TOKEN_EVENT = "resolveai:auth-change";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Storage can be unavailable (private mode); the session is memory-only.
  }
  window.dispatchEvent(new Event(TOKEN_EVENT));
}

export function subscribeToAuthChanges(handler: () => void): () => void {
  window.addEventListener(TOKEN_EVENT, handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener(TOKEN_EVENT, handler);
    window.removeEventListener("storage", handler);
  };
}

function redirectToLogin() {
  if (window.location.pathname !== "/login") {
    window.location.assign("/login");
  }
}

export const apiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  headers: { "Content-Type": "application/json" },
  timeout: 60_000,
});

apiClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      const isAuthRoute = error.config?.url?.includes("/auth/");
      if (!isAuthRoute) {
        setToken(null);
        redirectToLogin();
      }
    }
    return Promise.reject(error);
  },
);

/** Uploads must not carry the JSON content type. */
export const uploadClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  timeout: 120_000,
});

uploadClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});