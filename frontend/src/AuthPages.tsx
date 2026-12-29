import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import type { ToastType } from './App';
import type { AuthUser } from './types';

type AuthMode = 'login' | 'register' | 'forgot' | 'reset' | 'otp';

const features = [
  ['⌕', 'Find & Engage Capabilities', 'Discover verified workshops, fabricators and engineers.'],
  ['⚒', 'Reverse Auction', 'Get competitive quotes for your manufacturing needs.'],
  ['▱', 'Project Collaboration', 'Coordinate with partners from brief to delivery.'],
  ['✓', 'Quality & Compliance', 'Track inspection and delivery performance.'],
  ['↗', 'Performance & Value', 'Build stronger outcomes with trusted suppliers.'],
];

const REGISTER_ROLES = [
  { value: 'vendor', label: 'Manufacturer / MSME Workshop' },
  { value: 'buyer', label: 'Buyer / Principal' },
  { value: 'facilitation_centre', label: 'Facilitation Centre' },
  { value: 'engineering_consultant', label: 'Engineering Consultant' },
  { value: 'quality_inspector', label: 'Quality Inspector' },
  { value: 'project_management_consultant', label: 'Project Management Consultant' },
  { value: 'financial_consultant', label: 'Financial Consultant' },
  { value: 'consultant', label: 'General Consultant / Inspection Agency' },
  { value: 'finance_partner', label: 'Finance Partner' },
];

function getInitialMode(): { mode: AuthMode; token: string } {
  const params = new URLSearchParams(window.location.search);
  const resetToken = params.get('reset_token') ?? '';
  if (resetToken) return { mode: 'reset', token: resetToken };
  if (window.location.pathname.toLowerCase().includes('register')) return { mode: 'register', token: '' };
  if (window.location.pathname.toLowerCase().includes('forgot')) return { mode: 'forgot', token: '' };
  return { mode: 'login', token: '' };
}

