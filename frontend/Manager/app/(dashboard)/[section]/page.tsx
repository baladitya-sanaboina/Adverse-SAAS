import { ErrorState, FoundationPage } from "@/components/foundation/ui-foundation";
import { BrandLibraryPage } from "@loopless-shared/brand-library/brand-library-page";
import { MyLeavePage } from "@loopless-shared/leave/leave-page";
import { AgendaPage } from "@loopless-shared/agenda/agenda-page";
import { WorkCalendarPage } from "@loopless-shared/calendar/work-calendar";
import { ContentCalendarPage } from "@loopless-shared/calendar/content-calendar";
import { ChatPage } from "@loopless-shared/chat/chat-page";
import { AnimatedErrorPage } from "@/components/status/AnimatedErrorPage";
import { navigationItems } from "@/lib/navigation";
import { ProfilePage } from "@/components/profile/ProfilePage";
import { NotificationsPage } from "@loopless-shared/notifications/notification-center";
import { ClientManagementPage } from "@/components/clients/client-management-page";
import { CrmPipelinePage } from "@/components/crm/crm-pipeline-page";
import { ManagerEarningsPage, ManagerSheetsPage, MyTasksPage } from "@/components/workspace/workspace-pages";
import { TeamReviewsPage } from "@loopless-shared/production/team-reviews-page";
import { ExpensesPage } from "@loopless-shared/expenses/expenses-page";

const errors: Record<string, string> = {
  "401": "Unauthorized",
  "403": "Forbidden",
  "404": "Page not found",
  "500": "Server error",
};

export default async function SectionPage({
  params,
  searchParams,
}: {
  params: Promise<{ section: string }>;
  searchParams: Promise<{ client?: string | string[] }>;
}) {
  const { section } = await params;
  if (section === "404") return <AnimatedErrorPage />;
  if (section === "notifications") return <NotificationsPage />;
  if (section === "chat") return <ChatPage role="MANAGER" />;
  if (section === "agenda") return <AgendaPage role="MANAGER" />;
  if (section === "calendar") return <WorkCalendarPage />;
  if (section === "content-calendar") return <ContentCalendarPage role="STAFF" />;
  if (errors[section]) return <ErrorState code={section} title={errors[section]} />;
  if (section === "profile") return <ProfilePage />;
  if (section === "settings") return <ProfilePage initialTab="settings" />;
  if (section === "clients") return <ClientManagementPage />;
  if (section === "crm") return <CrmPipelinePage />;
  if (section === "leave") return <MyLeavePage />;
  if (section === "brand-library") {
    const { client } = await searchParams;
    return <BrandLibraryPage clientId={typeof client === "string" ? client : undefined} />;
  }
  if (section === "tasks") return <MyTasksPage />;
  if (section === "reviews") return <TeamReviewsPage who="STAFF" />;
  if (section === "expenses") return <ExpensesPage who="STAFF" />;
  if (section === "earnings") return <ManagerEarningsPage />;
  if (section === "sheets") return <ManagerSheetsPage />;
  const item = navigationItems.find(({ href }) => href === `/${section}`);
  if (!item) return <AnimatedErrorPage />;
  return <FoundationPage title={item.label} />;
}
