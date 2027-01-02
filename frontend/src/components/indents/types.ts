export type IndentStatus =
  | 'DRAFT'
  | 'SUBMITTED'
  | 'TECHNICAL_REVIEW'
  | 'FINANCIAL_REVIEW'
  | 'FINAL_APPROVAL'
  | 'APPROVED'
  | 'RETURNED'
  | 'REJECTED'
  | 'ON_HOLD'
  | 'CANCELLED'
  | 'RFQ_CREATED';

export type IndentCategory =
  | 'raw_materials'
  | 'manufacturing_components'
  | 'manufacturing_job_work'
  | 'engineering_services'
  | 'industrial_services'
  | 'complete_project'
  | 'collaborative_manufacturing';

export type IndentPriority = 'normal' | 'urgent' | 'critical';
export type ManufacturingArrangement = 'single_participant' | 'collaborative_multiple' | 'complete_turnkey';
export type WorkflowMode = 'sequential' | 'parallel' | 'hybrid';

export type TechnicalRequirements = {
  item_name?: string;
  item_description?: string;
  material_grade?: string;
  dimensions?: string;
  manufacturing_process?: string;
  technical_specifications?: string;
  quality_standards?: string;
  drawing_reference?: string;
};

export type IndentItem = {
  item_id: string;
  indent_id: string;
  item_code: string;
  item_description: string;
  quantity: number;
  unit: string;
  estimated_unit_price_paise: number;
  estimated_total_price_paise: number;
  technical_specifications?: string;
  quality_requirements?: string;
};

export type IndentDocument = {
  document_id: string;
  indent_id: string;
  file_name: string;
  category: string;
  content_type?: string;
  size_bytes?: number;
  checksum_sha256?: string;
  description?: string;
  storage_status?: string;
  uploaded_by_name?: string;
  created_at?: string;
};

export type IndentApproval = {
  approval_id: string;
  indent_id: string;
  indent_number?: string;
  revision?: number;
  stage: 'TECHNICAL_REVIEW' | 'FINANCIAL_REVIEW' | 'FINAL_APPROVAL';
  workflow_mode?: WorkflowMode;
  sequence_order?: number;
  required?: boolean;
  approver_user_id?: string | null;
  approver_name?: string | null;
  approver_role?: string | null;
  decision: 'PENDING' | 'APPROVED' | 'REJECTED' | 'RETURNED';
  remarks?: string;
  reference_documents?: string[];
  decided_at?: string | null;
  created_at?: string;
  // Enriched fields on /approvals/my-pending
  indent_title?: string;
  indent_status?: IndentStatus;
  indent_priority?: IndentPriority;
  estimated_budget_paise?: number;
  department?: string;
  principal_org_name?: string;
};

export type IndentAuditLog = {
  log_id: string;
  indent_id: string;
  action: string;
  actor_name?: string;
  actor_role?: string;
  previous_status?: string | null;
  new_status?: string | null;
  details?: Record<string, unknown>;
  created_at?: string;
};

export type IndentRfq = {
  rfq_id: string;
  indent_id?: string;
  indent_number?: string;
  requirement_id?: string;
  title: string;
  status: string;
  due_date?: string;
  estimated_budget_paise?: number;
  invitations?: { vendor_id: string; status: string }[];
  responses?: { response_id: string; vendor_id: string; quoted_amount_paise: number }[];
  created_at?: string;
};

export type IndentRecord = {
  indent_id: string;
  indent_number: string;
  principal_id: string;
  principal_org_name: string;
  created_by_user_id: string;
  created_by_name: string;
  project_id?: string | null;
  project_title?: string | null;
  project_cost_centre?: string;
  department: string;
  title: string;
  category: IndentCategory;
  priority: IndentPriority;
  description: string;
  technical_requirements?: TechnicalRequirements;
  estimated_budget_paise: number;
  boq_total_paise?: number;
  boq_item_count?: number;
  total_quantity?: number;
  document_count?: number;
  rfq_count?: number;
  currency: string;
  required_delivery_date?: string | null;
  delivery_location?: string;
  delivery_instructions?: string;
  manufacturing_arrangement: ManufacturingArrangement;
  special_instructions?: string;
  inspection_requirements?: string;
  packaging_requirements?: string;
  remarks?: string;
  declaration_accepted?: boolean;
  workflow_mode?: WorkflowMode;
  revision?: number;
  status: IndentStatus;
  validation_errors?: string[];
  validation_warnings?: string[];
  linked_requirement_id?: string | null;
  created_at?: string;
  updated_at?: string;
  submitted_at?: string | null;
  approved_at?: string | null;
};

export type IndentVisibility = {
  can_view: boolean;
  role_view: string;
  permissions: string[];
  allowed_actions: string[];
  visible_tabs: string[];
  pending_approval_id?: string | null;
  pending_stage?: string | null;
  hide_internal_remarks: boolean;
  hide_confidential_financials: boolean;
  is_owner: boolean;
  is_creator: boolean;
};

