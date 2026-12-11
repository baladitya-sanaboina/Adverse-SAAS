import { ErrorState, FoundationPage } from "@/components/foundation/ui-foundation";
import { BrandLibraryPage } from "@loopless-shared/brand-library/brand-library-page";
import { TeamAvailabilityPage } from "@loopless-shared/leave/leave-page";
import { AgendaPage } from "@loopless-shared/agenda/agenda-page";
import { ChatPage } from "@loopless-shared/chat/chat-page";
import { AnimatedErrorPage } from "@/components/status/AnimatedErrorPage";
import { navigationItems } from "@/lib/navigation";
import { ProfilePage } from "@/components/profile/ProfilePage";
import { InvoicesPage } from "@/components/invoices/invoices-page";
import { NotificationsPage } from "@loopless-shared/notifications/notification-center";
import { CompanySettingsPage } from "@/components/settings/company-settings-page";
import { EmployeeDirectoryPage } from "@/components/employees/employee-directory-page";
import { ClientManagementPage } from "@/components/clients/client-management-page";
import { CrmPipelinePage } from "@/components/crm/crm-pipeline-page";
import { TaskManagementPage } from "@/components/tasks/task-management-page";
import { TeamReviewsPage } from "@loopless-shared/production/team-reviews-page";
import { ExpensesPage } from "@loopless-shared/expenses/expenses-page";
import { PaymentsPage } from "@/components/payments/payments-page";
import { PaymentSheetsPage } from "@/components/sheets/payment-sheets-page";
import { ContentCalendarPage } from "@loopless-shared/calendar/content-calendar";
import { ClientAccessPage } from "@/components/client-access/client-access-page";
import { EarningsPage } from "@/components/earnings/earnings-page";
import { DocumentsPage } from "@/components/documents/documents-page";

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
  searchParams: Promise<{ client?: string | string[]; view?: string | string[] }>;
}) {
  const { section } = await params;
  if (section === "404") return <AnimatedErrorPage />;
  if (section === "notifications") return <NotificationsPage />;
  if (section === "chat") return <ChatPage role="ADMIN" />;
  if (section === "agenda") return <AgendaPage role="ADMIN" />;
  if (errors[section]) return <ErrorState code={section} title={errors[section]} />;
  if (section === "employees") return <EmployeeDirectoryPage />;
  if (section === "clients") return <ClientManagementPage />;
  if (section === "crm") {
    const { view } = await searchParams;
    return <CrmPipelinePage key={view === "follow-ups" ? "follow-ups" : "crm"} showFollowUps={view === "follow-ups"} />;
  }
  if (section === "leave") return <TeamAvailabilityPage />;
  if (section === "brand-library") {
    const { client } = await searchParams;
    return <BrandLibraryPage canManage clientId={typeof client === "string" ? client : undefined} />;
  }
  if (section === "tasks") return <TaskManagementPage />;
  if (section === "reviews") return <TeamReviewsPage who="ADMIN" />;
  if (section === "expenses") return <ExpensesPage who="ADMIN" />;
  if (section === "calendar") return <ContentCalendarPage role="ADMIN" />;
  if (section === "client-access") return <ClientAccessPage />;
  if (section === "payments") return <PaymentsPage />;
  if (section === "sheets") return <PaymentSheetsPage />;
  if (section === "invoices") return <InvoicesPage />;
  if (section === "earnings") return <EarningsPage />;
  if (section === "documents") {
    const { client } = await searchParams;
    return <DocumentsPage clientId={typeof client === "string" ? client : undefined} />;
  }
  if (section === "profile") return <ProfilePage />;
  if (section === "settings") return <CompanySettingsPage />;
  const item = navigationItems.find(({ href }) => href === `/${section}`);
  if (!item) return <AnimatedErrorPage />;
  return <FoundationPage title={item.label} />;
}
