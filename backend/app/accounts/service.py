import hashlib
import re
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from contextlib import contextmanager

from .passwords import hash_password, verify_password
from .profile import avatar_png, display_name, InvalidProfile

SESSION_SECONDS = 7*24*3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class AccountError(ValueError):
    def __init__(self, code, status=422):
        self.code, self.status = code, status
        super().__init__(code)


def username(value):
    if not isinstance(value, str):
        raise AccountError('invalid_registration')
    value=value.strip()
    if not value or len(value)>128 or re.search(r'[\x00-\x1f\x7f]',value):
        raise AccountError('invalid_registration')
    return value.lower()


def password(value):
    if not isinstance(value, str) or not 6 <= len(value) <= 128:
        raise AccountError('invalid_registration')
    return value


class AccountService:
    def __init__(self, path, *, clock=time.time):
        self.path, self.clock = Path(path), clock

    @contextmanager
    def connect(self):
        for p in (self.path, *self.path.parents):
            if p.is_symlink() or p.is_junction():
                raise ValueError('path_not_allowed')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db=sqlite3.connect(self.path, timeout=10)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA secure_delete=ON')
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member');
            CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at REAL NOT NULL, created_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS invites(token_hash TEXT PRIMARY KEY, remaining INTEGER NOT NULL, expires_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS attempts(bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, until REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS favorites(user_id TEXT NOT NULL REFERENCES users(id), article_key TEXT NOT NULL, position INTEGER NOT NULL, PRIMARY KEY(user_id,article_key));
            CREATE TABLE IF NOT EXISTS retention_removed_articles(notice_id TEXT PRIMARY KEY,url TEXT,removed_at TEXT);
            CREATE TABLE IF NOT EXISTS account_profiles(user_id TEXT PRIMARY KEY REFERENCES users(id), nickname TEXT NOT NULL, avatar BLOB, avatar_version TEXT);
        ''')
        try:
            with db:
                yield db
        finally:
            db.close()

    def consume_attempt(self, bucket, *, limit, window=60):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            now=self.clock()
            row=db.execute('SELECT count,until FROM attempts WHERE bucket=?',(bucket,)).fetchone()
            if row and row['until']>now and row['count']>=limit:
                return False
            count=row['count']+1 if row and row['until']>now else 1
            until=row['until'] if row and row['until']>now else now+window
            db.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)',(bucket,count,until))
        return True

    def issue_invite(self, *, uses=1, lifetime=86400):
        if not isinstance(uses,int) or not 1<=uses<=100 or not 0<lifetime<=30*86400:
            raise ValueError('invalid_invite')
        token=secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute('DELETE FROM invites WHERE expires_at<=? OR remaining=0',(self.clock(),))
            if db.execute('SELECT count(*) FROM invites').fetchone()[0]>=1000:
                raise ValueError('invite_capacity')
            db.execute('INSERT INTO invites VALUES(?,?,?)',(digest(token),uses,self.clock()+lifetime))
        return token

    def register(self, name, secret, invite=None):
        name,secret=username(name),password(secret)
        if invite is not None:
            if not isinstance(invite,str) or len(invite)>128:
                raise AccountError('invalid_registration')
            with self.connect() as db:
                row=db.execute('SELECT remaining,expires_at FROM invites WHERE token_hash=?',(digest(invite),)).fetchone()
                if not row or row['remaining']<1 or row['expires_at']<=self.clock():
                    raise AccountError('invalid_registration')
        hashed=hash_password(secret)
        user={'id':uuid.uuid4().hex,'username':name}
        try:
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('SELECT count(*) FROM users').fetchone()[0]>=100:
                    raise AccountError('registration_capacity',429)
                if invite is not None:
                    used=db.execute('UPDATE invites SET remaining=remaining-1 WHERE token_hash=? AND remaining>0 AND expires_at>?',(digest(invite),self.clock()))
                    if used.rowcount!=1:raise AccountError('invalid_registration')
                db.execute('INSERT INTO users(id,username,password_hash) VALUES(?,?,?)',(user['id'],name,hashed))
        except sqlite3.IntegrityError:
            raise AccountError('invalid_registration') from None
        return user

    def login(self,name,secret):
        try:
            name=username(name)
            if not isinstance(secret,str) or not 1<=len(secret)<=128:raise ValueError()
        except ValueError:
            raise AccountError('invalid_credentials',401) from None
        with self.connect() as db:
            row=db.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
        if not verify_password(secret,row['password_hash'] if row else None):
            raise AccountError('invalid_credentials',401)
        return {'id':row['id'],'username':row['username']}

    def create_session(self,user_id):
        token=secrets.token_urlsafe(32);now=self.clock()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM sessions WHERE expires_at<=?',(now,))
            db.execute('DELETE FROM sessions WHERE user_id=? AND token_hash NOT IN (SELECT token_hash FROM sessions WHERE user_id=? ORDER BY created_at DESC LIMIT 2)',(user_id,user_id))
            db.execute('INSERT INTO sessions VALUES(?,?,?,?)',(digest(token),user_id,now+SESSION_SECONDS,now))
        return token

    def resolve(self,token):
        if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token) or not self.path.exists():return None
        with self.connect() as db:
            row=db.execute('SELECT users.id,users.username,users.role,COALESCE(account_profiles.nickname,users.username) AS nickname,account_profiles.avatar_version FROM users JOIN sessions ON users.id=sessions.user_id LEFT JOIN account_profiles ON account_profiles.user_id=users.id WHERE token_hash=? AND expires_at>?',(digest(token),self.clock())).fetchone()
        return dict(row) if row else None

    def update_profile(self, user_id, value):
        try:
            nickname = display_name(value['nickname'])
            avatar = avatar_png(value['avatar']) if 'avatar' in value else None
        except (InvalidProfile, KeyError):
            raise AccountError('invalid_profile') from None
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if 'avatar' not in value:
                row = db.execute('SELECT avatar FROM account_profiles WHERE user_id=?', (user_id,)).fetchone()
                avatar = row['avatar'] if row else None
            version = hashlib.sha256(avatar).hexdigest() if avatar is not None else None
            db.execute('INSERT INTO account_profiles(user_id,nickname,avatar,avatar_version) VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET nickname=excluded.nickname,avatar=excluded.avatar,avatar_version=excluded.avatar_version', (user_id,nickname,avatar,version))

    def profile_avatar(self, user_id):
        with self.connect() as db:
            row = db.execute('SELECT avatar FROM account_profiles WHERE user_id=?', (user_id,)).fetchone()
        return row['avatar'] if row else None

    def logout(self,token):
        if token and self.path.exists():
            with self.connect() as db:db.execute('DELETE FROM sessions WHERE token_hash=?',(digest(token),))

    def owner_ids(self):
        if not self.path.exists():return []
        with self.connect() as db:return [r[0] for r in db.execute('SELECT id FROM users')]

    def favorites(self,user_id,keys=None):
        if keys is not None and (not isinstance(keys,list) or not 1<=len(keys)<=20 or any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',k) for k in keys)):
            raise AccountError('invalid_favorites')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            ids=[r[0] for r in db.execute('SELECT article_key FROM favorites WHERE user_id=? ORDER BY position',(user_id,))]
            if keys is not None:
                group=list(dict.fromkeys(keys))
                if any(k in ids for k in group):
                    ids=[k for k in ids if k not in group]
                else:
                    # The cleanup transaction records removals in this same DB.
                    # Serialize here so a stale page cannot save a deleted notice.
                    removed={r[0] for r in db.execute('SELECT notice_id FROM retention_removed_articles')}
                    group=[k for k in group if (k[7:] if k.startswith('notice-') else k) not in removed]
                    if not group:raise AccountError('article_removed',404)
                    ids+=group
                if len(ids)>500:raise AccountError('favorites_capacity',409)
                db.execute('DELETE FROM favorites WHERE user_id=?',(user_id,))
                db.executemany('INSERT INTO favorites VALUES(?,?,?)',[(user_id,k,i) for i,k in enumerate(ids)])
        return {'ids':ids}
