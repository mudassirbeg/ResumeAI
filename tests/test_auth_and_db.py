from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
import os
import tempfile

import PyPDF2
import pytest
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app import create_app
from models import JobMatchHistory, Resume, ResumeAnalysis, User, UserSession, db


@pytest.fixture()
def temp_env(tmp_path):
    db_file = tmp_path / 'test_resumeai.db'
    csv_file = tmp_path / 'legacy_users.csv'
    with open(csv_file, mode='w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['name', 'email', 'password'])
        writer.writerow(['Demo User', 'demo@resumeai.com', generate_password_hash('demo123')])
        writer.writerow(['Legacy Plain', 'legacy@example.com', 'legacyPass1'])

    yield {
        'SQLALCHEMY_DATABASE_URI': f'sqlite:///{db_file.as_posix()}',
        'LEGACY_USERS_CSV': str(csv_file),
        'TESTING': True,
        'RATELIMIT_ENABLED': False,
        'SECRET_KEY': 'test-secret-key',
    }


def _make_pdf_bytes(text: str = 'Python React SQL AWS Docker') -> bytes:
    """Create a valid minimal PDF (blank page; text supplied via form or PyPDF2)."""
    buf = io.BytesIO()
    writer = PyPDF2.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buf)
    return buf.getvalue()


def test_user_model_normalization_hashing_and_db_unique_constraint(temp_env):
    app = create_app(temp_env)
    with app.app_context():
        assert db.session.execute(db.text('SELECT 1')).scalar() == 1

        u1 = User(full_name='Direct Model User', email='  Direct.User@Example.COM ')
        u1.set_password('StrongPass99')
        assert u1.email == 'direct.user@example.com'
        assert u1.password_hash.startswith(('scrypt:', 'pbkdf2:'))
        assert u1.check_password('StrongPass99') is True
        assert u1.check_password('wrong') is False

        db.session.add(u1)
        db.session.commit()

        fetched = db.session.get(User, u1.id)
        assert fetched is not None
        assert fetched.email == 'direct.user@example.com'
        assert fetched.created_at is not None and fetched.updated_at is not None

        # Direct ORM duplicate with different case & whitespace must fail at DB constraint level
        u_dup = User(full_name='Dup User', email='DIRECT.user@example.com  ')
        u_dup.set_password('AnotherPass1')
        db.session.add(u_dup)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_legacy_csv_migration_preserves_users_without_plaintext(temp_env):
    app = create_app(temp_env)
    with app.app_context():
        users = User.query.order_by(User.email).all()
        assert len(users) == 2
        for u in users:
            assert u.password_hash.startswith(('scrypt:', 'pbkdf2:'))
            assert u.password_hash != 'legacyPass1'

    client = app.test_client()
    r1 = client.post('/api/auth/login', json={'email': 'demo@resumeai.com', 'password': 'demo123'})
    assert r1.status_code == 200
    r2 = client.post('/api/auth/login', json={'email': 'LEGACY@example.com', 'password': 'legacyPass1'})
    assert r2.status_code == 200


def test_signup_validation_and_duplicate_case_insensitive(temp_env):
    app = create_app(temp_env)
    client = app.test_client()

    # Password mismatch
    bad_mismatch = client.post('/api/auth/signup', json={
        'fullName': 'Mudassir Beg',
        'email': 'Mudassir@gmail.com',
        'password': 'password123',
        'confirmPassword': 'different123',
    })
    assert bad_mismatch.status_code == 400

    # Valid registration
    ok = client.post('/api/auth/signup', json={
        'fullName': 'Mudassir Beg',
        'email': '  Mudassir@gmail.com ',
        'password': 'password123',
        'confirmPassword': 'password123',
    })
    assert ok.status_code == 201
    assert ok.get_json()['user']['email'] == 'mudassir@gmail.com'

    # Exact duplicate
    dup1 = client.post('/api/auth/signup', json={
        'fullName': 'Another Name',
        'email': 'mudassir@gmail.com',
        'password': 'password123',
        'confirmPassword': 'password123',
    })
    assert dup1.status_code == 409

    # Different capitalization duplicate
    dup2 = client.post('/api/auth/signup', json={
        'fullName': 'Another Name',
        'email': 'MUDASSIR@GMAIL.COM',
        'password': 'password123',
        'confirmPassword': 'password123',
    })
    assert dup2.status_code == 409

    with app.app_context():
        assert User.query.filter_by(email='mudassir@gmail.com').count() == 1
        user = User.query.filter_by(email='mudassir@gmail.com').first()
        assert user.password_hash != 'password123'


