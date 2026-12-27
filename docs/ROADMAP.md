# Meridian — Engineering Roadmap

| Phase | Milestone | Status |
|---|---|---|
| 1 | Investigate `courses.aut.ac.ir` auth & webservice capabilities; finalize architecture | Completed |
| 2 | Core FastAPI backend, SQLAlchemy 2.x schema, scrypt auth & Fernet vault | Completed |
| 3 | Modular LMS framework (`base.py`, `registry.py`, `aut_moodle.py`, `mock_provider.py`, diff engine & APScheduler) | Completed |
| 4 | Deterministic Google OR-Tools CP-SAT scheduling engine, risk analyzer, what-if simulator & exam mode | Completed |
| 5 | Hybrid AI layer (NL parser, complexity & subtask decomposer, tool-calling assistant with confirmation gate, weekly reports) | Completed |
| 6 | Premium React 18 + TypeScript + Tailwind v3 frontend (Dashboard, Assignments, Interactive Calendar, Planner, Assistant, LMS Sync, Analytics, Settings) | Completed |
| 7 | Automated pytest suite, TypeScript/Vite build verification, security & UX polish, live smoke test | Completed |

## Known External Limitations & Mitigations
- **Live AUT Credentials**: Because we do not possess the user's real AUT credentials, live Moodle API calls are implemented and unit-tested against mocked Moodle 4.5+ responses matching `courses.aut.ac.ir`'s verified endpoints. The user can connect their real account anytime via the LMS Sync vault page, or explore immediately with the built-in **AUT CE Semester Sandbox** provider.
- **CAS MFA / CAPTCHA**: If `accounts.aut.ac.ir` prompts for OTP/MFA or CAPTCHA during CAS login, Meridian pauses cleanly and asks the user to supply an official Moodle Web Service token or complete authentication themselves rather than attempting any bypass.
- **Campus Network / Firewall**: Some university endpoints may enforce IP/VPN restrictions. Error states provide clear diagnostics and retry controls.
