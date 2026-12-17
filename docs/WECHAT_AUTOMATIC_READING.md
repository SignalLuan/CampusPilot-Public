**简体中文** · [English](WECHAT_AUTOMATIC_READING.en.md)

# 公众号公开文章读取

当前API由`SharedPublicBrowser`复用`collection.browser.fetch_wechat_browser`，与自动发现使用同一项目独立Chrome。手动导入微信文章优先用该读取器；自动文章直接复用已验证并保存的正文快照，再进入相同资源/OCR/报告流程。无需粘贴正文，不依赖用户微信登录。

## 当前配置

需要Node、Python和可用Chrome/Chromium。`chrome_executable()`依次查询PATH、Windows标准Chrome路径和本机agent-browser浏览器缓存；当前读取器不使用`CAMPUSPILOT_BROWSER_EXECUTABLE`或`CAMPUSPILOT_BROWSER_READER_BINARY`覆盖路径。这两个变量仅属于保留的旧PublicWechatBrowser兼容实现，不是生产入口的配置要求。

每篇创建新的项目UUID配置目录，位于`runtime_data/collector/wechat-browser-profiles/`，结束后关闭本次Chrome并清理该目录。不会接管个人浏览器、复制用户profile、Cookie或扫码会话。Node/Chrome子进程只接收必要系统环境，不带模型Key。

## 访问与证据边界

- 只接受公开HTTPS微信文章。最终文档必须对应原文章URL、HTTP200及HTML类型，不把跳转页当正文。
- 允许原文章文档，以及`mp.weixin.qq.com`、`res.wx.qq.com`、`res2.wx.qq.com`必要`.js`静态脚本；拒绝其他文档、媒体、图片、字体和任意XHR/fetch。当前普通浏览器允许必要页面脚本，不能再描述成“禁用全部脚本”。
- 核对原标题、账号、发布时间及`#js_content`。纯图片正文可以进入后续OCR，但无正文不被改称完整读取。
- Python调用总等待65秒，DOM UTF-8最多2000000字节；超时只终止本次自有进程树。浏览器策略不是操作系统网络沙箱，也不是HTTP读取器48次/40MiB的等价限额。
- 图片/附件由受限HTTP读取器另行处理；视频只提供原文入口，不播放。保存的是渲染后的正文容器快照，不是网络整页原始HTML。
- 验证码、客户端要求、文章删除或权限限制保留失败原因，不绕过验证、不导入个人登录，不承诺任何公开文章都能成功。