def test_concurrent_registration_prevents_duplicates(temp_env):
    app = create_app(temp_env)
    emails = [
        'Mudassir.Race@gmail.com',
        'mudassir.race@gmail.com',
        '  MUDASSIR.RACE@GMAIL.COM ',
        'mudassir.race@Gmail.com',
        'Mudassir.race@gmail.COM',
        'mudassir.race@GMAIL.com',
    ]

    def attempt_signup(addr: str) -> int:
        c = app.test_client()
        resp = c.post('/api/auth/signup', json={
            'fullName': 'Concurrent User',
            'email': addr,
            'password': 'password123',
            'confirmPassword': 'password123',
        })
        return resp.status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(attempt_signup, emails))

    assert statuses.count(201) == 1
    assert statuses.count(409) == len(emails) - 1
    with app.app_context():
        assert User.query.filter_by(email='mudassir.race@gmail.com').count() == 1


def test_login_refresh_logout_and_session_invalidation(temp_env):
    app = create_app(temp_env)
    client = app.test_client()

    # Wrong password
    bad = client.post('/api/auth/login', json={'email': 'demo@resumeai.com', 'password': 'wrong'})
    assert bad.status_code == 401

    # Valid login
    ok = client.post('/api/auth/login', json={'email': '  DEMO@resumeai.com ', 'password': 'demo123'})
    assert ok.status_code == 200
    cookie = ok.headers.get('Set-Cookie', '')
    assert 'HttpOnly' in cookie and 'resumeai_session=' in cookie
    raw_session_value = cookie.split('resumeai_session=', 1)[1].split(';', 1)[0]

    # Simulates refresh -> /api/auth/me and /api/auth/session stay authenticated
    me = client.get('/api/auth/me')
    assert me.status_code == 200
    assert me.get_json()['user']['email'] == 'demo@resumeai.com'
    sess = client.get('/api/auth/session')
    assert sess.status_code == 200 and sess.get_json()['authenticated'] is True

    # Logout invalidates session in DB
    out = client.post('/api/auth/logout')
    assert out.status_code == 200
    assert client.get('/api/auth/me').status_code == 401
    sess_after = client.get('/api/auth/session')
    assert sess_after.status_code == 200 and sess_after.get_json()['authenticated'] is False

    # Replaying old session cookie manually must fail
    client.set_cookie('resumeai_session', raw_session_value)
    assert client.get('/api/auth/me').status_code == 401


def test_unauthorized_access_blocked(temp_env):
    app = create_app(temp_env)
    client = app.test_client()

    assert client.get('/api/auth/me').status_code == 401
    assert client.get('/api/dashboard').status_code == 401
    assert client.get('/api/analyses').status_code == 401
    assert client.get('/api/analyses/1').status_code == 401
    assert client.get('/api/resumes').status_code == 401
    assert client.get('/api/job-matches').status_code == 401
    assert client.post('/api/analyze', data={'text': 'Python', 'roles': '["Software Engineer"]'}).status_code == 401
    assert client.post('/analyze', data={'text': 'Python', 'roles': '["Software Engineer"]'}).status_code == 401

    # Sensitive project files remain inaccessible
    for blocked in ['/users.csv', '/.env', '/app.py', '/models.py', '/test_resumeai.db']:
        assert client.get(blocked).status_code == 404


