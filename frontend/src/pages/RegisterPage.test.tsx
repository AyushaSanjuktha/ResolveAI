import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { AuthContext, type AuthState } from "@/context/AuthContext";
import RegisterPage from "@/pages/RegisterPage";
import { renderWithProviders } from "@/test/utils";

function renderRegister(register = vi.fn().mockResolvedValue(undefined)) {
  const value: AuthState = {
    user: null,
    isAuthenticated: false,
    isLoading: false,
    login: vi.fn(),
    register,
    logout: vi.fn(),
    hasRole: () => false,
    isStaff: false,
  };
  return {
    ...renderWithProviders(
      <AuthContext.Provider value={value}>
        <RegisterPage />
      </AuthContext.Provider>,
      { route: "/register" },
    ),
    register,
  };
}

describe("RegisterPage", () => {
  it("renders the full registration form", () => {
    renderRegister();
    expect(screen.getByLabelText("Full name")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password", { exact: true })).toBeInTheDocument();
    expect(screen.getByLabelText("Confirm password")).toBeInTheDocument();
  });

  it("rejects a weak password with each rule explained", async () => {
    const user = userEvent.setup();
    const { register } = renderRegister();

    await user.type(screen.getByLabelText("Full name"), "Weak Password");
    await user.type(screen.getByLabelText("Email"), "weak@resolveai.test");
    await user.type(screen.getByLabelText("Password", { exact: true }), "alllowercase1!");
    await user.type(screen.getByLabelText("Confirm password"), "alllowercase1!");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(/uppercase letter/i)).toBeInTheDocument();
    expect(register).not.toHaveBeenCalled();
  });

  it("rejects mismatched confirmation", async () => {
    const user = userEvent.setup();
    const { register } = renderRegister();

    await user.type(screen.getByLabelText("Full name"), "Mismatch Tester");
    await user.type(screen.getByLabelText("Email"), "mismatch@resolveai.test");
    await user.type(screen.getByLabelText("Password", { exact: true }), "StrongPass!1");
    await user.type(screen.getByLabelText("Confirm password"), "DifferentPass!1");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument();
    expect(register).not.toHaveBeenCalled();
  });

  it("submits when every field is valid", async () => {
    const user = userEvent.setup();
    const { register } = renderRegister();

    await user.type(screen.getByLabelText("Full name"), "New Employee");
    await user.type(screen.getByLabelText("Email"), "new@resolveai.test");
    await user.type(screen.getByLabelText("Password", { exact: true }), "StrongPass!1");
    await user.type(screen.getByLabelText("Confirm password"), "StrongPass!1");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    await vi.waitFor(() => {
      expect(register).toHaveBeenCalledWith({
        email: "new@resolveai.test",
        full_name: "New Employee",
        password: "StrongPass!1",
      });
    });
  });

  it("surfaces the API error on failure", async () => {
    const user = userEvent.setup();
    const register = vi.fn().mockRejectedValue({
      response: { data: { error: { message: "An account with this email already exists." } } },
    });
    renderRegister(register);

    await user.type(screen.getByLabelText("Full name"), "Duplicate Tester");
    await user.type(screen.getByLabelText("Email"), "dupe@resolveai.test");
    await user.type(screen.getByLabelText("Password", { exact: true }), "StrongPass!1");
    await user.type(screen.getByLabelText("Confirm password"), "StrongPass!1");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "An account with this email already exists.",
    );
  });
});