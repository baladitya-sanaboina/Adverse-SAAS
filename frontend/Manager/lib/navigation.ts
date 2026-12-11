import {
  CalendarClock,
  CalendarCheck,
  FolderOpen,
  CalendarDays,
  CalendarRange,
  ChartNoAxesCombined,
  ClipboardCheck,
  ClipboardList,
  Contact,
  FileSearch,
  Gauge,
  HandCoins,
  Mail,
  MessagesSquare,
  NotebookTabs,
  UserRound,
  UsersRound,
  Receipt,
} from "lucide-react";

// `access`: the Access Control switch that can hide the page (owner request 2026-12-03).
export const navigationItems = [
  { href: "/dashboard", label: "Dashboard", icon: Gauge },
  { href: "/tasks", label: "My Tasks", icon: ClipboardList, access: "feature.tasks", module: "TASKS" },
  // Videos in review on their tasks (owner request 2026-12-11); Access Control can hide it.
  { href: "/reviews", label: "Reviews", icon: ClipboardCheck, access: "page.reviews", module: "TASKS" },
  { href: "/earnings", label: "My Earnings", icon: HandCoins, access: "page.earnings", module: "TASKS" },
  { href: "/sheets", label: "Payment Sheets", icon: NotebookTabs, access: "page.sheets", module: "TASKS" },
  { href: "/calendar", label: "Work Calendar", icon: CalendarDays, access: "page.work_calendar" },
  // Content calendars of the clients the admin gave access to (owner request 2026-11-26).
  { href: "/content-calendar", label: "Content Calendar", icon: CalendarRange, access: "feature.content_calendar" },
  { href: "/leave", label: "My Leave", icon: CalendarCheck, access: "page.leave", accessOff: true },
  {
    href: "/brand-library",
    label: "Client Brand Library",
    icon: FolderOpen,
    access: "page.brand_library",
    accessOff: true,
  },
  { href: "/chat", label: "Chat", icon: MessagesSquare, access: "page.chat" },
  // Mail opens in its own tab (owner request 2026-11-15).
  { href: "/mail", label: "Mail", icon: Mail, access: "page.mail", newTab: true },
  // Events, meetings, deadlines and todos (owner request 2026-11-15).
  { href: "/agenda", label: "Calendar", icon: CalendarClock, access: "page.agenda" },
  {
    href: "/employees",
    label: "Team",
    icon: UsersRound,
    access: "page.team",
    module: "EMPLOYEES",
    feature: "EMPLOYEE_MANAGEMENT",
  },
  {
    href: "/clients",
    label: "Clients",
    icon: Contact,
    access: "page.clients",
    module: "CLIENTS",
    feature: "CLIENT_MANAGEMENT",
  },
  { href: "/crm", label: "CRM", icon: ChartNoAxesCombined, access: "page.crm", module: "CRM", feature: "CRM" },
  // Job applications, only when the admin turns them on in Access Control (owner request 2026-12-08).
  { href: "/careers", label: "Careers", icon: FileSearch, access: "feature.applications", accessOff: true },
  // The Admin's expense notebook, only when the Admin gives it (owner request 2026-12-11).
  { href: "/expenses", label: "Expenses", icon: Receipt, access: "feature.expenses", accessOff: true },
  { href: "/profile", label: "Profile", icon: UserRound },
] as const;
