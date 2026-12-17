[简体中文](CONTRIBUTING.md) · **English**

# Feedback and contributions

[Report a bug](https://github.com/SignalLuan/CampusPilot-Public/issues/new?template=bug_en.yml) · [Suggest an improvement](https://github.com/SignalLuan/CampusPilot-Public/issues/new)

Include system versions, minimal reproduction steps, expected behavior and actual results. Use fictional accounts and demo data. Remove keys, sessions, personal information and private notices. Follow the [security guide](SECURITY.en.md) for security reports.

Run the relevant checks in each component directory. In your pull request explain the purpose, results and anything still unverified.

- After installing frontend dependencies, run `npm test`, `npm run typecheck` and `npm run build`.
- After installing backend development dependencies, run `./.venv/Scripts/python.exe -m pytest -q -ra`.
- Add offline regression cases for report or scoring changes. Test isolation between users whenever account data is involved.
