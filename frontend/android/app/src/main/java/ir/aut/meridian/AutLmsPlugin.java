package ir.aut.meridian;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Native Capacitor plugin for direct on-device read-only sync with courses.aut.ac.ir
 * via AUT Unified SSO (accounts.aut.ac.ir/cas/login).
 *
 * Connects directly from the student's own phone so no external backend server is required
 * and AUT university IP protections never block the student. Never bypasses CAPTCHA/MFA.
 */
@CapacitorPlugin(name = "AutLms")
public class AutLmsPlugin extends Plugin {
    private static final String DEFAULT_BASE = "https://courses.aut.ac.ir";
    private static final String DEFAULT_CAS = "https://accounts.aut.ac.ir/cas/login";
    private static final String USER_AGENT =
            "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Mobile Safari/537.36";
    private static final String[] PALETTE = {
            "#6366f1", "#0ea5e9", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6", "#14b8a6", "#f97316"
    };

    private final ExecutorService executor = Executors.newSingleThreadExecutor();

    private static class HttpResp {
        int code;
        String finalUrl;
        String body;
    }

    private static class SimpleSession {
        final Map<String, Map<String, String>> cookiesByHost = new HashMap<>();

        void storeCookies(URL url, Map<String, List<String>> headers) {
            String host = url.getHost().toLowerCase();
            Map<String, String> jar = cookiesByHost.computeIfAbsent(host, k -> new HashMap<>());
            for (Map.Entry<String, List<String>> entry : headers.entrySet()) {
                if (entry.getKey() != null && entry.getKey().equalsIgnoreCase("Set-Cookie")) {
                    for (String val : entry.getValue()) {
                        String[] parts = val.split(";");
                        if (parts.length == 0) continue;
                        int eq = parts[0].indexOf('=');
                        if (eq <= 0) continue;
                        String name = parts[0].substring(0, eq).trim();
                        String value = parts[0].substring(eq + 1).trim();
                        if (value.isEmpty() || value.equalsIgnoreCase("deleted")) {
                            jar.remove(name);
                        } else {
                            jar.put(name, value);
                        }
                    }
                }
            }
        }

        String cookieHeader(URL url) {
            String host = url.getHost().toLowerCase();
            Map<String, String> jar = cookiesByHost.get(host);
            if (jar == null || jar.isEmpty()) return null;
            StringBuilder sb = new StringBuilder();
            for (Map.Entry<String, String> e : jar.entrySet()) {
                if (sb.length() > 0) sb.append("; ");
                sb.append(e.getKey()).append('=').append(e.getValue());
            }
            return sb.toString();
        }

        void setCookie(String host, String name, String value) {
            cookiesByHost.computeIfAbsent(host.toLowerCase(), k -> new HashMap<>()).put(name, value);
        }

        JSONObject exportCookies(String host) throws Exception {
            JSONObject out = new JSONObject();
            Map<String, String> jar = cookiesByHost.get(host.toLowerCase());
            if (jar != null) {
                for (Map.Entry<String, String> e : jar.entrySet()) {
                    if (e.getKey().equals("MoodleSession") || e.getKey().equals("MOODLEID1_") || e.getKey().equals("HAX")) {
                        out.put(e.getKey(), e.getValue());
                    }
                }
            }
            return out;
        }

