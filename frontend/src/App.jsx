import React, { useCallback, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import Header from './components/Header';
import LandingPage from './components/LandingPage';
import AuthPage from './components/AuthPage';
import DashboardPage from './components/DashboardPage';
import ResultsPage from './components/ResultsPage';
import HistoryPage from './components/HistoryPage';
import ProtectedRoute from './components/ProtectedRoute';

export default function App() {
  const [toastMsg, setToastMsg] = useState('');

  const showToast = useCallback((msg) => {
    setToastMsg(msg);
    window.clearTimeout(window.__resumeAiToastTimer);
    window.__resumeAiToastTimer = window.setTimeout(() => {
      setToastMsg('');
    }, 3200);
  }, []);

  const handleSessionExpired = useCallback(() => {
    showToast('⚠️ Session expired. Please sign in again.');
  }, [showToast]);

  return (
    <AuthProvider onSessionExpired={handleSessionExpired}>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <div className="app-shell">
          <Header onToast={showToast} />
          <main className="app-main">
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/login" element={<AuthPage initialMode="login" onToast={showToast} />} />
              <Route path="/signup" element={<AuthPage initialMode="signup" onToast={showToast} />} />
              <Route
                path="/dashboard"
                element={
                  <ProtectedRoute>
                    <DashboardPage onToast={showToast} />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/results/:id"
                element={
                  <ProtectedRoute>
                    <ResultsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/history"
                element={
                  <ProtectedRoute>
                    <HistoryPage onToast={showToast} />
                  </ProtectedRoute>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </main>
          <footer className="footer">
            Built with ✦ by <strong>Mudassir Beg</strong> &nbsp;·&nbsp; ResumeAI
          </footer>
          {toastMsg && <div className="toast">{toastMsg}</div>}
        </div>
      </BrowserRouter>
    </AuthProvider>
  );
}
