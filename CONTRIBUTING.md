**简体中文** · [English](CONTRIBUTING.en.md)

# 问题反馈与代码贡献

[中文问题反馈](https://github.com/SignalLuan/CampusPilot-Public/issues/new?template=bug.yml) · [提交改进建议](https://github.com/SignalLuan/CampusPilot-Public/issues/new)

报告问题时，请提供系统版本、最短复现步骤、预期和实际结果。使用虚构账号与演示数据，先移除密钥、会话信息、个人资料及私有公告。安全问题请按[安全说明](SECURITY.md)处理。

修改代码后，在对应目录运行以下检查，并在 Pull Request 中说明改动目的、验证结果和仍未验证的部分。

- 前端在安装依赖后运行 `npm test`、`npm run typecheck` 和 `npm run build`。
- 后端在安装开发依赖后运行 `./.venv/Scripts/python.exe -m pytest -q -ra`。
- 修改报告或评分逻辑时，请补充可离线复现的测试。涉及账号数据时，覆盖不同用户之间的隔离行为。
