import { useState } from 'react';
import type { AuthUser } from '../../types';
import IndentDashboard from './IndentDashboard';
import IndentDetailModal from './IndentDetailModal';
import IndentForm from './IndentForm';
import IndentListView from './IndentListView';
import PendingApprovalsView from './PendingApprovalsView';
import RoleDashboardView from './RoleDashboardView';
import './indents.css';
import type { IndentViewId } from './types';

export default function IndentManagement({
  view,
  user,
  onNavigate,
  onNotify,
}: {
  view: IndentViewId;
  user: AuthUser;
  onNavigate: (view: IndentViewId) => void;
  onNotify: (msg: string, type: 'success' | 'error' | 'info') => void;
}) {
  const [selectedIndentId, setSelectedIndentId] = useState<string | null>(null);
  const [selectedTab, setSelectedTab] = useState<string | undefined>(undefined);
  const [editIndentId, setEditIndentId] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const canCreate = ['buyer', 'facilitation_centre', 'administrator'].includes(user.account_type);

  function openIndent(indentId: string, tab?: string) {
    setSelectedIndentId(indentId);
    setSelectedTab(tab);
  }

  function startEdit(indentId: string) {
    setSelectedIndentId(null);
    setEditIndentId(indentId);
    onNavigate('indents-new');
  }

  return (
    <>
      {view === 'indents-role-dash' && (
        <RoleDashboardView
          key={`rdash-${refreshTick}`}
          user={user}
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={openIndent}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-dashboard' && (
        <IndentDashboard
          key={`dash-${refreshTick}`}
          canCreate={canCreate}
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={(id) => openIndent(id)}
        />
      )}

      {view === 'indents-new' && (
        <IndentForm
          key={editIndentId ?? 'new'}
          user={user}
          editIndentId={editIndentId}
          onSaved={(id) => {
            setEditIndentId(null);
            setRefreshTick((t) => t + 1);
            onNavigate('indents-all');
            openIndent(id);
          }}
          onCancel={() => {
            setEditIndentId(null);
            onNavigate('indents-dashboard');
          }}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-all' && (
        <IndentListView
          key={`all-${refreshTick}`}
          canCreate={canCreate}
          title="All Indents"
          subtitle="Search, filter, sort, and manage every manufacturing indent raised by your Principal organisation."
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={openIndent}
          onEditIndent={startEdit}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-drafts' && (
        <IndentListView
          key={`drafts-${refreshTick}`}
          canCreate={canCreate}
          title="Draft Indents"
          subtitle="Incomplete indents saved as draft. Edit, validate, and submit for approval when ready."
          defaultStatusFilter="DRAFT"
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={openIndent}
          onEditIndent={startEdit}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-pending' && (
        <PendingApprovalsView
          key={`pending-${refreshTick}`}
          onOpenIndent={openIndent}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-approved' && (
        <IndentListView
          key={`approved-${refreshTick}`}
          canCreate={canCreate}
          title="Approved Indents"
          subtitle="Fully approved indents ready for RFQ generation and AI manufacturer matchmaking."
          defaultStatusFilter="APPROVED"
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={openIndent}
          onEditIndent={startEdit}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-rejected' && (
        <IndentListView
          key={`rejected-${refreshTick}`}
          canCreate={canCreate}
          title="Rejected / Returned Indents"
          subtitle="Review reviewer remarks, revise returned indents, and resubmit for approval."
          defaultStatusFilter="REJECTED,RETURNED"
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={openIndent}
          onEditIndent={startEdit}
          onNotify={onNotify}
        />
      )}

      {view === 'indents-tracking' && (
        <IndentListView
          key={`tracking-${refreshTick}`}
          canCreate={canCreate}
          title="Indent Tracking"
          subtitle="End-to-end visual progress tracker from Draft through Approvals to RFQ creation."
          showTrackingBars
          onNavigate={(v) => {
            if (v === 'indents-new') setEditIndentId(null);
            onNavigate(v);
          }}
          onOpenIndent={openIndent}
          onEditIndent={startEdit}
          onNotify={onNotify}
        />
      )}

      {selectedIndentId && (
        <IndentDetailModal
          indentId={selectedIndentId}
          initialTab={selectedTab}
          user={user}
          onClose={() => setSelectedIndentId(null)}
          onEdit={startEdit}
          onChanged={() => setRefreshTick((t) => t + 1)}
          onNotify={onNotify}
        />
      )}
    </>
  );
}
