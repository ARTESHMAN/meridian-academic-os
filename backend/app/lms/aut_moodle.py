from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings
from app.lms.base import (
    LMSAuthError,
    LMSChallengeRequired,
    LMSCredentials,
    LMSError,
    LMSProvider,
    LMSSyncPayload,
    NormalizedAssignment,
    NormalizedAttachment,
    NormalizedCourse,
)

COURSE_PALETTE = [
    "#6366f1",
    "#0ea5e9",
    "#10b981",
    "#f59e0b",
    "#ec4899",
    "#8b5cf6",
    "#14b8a6",
    "#f97316",
]

COOKIE_TOKEN_PREFIX = "COOKIES:"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"


def _color_for(key: str) -> str:
    idx = int(hashlib.md5(key.encode("utf-8")).hexdigest()[:6], 16) % len(COURSE_PALETTE)
    return COURSE_PALETTE[idx]


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(html_lib.unescape(raw), "html.parser")
    text = soup.get_text("\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _clean_moodle_event_title(raw: str) -> str:
    """Clean Persian/English Moodle timeline wrappers like 'موعد تمرین ۴ سر رسیده است' -> 'تمرین ۴'."""
    t = html_lib.unescape(raw or "").strip()
    t = re.sub(r"^موعد\s+(.+?)\s+سر\s+رسیده\s+است$", r"\1", t)
    t = re.sub(r"^(.+?)\s+باید\s+تکمیل\s+شده\s+باشد$", r"\1", t)
    t = re.sub(r"^(.+?)\s+is\s+due$", r"\1", t, flags=re.IGNORECASE)
    t = re.sub(r"^(.+?)\s+closes$", r"\1", t, flags=re.IGNORECASE)
    return t.strip()


def _ts_to_dt(ts: Any) -> Optional[datetime]:
    try:
        val = int(ts)
        if val <= 0:
            return None
        return datetime.fromtimestamp(val, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _detect_task_type(title: str, mod_type: str = "assign") -> str:
    t = title.lower()
    if mod_type == "quiz" or any(k in t for k in ["quiz", "کوییز", "آزمون کوتاه"]):
        return "quiz"
    if any(k in t for k in ["exam", "midterm", "final", "امتحان", "میان ترم", "پایان ترم"]):
        return "exam"
    if any(k in t for k in ["project", "پروژه"]):
        return "project"
    if any(k in t for k in ["lab", "آزمایش", "کارگاه"]):
        return "lab"
    if any(k in t for k in ["read", "paper", "study", "مطالعه", "مقاله"]):
        return "reading"
    return "assignment"


def _has_captcha_or_mfa(html: str) -> Optional[str]:
    lower = html.lower()
    if any(k in lower for k in ["recaptcha", "hcaptcha", "cf-turnstile", "captcha-img", 'name="captcha"']):
        return "CAPTCHA challenge detected on the university login page."
    if any(k in lower for k in ['name="otp"', 'name="totp"', "two-factor", "verification code", "کد تایید", "رمز یکبار مصرف"]):
        return "MFA / One-Time Password (OTP) verification is required by AUT SSO."
    return None


def _extract_course_code(shortname: str, cid: int) -> str:
    m = re.search(r"(\d{5,8})", shortname or "")
    if m:
        return f"AUT-{m.group(1)}"
    return (shortname or f"AUT-{cid}")[:24]


class AUTMoodleProvider(LMSProvider):
    """Modular adapter for Amirkabir University of Technology Moodle LMS (courses.aut.ac.ir).

    Supported authentication paths (strictly read-only, never bypasses CAPTCHA/MFA):
    1. `cas_sso` (RECOMMENDED for AUT — "ورود با سامانه یکپارچه"):
       Signs in via `accounts.aut.ac.ir/cas/login` and extracts courses/assignments using
       Moodle 4.5+/5.x's authenticated `sesskey` AJAX API (`lib/ajax/service.php`).
       Saves encrypted Moodle session cookies so subsequent syncs run without re-entering passwords.
    2. `moodle_token` / `manual_token`:
       Official Moodle Mobile Web Services REST API (`/login/token.php` -> `/webservice/rest/server.php`).
    3. `moodle_form`:
       Direct Moodle login form (`/login/index.php`) + AJAX API fallback.
    4. `auto`:
       Tries cached session/token first, then AUT CAS/SSO (since standard AUT student accounts use SSO),
       then official Moodle token API and direct form fallback.
    """

    provider_id = "aut_moodle"
    display_name = "AUT Moodle LMS (courses.aut.ac.ir)"
    default_base_url = "https://courses.aut.ac.ir"
    description = (
        "Connects to Amirkabir University of Technology's Moodle 4.5+/5.x LMS via AUT Unified SSO "
        "(ورود با سامانه یکپارچه), official Web Services REST API, or direct Moodle form session."
    )
    supported_auth_methods = ["cas_sso", "auto", "moodle_token", "manual_token", "moodle_form"]

    def __init__(self, timeout: Optional[float] = None):
        self.timeout = timeout or get_settings().lms_http_timeout_seconds

    async def probe_capabilities(self, base_url: str) -> dict:
        base = base_url.rstrip("/")
        info: dict[str, Any] = {
            "base_url": base,
            "reachable": False,
            "token_api_available": False,
            "login_form_available": False,
            "cas_sso_available": False,
            "captcha_detected": False,
        }
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as client:
            try:
                r_tok = await client.get(f"{base}/login/token.php")
                if r_tok.status_code == 200 and ("missingparam" in r_tok.text or "error" in r_tok.text):
                    info["reachable"] = True
                    info["token_api_available"] = True
            except httpx.HTTPError:
                pass
            try:
                r_login = await client.get(f"{base}/login/index.php")
                if r_login.status_code == 200:
                    info["reachable"] = True
                    info["login_form_available"] = 'name="password"' in r_login.text
                    info["cas_sso_available"] = "authcasattras" in r_login.text.lower()
                    info["captcha_detected"] = _has_captcha_or_mfa(r_login.text) is not None
            except httpx.HTTPError as exc:
                info["error"] = str(exc)
        return info

    async def authenticate_and_fetch(self, credentials: LMSCredentials) -> LMSSyncPayload:
        base = (credentials.base_url or self.default_base_url).rstrip("/")
        method = credentials.auth_method or "cas_sso"
        headers = {"User-Agent": BROWSER_UA}

        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True, headers=headers) as client:
            # 1) Reuse saved encrypted CAS/Moodle session cookies if available (fast sync without password!)
            if credentials.token and credentials.token.startswith(COOKIE_TOKEN_PREFIX):
                try:
                    raw = json.loads(credentials.token[len(COOKIE_TOKEN_PREFIX):])
                    from urllib.parse import urlparse
                    host = urlparse(base).hostname or "courses.aut.ac.ir"
                    for k, v in (raw.get("cookies") or {}).items():
                        client.cookies.set(k, v, domain=host)
                    return await self._fetch_via_moodle_ajax(client, base, "cas_sso")
                except (LMSAuthError, LMSError, ValueError):
                    if not (credentials.username and credentials.password):
                        raise LMSAuthError(
                            "Your AUT SSO session has expired. Please re-enter your university username and password."
                        )
                    client.cookies.clear()

            # 2) Reuse existing or manually supplied Moodle Web Service token
            if credentials.token and not credentials.token.startswith(COOKIE_TOKEN_PREFIX):
                if method in ("auto", "moodle_token", "manual_token"):
                    try:
                        return await self._fetch_via_moodle_rest(client, base, credentials.token, "moodle_token")
                    except LMSAuthError:
                        if method == "manual_token":
                            raise

            if not credentials.username or not credentials.password:
                if method == "manual_token":
                    raise LMSAuthError("Please provide a valid Moodle Web Service token.")
                raise LMSAuthError("University username and password are required to sign in.")

            # 3) AUT Unified SSO / CAS ("ورود با سامانه یکپارچه") — primary method for AUT students!
            if method in ("cas_sso", "auto"):
                try:
                    initial_html = await self._login_via_cas(client, base, credentials.username, credentials.password)
                    return await self._fetch_via_moodle_ajax(client, base, "cas_sso", initial_html=initial_html)
                except LMSChallengeRequired:
                    raise
                except LMSAuthError:
                    if method == "cas_sso":
                        raise
                    client.cookies.clear()

            # 4) Official Moodle Mobile Web Services Token API
            if method in ("auto", "moodle_token"):
                try:
                    token = await self._obtain_moodle_token(client, base, credentials.username, credentials.password)
                    return await self._fetch_via_moodle_rest(client, base, token, "moodle_token")
                except LMSChallengeRequired:
                    raise
                except (LMSAuthError, LMSError):
                    if method == "moodle_token":
                        raise

            # 5) Direct Moodle login form + AJAX extraction
            initial_html = await self._login_via_moodle_form(client, base, credentials.username, credentials.password)
            return await self._fetch_via_moodle_ajax(client, base, "moodle_form", initial_html=initial_html)

    async def _login_via_cas(
        self, client: httpx.AsyncClient, base: str, username: str, password: str
    ) -> str:
        from urllib.parse import quote

        # Go directly to AUT CAS/SSO WITHOUT &gateway=true so CAS always presents the login form
        # instead of silently bouncing back to the public unauthenticated homepage.
        settings = get_settings()
        service_url = f"{base}/login/index.php?authCASattras=CASattras"
        cas_url = f"{settings.aut_cas_url}?service={quote(service_url, safe='')}"
        r_entry = await client.get(cas_url)
        r_entry.raise_for_status()

        # Check if already genuinely authenticated (must have logout link / non-guest session)
        if "courses.aut.ac.ir" in str(r_entry.url) and "login/logout.php" in r_entry.text:
            return r_entry.text

        challenge = _has_captcha_or_mfa(r_entry.text)
        if challenge:
            raise LMSChallengeRequired(challenge, "captcha")

        soup = BeautifulSoup(r_entry.text, "html.parser")
        form = soup.find("form")
        if not form:
            raise LMSError("Unable to locate login form on AUT CAS/SSO page (accounts.aut.ac.ir).")

        action = urljoin(str(r_entry.url), form.get("action") or "")
        payload: dict[str, str] = {}
        for inp in form.find_all("input"):
            name = inp.get("name")
            if name:
                payload[name] = inp.get("value") or ""
        payload["username"] = username
        payload["password"] = password
        payload.setdefault("_eventId", "submit")

        r_post = await client.post(action, data=payload)
        r_post.raise_for_status()

        challenge = _has_captcha_or_mfa(r_post.text)
        if challenge:
            raise LMSChallengeRequired(
                f"{challenge} Please complete SSO verification manually or supply a Moodle Web Service token.",
                "mfa_otp",
            )
        if "cas/login" in str(r_post.url) and 'name="password"' in r_post.text:
            raise LMSAuthError("AUT CAS/SSO (ورود با سامانه یکپارچه) rejected your username or password.")
        if "login/index.php" in str(r_post.url):
            raise LMSAuthError("AUT CAS/SSO returned to the Moodle login screen. Please check your credentials.")

        return r_post.text

    async def _login_via_moodle_form(
        self, client: httpx.AsyncClient, base: str, username: str, password: str
    ) -> str:
        r_page = await client.get(f"{base}/login/index.php")
        r_page.raise_for_status()
        challenge = _has_captcha_or_mfa(r_page.text)
        if challenge:
            raise LMSChallengeRequired(challenge, "captcha")

        soup = BeautifulSoup(r_page.text, "html.parser")
        token_input = soup.find("input", {"name": "logintoken"})
        form_data = {"username": username, "password": password}
        if token_input and token_input.get("value"):
            form_data["logintoken"] = token_input["value"]

        r_post = await client.post(f"{base}/login/index.php", data=form_data)
        r_post.raise_for_status()
        if "login/index.php" in str(r_post.url) and 'name="password"' in r_post.text:
            challenge = _has_captcha_or_mfa(r_post.text)
            if challenge:
                raise LMSChallengeRequired(challenge, "mfa_or_captcha")
            raise LMSAuthError("Direct Moodle login rejected username or password. For AUT accounts, select 'AUT CAS / SSO'.")
        return r_post.text

    async def _fetch_via_moodle_ajax(
        self,
        client: httpx.AsyncClient,
        base: str,
        auth_used: str,
        initial_html: str = "",
    ) -> LMSSyncPayload:
        """Fetch real enrolled courses & timeline deadlines using Moodle 4.5+/5.x authenticated AJAX API."""
        warnings: list[str] = []
        html_body = initial_html
        if not html_body or '"sesskey"' not in html_body:
            r_my = await client.get(f"{base}/my/")
            r_my.raise_for_status()
            if "login/index.php" in str(r_my.url) or "cas/login" in str(r_my.url):
                raise LMSAuthError("AUT session expired. Please sign in again.")
            html_body = r_my.text

        m_sk = re.search(r'"sesskey"\s*:\s*"([^"]+)"', html_body)
        if not m_sk:
            raise LMSAuthError("Unable to extract Moodle session key (sesskey). Session may have expired.")
        sesskey = m_sk.group(1)

        # Extract student display name if present
        soup_my = BeautifulSoup(html_body, "html.parser")
        display_name = ""
        for sel in (".usertext", ".userinitials", "[data-region='user-menu'] .text-truncate"):
            el = soup_my.select_one(sel)
            if el and el.get_text(strip=True):
                display_name = el.get_text(" ", strip=True)
                break

        async def ajax_call(methodname: str, args: dict) -> Any:
            resp = await client.post(
                f"{base}/lib/ajax/service.php?sesskey={sesskey}&info={methodname}",
                json=[{"index": 0, "methodname": methodname, "args": args}],
            )
            resp.raise_for_status()
            arr = resp.json()
            if not arr or not isinstance(arr, list):
                raise LMSError(f"Unexpected AJAX response for {methodname}")
            first = arr[0]
            if first.get("error"):
                exc = first.get("exception") or {}
                code = str(exc.get("errorcode", ""))
                if "login" in code or "sesskey" in code:
                    raise LMSAuthError("AUT session expired.")
                raise LMSError(f"{methodname}: {exc.get('message', 'unknown error')}")
            return first.get("data")

        # 1) Fetch enrolled courses (prefer current/inprogress semester first; fallback to all)
        raw_courses: list[dict] = []
        try:
            res_inprog = await ajax_call(
                "core_course_get_enrolled_courses_by_timeline_classification",
                {"offset": 0, "limit": 50, "classification": "inprogress", "sort": "fullname"},
            )
            raw_courses = (res_inprog or {}).get("courses") or []
        except LMSError:
            pass

        if not raw_courses:
            res_all = await ajax_call(
                "core_course_get_enrolled_courses_by_timeline_classification",
                {"offset": 0, "limit": 50, "classification": "all", "sort": "fullname"},
            )
            raw_courses = (res_all or {}).get("courses") or []

        courses_map: dict[str, NormalizedCourse] = {}
        for c in raw_courses:
            cid = int(c["id"])
            ext_id = f"moodle_course_{cid}"
            fullname = html_lib.unescape(str(c.get("fullname") or c.get("shortname") or f"Course {cid}")).strip()
            shortname = html_lib.unescape(str(c.get("shortname") or "")).strip()
            courses_map[ext_id] = NormalizedCourse(
                external_id=ext_id,
                code=_extract_course_code(shortname, cid),
                title=fullname[:255],
                color=_color_for(ext_id),
                lms_url=str(c.get("viewurl") or f"{base}/course/view.php?id={cid}"),
            )

        # 2) Fetch timeline action events (assignments, quizzes, projects, overdue items + exact due timestamps!)
        assignments: list[NormalizedAssignment] = []
        seen_ext: set[str] = set()
        now = datetime.now(timezone.utc)
        timesort_from = int(now.timestamp()) - 86400 * 45  # include recent overdue tasks

        try:
            ev_data = await ajax_call(
                "core_calendar_get_action_events_by_timesort",
                {
                    "limitnum": 50,
                    "timesortfrom": timesort_from,
                    "limittononsuspendedevents": True,
                },
            )
            for ev in (ev_data or {}).get("events") or []:
                mod = str(ev.get("modulename") or "assign")
                instance = ev.get("instance") or ev.get("id")
                ev_ext_id = f"moodle_{mod}_{instance}"
                if ev_ext_id in seen_ext:
                    continue
                seen_ext.add(ev_ext_id)

                course_info = ev.get("course") or {}
                cid = int(course_info.get("id") or 0)
                course_ext = f"moodle_course_{cid}" if cid else "moodle_course_general"
                if cid and course_ext not in courses_map:
                    c_full = html_lib.unescape(str(course_info.get("fullname") or f"Course {cid}")).strip()
                    c_short = html_lib.unescape(str(course_info.get("shortname") or "")).strip()
                    courses_map[course_ext] = NormalizedCourse(
                        external_id=course_ext,
                        code=_extract_course_code(c_short, cid),
                        title=c_full[:255],
                        color=_color_for(course_ext),
                        lms_url=str(course_info.get("viewurl") or f"{base}/course/view.php?id={cid}"),
                    )

                raw_title = str(ev.get("activityname") or ev.get("name") or f"Task {instance}")
                title = _clean_moodle_event_title(raw_title)
                due_dt = _ts_to_dt(ev.get("timesort") or ev.get("timestart"))
                is_overdue = bool(ev.get("overdue")) or (due_dt is not None and due_dt < now)
                desc = _strip_html(str(ev.get("description") or ""))
                url = str(ev.get("url") or (ev.get("action") or {}).get("url") or "")

                assignments.append(
                    NormalizedAssignment(
                        external_id=ev_ext_id,
                        course_external_id=course_ext,
                        title=title[:300],
                        description=desc,
                        task_type=_detect_task_type(title, mod),
                        deadline_at=due_dt,
                        status="overdue" if is_overdue else "pending",
                        lms_url=url,
                    )
                )
        except LMSError as exc:
            warnings.append(f"Timeline API warning: {exc}")

        # 3) Enrich each assignment with its full description & attachments from its Moodle page
        for na in assignments:
            if not na.lms_url or "/mod/assign/" not in na.lms_url:
                continue
            try:
                r_page = await client.get(na.lms_url)
                if r_page.status_code != 200 or "login/index.php" in str(r_page.url):
                    continue
                psoup = BeautifulSoup(r_page.text, "html.parser")
                intro = psoup.select_one('#intro, .activity-description, [data-region="activity-description"]')
                if intro:
                    full_text = intro.get_text("\n", strip=True)
                    if full_text and len(full_text) > len(na.description):
                        na.description = full_text
                seen_urls: set[str] = set()
                atts: list[NormalizedAttachment] = []
                for link in psoup.select('a[href*="pluginfile.php"]'):
                    href = str(link.get("href") or "")
                    name = link.get_text(" ", strip=True)
                    if href and name and href not in seen_urls and ("mod_assign/introattachment" in href or "assign" in href):
                        seen_urls.add(href)
                        atts.append(NormalizedAttachment(name=name, url=href))
                if atts:
                    na.attachments = atts
            except Exception:
                continue

        # 4) Filter out obvious past-semester AUT courses (14031, 14032, 14041, 14042) unless they have an active task
        active_course_exts = {a.course_external_id for a in assignments}
        old_terms = ("AUT-14031", "AUT-14032", "AUT-14041", "AUT-14042")
        filtered_courses = [
            c for c in courses_map.values() if c.external_id in active_course_exts or c.code not in old_terms
        ]

        # Persist encrypted cookies (NOT password!) so future Sync Now clicks stay fast & secure
        saved_map: dict[str, str] = {}
        for cookie in client.cookies.jar:
            if cookie.name in ("MoodleSession", "MOODLEID1_", "HAX") and cookie.value:
                saved_map[cookie.name] = cookie.value
        saved_cookie_token = COOKIE_TOKEN_PREFIX + json.dumps({"cookies": saved_map})

        return LMSSyncPayload(
            courses=filtered_courses,
            assignments=assignments,
            user_display_name=display_name,
            auth_method_used=auth_used,
            token=saved_cookie_token,
            warnings=warnings,
        )

    async def _obtain_moodle_token(
        self, client: httpx.AsyncClient, base: str, username: str, password: str
    ) -> str:
        resp = await client.post(
            f"{base}/login/token.php",
            data={"username": username, "password": password, "service": "moodle_mobile_app"},
        )
        if resp.status_code != 200:
            raise LMSError(f"Moodle token endpoint returned HTTP {resp.status_code}")
        data = resp.json()
        if data.get("token"):
            return str(data["token"])
        code = str(data.get("errorcode", "")).lower()
        msg = str(data.get("error", "Authentication failed"))
        if code in ("invalidlogin", "usernotconfirmed", "invalidcredentials"):
            raise LMSAuthError(f"Invalid credentials for Moodle token API: {msg}")
        raise LMSError(f"Moodle token API unavailable ({code}): {msg}")

    async def _ws_call(
        self, client: httpx.AsyncClient, base: str, token: str, function: str, params: Optional[dict] = None
    ) -> Any:
        query = {"wstoken": token, "moodlewsrestformat": "json", "wsfunction": function}
        if params:
            query.update(params)
        resp = await client.post(f"{base}/webservice/rest/server.php", data=query)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict) and data.get("exception"):
            code = str(data.get("errorcode", "")).lower()
            message = str(data.get("message", "Moodle API error"))
            if code in ("invalidtoken", "accessexception") and "token" in message.lower():
                raise LMSAuthError(f"Moodle session token expired or invalid: {message}")
            raise LMSError(f"{function} failed ({code}): {message}")
        return data

    async def _fetch_via_moodle_rest(
        self, client: httpx.AsyncClient, base: str, token: str, auth_used: str
    ) -> LMSSyncPayload:
        warnings: list[str] = []
        site_info = await self._ws_call(client, base, token, "core_webservice_get_site_info")
        user_id = site_info.get("userid")
        display_name = site_info.get("fullname") or site_info.get("username") or ""
        raw_courses = await self._ws_call(client, base, token, "core_enrol_get_users_courses", {"userid": user_id})

        courses: list[NormalizedCourse] = []
        course_ids: dict[int, str] = {}
        for c in raw_courses or []:
            cid = int(c["id"])
            ext_id = f"moodle_course_{cid}"
            course_ids[cid] = ext_id
            title = html_lib.unescape(str(c.get("fullname") or c.get("shortname") or f"Course {cid}")).strip()
            code = html_lib.unescape(str(c.get("shortname") or f"C-{cid}")).strip()
            courses.append(
                NormalizedCourse(
                    external_id=ext_id,
                    code=_extract_course_code(code, cid),
                    title=title[:255],
                    color=_color_for(ext_id),
                    lms_url=f"{base}/course/view.php?id={cid}",
                )
            )

        assignments: list[NormalizedAssignment] = []
        now = datetime.now(timezone.utc)
        if course_ids:
            try:
                course_params = {f"courseids[{i}]": cid for i, cid in enumerate(course_ids.keys())}
                assign_resp = await self._ws_call(client, base, token, "mod_assign_get_assignments", course_params)
                for course_block in (assign_resp or {}).get("courses", []):
                    cid = int(course_block["id"])
                    for a in course_block.get("assignments", []):
                        aid = int(a["id"])
                        cmid = a.get("cmid")
                        title = html_lib.unescape(str(a.get("name") or f"Assignment {aid}")).strip()
                        due_dt = _ts_to_dt(a.get("duedate"))
                        assignments.append(
                            NormalizedAssignment(
                                external_id=f"moodle_assign_{aid}",
                                course_external_id=course_ids.get(cid, f"moodle_course_{cid}"),
                                title=title[:300],
                                description=_strip_html(str(a.get("intro") or "")),
                                task_type=_detect_task_type(title, "assign"),
                                deadline_at=due_dt,
                                status="overdue" if (due_dt and due_dt < now) else "pending",
                                grade_max=float(a["grade"]) if a.get("grade") and float(a["grade"]) > 0 else None,
                                lms_url=f"{base}/mod/assign/view.php?id={cmid}" if cmid else f"{base}/course/view.php?id={cid}",
                            )
                        )
            except LMSError as exc:
                warnings.append(f"Assignment API partially unavailable: {exc}")

        return LMSSyncPayload(
            courses=courses,
            assignments=assignments,
            user_display_name=display_name,
            auth_method_used=auth_used,
            token=token,
            warnings=warnings,
        )
