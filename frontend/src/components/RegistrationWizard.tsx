import { useMemo, useState } from 'react';
import { api } from '../api';
import type { AuthUser, Company } from '../types';

type Field = { key: string; label: string; placeholder?: string; kind?: 'number' | 'textarea' | 'list' | 'select'; options?: string[] };

const vendorSteps: { title: string; description: string; fields: Field[] }[] = [
  { title: 'Company profile', description: 'Organisation identity, GST/Udyam and location.', fields: [
    { key: 'legal_name', label: 'Legal name of enterprise' },
    { key: 'trade_name', label: 'Trade name / brand' },
    { key: 'enterprise_type', label: 'Type of enterprise', kind: 'select', options: ['Proprietorship', 'Partnership', 'LLP', 'Private Limited', 'Public Limited'] },
    { key: 'udyam_number', label: 'MSME / Udyam number' },
    { key: 'gstin', label: 'GSTIN (optional)' },
    { key: 'cin_number', label: 'CIN / registration number' },
    { key: 'sector', label: 'Sector / industry', kind: 'select', options: ['Automobile', 'Engineering', 'Energy', 'Infrastructure', 'Railways', 'Aerospace', 'General Manufacturing'] },
    { key: 'establishment_year', label: 'Year of establishment', kind: 'number' },
    { key: 'state', label: 'State', kind: 'select', options: ['Andhra Pradesh', 'Gujarat', 'Haryana', 'Karnataka', 'Maharashtra', 'Tamil Nadu', 'Telangana', 'Uttar Pradesh', 'West Bengal'] },
    { key: 'district', label: 'District' },
    { key: 'city', label: 'City' },
    { key: 'pincode', label: 'PIN code (6 digits)' },
    { key: 'registered_address', label: 'Registered address', kind: 'textarea' },
  ] },
  { title: 'Capabilities & machinery', description: 'Processes, equipment, capacity and quality systems.', fields: [
    { key: 'manufacturing_processes', label: 'Processes offered (CSV)', kind: 'list', placeholder: 'CNC machining, welding' },
    { key: 'machinery_capabilities', label: 'Machinery capabilities (CSV)', kind: 'list', placeholder: '5-axis CNC, laser cutting' },
    { key: 'production_capacity', label: 'Monthly production capacity', kind: 'number' },
    { key: 'materials_handled', label: 'Materials handled (CSV)', kind: 'list', placeholder: 'Steel, aluminium, cast iron' },
    { key: 'quality_management', label: 'Quality systems (CSV)', kind: 'list', placeholder: 'ISO 9001, IATF 16949' },
    { key: 'machinery_list', label: 'Detailed machinery inventory', kind: 'textarea' },
  ] },
  { title: 'Workforce & compliance', description: 'Team size, certifications, financial capacity and review notes.', fields: [
    { key: 'total_workforce', label: 'Total workforce', kind: 'number' },
    { key: 'certifications', label: 'Certifications (CSV)', kind: 'list' },
    { key: 'major_customers', label: 'Major customers (CSV)', kind: 'list' },
    { key: 'annual_revenue', label: 'Annual turnover (last 3 years)', kind: 'textarea' },
    { key: 'profile_notes', label: 'Reviewer notes', kind: 'textarea' },
  ] },
];

const consultantSteps: { title: string; description: string; fields: Field[] }[] = [
  { title: 'Agency details', description: 'Organisation identity and registration.', fields: [
    { key: 'agency_name', label: 'Organisation name' },
    { key: 'organisation_type', label: 'Type of organisation' },
    { key: 'pan', label: 'PAN' },
    { key: 'gstin', label: 'GSTIN' },
    { key: 'registered_address', label: 'Registered address', kind: 'textarea' },
  ] },
  { title: 'Services & accreditations', description: 'Scope of services, regions and validity dates.', fields: [
    { key: 'services', label: 'Services offered (CSV)', kind: 'list' },
    { key: 'industries_served', label: 'Industries served (CSV)', kind: 'list' },
    { key: 'accreditations', label: 'Accreditations (CSV)', kind: 'list' },
    { key: 'team_size', label: 'Team size', kind: 'number' },
    { key: 'review_notes', label: 'Notes for review', kind: 'textarea' },
  ] },
];

