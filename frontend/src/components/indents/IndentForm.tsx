import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, formatPaise } from '../../api';
import type { AuthUser } from '../../types';
import {
  DOC_CATEGORIES,
  INDENT_ARRANGEMENTS,
  INDENT_CATEGORIES,
  formatBytes,
  type IndentCategory,
  type IndentDetailPayload,
  type IndentDocument,
  type IndentPriority,
  type ManufacturingArrangement,
  type WorkflowMode,
} from './types';

type BoqDraftRow = {
  tempId: string;
  item_id?: string;
  item_code: string;
  item_description: string;
  quantity: string;
  unit: string;
  estimated_unit_price_inr: string;
  technical_specifications: string;
  quality_requirements: string;
};

type ProjectOption = { project_id: string; title: string };

const EMPTY_ROW = (index: number): BoqDraftRow => ({
  tempId: `tmp_${Date.now()}_${index}`,
  item_code: `BOQ-${String(index).padStart(3, '0')}`,
  item_description: '',
  quantity: '1',
  unit: 'Nos',
  estimated_unit_price_inr: '0',
  technical_specifications: '',
  quality_requirements: '',
});

export default function IndentForm({
  user,
  editIndentId,
  onSaved,
  onCancel,
  onNotify,
}: {
  user: AuthUser;
  editIndentId?: string | null;
  onSaved: (indentId: string) => void;
  onCancel: () => void;
  onNotify: (msg: string, type: 'success' | 'error' | 'info') => void;
}) {
  const [indentId, setIndentId] = useState<string | null>(editIndentId ?? null);
  const [indentNumber, setIndentNumber] = useState<string>('Auto-generated on save');
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [loading, setLoading] = useState(Boolean(editIndentId));
  const [busy, setBusy] = useState(false);
  const [activeSection, setActiveSection] = useState(1);

  // Section 1: General
  const [projectId, setProjectId] = useState('');
  const [projectCostCentre, setProjectCostCentre] = useState('');
  const [department, setDepartment] = useState('Production');
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState<IndentCategory>('manufacturing_components');
  const [priority, setPriority] = useState<IndentPriority>('normal');
  const [description, setDescription] = useState('');

  // Section 2: Technical Requirements
  const [itemName, setItemName] = useState('');
  const [itemDescription, setItemDescription] = useState('');
  const [materialGrade, setMaterialGrade] = useState('');
  const [dimensions, setDimensions] = useState('');
  const [manufacturingProcess, setManufacturingProcess] = useState('');
  const [technicalSpecs, setTechnicalSpecs] = useState('');
  const [qualityStandards, setQualityStandards] = useState('');
  const [drawingRef, setDrawingRef] = useState('');

  // Section 3: BOQ
  const [boqRows, setBoqRows] = useState<BoqDraftRow[]>([EMPTY_ROW(1)]);

  // Section 4: Budget & Delivery
  const [manualBudgetInr, setManualBudgetInr] = useState('');
  const [requiredDeliveryDate, setRequiredDeliveryDate] = useState('');
  const [deliveryLocation, setDeliveryLocation] = useState('');
  const [deliveryInstructions, setDeliveryInstructions] = useState('');

  // Section 5: Manufacturing Arrangement
  const [arrangement, setArrangement] = useState<ManufacturingArrangement>('single_participant');
  const [workflowMode, setWorkflowMode] = useState<WorkflowMode>('sequential');

  // Section 6: Documents
  const [docs, setDocs] = useState<IndentDocument[]>([]);
  const [docCategory, setDocCategory] = useState('engineering_drawing');
  const [docDescription, setDocDescription] = useState('');
  const [pendingFiles, setPendingFiles] = useState<{ file: File; category: string; description: string }[]>([]);

  // Section 7: Additional Info & Declaration
  const [specialInstructions, setSpecialInstructions] = useState('');
  const [inspectionRequirements, setInspectionRequirements] = useState('');
  const [packagingRequirements, setPackagingRequirements] = useState('');
  const [remarks, setRemarks] = useState('');
  const [declaration, setDeclaration] = useState(false);

  // Preview & Validation states
  const [showPreview, setShowPreview] = useState(false);
  const [validationState, setValidationState] = useState<{ valid: boolean; errors: string[]; warnings: string[] } | null>(null);

  useEffect(() => {
    void api
      .get<ProjectOption[]>('/api/v1/projects?limit=50')
      .then((res) => setProjects(Array.isArray(res.data) ? res.data : []))
      .catch(() => setProjects([]));
  }, []);

  const loadExisting = useCallback(async (id: string) => {
    setLoading(true);
    try {
      const res = await api.get<IndentDetailPayload>(`/api/v1/indents/${id}`);
      const ind = res.data.indent;
      setIndentId(ind.indent_id);
      setIndentNumber(ind.indent_number);
      setProjectId(ind.project_id ?? '');
      setProjectCostCentre(ind.project_cost_centre ?? '');
      setDepartment(ind.department);
      setTitle(ind.title);
      setCategory(ind.category);
      setPriority(ind.priority);
      setDescription(ind.description);
      const tr = ind.technical_requirements ?? {};
      setItemName(tr.item_name ?? '');
      setItemDescription(tr.item_description ?? '');
      setMaterialGrade(tr.material_grade ?? '');
      setDimensions(tr.dimensions ?? '');
      setManufacturingProcess(tr.manufacturing_process ?? '');
      setTechnicalSpecs(tr.technical_specifications ?? '');
      setQualityStandards(tr.quality_standards ?? '');
      setDrawingRef(tr.drawing_reference ?? '');
      setManualBudgetInr(ind.estimated_budget_paise ? String(ind.estimated_budget_paise / 100) : '');
      setRequiredDeliveryDate(ind.required_delivery_date ? ind.required_delivery_date.slice(0, 10) : '');
      setDeliveryLocation(ind.delivery_location ?? '');
      setDeliveryInstructions(ind.delivery_instructions ?? '');
      setArrangement(ind.manufacturing_arrangement);
      setWorkflowMode(ind.workflow_mode ?? 'sequential');
      setSpecialInstructions(ind.special_instructions ?? '');
      setInspectionRequirements(ind.inspection_requirements ?? '');
      setPackagingRequirements(ind.packaging_requirements ?? '');
      setRemarks(ind.remarks ?? '');
      setDeclaration(Boolean(ind.declaration_accepted));
      setDocs(res.data.documents ?? []);
      setBoqRows(
        (res.data.items ?? []).length > 0
          ? res.data.items.map((it) => ({
              tempId: it.item_id,
              item_id: it.item_id,
              item_code: it.item_code,
              item_description: it.item_description,
              quantity: String(it.quantity),
              unit: it.unit,
              estimated_unit_price_inr: String(it.estimated_unit_price_paise / 100),
              technical_specifications: it.technical_specifications ?? '',
              quality_requirements: it.quality_requirements ?? '',
            }))
          : [EMPTY_ROW(1)],
      );
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Unable to load draft indent.', 'error');
    } finally {
      setLoading(false);
    }
  }, [onNotify]);

  useEffect(() => {
    if (editIndentId) void loadExisting(editIndentId);
  }, [editIndentId, loadExisting]);

  const boqTotalPaise = useMemo(() => {
    return boqRows.reduce((sum, row) => {
      const q = Number(row.quantity);
      const u = Number(row.estimated_unit_price_inr);
      if (!Number.isFinite(q) || !Number.isFinite(u) || q <= 0 || u < 0) return sum;
      return sum + Math.round(q * u * 100);
    }, 0);
  }, [boqRows]);

  const effectiveBudgetPaise = boqTotalPaise > 0 ? boqTotalPaise : Math.round((Number(manualBudgetInr) || 0) * 100);

  function buildIndentBody(includeInitialItems: boolean) {
    const validBoq = boqRows
      .filter((r) => r.item_code.trim() && r.item_description.trim() && Number(r.quantity) > 0)
      .map((r) => ({
        item_code: r.item_code.trim(),
        item_description: r.item_description.trim(),
        quantity: Number(r.quantity),
        unit: r.unit.trim() || 'Nos',
        estimated_unit_price_paise: Math.max(0, Math.round((Number(r.estimated_unit_price_inr) || 0) * 100)),
        technical_specifications: r.technical_specifications.trim(),
        quality_requirements: r.quality_requirements.trim(),
      }));

    return {
      title: title.trim(),
      project_id: projectId || null,
      project_cost_centre: projectCostCentre.trim(),
      department: department.trim(),
      category,
      priority,
      description: description.trim(),
      technical_requirements: {
        item_name: itemName.trim(),
        item_description: itemDescription.trim(),
        material_grade: materialGrade.trim(),
        dimensions: dimensions.trim(),
        manufacturing_process: manufacturingProcess.trim(),
        technical_specifications: technicalSpecs.trim(),
        quality_standards: qualityStandards.trim(),
        drawing_reference: drawingRef.trim(),
      },
      estimated_budget_paise: effectiveBudgetPaise,
      currency: 'INR',
      required_delivery_date: requiredDeliveryDate ? new Date(`${requiredDeliveryDate}T00:00:00Z`).toISOString() : null,
      delivery_location: deliveryLocation.trim(),
      delivery_instructions: deliveryInstructions.trim(),
      manufacturing_arrangement: arrangement,
      workflow_mode: workflowMode,
      special_instructions: specialInstructions.trim(),
      inspection_requirements: inspectionRequirements.trim(),
      packaging_requirements: packagingRequirements.trim(),
      remarks: remarks.trim(),
      declaration_accepted: declaration,
      ...(includeInitialItems ? { initial_items: validBoq } : {}),
    };
  }

  async function saveDraftInternal(): Promise<string | null> {
    if (!title.trim() || title.trim().length < 3) {
      onNotify('Indent title must be at least 3 characters.', 'error');
      return null;
    }
    if (!department.trim()) {
      onNotify('Department is required.', 'error');
      return null;
    }
    if (!description.trim() || description.trim().length < 10) {
      onNotify('Requirement description must be at least 10 characters.', 'error');
      return null;
    }

    let currentId = indentId;
    if (!currentId) {
      const res = await api.post<{ indent: { indent_id: string; indent_number: string } }>('/api/v1/indents', buildIndentBody(true));
      currentId = res.data.indent.indent_id;
      setIndentId(currentId);
      setIndentNumber(res.data.indent.indent_number);
    } else {
      await api.patch(`/api/v1/indents/${currentId}`, buildIndentBody(false));
      // Sync BOQ rows that were edited or added
      for (const row of boqRows) {
        if (!row.item_code.trim() || !row.item_description.trim() || Number(row.quantity) <= 0) continue;
        const payload = {
          item_code: row.item_code.trim(),
          item_description: row.item_description.trim(),
          quantity: Number(row.quantity),
          unit: row.unit.trim() || 'Nos',
          estimated_unit_price_paise: Math.max(0, Math.round((Number(row.estimated_unit_price_inr) || 0) * 100)),
          technical_specifications: row.technical_specifications.trim(),
          quality_requirements: row.quality_requirements.trim(),
        };
        if (row.item_id) {
          await api.patch(`/api/v1/indents/${currentId}/items/${row.item_id}`, payload);
        } else {
          const added = await api.post<{ item: { item_id: string } }>(`/api/v1/indents/${currentId}/items`, payload);
          row.item_id = added.data.item.item_id;
        }
      }
    }

    // Upload any queued files
    if (pendingFiles.length > 0) {
      const uploaded: IndentDocument[] = [];
      for (const pf of pendingFiles) {
        const fd = new FormData();
        fd.set('file', pf.file);
        fd.set('category', pf.category);
        fd.set('description', pf.description);
        const upRes = await api.upload<{ document: IndentDocument }>(`/api/v1/indents/${currentId}/documents`, fd);
        uploaded.push(upRes.data.document);
      }
      setDocs((prev) => [...uploaded, ...prev]);
      setPendingFiles([]);
    }

    return currentId;
  }

  async function handleSaveDraft() {
    setBusy(true);
    try {
      const id = await saveDraftInternal();
      if (id) {
        onNotify(`Draft saved (${indentNumber === 'Auto-generated on save' ? 'created' : indentNumber}).`, 'success');
        onSaved(id);
      }
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Unable to save draft.', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleValidate() {
    setBusy(true);
    try {
      const id = await saveDraftInternal();
      if (!id) return;
      const res = await api.post<{ valid: boolean; errors: string[]; warnings: string[] }>(`/api/v1/indents/${id}/validate`);
      setValidationState(res.data);
      if (res.data.valid) onNotify('Indent validated successfully — ready to submit!', 'success');
      else onNotify(`Validation found ${res.data.errors.length} issue(s). Please review.`, 'error');
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Validation failed.', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit() {
    setBusy(true);
    try {
      const id = await saveDraftInternal();
      if (!id) return;
      const valRes = await api.post<{ valid: boolean; errors: string[]; warnings: string[] }>(`/api/v1/indents/${id}/validate`);
      setValidationState(valRes.data);
      if (!valRes.data.valid) {
        onNotify('Please fix validation errors before submitting for approval.', 'error');
        return;
      }
      await api.post(`/api/v1/indents/${id}/submit`, { workflow_mode: workflowMode });
      onNotify('Indent submitted for multi-stage approval!', 'success');
      onSaved(id);
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Submission failed.', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleRemoveBoq(row: BoqDraftRow) {
    if (row.item_id && indentId) {
      try {
        await api.delete(`/api/v1/indents/${indentId}/items/${row.item_id}`);
      } catch (reason) {
        onNotify(reason instanceof Error ? reason.message : 'Could not delete BOQ item.', 'error');
        return;
      }
    }
    setBoqRows((prev) => (prev.length > 1 ? prev.filter((r) => r.tempId !== row.tempId) : [EMPTY_ROW(1)]));
  }

  async function handleDeleteDoc(docId: string) {
    if (!indentId) return;
    try {
      await api.delete(`/api/v1/indents/${indentId}/documents/${docId}`);
      setDocs((prev) => prev.filter((d) => d.document_id !== docId));
      onNotify('Document removed.', 'info');
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Could not remove document.', 'error');
    }
  }

  function jumpTo(num: number) {
    setActiveSection(num);
    document.getElementById(`ind-sec-${num}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  if (loading) {
    return (
      <div className="ws-card">
        <div className="ind-skeleton" style={{ height: 28, width: '40%' }} />
        <div className="ind-skeleton" style={{ height: 120 }} />
      </div>
    );
  }

  const sectionLabels = [
    'General',
    'Technical',
    'BOQ Items',
    'Budget & Delivery',
    'Arrangement',
    'Documents',
    'Remarks',
  ];

  return (
    <div className="ind-wrap">
      <div className="ws-welcome">
        <div>
          <span className="ws-eyebrow">PRINCIPAL INDENT MANAGEMENT · {indentNumber}</span>
          <h1>{editIndentId ? 'Edit Indent Draft' : 'Raise New Indent'}</h1>
          <p>Official procurement requirement raised by <strong>{user.full_name}</strong> ({user.account_type.replaceAll('_', ' ')}).</p>
        </div>
        <button type="button" className="company-secondary" onClick={onCancel}>← Back</button>
      </div>

      <div className="ind-stepper">
        {sectionLabels.map((lbl, idx) => (
          <button
            key={lbl}
            type="button"
            className={`ind-step-btn${activeSection === idx + 1 ? ' active' : ''}`}
            onClick={() => jumpTo(idx + 1)}
          >
            <span>{idx + 1}</span>
            {lbl}
          </button>
        ))}
      </div>

      {validationState && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {validationState.valid ? (
            <div className="ind-validation-ok">✓ Indent passed all mandatory validation checks and is ready to submit for approval.</div>
          ) : (
            <div className="ind-validation-err">
              <strong>Validation Errors:</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {validationState.errors.map((e) => <li key={e}>{e}</li>)}
              </ul>
            </div>
          )}
          {validationState.warnings.length > 0 && (
            <div className="ind-validation-warn">
              <strong>Recommendations:</strong> {validationState.warnings.join(' · ')}
            </div>
          )}
        </div>
      )}

      {/* Section 1: General Information */}
      <section id="ind-sec-1" className="ind-section">
        <h3><span className="ind-section-num">1</span>General Information</h3>
        <div className="ws-form-grid">
          <label><span>Indent Number (Auto)</span><input value={indentNumber} readOnly style={{ background: '#f8fafc' }} /></label>
          <label><span>Principal Organisation</span><input value={user.company_id ? `${user.full_name} (${user.company_id})` : user.full_name} readOnly style={{ background: '#f8fafc' }} /></label>
          <label>
            <span>Indent Title *</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g., CNC Machined Motor Housing Batch Q2" />
          </label>
          <label>
            <span>Department *</span>
            <input value={department} onChange={(e) => setDepartment(e.target.value)} placeholder="Production, Procurement, R&D…" />
          </label>
          <label>
            <span>Linked Project (Optional)</span>
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
              <option value="">— None / Standalone —</option>
              {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.title} ({p.project_id})</option>)}
            </select>
          </label>
          <label>
            <span>Project / Cost Centre Code</span>
            <input value={projectCostCentre} onChange={(e) => setProjectCostCentre(e.target.value)} placeholder="e.g., APP-2027-01" />
          </label>
          <label>
            <span>Indent Category *</span>
            <select value={category} onChange={(e) => setCategory(e.target.value as IndentCategory)}>
              {INDENT_CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </label>
          <label>
            <span>Priority *</span>
            <select value={priority} onChange={(e) => setPriority(e.target.value as IndentPriority)}>
              <option value="normal">Normal</option>
              <option value="urgent">Urgent</option>
              <option value="critical">Critical</option>
            </select>
          </label>
          <label className="wide">
            <span>Requirement Description *</span>
            <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Describe the overall manufacturing requirement, scope, quantities, and compliance expectations…" />
          </label>
        </div>
      </section>

      {/* Section 2: Technical Requirements */}
      <section id="ind-sec-2" className="ind-section">
        <h3><span className="ind-section-num">2</span>Technical Requirements</h3>
        <div className="ws-form-grid">
          <label><span>Item Name</span><input value={itemName} onChange={(e) => setItemName(e.target.value)} placeholder="e.g., Motor Housing MH-204" /></label>
          <label><span>Material Grade</span><input value={materialGrade} onChange={(e) => setMaterialGrade(e.target.value)} placeholder="e.g., Aluminium 6061-T6 / SS316L" /></label>
          <label><span>Dimensions / Tolerance</span><input value={dimensions} onChange={(e) => setDimensions(e.target.value)} placeholder="e.g., 240 × 180 × 95 mm, ±0.02 mm" /></label>
          <label><span>Manufacturing Process</span><input value={manufacturingProcess} onChange={(e) => setManufacturingProcess(e.target.value)} placeholder="e.g., CNC Machining, Laser Cutting, Welding" /></label>
          <label><span>Quality Standards</span><input value={qualityStandards} onChange={(e) => setQualityStandards(e.target.value)} placeholder="e.g., ISO 9001:2015, IATF 16949, AQL 2.5" /></label>
          <label><span>Drawing Reference</span><input value={drawingRef} onChange={(e) => setDrawingRef(e.target.value)} placeholder="e.g., DRW-MH204-RevC" /></label>
          <label className="wide"><span>Item Description</span><textarea rows={2} value={itemDescription} onChange={(e) => setItemDescription(e.target.value)} placeholder="Detailed part/component description…" /></label>
          <label className="wide"><span>Technical Specifications</span><textarea rows={3} value={technicalSpecs} onChange={(e) => setTechnicalSpecs(e.target.value)} placeholder="Finish, heat treatment, testing criteria, tolerances…" /></label>
        </div>
      </section>

      {/* Section 3: BOQ Builder */}
      <section id="ind-sec-3" className="ind-section">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <h3><span className="ind-section-num">3</span>BOQ (Bill of Quantities)</h3>
          <button
            type="button"
            className="company-secondary"
            onClick={() => setBoqRows((prev) => [...prev, EMPTY_ROW(prev.length + 1)])}
          >
            ＋ Add BOQ Item
          </button>
        </div>
        <div className="ind-table-scroll">
          <table className="ind-table" style={{ minWidth: 860 }}>
            <thead>
              <tr>
                <th>Item Code</th>
                <th>Description</th>
                <th>Qty</th>
                <th>Unit</th>
                <th>Est. Unit Price (₹)</th>
                <th>Est. Total (₹)</th>
                <th>Tech Specs / Quality</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {boqRows.map((row, idx) => {
                const lineTotalPaise = Math.round((Number(row.quantity) || 0) * (Number(row.estimated_unit_price_inr) || 0) * 100);
                return (
                  <tr key={row.tempId}>
                    <td>
                      <input
                        style={{ width: 92, padding: 6, border: '1px solid #cbd5e1', borderRadius: 6 }}
                        value={row.item_code}
                        onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, item_code: e.target.value } : r)))}
                      />
                    </td>
                    <td>
                      <input
                        style={{ width: '100%', minWidth: 160, padding: 6, border: '1px solid #cbd5e1', borderRadius: 6 }}
                        placeholder="Part / service description"
                        value={row.item_description}
                        onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, item_description: e.target.value } : r)))}
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        min="0.01"
                        step="any"
                        style={{ width: 78, padding: 6, border: '1px solid #cbd5e1', borderRadius: 6 }}
                        value={row.quantity}
                        onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, quantity: e.target.value } : r)))}
                      />
                    </td>
                    <td>
                      <input
                        style={{ width: 68, padding: 6, border: '1px solid #cbd5e1', borderRadius: 6 }}
                        value={row.unit}
                        onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, unit: e.target.value } : r)))}
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        min="0"
                        step="any"
                        style={{ width: 105, padding: 6, border: '1px solid #cbd5e1', borderRadius: 6 }}
                        value={row.estimated_unit_price_inr}
                        onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, estimated_unit_price_inr: e.target.value } : r)))}
                      />
                    </td>
                    <td><strong>{formatPaise(lineTotalPaise)}</strong></td>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                        <input
                          style={{ width: 165, padding: 5, border: '1px solid #cbd5e1', borderRadius: 6, fontSize: 12 }}
                          placeholder="Tech specs"
                          value={row.technical_specifications}
                          onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, technical_specifications: e.target.value } : r)))}
                        />
                        <input
                          style={{ width: 165, padding: 5, border: '1px solid #cbd5e1', borderRadius: 6, fontSize: 12 }}
                          placeholder="Quality req."
                          value={row.quality_requirements}
                          onChange={(e) => setBoqRows((prev) => prev.map((r, i) => (i === idx ? { ...r, quality_requirements: e.target.value } : r)))}
                        />
                      </div>
                    </td>
                    <td>
                      <button type="button" className="ws-action-btn danger" onClick={() => void handleRemoveBoq(row)}>✕</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="ind-boq-total">
          <span>Auto-Calculated BOQ Total:</span>
          <strong>{formatPaise(boqTotalPaise)}</strong>
        </div>
      </section>

      {/* Section 4: Budget & Delivery */}
      <section id="ind-sec-4" className="ind-section">
        <h3><span className="ind-section-num">4</span>Budget &amp; Delivery</h3>
        <div className="ws-form-grid">
          <label>
            <span>Estimated Budget (INR) *</span>
            <input
              type="number"
              min="0"
              value={boqTotalPaise > 0 ? String(boqTotalPaise / 100) : manualBudgetInr}
              readOnly={boqTotalPaise > 0}
              onChange={(e) => setManualBudgetInr(e.target.value)}
              placeholder="Auto-filled from BOQ items"
            />
          </label>
          <label><span>Currency</span><input value="INR" readOnly style={{ background: '#f8fafc' }} /></label>
          <label><span>Required Delivery Date *</span><input type="date" value={requiredDeliveryDate} onChange={(e) => setRequiredDeliveryDate(e.target.value)} /></label>
          <label><span>Delivery Location *</span><input value={deliveryLocation} onChange={(e) => setDeliveryLocation(e.target.value)} placeholder="Plant / city / state" /></label>
          <label className="wide"><span>Delivery Instructions</span><textarea rows={2} value={deliveryInstructions} onChange={(e) => setDeliveryInstructions(e.target.value)} placeholder="Staggered lots, unloading notes, gate pass requirements…" /></label>
        </div>
      </section>

      {/* Section 5: Manufacturing Arrangement & Approval Mode */}
      <section id="ind-sec-5" className="ind-section">
        <h3><span className="ind-section-num">5</span>Manufacturing Arrangement &amp; Workflow</h3>
        <div className="ind-radio-group">
          {INDENT_ARRANGEMENTS.map((opt) => (
            <label
              key={opt.value}
              className={`ind-radio-card${arrangement === opt.value ? ' selected' : ''}`}
            >
              <input
                type="radio"
                name="arrangement"
                checked={arrangement === opt.value}
                onChange={() => setArrangement(opt.value)}
              />
              <div>
                <strong>{opt.label}</strong>
                <small>
                  {opt.value === 'single_participant'
                    ? 'Assign full order to one qualified manufacturer.'
                    : opt.value === 'collaborative_multiple'
                    ? 'Split operations or lots across multiple MSMEs.'
                    : 'End-to-end turnkey manufacturing & assembly.'}
                </small>
              </div>
            </label>
          ))}
        </div>
        <div className="ws-form-grid">
          <label>
            <span>Approval Workflow Mode</span>
            <select value={workflowMode} onChange={(e) => setWorkflowMode(e.target.value as WorkflowMode)}>
              <option value="sequential">Sequential (Technical → Financial → Final Authority)</option>
              <option value="parallel">Parallel (All 3 stages review simultaneously)</option>
              <option value="hybrid">Hybrid (Technical &amp; Financial parallel → Final Authority)</option>
            </select>
          </label>
        </div>
      </section>

      {/* Section 6: Supporting Documents */}
      <section id="ind-sec-6" className="ind-section">
        <h3><span className="ind-section-num">6</span>Technical Documents Upload</h3>
        <div className="ind-upload-zone">
          <div className="ws-form-grid">
            <label>
              <span>Document Category</span>
              <select value={docCategory} onChange={(e) => setDocCategory(e.target.value)}>
                {DOC_CATEGORIES.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
              </select>
            </label>
            <label>
              <span>Description (optional)</span>
              <input value={docDescription} onChange={(e) => setDocDescription(e.target.value)} placeholder="e.g., Rev C drawing / BOQ Excel" />
            </label>
            <label className="wide">
              <span>Select File (PDF, DWG, DXF, XLSX, XLS, CSV, DOC, DOCX, PNG, JPG — max 15 MB)</span>
              <input
                type="file"
                accept=".pdf,.dwg,.dxf,.xlsx,.xls,.csv,.doc,.docx,.png,.jpg,.jpeg"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  setPendingFiles((prev) => [...prev, { file, category: docCategory, description: docDescription }]);
                  setDocDescription('');
                  e.target.value = '';
                }}
              />
            </label>
          </div>
          {pendingFiles.length > 0 && (
            <div className="ind-inline-cards">
              <strong style={{ fontSize: 12 }}>Queued for upload on Save/Submit:</strong>
              {pendingFiles.map((pf, idx) => (
                <div key={idx} className="ind-doc-row">
                  <span>📎 <strong>{pf.file.name}</strong> · {formatBytes(pf.file.size)} · {pf.category.replaceAll('_', ' ')}</span>
                  <button type="button" className="ws-action-btn danger" onClick={() => setPendingFiles((prev) => prev.filter((_, i) => i !== idx))}>Remove</button>
                </div>
              ))}
            </div>
          )}
        </div>
        {docs.length > 0 && (
          <div className="ind-inline-cards">
            {docs.map((d) => (
              <div key={d.document_id} className="ind-doc-row">
                <div>
                  <strong>{d.file_name}</strong>
                  <div className="ind-row-sub">{d.category.replaceAll('_', ' ')} · {formatBytes(d.size_bytes)}</div>
                </div>
                <button type="button" className="ws-action-btn danger" onClick={() => void handleDeleteDoc(d.document_id)}>Delete</button>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Section 7: Additional Information & Declaration */}
      <section id="ind-sec-7" className="ind-section">
        <h3><span className="ind-section-num">7</span>Additional Information &amp; Declaration</h3>
        <div className="ws-form-grid">
          <label><span>Special Instructions</span><textarea rows={2} value={specialInstructions} onChange={(e) => setSpecialInstructions(e.target.value)} /></label>
          <label><span>Inspection Requirements</span><textarea rows={2} value={inspectionRequirements} onChange={(e) => setInspectionRequirements(e.target.value)} placeholder="e.g., Third-party CMM report, witness test" /></label>
          <label><span>Packaging Requirements</span><textarea rows={2} value={packagingRequirements} onChange={(e) => setPackagingRequirements(e.target.value)} placeholder="e.g., VCI wrap, export wooden pallets" /></label>
          <label><span>Other Remarks</span><textarea rows={2} value={remarks} onChange={(e) => setRemarks(e.target.value)} /></label>
        </div>
        <label className="ind-declaration">
          <input type="checkbox" checked={declaration} onChange={(e) => setDeclaration(e.target.checked)} />
          <span>I confirm that the above requirement is genuine, technically reviewed, and submitted under the authorised Principal procurement process.</span>
        </label>
      </section>

      <div className="ind-form-footer">
        <div style={{ fontSize: 13, color: '#334155' }}>
          Estimated Budget: <strong style={{ color: '#0f766e', fontSize: 15 }}>{formatPaise(effectiveBudgetPaise)}</strong>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="company-secondary" disabled={busy} onClick={() => setShowPreview(true)}>
            Preview Indent
          </button>
          <button type="button" className="company-secondary" disabled={busy} onClick={() => void handleValidate()}>
            Validate Indent
          </button>
          <button type="button" className="company-secondary" disabled={busy} onClick={() => void handleSaveDraft()}>
            {busy ? 'Saving…' : 'Save as Draft'}
          </button>
          <button type="button" className="company-primary" disabled={busy} onClick={() => void handleSubmit()}>
            {busy ? 'Submitting…' : 'Submit for Approval →'}
          </button>
        </div>
      </div>

      {showPreview && (
        <div className="ind-modal-backdrop" onClick={() => setShowPreview(false)}>
          <div className="ind-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ind-modal-head">
              <div>
                <span className="ws-eyebrow">PREVIEW · {indentNumber}</span>
                <h2>{title || 'Untitled Indent'}</h2>
              </div>
              <button type="button" className="ind-modal-close" onClick={() => setShowPreview(false)}>×</button>
            </div>
            <div className="ind-modal-body">
              <div className="ws-details-grid">
                <div className="ws-detail-item"><span className="ws-detail-label">Department</span><span className="ws-detail-value">{department || '—'}</span></div>
                <div className="ws-detail-item"><span className="ws-detail-label">Category</span><span className="ws-detail-value">{category.replaceAll('_', ' ')}</span></div>
                <div className="ws-detail-item"><span className="ws-detail-label">Priority</span><span className="ws-detail-value">{priority.toUpperCase()}</span></div>
                <div className="ws-detail-item"><span className="ws-detail-label">Estimated Budget</span><span className="ws-detail-value">{formatPaise(effectiveBudgetPaise)}</span></div>
                <div className="ws-detail-item"><span className="ws-detail-label">Delivery Date</span><span className="ws-detail-value">{requiredDeliveryDate || '—'}</span></div>
                <div className="ws-detail-item"><span className="ws-detail-label">Delivery Location</span><span className="ws-detail-value">{deliveryLocation || '—'}</span></div>
                <div className="ws-detail-item wide"><span className="ws-detail-label">Description</span><span className="ws-detail-value">{description || '—'}</span></div>
              </div>
              <p className="ws-muted" style={{ margin: 0 }}>
                BOQ Items: <strong>{boqRows.filter((r) => r.item_description.trim()).length}</strong> ·
                Attached/Queued Documents: <strong>{docs.length + pendingFiles.length}</strong> ·
                Workflow: <strong>{workflowMode}</strong>
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