def test_resume_upload_history_and_cross_user_protection(temp_env):
    app = create_app(temp_env)
    client_a = app.test_client()
    client_b = app.test_client()

    # Register user A & user B
    assert client_a.post('/api/auth/signup', json={
        'fullName': 'Alice Engineer',
        'email': 'alice@example.com',
        'password': 'alicepass1',
        'confirmPassword': 'alicepass1',
    }).status_code == 201
    assert client_b.post('/api/auth/signup', json={
        'fullName': 'Bob Doctor',
        'email': 'bob@example.com',
        'password': 'bobpass1',
        'confirmPassword': 'bobpass1',
    }).status_code == 201

    # User A uploads a .txt resume
    res_a = client_a.post('/api/analyze', data={
        'roles': json.dumps(['Software Engineer']),
        'file': (io.BytesIO(b'Senior Software Engineer with Python, JavaScript, React, SQL, AWS, Docker, Git.'), 'alice_cv.txt'),
    }, content_type='multipart/form-data')
    assert res_a.status_code == 200
    data_a = res_a.get_json()
    analysis_a_id = data_a['analysisId']
    resume_a_id = data_a['resumeId']
    assert data_a['atsScore'] >= 50
    assert 'JavaScript' in data_a['presentSkills']

    # User A can retrieve dashboard, analyses, resumes, and job matches
    assert len(client_a.get('/api/analyses').get_json()['analyses']) == 1
    assert client_a.get(f'/api/analyses/{analysis_a_id}').status_code == 200
    assert client_a.get(f'/api/resumes/{resume_a_id}').status_code == 200
    assert client_a.get('/api/dashboard').get_json()['stats']['totalAnalyses'] == 1
    assert len(client_a.get('/api/job-matches').get_json()['jobMatches']) == 1

    # User B has empty history/dashboard and CANNOT access User A's records
    assert client_b.get('/api/analyses').get_json()['analyses'] == []
    assert client_b.get('/api/dashboard').get_json()['stats']['totalAnalyses'] == 0
    assert client_b.get(f'/api/analyses/{analysis_a_id}').status_code == 403
    assert client_b.delete(f'/api/analyses/{analysis_a_id}').status_code == 403
    assert client_b.get(f'/api/resumes/{resume_a_id}').status_code == 403

    # User A deletes own analysis
    assert client_a.delete(f'/api/analyses/{analysis_a_id}').status_code == 200
    assert client_a.get(f'/api/analyses/{analysis_a_id}').status_code == 404


def test_database_persistence_across_backend_restart(temp_env):
    # Boot 1: register user and save analysis
    app1 = create_app(temp_env)
    client1 = app1.test_client()
    assert client1.post('/api/auth/signup', json={
        'fullName': 'Persistent User',
        'email': 'persist@example.com',
        'password': 'persistpass',
        'confirmPassword': 'persistpass',
    }).status_code == 201
    r_an = client1.post('/api/analyze', data={
        'text': 'Board certified Doctor with Medical License, Diagnosis, Treatment, Clinical experience.',
        'roles': json.dumps(['Doctor']),
    })
    assert r_an.status_code == 200
    saved_id = r_an.get_json()['analysisId']

    with app1.app_context():
        db.session.remove()
        db.engine.dispose()

    # Boot 2: brand new Flask app instance connected to same SQLite DB
    app2 = create_app(temp_env)
    client2 = app2.test_client()
    login_resp = client2.post('/api/auth/login', json={
        'email': 'persist@example.com',
        'password': 'persistpass',
    })
    assert login_resp.status_code == 200
    history = client2.get('/api/analyses').get_json()['analyses']
    assert len(history) == 1
    assert history[0]['id'] == saved_id
    assert history[0]['jobMatches'][0]['role'] == 'Doctor'


def test_auth_rate_limiting(temp_env):
    cfg = dict(temp_env)
    cfg['RATELIMIT_ENABLED'] = True
    cfg['AUTH_RATE_LIMIT'] = '3 per minute'
    app = create_app(cfg)
    client = app.test_client()

    for _ in range(3):
        resp = client.post('/api/auth/login', json={'email': 'demo@resumeai.com', 'password': 'wrong'})
        assert resp.status_code == 401
    limited = client.post('/api/auth/login', json={'email': 'demo@resumeai.com', 'password': 'wrong'})
    assert limited.status_code == 429


