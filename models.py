import csv
import json
import os
from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, Index, event, func
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()

HASH_PREFIXES = ('scrypt:', 'pbkdf2:')


def utcnow() -> datetime:
    """Return current naive UTC timestamp for consistent SQLite/SQLAlchemy comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_email(email: str) -> str:
    """Normalize an email address by trimming whitespace and lowercasing."""
    return str(email or '').strip().lower()


@event.listens_for(Engine, 'connect')
def _configure_sqlite(dbapi_connection, _connection_record):
    """Enable foreign keys, WAL mode, and busy timeout on SQLite connections."""
    module_name = type(dbapi_connection).__module__
    if 'sqlite3' in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.execute('PRAGMA journal_mode=WAL')
        cursor.execute('PRAGMA busy_timeout=5000')
        cursor.close()


class User(db.Model):
    """Registered user account enforcing one account per normalized lowercase email."""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    sessions = db.relationship('UserSession', back_populates='user', cascade='all, delete-orphan', lazy=True)
    resumes = db.relationship('Resume', back_populates='user', cascade='all, delete-orphan', lazy=True)
    analyses = db.relationship('ResumeAnalysis', back_populates='user', cascade='all, delete-orphan', lazy=True)
    job_matches = db.relationship('JobMatchHistory', back_populates='user', cascade='all, delete-orphan', lazy=True)

    __table_args__ = (
        CheckConstraint('email = lower(trim(email))', name='ck_users_email_normalized'),
        Index('ix_users_email_lower', func.lower(email), unique=True),
    )

    @validates('email')
    def _normalize_email_field(self, _key: str, value: str) -> str:
        """Always normalize email to trimmed lowercase before persisting."""
        return normalize_email(value)

    def set_password(self, plain_password: str) -> None:
        """Hash and store a user's password using Werkzeug scrypt."""
        self.password_hash = generate_password_hash(plain_password)

    def check_password(self, plain_password: str) -> bool:
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, plain_password)

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.full_name,
            'fullName': self.full_name,
            'full_name': self.full_name,
            'email': self.email,
            'createdAt': self.created_at.isoformat() + 'Z',
        }


class UserSession(db.Model):
    """Server-side persistent session token linked to an authenticated user."""
    __tablename__ = 'user_sessions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    revoked_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', back_populates='sessions')

    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > utcnow()


class Resume(db.Model):
    """Uploaded or pasted resume content owned by a specific user."""
    __tablename__ = 'resumes'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False, default='Pasted Resume')
    file_type = db.Column(db.String(20), nullable=False, default='text')
    file_size = db.Column(db.Integer, nullable=False, default=0)
    extracted_text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship('User', back_populates='resumes')
    analyses = db.relationship('ResumeAnalysis', back_populates='resume', cascade='all, delete-orphan', lazy=True)

    def to_dict(self, include_text: bool = False) -> dict:
        data = {
            'id': self.id,
            'userId': self.user_id,
            'filename': self.filename,
            'fileType': self.file_type,
            'fileSize': self.file_size,
            'previewText': self.extracted_text[:240] + ('...' if len(self.extracted_text) > 240 else ''),
            'createdAt': self.created_at.isoformat() + 'Z',
        }
        if include_text:
            data['extractedText'] = self.extracted_text
        return data


class ResumeAnalysis(db.Model):
    """ATS evaluation result and skill breakdown tied to a user and resume."""
    __tablename__ = 'resume_analyses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    resume_id = db.Column(db.Integer, db.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False, index=True)
    candidate_name = db.Column(db.String(120), nullable=False, default='Analyzed Profile')
    target_roles_json = db.Column(db.Text, nullable=False, default='[]')
    ats_score = db.Column(db.Integer, nullable=False)
    ats_breakdown_json = db.Column(db.Text, nullable=False, default='{}')
    present_skills_json = db.Column(db.Text, nullable=False, default='[]')
    missing_skills_json = db.Column(db.Text, nullable=False, default='[]')
    suggested_skills_json = db.Column(db.Text, nullable=False, default='[]')
    improvements_json = db.Column(db.Text, nullable=False, default='[]')
    summary = db.Column(db.Text, nullable=False, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship('User', back_populates='analyses')
    resume = db.relationship('Resume', back_populates='analyses')
    job_matches = db.relationship('JobMatchHistory', back_populates='analysis', cascade='all, delete-orphan', lazy=True)

    def to_dict(self) -> dict:
        extracted = self.resume.extracted_text if self.resume else ''
        return {
            'id': self.id,
            'analysisId': self.id,
            'resumeId': self.resume_id,
            'userId': self.user_id,
            'candidateName': self.candidate_name,
            'roles': json.loads(self.target_roles_json),
            'atsScore': self.ats_score,
            'atsBreakdown': json.loads(self.ats_breakdown_json),
            'presentSkills': json.loads(self.present_skills_json),
            'missingSkills': json.loads(self.missing_skills_json),
            'suggestedSkills': json.loads(self.suggested_skills_json),
            'improvements': json.loads(self.improvements_json),
            'summary': self.summary,
            'extractedText': extracted[:600] + ('...' if len(extracted) > 600 else ''),
            'fullExtractedText': extracted,
            'resumeFilename': self.resume.filename if self.resume else 'Pasted Resume',
            'resumeFileType': self.resume.file_type if self.resume else 'text',
            'jobMatches': [jm.to_dict() for jm in self.job_matches],
            'createdAt': self.created_at.isoformat() + 'Z',
        }


class JobMatchHistory(db.Model):
    """Per-role job match result linked to both a resume analysis and its owning user."""
    __tablename__ = 'job_match_history'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey('resume_analyses.id', ondelete='CASCADE'), nullable=False, index=True)
    role = db.Column(db.String(120), nullable=False)
    match_score = db.Column(db.Integer, nullable=False)
    level = db.Column(db.String(60), nullable=False, default='Mid-level')
    reason = db.Column(db.Text, nullable=False, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship('User', back_populates='job_matches')
    analysis = db.relationship('ResumeAnalysis', back_populates='job_matches')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'analysisId': self.analysis_id,
            'role': self.role,
            'match': self.match_score,
            'level': self.level,
            'reason': self.reason,
            'createdAt': self.created_at.isoformat() + 'Z',
        }


def migrate_legacy_csv(csv_path: str | None) -> int:
    """Safely import legacy users.csv accounts into the database without deleting existing data."""
    if not csv_path or not os.path.exists(csv_path):
        return 0

    imported = 0
    with open(csv_path, mode='r', encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            email = normalize_email(row.get('email', ''))
            raw_pw = str(row.get('password', ''))
            if not email or '@' not in email or not raw_pw:
                continue
            if User.query.filter_by(email=email).first() is not None:
                continue

            full_name = str(row.get('name', '')).strip() or 'User'
            password_hash = raw_pw if raw_pw.startswith(HASH_PREFIXES) else generate_password_hash(raw_pw)
            db.session.add(User(full_name=full_name, email=email, password_hash=password_hash))
            try:
                db.session.commit()
                imported += 1
            except IntegrityError:
                db.session.rollback()
    return imported
