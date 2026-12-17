import pytest
from fastapi import FastAPI

from app.accounts.routes import account_router
from app.accounts.service import AccountError, AccountService
from conftest import ASGIClient

ORIGIN = 'http://127.0.0.1:3000'
HEADERS = {'origin': ORIGIN}


def setup_accounts(tmp_path):
    service = AccountService(tmp_path/'accounts.sqlite3')
    app = FastAPI()
    app.include_router(account_router(service, ORIGIN))
    return service, ASGIClient(app)


def test_registration_without_invite_persists_and_keeps_member_role(tmp_path):
    service, api = setup_accounts(tmp_path)
    response = api.post('/api/v1/auth/register', json={'username': '新用户', 'password': 'abc123'}, headers=HEADERS)
    assert response.status_code == 201, response.text
    assert response.json()['user']['role'] == 'member'
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'SameSite=strict' in response.headers['set-cookie']
    reopened = AccountService(service.path)
    assert reopened.login('新用户', 'abc123')['id'] == response.json()['user']['id']
    with reopened.connect() as db:
        assert db.execute('SELECT count(*) FROM invites').fetchone()[0] == 0
        assert db.execute('SELECT password_hash FROM users').fetchone()[0] != 'abc123'


def test_service_no_invite_and_duplicate_registration_preserve_original_login(tmp_path):
    service, _ = setup_accounts(tmp_path)
    first = service.register('student', 'abc123')
    with pytest.raises(AccountError):
        service.register('STUDENT', 'different-password')
    assert service.login('student', 'abc123')['id'] == first['id']
    assert len(service.owner_ids()) == 1


@pytest.mark.parametrize('data', [
    {'username': 'student', 'password': '12345'},
    {'username': ' ', 'password': 'abc123'},
    {'username': 'student', 'password': 'abc123', 'role': 'admin'},
    {'username': ['student'], 'password': 'abc123'},
])
def test_no_invite_still_validates_credentials_and_disallows_extra_privileges(tmp_path, data):
    service, api = setup_accounts(tmp_path)
    assert api.post('/api/v1/auth/register', json=data, headers=HEADERS).status_code == 422
    assert not service.owner_ids()


def test_no_invite_registration_keeps_origin_and_persistent_rate_limit(tmp_path):
    service, api = setup_accounts(tmp_path)
    service.clock = lambda: 1000
    data = {'username': 'student', 'password': 'abc123'}
    assert api.post('/api/v1/auth/register', json=data, headers={'origin': 'https://evil.invalid'}).status_code == 403
    for _ in range(10):
        assert api.post('/api/v1/auth/register', json={**data, 'password': 'short'}, headers=HEADERS).status_code == 422
    assert api.post('/api/v1/auth/register', json=data, headers=HEADERS).status_code == 429
    assert not AccountService(service.path, clock=lambda: 1000).consume_attempt('register', limit=10)
    assert not service.owner_ids()