def test_register_endpoint_snake_case_validation_and_unknown_login(temp_env):
    app = create_app(temp_env)
    client = app.test_client()

    # Invalid payloads -> 400
    assert client.post('/api/auth/register', data='not-json', content_type='text/plain').status_code == 400
    assert client.post('/api/auth/register', json={'full_name': 'A', 'email': 'a@b.com', 'password': 'secret1', 'confirm_password': 'secret1'}).status_code == 400
    assert client.post('/api/auth/register', json={'full_name': 'Valid Name', 'email': 'bad-email', 'password': 'secret1', 'confirm_password': 'secret1'}).status_code == 400
    assert client.post('/api/auth/register', json={'full_name': 'Valid Name', 'email': 'valid@b.com', 'password': '123', 'confirm_password': '123'}).status_code == 400
    assert client.post('/api/auth/register', json={'full_name': 'Valid Name', 'email': 'valid@b.com', 'password': 'secret1', 'confirm_password': 'wrong'}).status_code == 400
    assert client.post('/api/auth/register', json={'full_name': 123, 'email': 'valid@b.com', 'password': 'secret1', 'confirm_password': 'secret1'}).status_code == 400

    # Successful registration using snake_case fields + spoofed id/user_id ignored
    reg = client.post('/api/auth/register', json={
        'id': 9999,
        'user_id': 9999,
        'full_name': '  Phase Two User ',
        'email': '  Phase2.User@Example.COM ',
        'password': 'phase2password',
        'confirm_password': 'phase2password',
    })
    assert reg.status_code == 201
    body = reg.get_json()
    assert body['success'] is True
    assert body['user']['email'] == 'phase2.user@example.com'
    assert body['user']['full_name'] == 'Phase Two User'
    assert body['user']['id'] != 9999
    assert 'password_hash' not in body['user']
    assert 'password' not in body['user']

    # Duplicate via /api/auth/register -> 409
    dup = client.post('/api/auth/register', json={
        'full_name': 'Other',
        'email': 'phase2.user@example.com',
        'password': 'phase2password',
        'confirm_password': 'phase2password',
    })
    assert dup.status_code == 409

    # Current authenticated user via /api/auth/me returns no password_hash
    me = client.get('/api/auth/me')
    assert me.status_code == 200
    assert 'password_hash' not in me.get_json()['user']
    assert me.get_json()['user']['email'] == 'phase2.user@example.com'

    # Unknown email login -> 401
    unknown = client.post('/api/auth/login', json={'email': 'nobody@example.com', 'password': 'phase2password'})
    assert unknown.status_code == 401


def test_concurrent_register_endpoint_prevents_duplicates(temp_env):
    app = create_app(temp_env)
    emails = [
        'Race.Api@example.com',
        'race.api@example.com',
        '  RACE.API@EXAMPLE.COM ',
        'race.api@Example.com',
        'Race.API@example.COM',
        'race.api@EXAMPLE.com',
    ]

    def call_register(addr: str) -> int:
        c = app.test_client()
        return c.post('/api/auth/register', json={
            'full_name': 'Race Tester',
            'email': addr,
            'password': 'password123',
            'confirm_password': 'password123',
        }).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(call_register, emails))

    assert results.count(201) == 1
    assert results.count(409) == len(emails) - 1
    with app.app_context():
        assert User.query.filter_by(email='race.api@example.com').count() == 1


