import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  BookOpen,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  MessagesSquare,
  ShieldCheck,
  Ticket,
  Timer,
  X,
} from "lucide-react";

import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, exact: true },
  { to: "/copilot", label: "AI Copilot", icon: MessagesSquare },
  { to: "/conversations", label: "Conversations", icon: BookOpen },
  { to: "/tickets", label: "Tickets", icon: Ticket },
  { to: "/knowledge", label: "Knowledge Base", icon: BookOpen },
  { to: "/sla", label: "SLA", icon: Timer },
  { to: "/approvals", label: "Approvals", icon: ShieldCheck, staffOnly: true },
];

function roleLabel(role: string) {
  return role
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function AppLayout() {
  const { user, logout, isStaff } = useAuth();
  const [isMobileNavOpen, setIsMobileNavOpen] = useState(false);

  const items = NAV_ITEMS.filter((item) => !item.staffOnly || isStaff);

  const navigation = (
    <nav className="flex flex-col gap-1" aria-label="Main navigation">
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.exact}
          onClick={() => setIsMobileNavOpen(false)}
          className={({ isActive }) => cn("nav-link", isActive && "nav-link-active")}
        >
          <item.icon className="h-4 w-4 shrink-0" aria-hidden />
          {item.label}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-background">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-border bg-card md:block">
        <div className="flex h-16 items-center gap-2 border-b border-border px-5">
          <ListChecks className="h-5 w-5 text-primary" aria-hidden />
          <span className="font-semibold tracking-tight">ResolveAI</span>
        </div>
        <div className="p-3">{navigation}</div>
      </aside>

      {/* Mobile drawer */}
      {isMobileNavOpen ? (
        <div className="fixed inset-0 z-40 md:hidden">
          <div
            className="absolute inset-0 bg-black/40"
            aria-hidden
            onClick={() => setIsMobileNavOpen(false)}
          />
          <aside className="relative z-10 h-full w-64 border-r border-border bg-card">
            <div className="flex h-16 items-center justify-between border-b border-border px-4">
              <span className="font-semibold">ResolveAI</span>
              <Button
                variant="ghost"
                size="sm"
                aria-label="Close navigation"
                onClick={() => setIsMobileNavOpen(false)}
              >
                <X className="h-4 w-4" aria-hidden />
              </Button>
            </div>
            <div className="p-3">{navigation}</div>
          </aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center justify-between gap-4 border-b border-border bg-card px-4 md:px-6">
          <Button
            variant="ghost"
            size="sm"
            className="md:hidden"
            aria-label="Open navigation"
            onClick={() => setIsMobileNavOpen(true)}
          >
            <Menu className="h-4 w-4" aria-hidden />
          </Button>

          <p className="hidden text-sm text-muted-foreground md:block">
            Intelligent Knowledge & Support Copilot
          </p>

          <div className="flex items-center gap-3">
            <div className="text-right">
              <p className="text-sm font-medium leading-tight">{user?.full_name}</p>
              <p className="text-xs text-muted-foreground">{user?.email}</p>
            </div>
            <span className="badge border-primary/30 bg-primary/10 text-primary">
              {user ? roleLabel(user.role) : ""}
            </span>
            <Button variant="secondary" size="sm" onClick={logout}>
              <LogOut className="h-4 w-4" aria-hidden />
              Logout
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 md:px-6 md:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}