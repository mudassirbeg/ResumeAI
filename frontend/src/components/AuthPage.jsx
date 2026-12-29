import React, { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function AuthPage({ initialMode = 'login', onToast }) {
  const { user, authLoading, login, register } = useAuth();
  const [mode, setMode] = useState(initialMode);
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const navigate = useNavigate();
  const location = useLocation();
  const redirectTarget = location.state?.from || '/dashboard';

  useEffect(() => {
    setMode(initialMode);
    setErrorMsg('');
  }, [initialMode]);

  if (!authLoading && user) {
    return <Navigate to={redirectTarget} replace />;
  }

  const isSignup = mode === 'signup';

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setErrorMsg('');
    navigate(nextMode === 'signup' ? '/signup' : '/login', { replace: true, state: location.state });
  };

  const validateForm = () => {
    const trimmedEmail = email.trim().toLowerCase();
    if (isSignup) {
      if (fullName.trim().length < 2) {
        return 'Full name must be at least 2 characters.';
      }
      if (!EMAIL_PATTERN.test(trimmedEmail)) {
        return 'Please enter a valid email address.';
      }
      if (password.length < 6) {
        return 'Password must be at least 6 characters.';
      }
      if (password !== confirmPassword) {
        return 'Password and Confirm Password do not match.';
      }
    } else {
      if (!EMAIL_PATTERN.test(trimmedEmail)) {
        return 'Please enter a valid email address.';
      }
      if (!password) {
        return 'Please enter your password.';
      }
    }
    return '';
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg('');

    const validationError = validateForm();
    if (validationError) {
      setErrorMsg(validationError);
      return;
    }

    setSubmitting(true);
    try {
      const normalizedEmail = email.trim().toLowerCase();
      let authedUser;
      if (isSignup) {
        authedUser = await register({
          full_name: fullName.trim(),
          email: normalizedEmail,
          password,
          confirm_password: confirmPassword,
        });
        const displayFirst = (authedUser.full_name || authedUser.fullName || 'User').split(' ')[0];
        onToast(`🎉 Account created! Welcome, ${displayFirst}!`);
        navigate('/dashboard', { replace: true });
      } else {
        authedUser = await login(normalizedEmail, password);
        const displayFirst = (authedUser.full_name || authedUser.fullName || 'User').split(' ')[0];
        onToast(`👋 Welcome back, ${displayFirst}!`);
        navigate(redirectTarget, { replace: true });
      }
    } catch (err) {
      setErrorMsg(err.message || 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page">
      <div className="auth-wrap">
        <div className="auth-card">
          <h1 className="auth-title">{isSignup ? 'Create account' : 'Welcome back'}</h1>
          <p className="auth-sub">
            {isSignup ? 'Create a personal account to save your resume history' : 'Sign in to analyze your resume with AI'}
          </p>

          {errorMsg && (
            <div className="auth-error" role="alert">
              ⚠️ {errorMsg}
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate>
            {isSignup && (
              <div className="field">
                <label htmlFor="fullName">Full name</label>
                <input
                  id="fullName"
                  type="text"
                  placeholder="Mudassir Beg"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  autoComplete="name"
                  required
                />
              </div>
            )}

            <div className="field">
              <label htmlFor="authEmail">Email address</label>
              <input
                id="authEmail"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                required
              />
            </div>

            <div className="field">
              <label htmlFor="authPassword">Password</label>
              <div className="pass-wrap">
                <input
                  id="authPassword"
                  type={showPassword ? 'text' : 'password'}
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete={isSignup ? 'new-password' : 'current-password'}
                  required
                />
                <button
                  type="button"
                  className="pass-eye"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? '🙈' : '👁️'}
                </button>
              </div>
            </div>

            {isSignup && (
              <div className="field">
                <label htmlFor="confirmPassword">Confirm password</label>
                <div className="pass-wrap">
                  <input
                    id="confirmPassword"
                    type={showConfirmPassword ? 'text' : 'password'}
                    placeholder="••••••••"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    autoComplete="new-password"
                    required
                  />
                  <button
                    type="button"
                    className="pass-eye"
                    aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    onClick={() => setShowConfirmPassword((prev) => !prev)}
                  >
                    {showConfirmPassword ? '🙈' : '👁️'}
                  </button>
                </div>
              </div>
            )}

            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? (isSignup ? 'Creating account...' : 'Signing in...') : isSignup ? 'Create account' : 'Sign in'}
            </button>
          </form>

          <div style={{ textAlign: 'center', marginTop: '12px' }}>
            <Link to="/" style={{ fontSize: '13px', color: 'var(--text2)', textDecoration: 'none' }}>
              ← Return to Index
            </Link>
          </div>

          <div className="auth-toggle">
            {isSignup ? (
              <>
                Already have an account?{' '}
                <button type="button" onClick={() => switchMode('login')}>
                  Sign in
                </button>
              </>
            ) : (
              <>
                Don&apos;t have an account?{' '}
                <button type="button" onClick={() => switchMode('signup')}>
                  Create one
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
