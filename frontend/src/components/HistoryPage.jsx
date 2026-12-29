import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';

function getScoreColor(score) {
  if (score >= 75) return 'var(--green)';
  if (score >= 50) return 'var(--amber)';
  return 'var(--red)';
}

export default function HistoryPage({ onToast }) {
  const [analyses, setAnalyses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    api
      .getAnalyses()
      .then((res) => {
        if (!active) return;
        setAnalyses(res.analyses || []);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(err.message || 'Could not load analysis history.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleDelete = async (e, analysisId) => {
    e.stopPropagation();
    try {
      await api.deleteAnalysis(analysisId);
      setAnalyses((prev) => prev.filter((item) => item.id !== analysisId));
      onToast('🗑️ Analysis removed from history');
    } catch (err) {
      onToast(`⚠️ ${err.message || 'Failed to delete analysis'}`);
    }
  };

  return (
    <div className="page">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h1 className="section-title">Analysis History</h1>
          <p className="section-sub" style={{ marginBottom: 0 }}>
            Your persistent resume analyses and job match records
          </p>
        </div>
        <Link to="/dashboard" className="retry-btn">
          + New Analysis
        </Link>
      </div>

      {loading ? (
        <div className="loading-state">
          <div className="spinner" />
          <div className="loading-text">Loading your history...</div>
        </div>
      ) : errorMsg ? (
        <div className="auth-error" role="alert">
          ⚠️ {errorMsg}
        </div>
      ) : analyses.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--text3)' }}>
          No analyses yet. Upload your first resume on the dashboard!
        </div>
      ) : (
        <div className="job-cards">
          {analyses.map((h) => (
            <div
              key={h.id}
              className="job-card clickable"
              onClick={() => navigate(`/results/${h.id}`, { state: { analysis: h } })}
            >
              <div style={{ flex: 1 }}>
                <div className="job-role-name">
                  {h.resumeFilename || 'Pasted Resume'} — {h.candidateName || 'Resume Analysis'}
                </div>
                <div className="job-company">
                  {new Date(h.createdAt).toLocaleString()} • {(h.roles || []).slice(0, 3).join(', ')}
                </div>
              </div>
              <div className="match-pct" style={{ color: getScoreColor(h.atsScore) }}>
                {h.atsScore}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text3)' }}>ATS</div>
              <button
                type="button"
                className="logout-btn"
                onClick={(e) => handleDelete(e, h.id)}
                title="Delete analysis"
              >
                Delete
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