def test_csrf_protection_and_spoofed_user_id_ignored(temp_env):
    cfg = dict(temp_env)
    cfg['CSRF_STRICT'] = True
    app = create_app(cfg)
    client = app.test_client()

    # Registration/login work before session exists; verify spoofed Origin blocked
    bad_origin = client.post(
        '/api/auth/login',
        json={'email': 'demo@resumeai.com', 'password': 'demo123'},
        headers={'Origin': 'https://evil.example.com'},
    )
    assert bad_origin.status_code == 403

    # Valid login sets CSRF cookie
    ok_login = client.post('/api/auth/login', json={'email': 'demo@resumeai.com', 'password': 'demo123'})
    assert ok_login.status_code == 200
    csrf_resp = client.get('/api/auth/csrf-token')
    assert csrf_resp.status_code == 200
    csrf_token = csrf_resp.get_json()['csrfToken']

    # Strict mode rejects missing or invalid X-CSRF-Token
    assert client.post('/api/analyze', data={'text': 'Python SQL', 'roles': '["Software Engineer"]'}).status_code == 403
    assert client.post(
        '/api/analyze',
        data={'text': 'Python SQL', 'roles': '["Software Engineer"]'},
        headers={'X-CSRF-Token': 'wrong-token'},
    ).status_code == 403
    assert client.post(
        '/api/auth/logout',
        headers={'Sec-Fetch-Site': 'cross-site', 'X-CSRF-Token': csrf_token},
    ).status_code == 403

    # Valid X-CSRF-Token succeeds; spoofed user_id in form & query string is ignored
    ok_analyze = client.post(
        '/api/analyze?user_id=999',
        data={'user_id': '999', 'text': 'Python React SQL AWS', 'roles': '["Software Engineer"]'},
        headers={'X-CSRF-Token': csrf_token},
    )
    assert ok_analyze.status_code == 200
    demo_id = ok_login.get_json()['user']['id']
    assert ok_analyze.get_json()['userId'] == demo_id

    # Valid CSRF logout succeeds and invalidates session
    assert client.post('/api/auth/logout', headers={'X-CSRF-Token': csrf_token}).status_code == 200
    assert client.get('/api/auth/me').status_code == 401


def _build_pdf_with_text(text: str) -> bytes:
    """Build a minimal valid single-page PDF 1.4 containing extractable text."""
    escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    stream = f'BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET'.encode('latin-1')
    objects = [
        b'1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
        b'2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n',
        b'3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n',
        f'4 0 obj << /Length {len(stream)} >> stream\n'.encode('latin-1') + stream + b'\nendstream endobj\n',
        b'5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode('latin-1'))
    for off in offsets[1:]:
        out.extend(f'{off:010d} 00000 n \n'.encode('latin-1'))
    out.extend(f'trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n'.encode('latin-1'))
    return bytes(out)


def test_authenticated_pdf_upload_and_cross_origin_cookie_headers(temp_env):
    app = create_app(temp_env)
    unauth = app.test_client()
    pdf_bytes = _build_pdf_with_text('Python JavaScript React SQL AWS Docker Git HTML CSS Node.js Agile')

    # Unauthenticated PDF upload must return 401
    r_unauth = unauth.post(
        '/api/analyze',
        data={'roles': json.dumps(['Software Engineer']), 'file': (io.BytesIO(pdf_bytes), 'cv.pdf')},
        content_type='multipart/form-data',
    )
    assert r_unauth.status_code == 401

    # Authenticated user uploads PDF with Origin: http://localhost:5173 and X-CSRF-Token
    client = app.test_client()
    assert client.post('/api/auth/login', json={'email': 'demo@resumeai.com', 'password': 'demo123'}).status_code == 200
    csrf_token = client.get('/api/auth/csrf-token').get_json()['csrfToken']
    r_pdf = client.post(
        '/api/analyze',
        data={'roles': json.dumps(['Software Engineer']), 'file': (io.BytesIO(pdf_bytes), 'cv.pdf')},
        headers={'Origin': 'http://localhost:5173', 'X-CSRF-Token': csrf_token},
        content_type='multipart/form-data',
    )
    assert r_pdf.status_code == 200
    assert r_pdf.headers.get('Access-Control-Allow-Origin') == 'http://localhost:5173'
    assert r_pdf.headers.get('Access-Control-Allow-Credentials') == 'true'
    payload = r_pdf.get_json()
    assert payload['resumeFilename'] == 'cv.pdf'
    assert payload['atsScore'] >= 75
    assert 'JavaScript' in payload['presentSkills']
