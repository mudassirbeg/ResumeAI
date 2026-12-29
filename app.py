from collections import Counter
from datetime import timedelta
from functools import wraps
import hashlib
import hmac
import json
import os
import re
import secrets

from dotenv import load_dotenv
from flask import Flask, abort, g, jsonify, make_response, request, send_from_directory
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from sqlalchemy.exc import IntegrityError

from analyzer import analyze_resume_text, extract_file_text
from models import JobMatchHistory, Resume, ResumeAnalysis, User, UserSession, db, normalize_email, utcnow, migrate_legacy_csv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(BASE_DIR, 'frontend', 'dist')
EMAIL_REGEX = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def _resolve_database_uri(raw_uri: str | None) -> str:
    """Resolve relative SQLite URIs inside BASE_DIR while supporting absolute/external URIs."""
    uri = (raw_uri or 'sqlite:///resumeai.db').strip()
    if uri.startswith('sqlite:///') and not uri.startswith('sqlite:////') and uri != 'sqlite:///:memory:':
        rel_path = uri[len('sqlite:///'):]
        if not os.path.isabs(rel_path):
            abs_path = os.path.join(BASE_DIR, rel_path).replace('\\', '/')
            return f'sqlite:///{abs_path}'
    return uri


def hash_session_token(raw_token: str) -> str:
    """Hash a raw session cookie token with SHA-256 before storing or querying in the database."""
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def derive_csrf_token(secret_key: str, raw_session_token: str) -> str:
    """Derive a per-session CSRF token bound to the server SECRET_KEY and raw session token."""
    return hmac.new(
        secret_key.encode('utf-8'),
        raw_session_token.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()


def parse_json_body() -> dict | None:
    """Safely parse JSON body into a dict, returning None if invalid or missing."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def create_app(test_config: dict | None = None) -> Flask:
    """Application factory configuring database, CORS, rate limiting, auth, and SPA routes."""
    load_dotenv(os.path.join(BASE_DIR, '.env'))

    app = Flask(__name__, static_folder=None)

    db_uri = _resolve_database_uri(
        (test_config or {}).get('SQLALCHEMY_DATABASE_URI') or os.environ.get('DATABASE_URL')
    )
    cors_raw = (test_config or {}).get('CORS_ORIGINS') or os.environ.get(
        'CORS_ORIGINS',
        'http://localhost:5173,http://localhost:5000,http://127.0.0.1:5173,http://127.0.0.1:5000',
    )
    origins = [o.strip() for o in str(cors_raw).split(',') if o.strip()]

    app.config.update(
        SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
        SESSION_COOKIE_NAME='resumeai_session',
        CSRF_COOKIE_NAME='resumeai_csrf',
        SESSION_TTL_HOURS=int(os.environ.get('SESSION_TTL_HOURS', '24')),
        SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE', '0') == '1',
        CSRF_STRICT=os.environ.get('CSRF_STRICT', '0') == '1',
        AUTH_RATE_LIMIT=os.environ.get('AUTH_RATE_LIMIT', '20 per minute'),
        LEGACY_USERS_CSV=os.path.join(BASE_DIR, os.environ.get('LEGACY_USERS_CSV', 'users.csv')),
        RATELIMIT_ENABLED=True,
    )
    if db_uri.startswith('sqlite:'):
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
            'connect_args': {'check_same_thread': False, 'timeout': 15}
        }
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    CORS(
        app,
        resources={r'/api/*': {'origins': origins}, r'/analyze': {'origins': origins}},
        allow_headers=['Content-Type', 'X-CSRF-Token'],
        supports_credentials=True,
    )
    limiter = Limiter(
        key_func=get_remote_address,
        app=app,
        storage_uri='memory://',
        enabled=app.config.get('RATELIMIT_ENABLED', True),
    )
    app.extensions['resumeai_limiter'] = limiter

    with app.app_context():
        db.create_all()
        legacy_csv = app.config.get('LEGACY_USERS_CSV')
        if legacy_csv:
            migrate_legacy_csv(legacy_csv)

    def create_session_cookie(response, user: User):
        """Create a persistent DB session and attach HttpOnly session and CSRF cookies."""
        raw_token = secrets.token_urlsafe(32)
        csrf_token = derive_csrf_token(app.config['SECRET_KEY'], raw_token)
        ttl_hours = app.config['SESSION_TTL_HOURS']
        session_row = UserSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            expires_at=utcnow() + timedelta(hours=ttl_hours),
        )
        db.session.add(session_row)
        db.session.commit()

        response.set_cookie(
            app.config['SESSION_COOKIE_NAME'],
            raw_token,
            max_age=ttl_hours * 3600,
            httponly=True,
            samesite='Lax',
            secure=app.config['SESSION_COOKIE_SECURE'],
            path='/',
        )
        response.set_cookie(
            app.config['CSRF_COOKIE_NAME'],
            csrf_token,
            max_age=ttl_hours * 3600,
            httponly=False,
            samesite='Lax',
            secure=app.config['SESSION_COOKIE_SECURE'],
            path='/',
        )
        return response

    @app.before_request
    def enforce_csrf_protection():
        """Block cross-site mutating requests and validate X-CSRF-Token when supplied or strict."""
        if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            return None
        if not (request.path.startswith('/api/') or request.path == '/analyze'):
            return None

        allowed_origins = set(origins)
        allowed_origins.add(request.host_url.rstrip('/'))

        sec_fetch_site = request.headers.get('Sec-Fetch-Site', '').strip().lower()
        if sec_fetch_site == 'cross-site':
            return jsonify({'success': False, 'message': 'CSRF validation failed: cross-site request blocked.'}), 403

        req_origin = request.headers.get('Origin', '').strip().rstrip('/')
        if req_origin and req_origin not in allowed_origins:
            return jsonify({'success': False, 'message': 'CSRF validation failed: untrusted origin.'}), 403

        header_csrf = request.headers.get('X-CSRF-Token')
        raw_session = request.cookies.get(app.config['SESSION_COOKIE_NAME'])
        if raw_session and (header_csrf is not None or app.config.get('CSRF_STRICT')):
            expected = derive_csrf_token(app.config['SECRET_KEY'], raw_session)
            cookie_csrf = request.cookies.get(app.config['CSRF_COOKIE_NAME'], '')
            if not header_csrf or not hmac.compare_digest(header_csrf, expected) or (
                cookie_csrf and not hmac.compare_digest(header_csrf, cookie_csrf)
            ):
                return jsonify({'success': False, 'message': 'CSRF validation failed: invalid token.'}), 403
        return None

    def get_active_session() -> UserSession | None:
        """Look up the active, unrevoked, unexpired UserSession for the current request cookie."""
        raw_token = request.cookies.get(app.config['SESSION_COOKIE_NAME'])
        if not raw_token:
            return None
        session_row = UserSession.query.filter_by(token_hash=hash_session_token(raw_token)).first()
        if session_row is None or not session_row.is_active():
            return None
        return session_row

    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            session_row = get_active_session()
            if session_row is None or session_row.user is None:
                resp = make_response(
                    jsonify({'success': False, 'message': 'Authentication required. Please sign in.'}),
                    401,
                )
                if request.cookies.get(app.config['SESSION_COOKIE_NAME']):
                    resp.delete_cookie(app.config['SESSION_COOKIE_NAME'], path='/')
                return resp
            g.current_session = session_row
            g.current_user = session_row.user
            return fn(*args, **kwargs)
        return wrapper

    @app.errorhandler(413)
    def file_too_large(_error):
        return jsonify({'success': False, 'message': 'File too large. Maximum allowed size is 10MB.'}), 413

    @app.errorhandler(429)
    def rate_limit_exceeded(_error):
        return jsonify({'success': False, 'message': 'Too many authentication attempts. Please try again later.'}), 429

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'API endpoint not found'}), 404
        return error

    # ---------- Authentication Routes ----------

    def _handle_register():
        data = parse_json_body()
        if data is None:
            return jsonify({'success': False, 'message': 'Invalid JSON request body'}), 400

        raw_name = data.get('full_name')
        if raw_name is None:
            raw_name = data.get('fullName')
        if raw_name is None:
            raw_name = data.get('name')

        raw_email = data.get('email')
        raw_password = data.get('password')
        raw_confirm = data.get('confirm_password')
        if raw_confirm is None:
            raw_confirm = data.get('confirmPassword')

        if not all(isinstance(v, str) for v in (raw_name, raw_email, raw_password, raw_confirm)):
            return jsonify({'success': False, 'message': 'All registration fields must be valid strings.'}), 400

        full_name = raw_name.strip()
        email = normalize_email(raw_email)
        password = raw_password
        confirm_password = raw_confirm

        if len(full_name) < 2 or len(full_name) > 120:
            return jsonify({'success': False, 'message': 'Full name must be between 2 and 120 characters.'}), 400
        if not email or not EMAIL_REGEX.match(email) or len(email) > 255:
            return jsonify({'success': False, 'message': 'Please enter a valid email address.'}), 400
        if len(password) < 6 or len(password) > 128:
            return jsonify({'success': False, 'message': 'Password must be between 6 and 128 characters.'}), 400
        if not confirm_password or not hmac.compare_digest(password, confirm_password):
            return jsonify({'success': False, 'message': 'Passwords do not match.'}), 400

        if User.query.filter_by(email=email).first() is not None:
            return jsonify({'success': False, 'message': 'An account with this email already exists.'}), 409

        user = User(full_name=full_name, email=email)
        user.set_password(password)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({'success': False, 'message': 'An account with this email already exists.'}), 409

        resp = make_response(jsonify({'success': True, 'user': user.to_dict()}), 201)
        return create_session_cookie(resp, user)

    @app.route('/api/auth/register', methods=['POST'])
    @limiter.limit(lambda: app.config['AUTH_RATE_LIMIT'])
    def api_register():
        return _handle_register()

    @app.route('/api/auth/signup', methods=['POST'])
    @limiter.limit(lambda: app.config['AUTH_RATE_LIMIT'])
    def api_signup():
        return _handle_register()

    @app.route('/api/auth/login', methods=['POST'])
    @limiter.limit(lambda: app.config['AUTH_RATE_LIMIT'])
    def api_login():
        data = parse_json_body()
        if data is None:
            return jsonify({'success': False, 'message': 'Invalid JSON request body'}), 400

        raw_email = data.get('email')
        raw_password = data.get('password')
        if not isinstance(raw_email, str) or not isinstance(raw_password, str):
            return jsonify({'success': False, 'message': 'Email and password are required.'}), 400

        email = normalize_email(raw_email)
        password = raw_password
        if not email or not password:
            return jsonify({'success': False, 'message': 'Email and password are required.'}), 400

        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            return jsonify({'success': False, 'message': 'Invalid email or password.'}), 401

        resp = make_response(jsonify({'success': True, 'user': user.to_dict()}), 200)
        return create_session_cookie(resp, user)

    @app.route('/api/auth/logout', methods=['POST'])
    def api_logout():
        raw_token = request.cookies.get(app.config['SESSION_COOKIE_NAME'])
        if raw_token:
            session_row = UserSession.query.filter_by(token_hash=hash_session_token(raw_token)).first()
            if session_row is not None and session_row.revoked_at is None:
                session_row.revoked_at = utcnow()
                db.session.commit()

        resp = make_response(jsonify({'success': True, 'message': 'Signed out successfully.'}), 200)
        resp.delete_cookie(app.config['SESSION_COOKIE_NAME'], path='/')
        resp.delete_cookie(app.config['CSRF_COOKIE_NAME'], path='/')
        return resp

    @app.route('/api/auth/me', methods=['GET'])
    @login_required
    def api_me():
        return jsonify({'success': True, 'user': g.current_user.to_dict()})

    @app.route('/api/auth/csrf-token', methods=['GET'])
    @login_required
    def api_csrf_token():
        raw_token = request.cookies.get(app.config['SESSION_COOKIE_NAME'], '')
        csrf_token = derive_csrf_token(app.config['SECRET_KEY'], raw_token)
        resp = make_response(jsonify({'success': True, 'csrfToken': csrf_token}), 200)
        resp.set_cookie(
            app.config['CSRF_COOKIE_NAME'],
            csrf_token,
            max_age=app.config['SESSION_TTL_HOURS'] * 3600,
            httponly=False,
            samesite='Lax',
            secure=app.config['SESSION_COOKIE_SECURE'],
            path='/',
        )
        return resp

    @app.route('/api/auth/session', methods=['GET'])
    def api_session_status():
        session_row = get_active_session()
        if session_row is None or session_row.user is None:
            resp = make_response(jsonify({'authenticated': False, 'user': None}), 200)
            if request.cookies.get(app.config['SESSION_COOKIE_NAME']):
                resp.delete_cookie(app.config['SESSION_COOKIE_NAME'], path='/')
            return resp
        return jsonify({'authenticated': True, 'user': session_row.user.to_dict()})

    # ---------- Protected Resume, Analysis & Dashboard Routes ----------

    def _run_analysis_for_user():
        text = request.form.get('text', '')
        roles_str = request.form.get('roles', '[]')
        try:
            parsed_roles = json.loads(roles_str) if roles_str else []
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'Invalid roles format.'}), 400

        if not isinstance(parsed_roles, list) or not all(isinstance(r, str) for r in parsed_roles):
            return jsonify({'success': False, 'message': 'Roles must be a list of role names.'}), 400

        roles = [r.strip() for r in parsed_roles if r.strip()]
        if not roles:
            roles = ['Software Engineer']

        filename = 'Pasted Resume'
        file_type = 'text'
        file_size = len(text.encode('utf-8'))
        file_error = None

        if 'file' in request.files:
            uploaded = request.files['file']
            if uploaded and (uploaded.filename or '').strip():
                filename = os.path.basename(uploaded.filename.strip())
                extracted, file_size, file_type, file_error = extract_file_text(uploaded)
                if file_error and not text.strip():
                    return jsonify({'success': False, 'message': file_error}), 400
                if extracted:
                    text = f'{text}\n{extracted}' if text.strip() else extracted

        stripped_text = text.strip()
        if not stripped_text:
            msg = file_error or 'Please provide resume text or upload a readable PDF or TXT file.'
            return jsonify({'success': False, 'message': msg}), 400

        result = analyze_resume_text(
            stripped_text,
            roles,
            candidate_name=g.current_user.full_name,
        )

        resume_row = Resume(
            user_id=g.current_user.id,
            filename=filename,
            file_type=file_type,
            file_size=file_size,
            extracted_text=stripped_text,
        )
        db.session.add(resume_row)
        db.session.flush()

        analysis_row = ResumeAnalysis(
            user_id=g.current_user.id,
            resume_id=resume_row.id,
            candidate_name=result['candidateName'],
            target_roles_json=json.dumps(result['roles']),
            ats_score=result['atsScore'],
            ats_breakdown_json=json.dumps(result['atsBreakdown']),
            present_skills_json=json.dumps(result['presentSkills']),
            missing_skills_json=json.dumps(result['missingSkills']),
            suggested_skills_json=json.dumps(result['suggestedSkills']),
            improvements_json=json.dumps(result['improvements']),
            summary=result['summary'],
        )
        db.session.add(analysis_row)
        db.session.flush()

        for jm in result['jobMatches']:
            db.session.add(
                JobMatchHistory(
                    user_id=g.current_user.id,
                    analysis_id=analysis_row.id,
                    role=jm['role'],
                    match_score=jm['match'],
                    level=jm['level'],
                    reason=jm['reason'],
                )
            )

        db.session.commit()
        return jsonify(analysis_row.to_dict()), 200

    @app.route('/api/analyze', methods=['POST'])
    @app.route('/analyze', methods=['POST'])
    @login_required
    def api_analyze():
        return _run_analysis_for_user()

    @app.route('/api/dashboard', methods=['GET'])
    @login_required
    def api_dashboard():
        user_id = g.current_user.id
        analyses = (
            ResumeAnalysis.query.filter_by(user_id=user_id)
            .order_by(ResumeAnalysis.created_at.desc(), ResumeAnalysis.id.desc())
            .all()
        )
        resumes = (
            Resume.query.filter_by(user_id=user_id)
            .order_by(Resume.created_at.desc(), Resume.id.desc())
            .all()
        )
        matches = (
            JobMatchHistory.query.filter_by(user_id=user_id)
            .order_by(JobMatchHistory.created_at.desc(), JobMatchHistory.id.desc())
            .all()
        )

        scores = [a.ats_score for a in analyses]
        avg_score = round(sum(scores) / len(scores)) if scores else 0
        best_score = max(scores) if scores else 0
        role_counts = Counter(m.role for m in matches)
        top_roles = [role for role, _count in role_counts.most_common(3)]

        return jsonify({
            'success': True,
            'user': g.current_user.to_dict(),
            'stats': {
                'totalResumes': len(resumes),
                'totalAnalyses': len(analyses),
                'averageAtsScore': avg_score,
                'bestAtsScore': best_score,
                'totalJobMatches': len(matches),
                'topRoles': top_roles,
            },
            'recentAnalyses': [a.to_dict() for a in analyses[:10]],
            'recentResumes': [r.to_dict() for r in resumes[:10]],
        })

    @app.route('/api/analyses', methods=['GET'])
    @login_required
    def api_list_analyses():
        analyses = (
            ResumeAnalysis.query.filter_by(user_id=g.current_user.id)
            .order_by(ResumeAnalysis.created_at.desc(), ResumeAnalysis.id.desc())
            .all()
        )
        return jsonify({'success': True, 'analyses': [a.to_dict() for a in analyses]})

    @app.route('/api/analyses/<int:analysis_id>', methods=['GET'])
    @login_required
    def api_get_analysis(analysis_id: int):
        analysis = db.session.get(ResumeAnalysis, analysis_id)
        if analysis is None:
            return jsonify({'success': False, 'message': 'Analysis not found.'}), 404
        if analysis.user_id != g.current_user.id:
            return jsonify({'success': False, 'message': 'Forbidden: you do not own this analysis.'}), 403
        return jsonify({'success': True, 'analysis': analysis.to_dict()})

    @app.route('/api/analyses/<int:analysis_id>', methods=['DELETE'])
    @login_required
    def api_delete_analysis(analysis_id: int):
        analysis = db.session.get(ResumeAnalysis, analysis_id)
        if analysis is None:
            return jsonify({'success': False, 'message': 'Analysis not found.'}), 404
        if analysis.user_id != g.current_user.id:
            return jsonify({'success': False, 'message': 'Forbidden: you do not own this analysis.'}), 403

        resume = analysis.resume
        db.session.delete(analysis)
        db.session.flush()
        if resume is not None and len(resume.analyses) == 0:
            db.session.delete(resume)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Analysis deleted.'})

    @app.route('/api/resumes', methods=['GET'])
    @login_required
    def api_list_resumes():
        resumes = (
            Resume.query.filter_by(user_id=g.current_user.id)
            .order_by(Resume.created_at.desc(), Resume.id.desc())
            .all()
        )
        return jsonify({'success': True, 'resumes': [r.to_dict() for r in resumes]})

    @app.route('/api/resumes/<int:resume_id>', methods=['GET'])
    @login_required
    def api_get_resume(resume_id: int):
        resume = db.session.get(Resume, resume_id)
        if resume is None:
            return jsonify({'success': False, 'message': 'Resume not found.'}), 404
        if resume.user_id != g.current_user.id:
            return jsonify({'success': False, 'message': 'Forbidden: you do not own this resume.'}), 403
        return jsonify({'success': True, 'resume': resume.to_dict(include_text=True)})

    @app.route('/api/job-matches', methods=['GET'])
    @login_required
    def api_list_job_matches():
        matches = (
            JobMatchHistory.query.filter_by(user_id=g.current_user.id)
            .order_by(JobMatchHistory.created_at.desc(), JobMatchHistory.id.desc())
            .all()
        )
        return jsonify({'success': True, 'jobMatches': [m.to_dict() for m in matches]})

    # ---------- Public Assets & React SPA Serving ----------

    @app.route('/favicon.ico')
    def serve_favicon():
        return '', 204

    @app.route('/happy_anime.png')
    @app.route('/sad_anime.png')
    def serve_public_image():
        asset_name = request.path.lstrip('/')
        if asset_name not in {'happy_anime.png', 'sad_anime.png'}:
            abort(404)
        return send_from_directory(BASE_DIR, asset_name)

    @app.route('/assets/<path:filename>')
    def serve_frontend_assets(filename: str):
        assets_dir = os.path.join(DIST_DIR, 'assets')
        if not os.path.isdir(assets_dir):
            abort(404)
        return send_from_directory(assets_dir, filename)

    @app.route('/')
    @app.route('/login')
    @app.route('/signup')
    @app.route('/dashboard')
    @app.route('/history')
    @app.route('/results')
    @app.route('/results/<path:_subpath>')
    def serve_spa(_subpath: str | None = None):
        dist_index = os.path.join(DIST_DIR, 'index.html')
        if os.path.isfile(dist_index):
            resp = make_response(send_from_directory(DIST_DIR, 'index.html'))
        else:
            resp = make_response(send_from_directory(BASE_DIR, 'ai_resume_analyzer_job_matcher.html'))
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    return app


app = create_app()


if __name__ == '__main__':
    debug_enabled = os.environ.get('FLASK_DEBUG') == '1'
    host = os.environ.get('HOST', 'localhost')
    port = int(os.environ.get('PORT', 5000))
    app.run(host=host, debug=debug_enabled, port=port)
