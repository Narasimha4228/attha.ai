export type AccountRole =
  | 'buyer'
  | 'vendor'
  | 'manufacturer'
  | 'facilitation_centre'
  | 'engineering_consultant'
  | 'quality_inspector'
  | 'project_management_consultant'
  | 'financial_consultant'
  | 'consultant'
  | 'administrator'
  | 'finance_officer'
  | 'finance_partner'
  | 'auditor'
  | 'security_officer';

export type AuthUser = {
  user_id: string;
  full_name: string;
  email: string;
  mobile: string;
  account_type: AccountRole;
  roles?: string[];
  account_status: string;
  company_id?: string | null;
};

export type PlatformDomain = {
  id: string;
  number?: string;
  name: string;
  phase: string;
  basePath?: string;
  state: 'implemented' | 'provider-required' | 'planned' | string;
};

export type Company = {
  company_id: string;
  company_name: string;
  registered_name?: string;
  industry?: string;
  sector?: string;
  verification_status?: string;
  registration_status?: string;
  registration_profile?: Record<string, string>;
  manufacturing_processes?: string[];
  machinery_capabilities?: string[];
  production_capacity?: number;
};

export type FormFieldDef = {
  key: string;
  label: string;
  type?: 'text' | 'number' | 'textarea' | 'select' | 'datetime' | 'paise' | 'csv' | 'boolean';
  required?: boolean;
  placeholder?: string;
  defaultValue?: string;
  options?: { value: string; label: string }[];
};

export type RowActionDef = {
  label: string;
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  path: (row: Record<string, unknown>) => string;
  body?: Record<string, unknown> | ((row: Record<string, unknown>) => Record<string, unknown>);
  fields?: FormFieldDef[];
  tone?: 'primary' | 'success' | 'danger' | 'neutral';
  requiresField?: string;
};

export type ExtraTabDef = {
  label: string;
  endpoint: string;
  method?: 'GET' | 'POST' | 'PATCH';
  body?: Record<string, unknown>;
  fields?: FormFieldDef[];
  createEndpoint?: string;
  createFields?: FormFieldDef[];
  idField?: string;
  titleField?: string;
  subtitleFields?: string[];
  statusField?: string;
  rowActions?: RowActionDef[];
  multipartUpload?: boolean;
};

export type ModuleDefinition = {
  id: string;
  number: string;
  label: string;
  phase: 'Foundation' | 'Marketplace' | 'Procurement' | 'Execution' | 'Finance' | 'Enterprise';
  icon: string;
  description: string;
  listEndpoint: string;
  createEndpoint?: string;
  idField: string;
  titleField: string;
  subtitleFields?: string[];
  statusField?: string;
  providerRequired?: boolean;
  providerNote?: string;
  createFields?: FormFieldDef[];
  rowActions?: RowActionDef[];
  extraLinks?: ExtraTabDef[];
  multipartUpload?: boolean;
};
