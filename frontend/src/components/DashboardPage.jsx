import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';
import { ROLES } from '../data/roles';

const MAX_FILE_BYTES = 10 * 1024 * 1024;

function getScoreColor(score) {
  if (score >= 75) return 'var(--green)';
  if (score >= 50) return 'var(--amber)';
  return 'var(--red)';
}

export default function DashboardPage({ onToast }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const fileInputRef = useRef(null);

  const [dashboardStats, setDashboardStats] = useState(null);
  const [recentAnalyses, setRecentAnalyses] = useState([]);
  const [selectedRoles, setSelectedRoles] = useState([]);
  const [resumeText, setResumeText] = useState('');
  const [uploadedFile, setUploadedFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    let active = true;
    api
      .getDashboard()
      .then((data) => {
        if (!active) return;
        setDashboardStats(data.stats);
        setRecentAnalyses(data.recentAnalyses || []);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const toggleRole = (roleName) => {
    setSelectedRoles((prev) =>
      prev.includes(roleName) ? prev.filter((r) => r !== roleName) : [...prev, roleName]
    );
  };

  const acceptFile = (file) => {
    if (!file) return;
    const lowerName = (file.name || '').toLowerCase();
    if (!lowerName.endsWith('.pdf') && !lowerName.endsWith('.txt')) {
      onToast('⚠️ Please choose a .pdf or .txt file');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      onToast('⚠️ File exceeds 10MB limit');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }
    setUploadedFile(file);
  };

  const clearFile = () => {
    setUploadedFile(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const handleAnalyze = async () => {
    setErrorMsg('');
    const trimmed = resumeText.trim();
    if (!trimmed && !uploadedFile) {
      onToast('⚠️ Please upload a resume or paste your text');
      return;
    }
    if (selectedRoles.length === 0) {
      onToast('⚠️ Please select at least one target role');
      return;
    }

    setAnalyzing(true);
    try {
      const result = await api.analyzeResume({
        text: trimmed,
        file: uploadedFile,
        roles: selectedRoles,
      });
      onToast('✅ Analysis saved to your dashboard!');
      navigate(`/results/${result.analysisId}`, { state: { analysis: result } });
    } catch (err) {
      if (err.status === 401) {
        return;
      }
      const msg = err.message || 'Analysis failed.';
      setErrorMsg(msg);
      onToast(`⚠️ ${msg}`);
    } finally {
      setAnalyzing(false);
    }
  };

  if (analyzing) {
    return (
      <div className="page">
        <div className="loading-state">
          <div className="spinner" />
          <div className="loading-text">AI is analyzing your resume...</div>
          <div className="loading-sub">Extracting skills, scoring ATS compatibility, matching jobs</div>
          <div className="pulse-dots">
            <div className="pulse-dot" />
            <div className="pulse-dot" />
            <div className="pulse-dot" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="dashboard-welcome">
        <div>
          <h1 className="section-title">Welcome, {user?.full_name || user?.fullName || user?.name}</h1>
          <p className="section-sub" style={{ marginBottom: 0 }}>
            Signed in as <strong>{user?.email}</strong> • Upload your PDF/TXT resume or paste text for personalized ATS insights
          </p>
        </div>
        {recentAnalyses.length > 0 && (
          <Link to="/history" className="retry-btn">
            View History ({dashboardStats?.totalAnalyses ?? recentAnalyses.length}) →
          </Link>
        )}
      </div>

      {dashboardStats && (
        <div className="dashboard-stats">
          <div className="stat-box">
            <div className="stat-num" style={{ color: 'var(--accent)' }}>
              {dashboardStats.totalAnalyses}
            </div>
            <div className="stat-lbl">Saved Analyses</div>
          </div>
          <div className="stat-box">
            <div className="stat-num" style={{ color: getScoreColor(dashboardStats.averageAtsScore) }}>
              {dashboardStats.averageAtsScore}
            </div>
            <div className="stat-lbl">Average ATS</div>
          </div>
          <div className="stat-box">
            <div className="stat-num" style={{ color: getScoreColor(dashboardStats.bestAtsScore) }}>
              {dashboardStats.bestAtsScore}
            </div>
            <div className="stat-lbl">Best ATS</div>
          </div>
          <div className="stat-box">
            <div className="stat-num" style={{ color: 'var(--accent3)' }}>
              {dashboardStats.totalResumes}
            </div>
            <div className="stat-lbl">Uploaded Resumes</div>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="auth-error" role="alert">
          ⚠️ {errorMsg}
        </div>
      )}

      <div
        className={`upload-zone ${isDragging ? 'drag' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={(e) => {
          e.preventDefault();
          setIsDragging(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          if (e.dataTransfer.files[0]) acceptFile(e.dataTransfer.files[0]);
        }}
      >
        <input
          ref={fileInputRef}
          id="fileInput"
          type="file"
          accept=".pdf,.txt"
          aria-label="Upload resume PDF or TXT file"
          onChange={(e) => {
            if (e.target.files[0]) acceptFile(e.target.files[0]);
          }}
        />
        <div className="upload-icon">📄</div>
        <div className="upload-title">Drop your resume here</div>
        <div className="upload-hint">PDF or TXT • Max 10MB</div>
      </div>

      {uploadedFile && (
        <div className="file-chosen">
          <div className="file-icon">📋</div>
          <div style={{ flex: 1 }}>
            <div className="file-name">{uploadedFile.name}</div>
            <div className="file-size">{(uploadedFile.size / 1024).toFixed(1)} KB</div>
          </div>
          <button
            type="button"
            aria-label="Remove selected file"
            onClick={clearFile}
            style={{
              cursor: 'pointer',
              color: 'var(--text3)',
              fontSize: '18px',
              background: 'none',
              border: 'none',
            }}
          >
            ✕
          </button>
        </div>
      )}

      <div className="divider" />

      <div style={{ marginBottom: '1rem' }}>
        <div style={{ fontFamily: "'Syne',sans-serif", fontSize: '1rem', fontWeight: 700, marginBottom: '4px' }}>
          Target Job Roles
        </div>
        <div style={{ fontSize: '13px', color: 'var(--text2)', marginBottom: '1rem' }}>
          Select all that interest you
        </div>
        <div className="roles-grid">
          {ROLES.map((role) => {
            const isSelected = selectedRoles.includes(role.name);
            return (
              <button
                key={role.name}
                type="button"
                className={`role-chip ${isSelected ? 'selected' : ''}`}
                onClick={() => toggleRole(role.name)}
              >
                <span className="role-icon">{role.icon}</span>
                {role.name}
              </button>
            );
          })}
        </div>
      </div>

      <div style={{ marginBottom: '1rem' }}>
        <label
          htmlFor="resumeText"
          style={{
            display: 'block',
            fontFamily: "'Syne',sans-serif",
            fontSize: '1rem',
            fontWeight: 700,
            marginBottom: '4px',
          }}
        >
          Or describe your resume
        </label>
        <div style={{ fontSize: '13px', color: 'var(--text2)', marginBottom: '8px' }}>
          Paste your resume text or describe your experience
        </div>
        <textarea
          id="resumeText"
          className="resume-textarea"
          placeholder="Paste your resume here or describe your skills, experience, and background..."
          value={resumeText}
          onChange={(e) => setResumeText(e.target.value)}
        />
      </div>

      <button type="button" className="analyze-btn" onClick={handleAnalyze} disabled={analyzing}>
        <span>✦</span> Analyze with AI
      </button>
    </div>
  );
}