export type IndentManufacturing = {
  projects: { project_id: string; title: string; status: string; progress?: number; vendor_id?: string }[];
  work_orders: { order_id: string; title: string; status: string; amount_paise?: number; delivery_due_date?: string }[];
  inspections: { inspection_id: string; title: string; status: string; result?: string; scheduled_date?: string }[];
  deliveries: { delivery_id: string; batch_number: string; quantity: number; unit?: string; status: string; carrier?: string; tracking_ref?: string }[];
};

export type IndentDetailPayload = {
  indent: IndentRecord;
  items: IndentItem[];
  documents: IndentDocument[];
  approvals: IndentApproval[];
  audit_logs: IndentAuditLog[];
  rfqs: IndentRfq[];
  manufacturing?: IndentManufacturing;
  visibility?: IndentVisibility;
};

export type IndentSummaryPayload = {
  kpis: {
    total_indents: number;
    draft_indents: number;
    pending_approvals: number;
    my_pending_approvals: number;
    approved_indents: number;
    rejected_indents: number;
    rfqs_generated: number;
    total_budget_paise: number;
  };
  status_distribution: { status: string; count: number }[];
  monthly_trend: { month: string; label: string; count: number }[];
  recent_indents: IndentRecord[];
  recent_activity: IndentAuditLog[];
};

export type IndentViewId =
  | 'indents-role-dash'
  | 'indents-dashboard'
  | 'indents-new'
  | 'indents-all'
  | 'indents-drafts'
  | 'indents-pending'
  | 'indents-approved'
  | 'indents-rejected'
  | 'indents-tracking';

export const INDENT_CATEGORIES: { value: IndentCategory; label: string }[] = [
  { value: 'raw_materials', label: 'Raw Materials' },
  { value: 'manufacturing_components', label: 'Manufacturing Components' },
  { value: 'manufacturing_job_work', label: 'Manufacturing Job Work' },
  { value: 'engineering_services', label: 'Engineering Services' },
  { value: 'industrial_services', label: 'Industrial Services' },
  { value: 'complete_project', label: 'Complete Manufacturing Project' },
  { value: 'collaborative_manufacturing', label: 'Collaborative Manufacturing (Multi-Supplier)' },
];

export const INDENT_ARRANGEMENTS: { value: ManufacturingArrangement; label: string }[] = [
  { value: 'single_participant', label: 'Single Manufacturing Participant' },
  { value: 'collaborative_multiple', label: 'Multiple Participants – Collaborative Manufacturing' },
  { value: 'complete_turnkey', label: 'Complete Turnkey Assignment' },
];

export const DOC_CATEGORIES = [
  { value: 'engineering_drawing', label: 'Engineering Drawings' },
  { value: 'boq_sheet', label: 'BOQ Excel / PDF' },
  { value: 'technical_specification', label: 'Technical Specifications' },
  { value: 'quality_standard', label: 'Quality Standards' },
  { value: 'reference_image', label: 'Reference Images' },
  { value: 'other', label: 'Other Supporting Documents' },
];

export const STATUS_LABELS: Record<string, string> = {
  DRAFT: 'Draft',
  SUBMITTED: 'Submitted',
  TECHNICAL_REVIEW: 'Technical Review',
  FINANCIAL_REVIEW: 'Financial Review',
  FINAL_APPROVAL: 'Final Approval',
  APPROVED: 'Approved',
  RETURNED: 'Returned',
  REJECTED: 'Rejected',
  ON_HOLD: 'On Hold',
  CANCELLED: 'Cancelled',
  RFQ_CREATED: 'In RFQ',
};

export const STATUS_COLORS: Record<string, string> = {
  DRAFT: '#64748b',
  SUBMITTED: '#2563eb',
  TECHNICAL_REVIEW: '#0891b2',
  FINANCIAL_REVIEW: '#d97706',
  FINAL_APPROVAL: '#7c3aed',
  APPROVED: '#16a34a',
  RETURNED: '#ea580c',
  REJECTED: '#dc2626',
  ON_HOLD: '#ca8a04',
  CANCELLED: '#94a3b8',
  RFQ_CREATED: '#0d9488',
};

export const WORKFLOW_STEPS = [
  { key: 'DRAFT', label: 'Draft' },
  { key: 'TECHNICAL_REVIEW', label: 'Technical' },
  { key: 'FINANCIAL_REVIEW', label: 'Financial' },
  { key: 'FINAL_APPROVAL', label: 'Final Authority' },
  { key: 'APPROVED', label: 'Approved' },
  { key: 'RFQ_CREATED', label: 'RFQ Created' },
];

export function stageLabel(stage: string): string {
  if (stage === 'TECHNICAL_REVIEW') return 'Technical Review';
  if (stage === 'FINANCIAL_REVIEW') return 'Financial Review';
  if (stage === 'FINAL_APPROVAL') return 'Final Authority Approval';
  return stage.replaceAll('_', ' ');
}

export function categoryLabel(cat: string): string {
  return INDENT_CATEGORIES.find((c) => c.value === cat)?.label ?? cat.replaceAll('_', ' ');
}

export function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
