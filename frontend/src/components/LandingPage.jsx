import React from 'react';
import { Link, Navigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export default function LandingPage() {
  const { user, authLoading } = useAuth();

  if (!authLoading && user) {
    return <Navigate to="/dashboard" replace />;
  }

  return (
    <div className="page">
      <div className="landing-wrap">
        <h1 className="landing-title">
          Score your resume
          <br />
          and match with jobs.
        </h1>
        <p className="landing-sub">
          Get an AI-powered ATS score, tailored skill recommendations, and professional feedback with Anime character reactions.
        </p>
        <Link
          to="/login"
          className="btn-primary"
          style={{
            maxWidth: '240px',
            padding: '16px 32px',
            fontSize: '16px',
            textDecoration: 'none',
            display: 'inline-block',
          }}
        >
          Get Started
        </Link>
      </div>
    </div>
  );
}
