import base64
from io import BytesIO

import pytest
from fastapi import FastAPI
from PIL import Image, PngImagePlugin

from app.accounts.routes import account_router
from app.accounts.service import AccountService
from conftest import ASGIClient

ORIGIN = 'http://127.0.0.1:3000'


def image_url(size=(400, 200)):
    out = BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text('private-note', 'must be removed')
    Image.new('RGB', size, '#8477e8').save(out, format='PNG', pnginfo=metadata)
    return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode()


def setup(tmp_path):
    service = AccountService(tmp_path/'accounts.sqlite3')
    app = FastAPI()
    app.include_router(account_router(service, ORIGIN))
    api = ASGIClient(app)
    users = []
    for name in ['student-a', 'student-b']:
        response = api.post('/api/v1/auth/register', json={'username': name, 'password': 'abc123'}, headers={'origin': ORIGIN})
        assert response.status_code == 201
        users.append((response.json()['user'], {'origin': ORIGIN, 'cookie': response.headers['set-cookie'].split(';')[0]}))
    return service, api, users


def test_profile_persists_without_changing_login_or_other_account(tmp_path):
    service, api, [(a, ha), (b, hb)] = setup(tmp_path)
    response = api.post('/api/v1/auth/profile', json={'nickname': '  小舟🌟  ', 'avatar': image_url()}, headers=ha)
    assert response.status_code == 200, response.text
    user = response.json()['user']
    assert user['nickname'] == '小舟🌟'
    assert user['username'] == 'student-a' and user['role'] == 'member'
    assert len(user['avatar_version']) == 64
    assert 'avatar' not in user
    avatar = api.get('/api/v1/auth/avatar', headers=ha)
    assert avatar.status_code == 200
    assert avatar.headers['content-type'] == 'image/png'
    assert avatar.headers['cache-control'] == 'no-store'
    with Image.open(BytesIO(avatar.content)) as img:
        assert img.size == (256, 256)
        assert 'private-note' not in img.info
    assert api.get('/api/v1/auth/avatar', headers=hb).status_code == 404
    assert api.get('/api/v1/auth/session', headers=hb).json()['user']['nickname'] == 'student-b'
    reopened = AccountService(service.path)
    assert reopened.resolve(ha['cookie'].split('=', 1)[1])['nickname'] == '小舟🌟'
    assert reopened.login('student-a', 'abc123')['id'] == a['id']
    assert api.post('/api/v1/auth/profile', json={'nickname': '新昵称'}, headers=ha).json()['user']['avatar_version'] == user['avatar_version']
    cleared = api.post('/api/v1/auth/profile', json={'nickname': '新昵称', 'avatar': None}, headers=ha)
    assert cleared.status_code == 200
    assert cleared.json()['user']['avatar_version'] is None
    assert api.get('/api/v1/auth/avatar', headers=ha).status_code == 404


@pytest.mark.parametrize('payload', [
    {'nickname': ''}, {'nickname': 'a'*25}, {'nickname': 'bad\nname'},
    {'nickname': 'a', 'owner_id': 'other'}, {'nickname': 'a', 'role': 'admin'},
    {'nickname': 'a', 'avatar': 'https://example.test/picture.png'},
    {'nickname': 'a', 'avatar': 'data:image/svg+xml;base64,PHN2Zy8+'},
    {'nickname': 'a', 'avatar': 'data:image/png;base64,YmFk'},
    {'nickname': 'a', 'avatar': False},
])
def test_invalid_profile_is_atomic(tmp_path, payload):
    _, api, [(_, ha), _] = setup(tmp_path)
    response = api.post('/api/v1/auth/profile', json=payload, headers=ha)
    assert response.status_code == 422, response.text
    assert api.get('/api/v1/auth/session', headers=ha).json()['user']['nickname'] == 'student-a'


def test_profile_rejects_anonymous_foreign_origin_and_oversize(tmp_path):
    _, api, [(_, ha), _] = setup(tmp_path)
    for endpoint, method in [('profile', 'POST'), ('avatar', 'GET')]:
        kwargs = {'json': {'nickname': 'test'}} if method == 'POST' else {}
        assert api.request(method, '/api/v1/auth/'+endpoint, headers={'origin': ORIGIN}, **kwargs).status_code == 401
        assert api.request(method, '/api/v1/auth/'+endpoint, headers={**ha, 'origin': 'https://evil.test'}, **kwargs).status_code == 403
    assert api.post('/api/v1/auth/profile', json={'nickname': 'test', 'avatar': 'x'*530000}, headers=ha).status_code == 413


def test_existing_user_without_profile_stays_compatible(tmp_path):
    service, api, [(a, ha), _] = setup(tmp_path)
    user = api.get('/api/v1/auth/session', headers=ha).json()['user']
    assert user['nickname'] == a['username'] and user['avatar_version'] is None
    assert service.favorites(a['id'], ['notice-test'])['ids'] == ['notice-test']
