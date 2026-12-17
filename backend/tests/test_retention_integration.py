"""Owning API integration; synthetic fixtures, no network/model calls."""
import sqlite3

import pytest

from app.accounts.service import AccountService, AccountError
from app.main import create_app
from app.importing import service as importing
from conftest import SCHEMA_PATH


def test_stale_favorite_is_refused_but_existing_favorite_can_be_removed(tmp_path):
    accounts = AccountService(tmp_path/'accounts.sqlite3')
    user = accounts.register('synthetic', 'abcdef', accounts.issue_invite())
    ident = 'a'*32
    accounts.favorites(user['id'], ['notice-'+ident])
    with accounts.connect() as db:
        db.execute('INSERT INTO retention_removed_articles VALUES(?,?,?)',(ident,'https://example.org/old','2026-11-28'))
    assert accounts.favorites(user['id'], ['notice-'+ident]) == {'ids':[]}
    with pytest.raises(AccountError) as error:
        accounts.favorites(user['id'], ['notice-'+ident])
    assert error.value.status == 404
    assert accounts.favorites(user['id']) == {'ids':[]}


def test_reference_alias_can_still_be_saved_after_collected_copy_removed(tmp_path):
    accounts = AccountService(tmp_path/'accounts.sqlite3')
    user = accounts.register('synthetic', 'abcdef', accounts.issue_invite())
    ident = 'b'*32
    with accounts.connect() as db:
        db.execute('INSERT INTO retention_removed_articles VALUES(?,?,?)',(ident,'https://example.org/old','2026-11-28'))
    assert accounts.favorites(user['id'], ['notice-'+ident,'reference-1']) == {'ids':['reference-1']}


def test_account_api_owns_retention_and_public_aliases(public_data,tmp_path):
    public_data.add()
    app = create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',
                     auth_origin='http://127.0.0.1:3104')
    subject = app.state.retention_service
    assert subject.coordinator is app.state.report_coordinator
    assert subject.favorites_db == tmp_path/'accounts.sqlite3'
    assert subject.aliases_provider()
    # A public preview without reliable server favorites cannot silently delete.
    plain = create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,
                       schema_path=SCHEMA_PATH,import_root=tmp_path/'plain')
    assert plain.state.retention_service is None


def test_reports_can_exceed_old_200_limit_and_reload(tmp_path):
    subject = importing.ImportService(tmp_path/'reports')
    ids = [subject.create('https://example.sysu.edu.cn/'+str(i),queued=True).id for i in range(201)]
    reloaded = importing.ImportService(subject.root,recover_running=False)
    assert set(ids) <= set(reloaded.reports)
    assert not reloaded._startup_capacity
    assert importing.MAX_REPORTS > 200
