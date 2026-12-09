import { OrganizationPage } from "@/components/organization/organization-page";
import { InvitationsPage } from "@/components/invitations/invitations-page";
import { AnimatedErrorPage } from "@/components/status/AnimatedErrorPage";
import { CompanyUsersPage } from "@/components/users/company-users-page";
import { RoleManagementPage } from "@/components/roles/role-management-page";

export default async function CompanySectionPage({
  params,
  searchParams,
}: {
  params: Promise<{ section: string }>;
  searchParams: Promise<{ candidate?: string | string[] }>;
}) {
  const { section } = await params;
  if (section === "departments" || section === "branches") return <OrganizationPage kind={section} />;
  if (section === "invitations") {
    const { candidate } = await searchParams;
    return <InvitationsPage candidateId={typeof candidate === "string" ? candidate : undefined} />;
  }
  if (section === "users") return <CompanyUsersPage />;
  if (section === "roles") return <RoleManagementPage />;
  return <AnimatedErrorPage />;
}
