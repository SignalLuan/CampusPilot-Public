[简体中文](ARCHITECTURE.md) · **English**

# Architecture and permissions

```mermaid
flowchart LR
    Browser[Browser] --> Web[Next.js same-origin proxy]
    Web --> API[FastAPI]
    API --> DB[(SQLite)]
    API --> Files[Reports and source snapshots]
    Worker[Collector] --> Files
    Worker --> DB
    API --> Model[Optional model service]
```

Browsers reach the backend through the frontend proxy. Public samples are shared. The signed-in account determines access to profiles, bookmarks, manual imports, chats and projects. Each instance needs its own accounts database and model usage ledger.

The collector discovers and saves articles. The API processes the report queue. Check the last poll time, saved records and report status separately. Starting the frontend and API alone does not schedule collection.

Local rules can match articles independently. Model-assisted scoring requires configuration and account consent. The assistant drafts plans. Only user confirmation creates projects and tasks.
