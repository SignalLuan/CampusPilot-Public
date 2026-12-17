import re
import sqlite3
import threading

from app.personal.service import PersonalService


class AccountPersonalService:
    """Separate owner stores; existing single-person data is never auto-claimed."""
    def __init__(self, accounts, documents, subscriptions=None,*,scorer=None,imports=None):
        self.accounts,self.documents=accounts,documents
        self.subscriptions=subscriptions
        self.scorer=scorer
        self.imports=imports
        self.services={};self.lock=threading.Lock()
        self.stopped=threading.Event();self.thread=None

    def for_user(self,user_id):
        if not re.fullmatch(r'[a-f0-9]{32}',user_id):raise ValueError('invalid_owner')
        with self.lock:
            if user_id not in self.services:
                path=self.accounts.path.parent/'account-personal'/user_id/'personal.sqlite3'
                self.services[user_id]=PersonalService(path,lambda:self.documents_for(user_id),scorer=self.scorer)
            return self.services[user_id]

    def documents_for(self,user_id):
        from app.importing.opportunities import article_identity
        # documents() is the same shared public corpus readable in Discover.
        # Following controls future collection, not access to existing public
        # articles. In particular, unknown dates are not evidence of irrelevance.
        docs=[doc for doc in self.documents()
              if not str(doc.get('key','')).startswith('imported:')
              and doc.get('owner_id') is None and doc.get('origin')!='manual']
        owned=self.imported_for(user_id)
        identities={article_identity(doc['url']) for doc in owned}
        return [doc for doc in docs if article_identity(doc['url']) not in identities]+owned

    def imported_for(self,user_id):
        from app.importing.opportunities import imported_documents
        if not re.fullmatch(r'[a-f0-9]{32}',user_id):raise ValueError('invalid_owner')
        return imported_documents(self.imports,user_id) if self.imports else []

    def opportunities_for(self,user_id):
        from app.importing.opportunities import opportunity_cards
        return opportunity_cards(self.imported_for(user_id))

    def apply_change(self,user_id,change):
        selected=self.for_user(user_id)
        # Serialize writes with the owner's scan. Public recommendation access
        # no longer depends on follows, so a follow change must not discard valid
        # matches if refreshing the shared corpus temporarily fails.
        with selected.scan_lock:
            result=change()
            selected._scan()
            return result

    def scan(self):
        for owner in self.accounts.owner_ids():
            if self.stopped.is_set():break
            try:self.for_user(owner).scan()
            except (OSError,ValueError,sqlite3.Error):pass

    def _run(self):
        while not self.stopped.is_set():
            try:
                self.scan()
                for owner in self.accounts.owner_ids():
                    if self.stopped.is_set():break
                    self.for_user(owner).evaluate_pending()
            except (OSError,ValueError,sqlite3.Error):pass
            self.stopped.wait(5)

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stopped.clear()
        self.thread=threading.Thread(target=self._run,name='account-matcher',daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:self.thread.join(timeout=130)