export default function AuthPages({
  onAuthenticated,
  onNotify,
  startupError,
}: {
  onAuthenticated: (user: AuthUser) => void;
  onNotify: (message: string, type?: ToastType) => void;
  startupError: string;
}) {
  const initial = getInitialMode();
  const [mode, setMode] = useState<AuthMode>(initial.mode);
  const [resetToken, setResetToken] = useState(initial.token);
  const [role, setRole] = useState('buyer');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmation, setShowConfirmation] = useState(false);
  const [password, setPassword] = useState('');

  function navigate(next: AuthMode) {
    setMode(next);
    setError('');
    setNotice('');
    setPassword('');
    if (next === 'login' || next === 'register') {
      window.history.pushState(null, '', next === 'register' ? '/register.html' : '/login.html');
    } else if (next === 'forgot') {
      window.history.pushState(null, '', '/forgot-password');
    }
  }

  useEffect(() => {
    const onPopState = () => {
      const next = getInitialMode();
      setMode(next.mode);
      if (next.token) setResetToken(next.token);
      setPassword('');
      setError('');
      setNotice('');
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    const form = new FormData(event.currentTarget);
    const registering = mode === 'register';

    try {
      if (mode === 'otp') {
        await api.post('/api/v1/auth/otp/send', { destination: String(form.get('destination')), channel: 'sms' });
        const msg = 'OTP sent successfully.';
        setNotice(msg);
        onNotify(msg, 'success');
        return;
      }

      if (mode === 'forgot') {
        const res = await api.post<{ message?: string }>('/api/v1/auth/password/forgot', {
          email: String(form.get('email')).trim(),
        });
        const msg = res.data?.message ?? 'If an account exists for this email, a password reset link has been sent.';
        setNotice(msg);
        onNotify(msg, 'success');
        return;
      }

      if (mode === 'reset') {
        const tokenValue = String(form.get('token') ?? resetToken).trim();
        const newPassword = String(form.get('password'));
        const confirmPassword = String(form.get('confirm_password'));
        if (!tokenValue) {
          throw new Error('Please enter the reset token from your email.');
        }
        if (newPassword !== confirmPassword) {
          throw new Error('Passwords do not match. Please check both password fields.');
        }
        const classes = [/[a-z]/.test(newPassword), /[A-Z]/.test(newPassword), /\d/.test(newPassword), /[^A-Za-z0-9]/.test(newPassword)].filter(Boolean).length;
        if (newPassword.length < 8 || classes < 2) {
          throw new Error('Choose a stronger password: use at least 8 characters and combine at least two character types.');
        }
        await api.post('/api/v1/auth/password/reset', {
          token: tokenValue,
          password: newPassword,
          confirm_password: confirmPassword,
        });
        const msg = 'Password reset successful! You can now sign in with your new password.';
        setResetToken('');
        setPassword('');
        window.history.replaceState(null, '', '/login.html');
        setMode('login');
        setNotice(msg);
        onNotify(msg, 'success');
        return;
      }

      const pw = String(form.get('password'));
      if (registering && pw !== String(form.get('confirm_password'))) {
        throw new Error('Passwords do not match. Please check both password fields.');
      }
      const classes = [/[a-z]/.test(pw), /[A-Z]/.test(pw), /\d/.test(pw), /[^A-Za-z0-9]/.test(pw)].filter(Boolean).length;
      if (registering && (pw.length < 8 || classes < 2)) {
        throw new Error('Choose a stronger password: use at least 8 characters and combine at least two character types.');
      }

      const payload: Record<string, string | boolean> = registering
        ? {
            full_name: String(form.get('full_name')),
            email: String(form.get('email')),
            mobile: String(form.get('mobile')),
            password: pw,
            confirm_password: String(form.get('confirm_password')),
            account_type: String(form.get('account_type')),
            accepted_terms: form.get('accepted_terms') === 'on',
          }
        : {
            identifier: String(form.get('identifier')),
            password: pw,
            remember_me: form.get('remember_me') === 'on',
          };
      const companyName = registering ? String(form.get('company_name') ?? '').trim() : '';
      if (companyName) payload.company_name = companyName;

      const body = await api.post<{ user: AuthUser }>(`/api/v1/auth/${registering ? 'register' : 'login'}`, payload);
      if (registering) {
        window.history.replaceState(null, '', '/login.html');
        setMode('login');
        setPassword('');
        const msg = 'Registration successful! Your account has been created — sign in to continue.';
        setNotice(msg);
        onNotify('Registration successful! You can now sign in.', 'success');
      } else {
        setPassword('');
        onAuthenticated(body.data.user);
      }
    } catch (reason) {
      let msg = reason instanceof Error ? reason.message : 'Request failed. Please try again.';
      if (mode === 'login' && reason instanceof ApiError && reason.status === 401) {
        msg = 'Invalid credentials. Please check your email/mobile and password.';
      }
      setError(msg);
      onNotify(msg, 'error');
    } finally {
      setBusy(false);
    }
  }

  const isRegister = mode === 'register';
  const isForgot = mode === 'forgot';
  const isReset = mode === 'reset';
  const isOtp = mode === 'otp';
  const showPasswordInput = !isForgot;
  const isNewPassword = isRegister || isReset;
  const strength =
    password.length < 8
      ? 0
      : [/[a-z]/.test(password), /[A-Z]/.test(password), /\d/.test(password), /[^A-Za-z0-9]/.test(password)].filter(Boolean).length;
  const strengthText = password.length < 8 ? 'Use at least 8 characters' : strength < 2 ? 'Weak' : strength < 4 ? 'Good' : 'Strong';

  return (
    <main className="auth-v2">
      <section className="auth-v2-visual">
        <a className="auth-v2-brand" href="/login.html">
          <strong>Attha<span>.ai</span></strong>
          <i />Collaborative Manufacturing &amp; Industrial Services Marketplace
        </a>
        <div className="auth-v2-intro">
          <h1>{isRegister ? 'Join the network.' : 'Connecting capabilities.'}</h1>
          <h2>{isRegister ? 'Grow your capabilities.' : 'Creating value.'}</h2>
          <p>Bring buyers, workshops, manufacturers, inspectors, consultants and finance partners together in one connected industrial marketplace.</p>
        </div>
        {isRegister ? (
          <div className="auth-v2-benefits">
            {features.slice(0, 3).map(([icon, title, copy]) => (
              <article key={title}><span>{icon}</span><div><strong>{title}</strong><small>{copy}</small></div></article>
            ))}
          </div>
        ) : (
          <div className="auth-v2-network">
            <div className="network-orbit orbit-one" />
            <div className="network-orbit orbit-two" />
            <div className="network-hub"><b>Attha.ai</b><small>manufacturing exchange</small></div>
            {[
              ['Manufacturing Capacity', 'network-one', '▦'],
              ['Fabrication & Assembly', 'network-two', '⚙'],
              ['Materials & Procurement', 'network-three', '⇄'],
              ['Project Management', 'network-four', '◫'],
              ['Quality & Inspection', 'network-five', '✓'],
              ['Engineering & Design', 'network-six', '⌘'],
              ['MSME Workshops', 'network-seven', '⌂'],
            ].map(([label, cls, icon]) => (
              <div className={`network-node ${cls}`} key={label}><i>{icon}</i><span>{label}</span></div>
            ))}
          </div>
        )}
        <nav className="auth-v2-featurebar">{features.map(([, title]) => <span key={title}>{title}</span>)}</nav>
      </section>
      <section className="auth-v2-panel">
        <div className="auth-v2-card">
          <a className="auth-v2-card-logo" href="/login.html">Attha<span>.ai</span></a>
          <div className="auth-v2-eyebrow">YOUR WORKSPACE, CONNECTED</div>
          <h2>
            {isRegister
              ? 'Create your account'
              : isForgot
                ? 'Forgot password'
                : isReset
                  ? 'Set a new password'
                  : isOtp
                    ? 'Continue with OTP'
                    : 'Welcome'}
          </h2>
          <p className="auth-v2-subtitle">
            {isRegister
              ? 'Start collaborating on Attha.ai.'
              : isForgot
                ? 'Enter your registered email to receive a reset link.'
                : isReset
                  ? 'Enter your reset token and choose a strong new password.'
                  : isOtp
                    ? 'OTP requires an SMS/email provider.'
                    : 'Sign in to your Attha.ai workspace.'}
          </p>
          {startupError && <div className="auth-v2-alert" role="status">{startupError}</div>}
          {error && <div className="auth-v2-alert" role="alert">{error}</div>}
          {notice && <div className="auth-v2-notice" role="status">{notice}</div>}
          {isOtp ? (
            <div className="auth-v2-unavailable">
              <span>▣</span>
              <strong>OTP sign-in is not enabled yet</strong>
              <p>An SMS or email delivery provider has not been connected for this workspace. Please sign in using your password.</p>
              <button className="auth-v2-submit" type="button" onClick={() => navigate('login')}>Back to password sign in</button>
            </div>
          ) : (
            <form className="auth-v2-form" onSubmit={submit}>
              {isRegister && (
                <label>Full name<input name="full_name" autoComplete="name" placeholder="Your full name" minLength={2} maxLength={100} required /></label>
              )}
              {isForgot ? (
                <label>Email address<input name="email" type="email" autoComplete="email" placeholder="you@company.com" required /></label>
              ) : isReset ? (
                <label>
                  Reset token
                  <input
                    name="token"
                    placeholder="Paste your password reset token"
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                    minLength={20}
                    required
                  />
                </label>
              ) : isRegister ? (
                <>
                  <label>Email address<input name="email" type="email" autoComplete="email" placeholder="you@company.com" required /></label>
                  <label>Mobile number<input name="mobile" type="tel" inputMode="tel" autoComplete="tel" placeholder="9876543210" pattern="[+]?[0-9]{10,15}" maxLength={16} required /></label>
                  <label>Company name <span className="auth-v2-optional">Optional</span><input name="company_name" autoComplete="organization" placeholder="Your company or workshop" maxLength={160} /></label>
                  <label>
                    Joining role
                    <select name="account_type" value={role} onChange={(e) => setRole(e.target.value)}>
                      {REGISTER_ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                    </select>
                  </label>
                </>
              ) : (
                <label>Email address or mobile number<input name="identifier" autoComplete="username" placeholder="Enter email or mobile number" required /></label>
              )}
              {showPasswordInput && (
                <label>
                  {isReset ? 'New password' : 'Password'}
                  <div className="auth-v2-password">
                    <input
                      name="password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete={isNewPassword ? 'new-password' : 'current-password'}
                      placeholder={isNewPassword ? 'At least 8 characters' : 'Enter your password'}
                      minLength={isNewPassword ? 8 : 1}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                    />
                    <button type="button" onClick={() => setShowPassword(!showPassword)}>{showPassword ? 'Hide' : 'Show'}</button>
                  </div>
                  {isNewPassword && <div className={`auth-v2-strength strength-${strength}`}><i><b /></i><small>{strengthText}</small></div>}
                </label>
              )}
              {isNewPassword && (
                <label>
                  Confirm password
                  <div className="auth-v2-password">
                    <input name="confirm_password" type={showConfirmation ? 'text' : 'password'} autoComplete="new-password" placeholder="Enter your password again" minLength={8} required />
                    <button type="button" onClick={() => setShowConfirmation(!showConfirmation)}>{showConfirmation ? 'Hide' : 'Show'}</button>
                  </div>
                </label>
              )}
              {isRegister && (
                <label className="auth-v2-terms"><input name="accepted_terms" type="checkbox" required /><span>I agree to the Terms of Service and Privacy Policy.</span></label>
              )}
              {mode === 'login' && (
                <div className="auth-v2-options">
                  <label><input name="remember_me" type="checkbox" /> Remember me</label>
                  <button type="button" onClick={() => navigate('forgot')}>Forgot password?</button>
                </div>
              )}
              <button className="auth-v2-submit" type="submit" disabled={busy}>
                {busy
                  ? 'Please wait…'
                  : isRegister
                    ? 'Create account'
                    : isForgot
                      ? 'Send reset link'
                      : isReset
                        ? 'Update password'
                        : 'Sign in'} <span>→</span>
              </button>
            </form>
          )}
          {isForgot && (
            <button className="auth-v2-back" type="button" onClick={() => navigate('reset')}>
              Already have a reset token? Set new password →
            </button>
          )}
          {mode === 'login' && (
            <>
              <div className="auth-v2-divider"><span>OR</span></div>
              <button className="auth-v2-otp-button" type="button" onClick={() => navigate('otp')}>▣ &nbsp; Continue with OTP</button>
            </>
          )}
          {!isForgot && !isReset && !isOtp && (
            <div className="auth-v2-switch">
              {isRegister ? 'Already have an account?' : 'New to Attha.ai?'}
              <button type="button" onClick={() => navigate(isRegister ? 'login' : 'register')}>
                {isRegister ? 'Sign in' : 'Create an account'}
              </button>
              <a href="mailto:support@attha.ai">Need help?</a>
            </div>
          )}
          {(isForgot || isReset || isOtp) && <button className="auth-v2-back" type="button" onClick={() => navigate('login')}>← Back to sign in</button>}
          <div className="auth-v2-security">♢ &nbsp;Secure access to your workspace</div>
        </div>
      </section>
    </main>
  );
}
