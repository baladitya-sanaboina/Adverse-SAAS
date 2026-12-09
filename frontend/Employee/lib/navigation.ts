import {
  Banknote,
  CalendarClock,
  CalendarCheck,
  FolderOpen,
  CalendarDays,
  CalendarRange,
  ChartNoAxesCombined,
  ClipboardList,
  Contact,
  FileSearch,
  Gauge,
  Mail,
  MessagesSquare,
  UserRound,
} from "lucide-react";

// `access`: the Access Control switch that can hide the page (owner request 2026-12-03).
export const navigationItems = [
  { href: "/dashboard", label: "Dashboard", icon: Gauge },
  { href: "/tasks", label: "My Tasks", icon: ClipboardList, access: "feature.tasks", module: "TASKS" },
  { href: "/salary", label: "My Salary", icon: Banknote, access: "page.salary", module: "TASKS" },
  { href: "/calendar", label: "Work Calendar", icon: CalendarDays, access: "page.work_calendar" },
  // Content calendars of the clients the admin gave access to (owner request 2026-11-26).
  { href: "/content-calendar", label: "Content Calendar", icon: CalendarRange, access: "feature.content_calendar" },
  { href: "/leave", label: "Leave & Team Availability", icon: CalendarCheck, access: "page.leave", accessOff: true },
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
  { href: "/profile", label: "Profile", icon: UserRound },
] as const;
