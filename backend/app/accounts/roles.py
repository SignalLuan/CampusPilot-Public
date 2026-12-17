"""Explicit local-operator role management; never exposed through HTTP."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .service import AccountError, username


def set_role(database, name, role):
    path=Path(database)
    if role not in {'member','admin'}:
        raise ValueError('invalid_role')
    name=username(name)
    if not path.is_file() or any(p.is_symlink() or p.is_junction() for p in (path,*path.parents)):
        raise ValueError('existing_regular_database_required')
    # Do not create a new database or alter an unrelated schema on a path typo.
    with closing(sqlite3.connect(path,timeout=10)) as db:
        with db:
            row=db.execute('SELECT username,role FROM users WHERE username=?',(name,)).fetchone()
            if row is None:
                raise ValueError('registered_user_required')
            db.execute('UPDATE users SET role=? WHERE username=?',(role,name))
    return {'username':row[0],'role':role,'changed':row[1]!=role}


def main():
    parser=argparse.ArgumentParser(description='Set one existing CampusPilot account role on this machine')
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--username',required=True)
    parser.add_argument('--role',choices=['member','admin'],required=True)
    args=parser.parse_args()
    try:
        result=set_role(args.database,args.username,args.role)
    except (AccountError,ValueError,OSError,sqlite3.Error):
        parser.error('操作未完成：请确认数据库已存在、账号已注册且路径不是链接。')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    main()
