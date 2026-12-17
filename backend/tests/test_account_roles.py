import pytest
from app.accounts.service import AccountService
from app.accounts.roles import set_role


def test_operator_changes_only_named_existing_account_and_existing_session_reads_new_role(tmp_path):
    path=tmp_path/'accounts.sqlite3';service=AccountService(path)
    a=service.register('student-a','abc123',service.issue_invite())
    b=service.register('student-b','abc123',service.issue_invite())
    token=service.create_session(a['id']);other=service.create_session(b['id'])
    assert service.resolve(token)['role']=='member'
    assert set_role(path,' STUDENT-A ','admin')=={'username':'student-a','role':'admin','changed':True}
    assert service.resolve(token)['role']=='admin'
    assert service.resolve(other)['role']=='member'
    assert set_role(path,'student-a','admin')['changed'] is False
    assert set_role(path,'student-a','member')['changed'] is True


def test_operator_does_not_create_database_or_create_unknown_user(tmp_path):
    missing=tmp_path/'missing.sqlite3'
    with pytest.raises(ValueError):set_role(missing,'someone','admin')
    assert not missing.exists()
    path=tmp_path/'accounts.sqlite3';service=AccountService(path)
    service.register('member','abc123',service.issue_invite())
    with pytest.raises(ValueError):set_role(path,'missing','admin')
    with pytest.raises(ValueError):set_role(path,'member','owner')
    with service.connect() as db:assert db.execute('SELECT role FROM users').fetchall()[0][0]=='member'
