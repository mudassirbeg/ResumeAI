import React, { useEffect, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { api } from '../api';

function getScoreColor(score) {
  if (score >= 75) return 'var(--green)';
  if (score >= 50) return 'var(--amber)';
  return 'var(--red)';
}

export default function ResultsPage() {
  const { id } = useParams();
  const location = useLocation();
  const initialAnalysis =
    location.state?.analysis && String(location.state.analysis.analysisId) === String(id)
      ? location.state.analysis
      : null;

  const [data, setData] = useState(initialAnalysis);
  const [loading, setLoading] = useState(!initialAnalysis);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (initialAnalysis) {
      setData(initialAnalysis);
      setLoading(false);
      return;
    }

    let active = true;
    setLoading(true);
    setErrorMsg('');
    api
      .getAnalysis(id)
      .then((res) => {
        if (!active) return;
        setData(res.analysis);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(err.message || 'Unable to load analysis.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [id, initialAnalysis]);

  if (loading) {
    return (
      <div className="page">
        <div className="loading-state">
          <div className="spinner" />
          <div className="loading-text">Loading analysis results...</div>
        </div>
      </div>
    );
  }

  if (errorMsg || !data) {
    return (
      <div className="page">
        <div style={{ textAlign: 'center', padding: '3rem' }}>
          <div style={{ fontSize: '3rem' }}>⚠️</div>
          <div style={{ fontFamily: "'Syne',sans-serif", fontSize: '1.1rem', fontWeight: 700, margin: '1rem 0' }}>
            Unable to view analysis
          </div>
          <div style={{ color: 'var(--text2)', fontSize: '13px', marginBottom: '1.5rem' }}>
            {errorMsg || 'Analysis record was not found.'}
          </div>
          <Link to="/dashboard" className="retry-btn">
            ← Back to Dashboard
          </Link>
        </div>
      </div>
    );
  }

  const sc = Number(data.atsScore) || 0;
  const col = getScoreColor(sc);
  const bd = data.atsBreakdown || { formatting: 70, keywords: 65, experience: 80, education: 75 };
  const roles = data.roles || [];
  const presentSkills = data.presentSkills || [];
  const missingSkills = data.missingSkills || [];
  const suggestedSkills = data.suggestedSkills || [];
  const jobMatches = (data.jobMatches || []).slice().sort((a, b) => b.match - a.match);
  const animeImg = sc >= 75 ? '/happy_anime.png' : '/sad_anime.png';
  const radius = 42;
  const circumference = 2 * Math.PI * radius;

  return (
    <div className="page">
      <div className="results-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '1.5rem', flex: 1 }}>
          <div style={{ position: 'relative', width: '100px', height: '100px', flexShrink: 0 }}>
            <svg viewBox="0 0 100 100" style={{ width: '100px', height: '100px', transform: 'rotate(-90deg)' }}>
              <circle cx="50" cy="50" r={radius} fill="none" stroke="var(--bg4)" strokeWidth="10" />
              <circle
                cx="50"
                cy="50"
                r={radius}
                fill="none"
                stroke={col}
                strokeWidth="10"
                strokeDasharray={circumference}
                strokeDashoffset={circumference * (1 - sc / 100)}
                strokeLinecap="round"
                style={{ transition: 'stroke-dashoffset 1.2s ease' }}
              />
            </svg>
            <div
              style={{
                position: 'absolute',
                inset: 0,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <span style={{ fontFamily: "'Syne',sans-serif", fontSize: '1.4rem', fontWeight: 800, color: col }}>
                {sc}
              </span>
              <span
                style={{
                  fontSize: '9px',
                  color: 'var(--text2)',
                  fontWeight: 600,
                  textTransform: 'uppercase',
                  letterSpacing: '1px',
                }}
              >
                ATS
              </span>
            </div>
          </div>

          <div className="results-meta">
            <h1 className="results-title">{data.candidateName || 'Your Resume'}</h1>
            <div className="results-sub" style={{ marginBottom: '8px' }}>
              {data.summary || 'Analysis complete'}
            </div>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {roles.slice(0, 3).map((r) => (
                <span key={r} className="skill-tag suggested">
                  {r}
                </span>
              ))}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <img
            src={animeImg}
            alt={sc >= 75 ? 'Great job!' : 'Needs improvement'}
            title={sc >= 75 ? 'Great job!' : 'Needs improvement'}
            style={{
              width: '100px',
              height: '100px',
              objectFit: 'cover',
              borderRadius: '18px',
              border: '1px solid var(--border)',
              boxShadow: '0 10px 25px rgba(0,0,0,0.05)',
            }}
          />
          <Link to="/dashboard" className="retry-btn">
            ← New Analysis
          </Link>
        </div>
      </div>

      <div className="stats-row">
        <div className="stat-box">
          <div className="stat-num" style={{ color: 'var(--green)' }}>
            {presentSkills.length}
          </div>
          <div className="stat-lbl">Skills found</div>
        </div>
        <div className="stat-box">
          <div className="stat-num" style={{ color: 'var(--red)' }}>
            {missingSkills.length}
          </div>
          <div className="stat-lbl">Skills missing</div>
        </div>
        <div className="stat-box">
          <div className="stat-num" style={{ color: 'var(--accent2)' }}>
            {jobMatches.length}
          </div>
          <div className="stat-lbl">Job matches</div>
        </div>
      </div>

      <div className="cards-grid">
        <div className="card">
          <div className="card-header">
            <div className="card-icon blue">📊</div>
            <div>
              <div className="card-title">ATS Score Breakdown</div>
              <div className="card-sub">Applicant Tracking System compatibility</div>
            </div>
          </div>
          {Object.entries(bd).map(([k, v]) => (
            <div className="ats-bar-wrap" key={k}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '5px' }}>
                <span style={{ fontSize: '13px', textTransform: 'capitalize', color: 'var(--text2)' }}>{k}</span>
                <span style={{ fontFamily: "'Syne',sans-serif", fontSize: '13px', fontWeight: 700, color: getScoreColor(v) }}>
                  {Number(v)}%
                </span>
              </div>
              <div className="ats-bar-bg">
                <div className="ats-bar-fill" style={{ width: `${Number(v)}%`, background: getScoreColor(v) }} />
              </div>
            </div>
          ))}
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-icon green">✅</div>
            <div>
              <div className="card-title">Skills Found</div>
              <div className="card-sub">Detected in your resume</div>
            </div>
          </div>
          <div className="skill-tags">
            {presentSkills.length ? (
              presentSkills.map((s) => (
                <span key={s} className="skill-tag present">
                  {s}
                </span>
              ))
            ) : (
              <span style={{ fontSize: '13px', color: 'var(--text3)' }}>No target skills detected yet</span>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-icon red">⚡</div>
            <div>
              <div className="card-title">Missing Skills</div>
              <div className="card-sub">Add these to boost your ATS score</div>
            </div>
          </div>
          <div className="skill-tags">
            {missingSkills.length ? (
              missingSkills.map((s) => (
                <span key={s} className="skill-tag missing">
                  {s}
                </span>
              ))
            ) : (
              <span style={{ fontSize: '13px', color: 'var(--green)' }}>None — great coverage!</span>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-icon amber">💡</div>
            <div>
              <div className="card-title">Recommended Skills</div>
              <div className="card-sub">Learn these to stand out</div>
            </div>
          </div>
          <div className="skill-tags">
            {suggestedSkills.length ? (
              suggestedSkills.map((s) => (
                <span key={s} className="skill-tag suggested">
                  {s}
                </span>
              ))
            ) : (
              <span style={{ fontSize: '13px', color: 'var(--text3)' }}>All suggested keywords covered</span>
            )}
          </div>
        </div>

        <div className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-header">
            <div className="card-icon purple">🎯</div>
            <div>
              <div className="card-title">Job Role Matches</div>
              <div className="card-sub">How well you match each target role</div>
            </div>
          </div>
          <div className="job-cards">
            {jobMatches.map((j) => (
              <div className="job-card" key={j.role}>
                <div style={{ flex: 1 }}>
                  <div className="job-role-name">{j.role}</div>
                  <div className="job-company" style={{ color: 'var(--text3)' }}>
                    {j.level || 'Mid-level'} • {j.reason || ''}
                  </div>
                </div>
                <div className="match-bar-wrap">
                  <div className="match-bar">
                    <div className="match-fill" style={{ width: `${Number(j.match)}%`, background: getScoreColor(j.match) }} />
                  </div>
                </div>
                <div className="match-pct" style={{ color: getScoreColor(j.match) }}>
                  {Number(j.match)}%
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-header">
            <div className="card-icon blue">📄</div>
            <div>
              <div className="card-title">Extracted Resume Content</div>
              <div className="card-sub">
                Source: {data.resumeFilename || 'Pasted Resume'}
              </div>
            </div>
          </div>
          <div
            style={{
              background: 'var(--bg3)',
              border: '1px solid var(--border)',
              borderRadius: '10px',
              padding: '14px',
              fontFamily: 'monospace',
              fontSize: '12px',
              color: 'var(--text2)',
              whiteSpace: 'pre-wrap',
              maxHeight: '220px',
              overflowY: 'auto',
              lineHeight: 1.6,
            }}
          >
            {data.extractedText || 'No text extracted.'}
          </div>
        </div>

        <div className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-header">
            <div className="card-icon blue">🚀</div>
            <div>
              <div className="card-title">Suggested Improvements</div>
              <div className="card-sub">AI-powered recommendations to boost your resume</div>
            </div>
          </div>
          <div className="improvement-list">
            {(data.improvements || []).map((imp, i) => (
              <div className="improvement-item" key={i}>
                <div className="improvement-num">{i + 1}</div>
                <div className="improvement-text">{imp}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
