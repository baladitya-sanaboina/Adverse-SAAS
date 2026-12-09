export interface CurrentUserPermission {
  module: string;
  module_name: string;
  action: string;
  action_name: string;
}

export interface CurrentUser {
  user: {
    id: string;
    name: string;
    email: string;
    status: string;
    created_at: string;
    profile_image_url: string | null;
    first_tour_pending?: boolean;
  };
  company: {
    id: string;
    name: string;
    code: string;
    subscription_plan: string;
    status: string;
    subscription_features: Record<string, boolean>;
  } | null;
  role: { id: string; name: string; code: string };
  permissions: CurrentUserPermission[];
  // Access Control switches (owner request 2026-12-03), e.g. { "page.crm": "OFF" }.
  access?: Record<string, string>;
}

export interface ApiError {
  code?: string;
  detail?: string;
}
