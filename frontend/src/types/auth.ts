export type EstablishmentAccess = {
  id: string;
  name: string;
  code: string;
  organization_id: string;
  organization_name: string;
  role: string;
  permissions: string[];
};

export type OrganizationAccess = { id: string; name: string };

export type CurrentUser = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  phone: string;
  is_active: boolean;
  created_at: string;
  last_login: string | null;
  organizations: OrganizationAccess[];
  establishments: EstablishmentAccess[];
  roles: string[];
  permissions: string[];
  active_establishment_id: string | null;
  default_establishment_id: string | null;
};

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };
