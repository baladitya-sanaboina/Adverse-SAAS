"use client";

import { ClientManagementPage as SharedClientManagementPage } from "@loopless-shared/clients/client-management-page";
import { ClientBillingSettings } from "./client-billing-settings";
import { ClientPhotoPanel } from "./client-photo-panel";
import { ClientWorkPanel } from "./client-work-panel";

/** Admin's client page: the shared page plus the client's photo, videos, money and billing (Admin only). */
export function ClientManagementPage({ initialClientId }: { initialClientId?: string }) {
  return (
    <SharedClientManagementPage
      initialClientId={initialClientId}
      renderPhoto={(clientId, onChanged) => <ClientPhotoPanel clientId={clientId} onChanged={onChanged} />}
      renderWork={(clientId) => (
        <>
          <ClientWorkPanel clientId={clientId} />
          <ClientBillingSettings clientId={clientId} />
        </>
      )}
    />
  );
}
