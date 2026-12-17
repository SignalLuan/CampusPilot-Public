[简体中文](WECHAT_AUTOMATIC_READING.md) · **English**

# Reading public WeChat articles

The API uses `SharedPublicBrowser` to call `collection.browser.fetch_wechat_browser` with the same isolated Chrome setup as automatic discovery. Manual imports try this reader first. Automatic imports reuse verified body snapshots. Both follow the same resource, OCR and reporting pipeline. No pasted article body or personal WeChat login is required.

## Configuration

Install Node.js, Python and Chrome or Chromium. `chrome_executable()` searches PATH, standard Windows Chrome paths and the local agent-browser cache in order. Only the legacy PublicWechatBrowser implementation uses `CAMPUSPILOT_BROWSER_EXECUTABLE` and `CAMPUSPILOT_BROWSER_READER_BINARY`. Neither overrides the current reader.

Each article gets a UUID profile under `runtime_data/collector/wechat-browser-profiles/`. The reader closes its Chrome instance and removes the directory afterward. Personal browsers, profiles, cookies and QR login sessions stay untouched. Node and Chrome receive only necessary system variables, excluding model keys.

## Access and evidence

- Only public HTTPS WeChat articles qualify. The final document must match the original URL, return HTTP 200 and contain HTML. Redirect pages do not count as article text.
- The browser allows the article document and required static `.js` scripts from `mp.weixin.qq.com`, `res.wx.qq.com` and `res2.wx.qq.com`. It blocks other documents, media, images, fonts and arbitrary XHR or fetch requests. Required page scripts can run.
- The reader checks the title, account, publication time and `#js_content`. Image-only articles may proceed to OCR. Missing body text never counts as complete coverage.
- Python waits up to 65 seconds and accepts up to 2,000,000 UTF-8 bytes of DOM. A timeout terminates only the owned process tree. Browser policy provides neither OS-level network isolation nor the HTTP reader's 48-request and 40 MiB limits.
- The restricted HTTP reader handles images and attachments separately. Videos link back to the article without playback. The saved snapshot captures the rendered body container rather than the entire HTTP response.
- The reader records CAPTCHAs, client requirements, removals and permission failures. It never bypasses verification or imports a personal login. Some public articles may remain inaccessible.