        private String readBody(HttpURLConnection conn) throws Exception {
            InputStream is = conn.getResponseCode() >= 400 ? conn.getErrorStream() : conn.getInputStream();
            if (is == null) return "";
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) != -1) {
                baos.write(buf, 0, n);
            }
            is.close();
            return baos.toString(StandardCharsets.UTF_8.name());
        }

        HttpResp request(String method, String urlStr, String contentType, String body) throws Exception {
            String currentUrl = urlStr;
            String currentMethod = method;
            String currentBody = body;
            String currentCT = contentType;

            for (int hop = 0; hop < 12; hop++) {
                URL url = new URL(currentUrl);
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setInstanceFollowRedirects(false);
                conn.setConnectTimeout(25000);
                conn.setReadTimeout(45000);
                conn.setRequestMethod(currentMethod);
                conn.setRequestProperty("User-Agent", USER_AGENT);
                conn.setRequestProperty("Accept", "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8");
                String ch = cookieHeader(url);
                if (ch != null) conn.setRequestProperty("Cookie", ch);

                if (currentBody != null && (currentMethod.equals("POST") || currentMethod.equals("PUT"))) {
                    conn.setDoOutput(true);
                    if (currentCT != null) conn.setRequestProperty("Content-Type", currentCT);
                    byte[] bytes = currentBody.getBytes(StandardCharsets.UTF_8);
                    conn.setRequestProperty("Content-Length", String.valueOf(bytes.length));
                    try (OutputStream os = conn.getOutputStream()) {
                        os.write(bytes);
                    }
                }

                int code = conn.getResponseCode();
                storeCookies(url, conn.getHeaderFields());

                if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                    String loc = conn.getHeaderField("Location");
                    conn.disconnect();
                    if (loc == null || loc.isEmpty()) break;
                    URL resolved = new URL(url, loc);
                    currentUrl = resolved.toString();
                    if (code != 307 && code != 308) {
                        currentMethod = "GET";
                        currentBody = null;
                        currentCT = null;
                    }
                    continue;
                }

                HttpResp resp = new HttpResp();
                resp.code = code;
                resp.finalUrl = currentUrl;
                resp.body = readBody(conn);
                conn.disconnect();
                return resp;
            }
            throw new Exception("Too many redirects while connecting to AUT LMS.");
        }

        HttpResp get(String url) throws Exception {
            return request("GET", url, null, null);
        }

        HttpResp postForm(String url, Map<String, String> data) throws Exception {
            StringBuilder sb = new StringBuilder();
            for (Map.Entry<String, String> e : data.entrySet()) {
                if (sb.length() > 0) sb.append('&');
                sb.append(URLEncoder.encode(e.getKey(), "UTF-8"));
                sb.append('=');
                sb.append(URLEncoder.encode(e.getValue() == null ? "" : e.getValue(), "UTF-8"));
            }
            return request("POST", url, "application/x-www-form-urlencoded", sb.toString());
        }

        HttpResp postJson(String url, String json) throws Exception {
            return request("POST", url, "application/json", json);
        }
    }

    private static String checkChallenge(String html) {
        String lower = html.toLowerCase();
        if (lower.contains("recaptcha") || lower.contains("hcaptcha") || lower.contains("cf-turnstile") || lower.contains("name=\"captcha\"")) {
            return "CAPTCHA challenge detected on AUT login page. Please complete verification in a browser.";
        }
        if (lower.contains("name=\"otp\"") || lower.contains("name=\"totp\"") || lower.contains("کد تایید") || lower.contains("رمز یکبار مصرف")) {
            return "MFA / One-Time Password (OTP) verification is required by AUT SSO.";
        }
        return null;
    }

    private static String unescapeHtml(String s) {
        if (s == null) return "";
        return s.replace("&amp;", "&")
                .replace("&#38;", "&")
                .replace("&lt;", "<")
                .replace("&gt;", ">")
                .replace("&quot;", "\"")
                .replace("&#39;", "'")
                .replace("&nbsp;", " ")
                .replace("&zwnj;", "\u200c");
    }

    private static String stripHtml(String raw) {
        if (raw == null || raw.isEmpty()) return "";
        String t = unescapeHtml(raw);
        t = t.replaceAll("(?is)<script[^>]*>.*?</script>", " ");
        t = t.replaceAll("(?is)<style[^>]*>.*?</style>", " ");
        t = t.replaceAll("(?i)<br\\s*/?>", "\n");
        t = t.replaceAll("(?i)</p>|</div>|</li>|</tr>", "\n");
        t = t.replaceAll("<[^>]+>", " ");
        t = unescapeHtml(t);
        t = t.replaceAll("[ \\t\\r\\f]+", " ");
        t = t.replaceAll("\\n\\s*\\n+", "\n\n");
        return t.trim();
    }

    private static String cleanEventTitle(String raw) {
        String t = unescapeHtml(raw == null ? "" : raw).trim();
        t = t.replaceAll("^موعد\\s+(.+?)\\s+سر\\s+رسیده\\s+است$", "$1");
        t = t.replaceAll("^(.+?)\\s+باید\\s+تکمیل\\s+شده\\s+باشد$", "$1");
        t = t.replaceAll("(?i)^(.+?)\\s+is\\s+due$", "$1");
        t = t.replaceAll("(?i)^(.+?)\\s+closes$", "$1");
        return t.trim();
    }

    private static String extractCourseCode(String shortname, int cid) {
        Matcher m = Pattern.compile("(\\d{5,8})").matcher(shortname == null ? "" : shortname);
        if (m.find()) return "AUT-" + m.group(1);
        if (shortname != null && !shortname.isEmpty()) {
            return shortname.length() > 24 ? shortname.substring(0, 24) : shortname;
        }
        return "AUT-" + cid;
    }

    private static String detectTaskType(String title, String mod) {
        String t = (title == null ? "" : title).toLowerCase();
        if ("quiz".equals(mod) || t.contains("quiz") || t.contains("کوییز")) return "quiz";
        if (t.contains("exam") || t.contains("midterm") || t.contains("final") || t.contains("امتحان")) return "exam";
        if (t.contains("project") || t.contains("پروژه")) return "project";
        if (t.contains("lab") || t.contains("آزمایش") || t.contains("کارگاه")) return "lab";
        return "assignment";
    }

    private static String colorFor(String key) {
        return PALETTE[Math.abs(key.hashCode()) % PALETTE.length];
    }

    private static String extractIntro(String pageHtml) {
        // Match Moodle activity description / #intro container cleanly
        Matcher m = Pattern.compile("(?is)id=[\"']intro[\"'][^>]*>(.*?)</div>\\s*(?:<div|<section|</div)").matcher(pageHtml);
        if (m.find()) {
            String txt = stripHtml(m.group(1));
            if (!txt.isEmpty()) return txt;
        }
        Matcher m2 = Pattern.compile("(?is)class=[\"'][^\"']*activity-description[^\"']*[\"'][^>]*>(.*?)</div>").matcher(pageHtml);
        if (m2.find()) {
            String txt = stripHtml(m2.group(1));
            if (!txt.isEmpty()) return txt;
        }
        return "";
    }

    private static JSONArray extractAttachments(String pageHtml) throws Exception {
        JSONArray arr = new JSONArray();
        Set<String> seen = new HashSet<>();
        Matcher m = Pattern.compile("(?is)<a[^>]+href=[\"']([^\"']*pluginfile\\.php[^\"']*)[\"'][^>]*>(.*?)</a>").matcher(pageHtml);
        while (m.find()) {
            String href = unescapeHtml(m.group(1));
            String name = stripHtml(m.group(2));
            if (href.contains("assign") && !name.isEmpty() && seen.add(href)) {
                JSONObject att = new JSONObject();
                att.put("name", name);
                att.put("url", href);
                att.put("size_bytes", 0);
                att.put("mime_type", "");
                arr.put(att);
            }
        }
        return arr;
    }

    private static JSObject fetchAll(SimpleSession session, String base, String initialHtml) throws Exception {
        String html = initialHtml;
        if (html == null || !html.contains("\"sesskey\"")) {
            HttpResp my = session.get(base + "/my/");
            if (my.finalUrl.contains("login/index.php") || my.finalUrl.contains("cas/login")) {
                throw new Exception("AUTH_EXPIRED:Your AUT session expired. Please sign in again.");
            }
            html = my.body;
        }

        Matcher skm = Pattern.compile("\"sesskey\"\\s*:\\s*\"([^\"]+)\"").matcher(html);
        if (!skm.find()) {
            throw new Exception("AUTH_EXPIRED:Unable to obtain AUT Moodle sesskey. Please sign in again.");
        }
        String sesskey = skm.group(1);

        // Extract student initials/name
        String displayName = "";
        Matcher nm = Pattern.compile("(?is)class=[\"'][^\"']*usertext[^\"']*[\"'][^>]*>(.*?)</").matcher(html);
        if (nm.find()) displayName = stripHtml(nm.group(1));
        if (displayName.isEmpty()) {
            Matcher nm2 = Pattern.compile("(?is)class=[\"'][^\"']*userinitials[^\"']*[\"'][^>]*>(.*?)</").matcher(html);
            if (nm2.find()) displayName = stripHtml(nm2.group(1));
        }

        // 1) Fetch courses via Moodle AJAX API
        JSONArray courseReq = new JSONArray().put(new JSONObject()
                .put("index", 0)
                .put("methodname", "core_course_get_enrolled_courses_by_timeline_classification")
                .put("args", new JSONObject()
                        .put("offset", 0)
                        .put("limit", 50)
                        .put("classification", "all")
                        .put("sort", "fullname")));
        HttpResp courseResp = session.postJson(
                base + "/lib/ajax/service.php?sesskey=" + URLEncoder.encode(sesskey, "UTF-8")
                        + "&info=core_course_get_enrolled_courses_by_timeline_classification",
                courseReq.toString());
        JSONArray cArr = new JSONArray(courseResp.body);
        JSONObject cFirst = cArr.getJSONObject(0);
        if (cFirst.optBoolean("error", false)) {
            throw new Exception("AUTH_EXPIRED:AUT Moodle session rejected AJAX request. Please sign in again.");
        }
        JSONArray rawCourses = cFirst.getJSONObject("data").optJSONArray("courses");
        if (rawCourses == null) rawCourses = new JSONArray();

        Map<String, JSONObject> coursesMap = new HashMap<>();
        for (int i = 0; i < rawCourses.length(); i++) {
            JSONObject c = rawCourses.getJSONObject(i);
            int cid = c.getInt("id");
            String extId = "moodle_course_" + cid;
            String fullname = unescapeHtml(c.optString("fullname", c.optString("shortname", "Course " + cid))).trim();
            String shortname = unescapeHtml(c.optString("shortname", "")).trim();
            JSONObject nc = new JSONObject();
            nc.put("external_id", extId);
            nc.put("code", extractCourseCode(shortname, cid));
            nc.put("title", fullname);
            nc.put("color", colorFor(extId));
            nc.put("lms_url", c.optString("viewurl", base + "/course/view.php?id=" + cid));
            coursesMap.put(extId, nc);
        }

        // 2) Fetch timeline assignments/deadlines (limitnum MUST be 1..50!)
        long nowSec = System.currentTimeMillis() / 1000L;
        JSONArray evReq = new JSONArray().put(new JSONObject()
                .put("index", 0)
                .put("methodname", "core_calendar_get_action_events_by_timesort")
                .put("args", new JSONObject()
                        .put("limitnum", 50)
                        .put("timesortfrom", nowSec - 86400L * 45L)
                        .put("limittononsuspendedevents", true)));
        HttpResp evResp = session.postJson(
                base + "/lib/ajax/service.php?sesskey=" + URLEncoder.encode(sesskey, "UTF-8")
                        + "&info=core_calendar_get_action_events_by_timesort",
                evReq.toString());
        JSONArray eArr = new JSONArray(evResp.body);
        JSONObject eFirst = eArr.getJSONObject(0);
        JSONArray rawEvents = (!eFirst.optBoolean("error", false) && eFirst.has("data"))
                ? eFirst.getJSONObject("data").optJSONArray("events")
                : new JSONArray();
        if (rawEvents == null) rawEvents = new JSONArray();

        JSArray assignments = new JSArray();
        Set<String> seenExt = new HashSet<>();
        Set<String> activeCourseExts = new HashSet<>();

        for (int i = 0; i < rawEvents.length(); i++) {
            JSONObject ev = rawEvents.getJSONObject(i);
            String mod = ev.optString("modulename", "assign");
            String instance = ev.optString("instance", ev.optString("id", String.valueOf(i)));
            String extId = "moodle_" + mod + "_" + instance;
            if (!seenExt.add(extId)) continue;

            JSONObject cInfo = ev.optJSONObject("course");
            int cid = cInfo != null ? cInfo.optInt("id", 0) : 0;
            String courseExt = cid > 0 ? "moodle_course_" + cid : "moodle_course_general";
            activeCourseExts.add(courseExt);
            if (cid > 0 && !coursesMap.containsKey(courseExt)) {
                String cFull = unescapeHtml(cInfo.optString("fullname", "Course " + cid)).trim();
                String cShort = unescapeHtml(cInfo.optString("shortname", "")).trim();
                JSONObject nc = new JSONObject();
                nc.put("external_id", courseExt);
                nc.put("code", extractCourseCode(cShort, cid));
                nc.put("title", cFull);
                nc.put("color", colorFor(courseExt));
                nc.put("lms_url", cInfo.optString("viewurl", base + "/course/view.php?id=" + cid));
                coursesMap.put(courseExt, nc);
            }

            String rawTitle = ev.optString("activityname", ev.optString("name", "Task " + instance));
            String title = cleanEventTitle(rawTitle);
            long dueSec = ev.optLong("timesort", ev.optLong("timestart", 0));
            boolean overdue = ev.optBoolean("overdue", false) || (dueSec > 0 && dueSec < nowSec);
            String desc = stripHtml(ev.optString("description", ""));
            String url = ev.optString("url", "");
            if (url.isEmpty() && ev.optJSONObject("action") != null) {
                url = ev.getJSONObject("action").optString("url", "");
            }

            JSONArray attachments = new JSONArray();
            // 3) Enrich full description & attachments from assignment page
            if (url.contains("/mod/assign/")) {
                try {
                    HttpResp pr = session.get(url);
                    if (pr.code == 200 && !pr.finalUrl.contains("login/index.php")) {
                        String fullDesc = extractIntro(pr.body);
                        if (!fullDesc.isEmpty() && fullDesc.length() > desc.length()) desc = fullDesc;
                        attachments = extractAttachments(pr.body);
                    }
                } catch (Exception ignored) {
                }
            }

            JSObject na = new JSObject();
            na.put("external_id", extId);
            na.put("course_external_id", courseExt);
            na.put("title", title);
            na.put("description", desc);
            na.put("task_type", detectTaskType(title, mod));
            na.put("deadline_ts", dueSec > 0 ? dueSec : JSONObject.NULL);
            na.put("status", overdue ? "overdue" : "pending");
            na.put("lms_url", url);
            na.put("attachments", attachments);
            assignments.put(na);
        }

        // 4) Filter out obvious past-semester courses (14031, 14032, 14041, 14042) unless they have an active task
        JSArray coursesOut = new JSArray();
        for (JSONObject c : coursesMap.values()) {
            String code = c.optString("code", "");
            String ext = c.optString("external_id", "");
            boolean isOld = code.equals("AUT-14031") || code.equals("AUT-14032")
                    || code.equals("AUT-14041") || code.equals("AUT-14042");
            if (!isOld || activeCourseExts.contains(ext)) {
                coursesOut.put(c);
            }
        }

        JSObject result = new JSObject();
        result.put("display_name", displayName);
        result.put("courses", coursesOut);
        result.put("assignments", assignments);
        result.put("cookies", session.exportCookies(new URL(base).getHost()));
        return result;
    }

    @PluginMethod
    public void loginAndSync(PluginCall call) {
        String username = call.getString("username", "").trim();
        String password = call.getString("password", "");
        String base = call.getString("baseUrl", DEFAULT_BASE).replaceAll("/+$", "");
        String casBase = call.getString("casUrl", DEFAULT_CAS);

        if (username.isEmpty() || password.isEmpty()) {
            call.reject("AUT username and password are required.");
            return;
        }

        executor.execute(() -> {
            try {
                SimpleSession session = new SimpleSession();
                String serviceUrl = base + "/login/index.php?authCASattras=CASattras";
                String casUrl = casBase + "?service=" + URLEncoder.encode(serviceUrl, "UTF-8");

                HttpResp entry = session.get(casUrl);
                String ch1 = checkChallenge(entry.body);
                if (ch1 != null) {
                    call.reject("CHALLENGE_REQUIRED:" + ch1);
                    return;
                }

                String initialHtml = "";
                if (entry.finalUrl.contains("courses.aut.ac.ir") && entry.body.contains("login/logout.php")) {
                    initialHtml = entry.body;
                } else {
                    // Extract CAS form action & hidden inputs
                    Matcher fm = Pattern.compile("(?is)<form([^>]*)>(.*?)</form>").matcher(entry.body);
                    if (!fm.find()) {
                        call.reject("Unable to locate login form on accounts.aut.ac.ir.");
                        return;
                    }
                    String formAttrs = fm.group(1);
                    String formInner = fm.group(2);
                    String action = entry.finalUrl;
                    Matcher am = Pattern.compile("(?i)action=[\"']([^\"']*)[\"']").matcher(formAttrs);
                    if (am.find() && !am.group(1).isEmpty()) {
                        action = new URL(new URL(entry.finalUrl), unescapeHtml(am.group(1))).toString();
                    }

                    Map<String, String> payload = new HashMap<>();
                    Matcher im = Pattern.compile("(?is)<input([^>]+)>").matcher(formInner);
                    while (im.find()) {
                        String attrs = im.group(1);
                        Matcher nm = Pattern.compile("(?i)name=[\"']([^\"']+)[\"']").matcher(attrs);
                        if (!nm.find()) continue;
                        String name = nm.group(1);
                        Matcher vm = Pattern.compile("(?i)value=[\"']([^\"']*)[\"']").matcher(attrs);
                        payload.put(name, vm.find() ? unescapeHtml(vm.group(1)) : "");
                    }
                    payload.put("username", username);
                    payload.put("password", password);
                    if (!payload.containsKey("_eventId") || payload.get("_eventId").isEmpty()) {
                        payload.put("_eventId", "submit");
                    }

                    HttpResp postResp = session.postForm(action, payload);
                    String ch2 = checkChallenge(postResp.body);
                    if (ch2 != null) {
                        call.reject("CHALLENGE_REQUIRED:" + ch2);
                        return;
                    }
                    if (postResp.finalUrl.contains("cas/login") && postResp.body.contains("name=\"password\"")) {
                        call.reject("Invalid AUT username or password (ورود ناموفق بود).");
                        return;
                    }
                    if (postResp.finalUrl.contains("login/index.php")) {
                        call.reject("AUT CAS/SSO returned to Moodle login screen. Check your credentials.");
                        return;
                    }
                    initialHtml = postResp.body;
                }

                JSObject data = fetchAll(session, base, initialHtml);
                call.resolve(data);
            } catch (Exception e) {
                call.reject(e.getMessage() != null ? e.getMessage() : "Connection error while syncing with courses.aut.ac.ir.");
            }
        });
    }

    @PluginMethod
    public void syncWithCookies(PluginCall call) {
        String base = call.getString("baseUrl", DEFAULT_BASE).replaceAll("/+$", "");
        JSObject cookies = call.getObject("cookies", new JSObject());
        executor.execute(() -> {
            try {
                SimpleSession session = new SimpleSession();
                String host = new URL(base).getHost();
                java.util.Iterator<String> it = cookies.keys();
                while (it.hasNext()) {
                    String k = it.next();
                    String v = cookies.getString(k, "");
                    if (!v.isEmpty()) session.setCookie(host, k, v);
                }
                JSObject data = fetchAll(session, base, "");
                call.resolve(data);
            } catch (Exception e) {
                call.reject(e.getMessage() != null ? e.getMessage() : "Session sync failed.");
            }
        });
    }
}
