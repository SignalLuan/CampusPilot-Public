"""Durable day-start boundaries and successful-check cursors for public collection."""
from datetime import datetime,date
from zoneinfo import ZoneInfo

TZ=ZoneInfo('Asia/Shanghai')
def day_start(now):return now.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0)
def publication_in_window(metadata,lower,now):
    raw=metadata.get('published_date')
    if not isinstance(raw,str):return None
    try:
        published=date.fromisoformat(raw)
        if published.isoformat()!=raw:return None
    except ValueError:return None
    if published>now.astimezone(TZ).date():return None
    return published>=lower.astimezone(TZ).date()

class CollectionWindow:
    def __init__(self,store):
        self.store=store
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS collection_windows(source_id TEXT PRIMARY KEY,start_at TEXT NOT NULL,successful_through TEXT)')
            if 'covered_start' not in {row[1] for row in db.execute('PRAGMA table_info(collection_windows)')}:
                db.execute('ALTER TABLE collection_windows ADD COLUMN covered_start TEXT')
                db.execute('UPDATE collection_windows SET covered_start=start_at WHERE successful_through IS NOT NULL')
            if 'acceptance_revision' not in {row[1] for row in db.execute('PRAGMA table_info(collection_windows)')}:
                db.execute('ALTER TABLE collection_windows ADD COLUMN acceptance_revision INTEGER')
    def last_success(self,source_id):
        with self.store.connect() as db:r=db.execute('SELECT successful_through FROM collection_windows WHERE source_id=?',(source_id,)).fetchone()
        return datetime.fromisoformat(r[0]) if r and r[0] else None
    def expands(self,source_id,start):
        """A new requested floor can trigger once without bypassing failed retry times."""
        proposed=datetime.fromisoformat(start) if isinstance(start,str) else start
        if proposed is None:return False
        with self.store.connect() as db:
            row=db.execute('SELECT start_at,covered_start FROM collection_windows WHERE source_id=?',(source_id,)).fetchone()
        return row is None or (proposed<datetime.fromisoformat(row[0]) and
                               (not row[1] or proposed<datetime.fromisoformat(row[1])))
    def begin(self,source_id,now,start=None):
        if now.tzinfo is None:raise ValueError('invalid_clock')
        proposed=datetime.fromisoformat(start) if isinstance(start,str) else start or day_start(now)
        if proposed.tzinfo is None:raise ValueError('invalid_start')
        with self.store.connect() as db:
            db.execute('INSERT OR IGNORE INTO collection_windows(source_id,start_at,acceptance_revision) VALUES(?,?,2)',(source_id,proposed.isoformat()))
            row=db.execute('SELECT start_at,successful_through,covered_start,acceptance_revision FROM collection_windows WHERE source_id=?',(source_id,)).fetchone()
            anchor=proposed if start is not None else datetime.fromisoformat(row[0])
            if row[3] is None or (anchor<datetime.fromisoformat(row[0]) and (not row[2] or anchor<datetime.fromisoformat(row[2]))):
                # Only prior date-window exclusions for this exact source are
                # reconsidered. Failed/processed/other-source candidates retain state.
                db.execute("UPDATE account_candidates SET error_code=NULL,last_attempt=NULL WHERE source_id=? AND error_code='outside_collection_window'",(source_id,))
            db.execute('UPDATE collection_windows SET start_at=?,acceptance_revision=2 WHERE source_id=?',(anchor.isoformat(),source_id))
        # Discovery can lag publication by days. A successful search is not proof
        # that every earlier article was found; retain late discoveries throughout
        # the persisted follow window. successful_through remains an audit cursor.
        return anchor
    def complete(self,source_id,now):
        with self.store.connect() as db:
            row=db.execute('SELECT start_at,covered_start FROM collection_windows WHERE source_id=?',(source_id,)).fetchone()
            covered=min(datetime.fromisoformat(value) for value in row if value)
            db.execute('UPDATE collection_windows SET successful_through=?,covered_start=? WHERE source_id=?',(now.isoformat(),covered.isoformat(),source_id))
