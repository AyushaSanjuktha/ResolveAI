import { beforeEach, describe, expect, it, vi } from "vitest";
import MockAdapter from "axios-mock-adapter";
import { apiClient, getToken, setToken, TOKEN_STORAGE_KEY } from "./client";

let mock: MockAdapter;

beforeEach(() => {
  localStorage.clear();
  mock = new MockAdapter(apiClient);
});

describe("api client token handling", () => {
  it("stores and reads a token", () => {
    setToken("a.b.c");
    expect(getToken()).toBe("a.b.c");
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe("a.b.c");
  });

  it("clears the token when set to null", () => {
    setToken("a.b.c");
    setToken(null);
    expect(getToken()).toBeNull();
  });

  it("does not throw when storage is unavailable", () => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = () => {
      throw new Error("storage blocked");
    };
    expect(() => setToken("token")).not.toThrow();
    expect(getToken()).toBeNull();
    Storage.prototype.setItem = original;
  });
});

describe("api client request behaviour", () => {
  it("attaches the bearer token to requests", async () => {
    setToken("a.b.c");
    mock.onGet("/api/v1/auth/me").reply((config) => {
      expect(config.headers?.Authorization).toBe("Bearer a.b.c");
      return [200, {}];
    });

    await apiClient.get("/api/v1/auth/me");
    expect(mock.history.get.length).toBe(1);
  });

  it("clears the session and redirects on a 401 from a protected route", async () => {
    // jsdom cannot navigate, so the redirect is observed via a spy.
    const assign = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, assign },
    });

    setToken("a.b.c");
    mock.onGet("/api/v1/tickets").reply(401, {
      error: { code: "unauthorized", message: "Token expired" },
    });

    await expect(apiClient.get("/api/v1/tickets")).rejects.toBeTruthy();
    expect(getToken()).toBeNull();
    expect(assign).toHaveBeenCalledWith("/login");

    Object.defineProperty(window, "location", {
      configurable: true,
      value: originalLocation,
    });
  });

  it("does not sign the user out for a 401 on an auth route", async () => {
    setToken("a.b.c");
    mock.onPost("/api/v1/auth/login").reply(401, {
      error: { message: "Invalid email or password." },
    });

    await expect(
      apiClient.post("/api/v1/auth/login", {}),
    ).rejects.toBeTruthy();
    expect(getToken()).toBe("a.b.c");
  });
});