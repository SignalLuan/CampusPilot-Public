[简体中文](AUTOMATIC_COLLECTION.md) · **English**

# Automatic updates from configured sources

## Hourly discovery and a shared report queue

The collector checks public sources at Sun Yat-sen University, South China University of Technology and other configured sites every hour. See the [source configuration](../backend/app/collection/config.py) for the list and interval. The collector saves article snapshots and the API processes queued reports according to its settings. Manual and automatic imports share resource readers, OCR and report generation.

The academic affairs and university websites provide discovery links. WeChat articles must match the verified publisher. The SYSU sports archive still requires the WeChat client, so only known verified articles are accessible. Public indexes can lag or omit items. The collector uses no QR login or private WeChat account.

Sources include [remote sensing](https://sges.sysu.edu.cn/), [intelligent systems](https://ise.sysu.edu.cn/) and [electronics and communication](https://sece.sysu.edu.cn/). The first two use restricted numeric `/article/` paths. The third accepts numeric `.htm` articles in approved sections such as news, admissions and teaching. It extracts only `.cont` and ignores navigation and index pages. Discovery considers up to 20 candidates at a time. Due sources share the cycle budget. Unchecked sources remain due so earlier entries cannot monopolize discovery.

### Reports and source evidence

Automatic reports reuse saved bodies and process images, attachments, OCR and model classification like manual imports. Sections cover overview, dates and locations, eligibility, materials, process, fees and awards, contacts and rules. A one-sentence overview and two lines for a single session keep the report compact. Each section has expandable evidence. Unread content stays distinct from missing information. Opening notices show hours, location, access and booking without assuming a registration deadline. One model request returns highlights and server-assigned excerpt IDs. The server restores and checks the citations. These checks cannot guarantee meaning or coverage.

WeChat uses a separate Chrome instance without personal logins, cookies or model credentials. Request policy restricts the original document and essential scripts. A restricted HTTP reader checks resources separately. The browser skips media and stops at CAPTCHAs or client requirements. `raw_sha256` hashes the rendered body snapshot written to disk, which may differ from the full network response.

### Queue behavior and failures

- The API holds the exclusive processing lock and handles automatic and manual reports in creation order, one at a time. Discovery only collects articles. The UI shows queued and running states and failure reasons. Polling never calls the model again.
- Matching URLs and evidence versions reuse reports. Body or link-target changes produce new versions. Previous versions and responses remain available for reuse if content reverts.
- Unstarted jobs resume after restart. Jobs with uncertain outcomes are marked interrupted to avoid duplicate charges. Completed reports can be reconciled with SQLite state.
- Rate limits, credential problems, insufficient funds or uncertain network outcomes pause subsequent jobs and display the reason. Recovery time stays unknown unless the provider confirms it. After resolving the issue use `--resume-paid` to resume subsequent jobs. Failed articles retain their failure records.
- The local journal allows 200 reports, 2 MiB each and 64 MiB total. Hitting a limit returns an error and preserves existing reports.

### Startup and scope

Start FastAPI first. Configure the model key only in its environment. Use these commands as needed.

```powershell
./scripts/Start-CampusPilotCollection.ps1 -Live
# Request a stop after the current discovery cycle.
./scripts/Start-CampusPilotCollection.ps1 -Stop
# After fixing the provider issue, run from backend to resume subsequent jobs.
./.venv/Scripts/python.exe -m app.collection.worker --watch --live --resume-paid
```

Avoid duplicate discovery workers. Stop the original before using the resume flag. Keep the computer awake and online with the API and worker running. These commands do not install a system service, schedule a task or change global settings.

`GET /api/v1/updates` and `/{id}` read local SQLite records and saved reports without invoking the model. The queue follows the API lifecycle. Manual import POST requests perform restricted local writes.
