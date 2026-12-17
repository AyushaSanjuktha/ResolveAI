import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { App } from "@/App";
import { AuthContext, type AuthState } from "@/context/AuthContext";

const signedOut: AuthState = {
  user: null,
  isAuthenticated: false,
  isLoading: false,
  login: async () => {
    throw new Error("not used");
  },
  register: async () => {
    throw new Error("not used");
  },
  logout: () => {},
  hasRole: () => false,
  isStaff: false,
};

function renderApp(route: string, auth: Partial<AuthState> = {}) {
  const value: AuthState = { ...signedOut, ...auth };
  return render(
    <AuthContext.Provider value={value}>
      <MemoryRouter initialEntries={[route]}>
        <App />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("routing and protected routes", () => {
  it("renders the login page at /login", () => {
    renderApp("/login");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("renders the registration page at /register", () => {
    renderApp("/register");
    expect(screen.getByRole("heading", { name: "Create an account" })).toBeInTheDocument();
  });

  it("redirects an unauthenticated user away from a protected route", () => {
    renderApp("/tickets");
    // The login form is shown instead of the ticket list.
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("redirects an unauthenticated user away from the copilot", () => {
    renderApp("/copilot");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows a restoring-session state while auth is loading", () => {
    renderApp("/tickets", { isLoading: true });
    expect(screen.getByText(/restoring session/i)).toBeInTheDocument();
  });

  it("shows a not-found page for an unknown authenticated route", () => {
    renderApp("/does-not-exist", {
      isAuthenticated: true,
      user: {
        id: "u",
        email: "e@x.test",
        full_name: "Tester",
        role: "employee",
        is_active: true,
        created_at: "",
        updated_at: "",
      },
      isStaff: false,
    });
    expect(screen.getByText(/page not found/i)).toBeInTheDocument();
  });
});