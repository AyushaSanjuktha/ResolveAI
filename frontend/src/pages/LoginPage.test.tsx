import { describe, expect, it, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { AuthContext, type AuthState } from "@/context/AuthContext";
import LoginPage from "@/pages/LoginPage";
import { renderWithProviders } from "@/test/utils";
import { makeUser } from "@/test/fixtures";

function renderLogin(overrides: Partial<AuthState> = {}) {
  const value: AuthState = {
    user: null,
    isAuthenticated: false,
    isLoading: false,
    login: vi.fn().mockResolvedValue(makeUser()),
    register: vi.fn(),
    logout: vi.fn(),
    hasRole: () => false,
    isStaff: false,
    ...overrides,
  };
  return {
    ...renderWithProviders(
      <AuthContext.Provider value={value}>
        <LoginPage />
      </AuthContext.Provider>,
      { route: "/login" },
    ),
    value,
  };
}

describe("LoginPage", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("renders email and password fields", () => {
    renderLogin();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("blocks submission when the email is invalid", async () => {
    const user = userEvent.setup();
    const { value } = renderLogin();

    await user.type(screen.getByLabelText("Email"), "not-an-email");
    await user.type(screen.getByLabelText("Password"), "SomePassword!1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText(/valid email/i)).toBeInTheDocument();
    expect(value.login).not.toHaveBeenCalled();
  });

  it("requires a password", async () => {
    const user = userEvent.setup();
    const { value } = renderLogin();

    await user.type(screen.getByLabelText("Email"), "alice@resolveai.test");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText(/password is required/i)).toBeInTheDocument();
    expect(value.login).not.toHaveBeenCalled();
  });

  it("calls login with the entered credentials", async () => {
    const user = userEvent.setup();
    const { value } = renderLogin();

    await user.type(screen.getByLabelText("Email"), "alice@resolveai.test");
    await user.type(screen.getByLabelText("Password"), "StrongPass!1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(value.login).toHaveBeenCalledWith("alice@resolveai.test", "StrongPass!1");
    });
  });

  it("shows the API error when login fails", async () => {
    const user = userEvent.setup();
    const login = vi.fn().mockRejectedValue({
      response: { data: { error: { message: "Invalid email or password." } } },
    });
    renderLogin({ login });

    await user.type(screen.getByLabelText("Email"), "alice@resolveai.test");
    await user.type(screen.getByLabelText("Password"), "WrongPass!1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
  });
});