export default function RegistrationWizard({
  user,
  company,
  profile,
  onCompanyChange,
  onProfileChange,
}: {
  user: AuthUser;
  company: Company | null;
  profile: Record<string, string>;
  onCompanyChange: (c: Company) => void;
  onProfileChange: (p: Record<string, string>) => void;
}) {
  const isVendor = user.account_type === 'vendor' || user.account_type === 'manufacturer';
  const wizardSteps = isVendor ? vendorSteps : consultantSteps;
  const [step, setStep] = useState(0);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const progress = useMemo(() => {
    const all = wizardSteps.flatMap((s) => s.fields);
    const filled = all.filter((f) => (profile[f.key] ?? '').trim()).length;
    return all.length ? Math.round((filled / all.length) * 100) : 0;
  }, [profile, wizardSteps]);

  async function save(submitForReview = false) {
    setSaving(true);
    setError('');
    setMessage('');
    const values = { ...profile };
    const asList = (key: string) => (values[key] ?? '').split(',').map((s) => s.trim()).filter(Boolean);
    try {
      if (isVendor) {
        const creating = !company;
        if (creating) {
          const req = ['legal_name', 'state', 'district', 'city', 'pincode', 'registered_address'];
          const missing = req.find((k) => !values[k]?.trim());
          if (missing) throw new Error(`Complete ${missing.replaceAll('_', ' ')} before saving.`);
        }
        const payload: Record<string, unknown> = creating
          ? {
              company_name: values.trade_name || values.legal_name,
              registered_name: values.legal_name,
              company_type: values.enterprise_type || 'Manufacturing',
              industry: values.sector || 'Manufacturing',
              sector: values.sector || 'Manufacturing',
              email: user.email,
              mobile: user.mobile,
              state: values.state,
              district: values.district,
              city: values.city,
              address: values.registered_address,
              pincode: values.pincode,
              gst_number: values.gstin || '',
              cin_number: values.cin_number || values.registration_number || '',
              establishment_year: Number(values.establishment_year) || undefined,
              manufacturing_processes: asList('manufacturing_processes'),
              machinery_capabilities: asList('machinery_capabilities'),
              production_capacity: Number(values.production_capacity) || 0,
              registration_profile: values,
            }
          : {
              registration_profile: values,
              manufacturing_processes: asList('manufacturing_processes'),
              machinery_capabilities: asList('machinery_capabilities'),
              production_capacity: Number(values.production_capacity) || 0,
              ...(values.trade_name || values.legal_name ? { company_name: values.trade_name || values.legal_name } : {}),
              ...(values.cin_number || values.registration_number ? { cin_number: values.cin_number || values.registration_number } : {}),
              ...(values.sector ? { industry: values.sector, sector: values.sector } : {}),
            };
        const res = creating
          ? await api.post<{ company: Company }>('/api/v1/companies', payload)
          : await api.patch<{ company: Company }>(`/api/v1/companies/${company.company_id}`, payload);
        let saved = res.data.company;
        onCompanyChange(saved);
        if (submitForReview) {
          const sub = await api.post<{ company: Company }>(`/api/v1/companies/${saved.company_id}/submit-registration`);
          saved = sub.data.company;
          onCompanyChange(saved);
          setMessage('Profile submitted for verification review.');
        } else {
          setMessage('Company profile saved.');
        }
      } else {
        await api.patch('/api/v1/users/me/registration-profile', { registration_profile: values });
        setMessage('Consultant registration profile saved.');
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Save failed');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="ws-card">
      <div className="ws-card-head">
        <div>
          <span className="ws-eyebrow">{isVendor ? 'VENDOR ONBOARDING' : 'CONSULTANT ONBOARDING'}</span>
          <h2>{isVendor ? 'Company Registration Profile' : 'Consultant Agency Profile'}</h2>
          <p>{company ? `${company.company_id} · Status: ${company.verification_status ?? 'pending_verification'}` : 'Complete your profile details for platform verification.'}</p>
        </div>
        <div className="ws-progress-badge">{progress}% complete</div>
      </div>

      {message && <div className="company-success">{message}</div>}
      {error && <div className="company-error">{error}</div>}

      <div className="ws-phase-tabs">
        {wizardSteps.map((s, idx) => (
          <button key={s.title} type="button" className={idx === step ? 'active' : ''} onClick={() => setStep(idx)}>
            {idx + 1}. {s.title}
          </button>
        ))}
      </div>

      <p className="ws-muted">{wizardSteps[step].description}</p>

      <div className="ws-form-grid">
        {wizardSteps[step].fields.map((field) => (
          <label key={field.key} className={field.kind === 'textarea' ? 'wide' : ''}>
            {field.label}
            {field.kind === 'textarea' ? (
              <textarea value={profile[field.key] ?? ''} placeholder={field.placeholder} onChange={(e) => onProfileChange({ ...profile, [field.key]: e.target.value })} />
            ) : field.kind === 'select' ? (
              <select value={profile[field.key] ?? ''} onChange={(e) => onProfileChange({ ...profile, [field.key]: e.target.value })}>
                <option value="">Select…</option>
                {field.options?.map((opt) => <option key={opt} value={opt}>{opt}</option>)}
              </select>
            ) : (
              <input type={field.kind === 'number' ? 'number' : 'text'} value={profile[field.key] ?? ''} placeholder={field.placeholder} onChange={(e) => onProfileChange({ ...profile, [field.key]: e.target.value })} />
            )}
          </label>
        ))}
      </div>

      <div className="ws-wizard-actions">
        <button className="company-secondary" disabled={step === 0} onClick={() => setStep(Math.max(0, step - 1))}>← Previous</button>
        <div>
          <button className="company-secondary" disabled={saving} onClick={() => void save(false)}>{saving ? 'Saving…' : 'Save Draft'}</button>
          {step < wizardSteps.length - 1 ? (
            <button className="company-primary" onClick={() => setStep(step + 1)}>Next →</button>
          ) : isVendor ? (
            <button className="company-primary" disabled={saving} onClick={() => void save(true)}>Submit for Verification →</button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
