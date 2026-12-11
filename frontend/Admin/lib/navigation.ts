import {
  CalendarClock,
  CalendarCheck,
  FolderOpen,
  CalendarDays,
  ChartNoAxesCombined,
  ClipboardCheck,
  ClipboardList,
  Contact,
  FileSearch,
  FileSignature,
  Gauge,
  Mail,
  MessagesSquare,
  NotebookTabs,
  PiggyBank,
  Receipt,
  ReceiptText,
  Settings,
  UserRound,
  UsersRound,
  Wallet,
  LockKeyhole,
} from "lucide-react";

export const navigationItems = [
  { href: "/dashboard", label: "Dashboard", icon: Gauge },
  {
    href: "/employees",
    label: "Employees",
    icon: UsersRound,
    module: "EMPLOYEES",
    feature: "EMPLOYEE_MANAGEMENT",
  },
  { href: "/careers", label: "Careers", icon: FileSearch, accountEmail: "admin@adverseindia.com" },
  { href: "/clients", label: "Clients", icon: Contact, module: "CLIENTS", feature: "CLIENT_MANAGEMENT" },
  { href: "/tasks", label: "Tasks", icon: ClipboardList, module: "TASKS", feature: "TASKS" },
  // Every video in review with its versions and changes (owner request 2026-12-11).
  { href: "/reviews", label: "Reviews", icon: ClipboardCheck, module: "TASKS", feature: "TASKS" },
  { href: "/calendar", label: "Content Calendar", icon: CalendarDays, module: "TASKS", feature: "TASKS" },
  // Which clients each manager or employee may see or work on (owner request 2026-11-26).
  // Access Control (owner request 2026-12-03; was Client Access): pages, features and client access.
  { href: "/client-access", label: "Access Control", icon: LockKeyhole, module: "TASKS", feature: "TASKS" },
  { href: "/leave", label: "Team Leave", icon: CalendarCheck },
  { href: "/brand-library", label: "Client Brand Library", icon: FolderOpen },
  { href: "/chat", label: "Chat", icon: MessagesSquare },
  // Mail opens in its own tab (owner request 2026-11-15).
  { href: "/mail", label: "Mail", icon: Mail, newTab: true },
  // Events, meetings, deadlines and todos (owner request 2026-11-15).
  { href: "/agenda", label: "Calendar", icon: CalendarClock },
  // Admin-only money pages: gated by role permission, not by the subscription plan.
  { href: "/payments", label: "Payments", icon: Wallet, module: "FINANCE" },
  { href: "/sheets", label: "Payment Sheets", icon: NotebookTabs, module: "FINANCE" },
  { href: "/invoices", label: "Invoices", icon: ReceiptText, module: "FINANCE" },
  // What each person's work brought in and what the Admin kept (owner request 2026-11-28).
  { href: "/earnings", label: "Earnings", icon: PiggyBank, module: "FINANCE" },
  // The Admin's own expense notebook (owner request 2026-12-11): not part of payments or earnings.
  { href: "/expenses", label: "Expenses", icon: Receipt },
  // Onboarding documents (owner request 2026-11-15): Admin only; the API refuses other roles.
  { href: "/documents", label: "Documents", icon: FileSignature },
  { href: "/crm", label: "CRM", icon: ChartNoAxesCombined, module: "CRM", feature: "CRM" },
  { href: "/profile", label: "My Profile", icon: UserRound },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;
