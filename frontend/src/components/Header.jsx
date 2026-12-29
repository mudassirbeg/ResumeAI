import React from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export default function Header({ onToast }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const initials = user
    ? (user.fullName || user.name || 'User')
        .trim()
        .split(/\s+/)
        .map((w) => w[0])
        .join('')
        .slice(0, 2)
        .toUpperCase()
    : '';

  const firstName = user ? (user.fullName || user.name || 'User').trim().split(/\s+/)[0] : '';

  const handleLogout = async () => {
    await logout();
    onToast('Signed out');
    navigate('/login', { replace: true });
  };

  return (
    <header className="header">
      <Link className="logo" to={user ? '/dashboard' : '/'}>
        Resume<span>AI</span>
      </Link>

      {user ? (
        <>
          <nav className="nav-tabs" aria-label="Primary navigation">
            <NavLink
              to="/dashboard"
              className={({ isActive }) => `nav-tab ${isActive ? 'active' : ''}`}
            >
              Analyze
            </NavLink>
            <NavLink
              to="/history"
              className={({ isActive }) => `nav-tab ${isActive ? 'active' : ''}`}
            >
              History
            </NavLink>
          </nav>

          <div className="user-badge">
            <div className="user-dot">{initials}</div>
            <span>{firstName}</span>
            <button type="button" className="logout-btn" onClick={handleLogout}>
              Log out
            </button>
          </div>
        </>
      ) : (
        <div className="header-actions">
          <Link to="/login" className="header-link-btn">
            Sign in
          </Link>
          <Link to="/signup" className="header-cta-btn">
            Sign up
          </Link>
        </div>
      )}
    </header>
  );
}
