//! Windows-native workflow services. No user source or prompts in the activity ledger.
use rusqlite::{params, Connection, OpenFlags};
use serde_json::{json, Value as V};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, HashSet},
    ffi::{c_char, CStr, CString},
    fs,
    os::windows::fs::MetadataExt,
    path::{Path, PathBuf},
    ptr,
    time::{SystemTime, UNIX_EPOCH},
};
use windows_sys::Win32::{
    Foundation::*,
    System::{Threading::*, Time::SystemTimeToTzSpecificLocalTime},
};
type Any<T> = Result<T, Box<dyn std::error::Error>>;
pub const VERSION: u32 = 5;
pub fn now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}
pub fn clock(ts: f64) -> String {
    let t = ((ts + 11644473600.0) * 10000000.0) as u64;
    let ft = FILETIME {
        dwLowDateTime: t as u32,
        dwHighDateTime: (t >> 32) as u32,
    };
    let (mut utc, mut local) = (SYSTEMTIME::default(), SYSTEMTIME::default());
    unsafe {
        windows_sys::Win32::System::Time::FileTimeToSystemTime(&ft, &mut utc);
        SystemTimeToTzSpecificLocalTime(ptr::null(), &utc, &mut local);
    }
    format!(
        "{:02}:{:02}:{:02}",
        local.wHour, local.wMinute, local.wSecond
    )
}
fn alive(id: u32) -> bool {
    unsafe {
        let h = OpenProcess(0x100000, 0, id);
        if h.is_null() {
            return false;
        }
        let ok = WaitForSingleObject(h, 0) == WAIT_TIMEOUT;
        CloseHandle(h);
        ok
    }
}
fn db(p: &Path, write: bool) -> Any<Connection> {
    let c = if write {
        Connection::open(p)?
    } else {
        Connection::open_with_flags(p, OpenFlags::SQLITE_OPEN_READ_ONLY)?
    };
    c.busy_timeout(std::time::Duration::from_millis(300))?;
    Ok(c)
}
fn receipt(v: &V) -> Any<V> {
    let path = Path::new(v["db"].as_str().ok_or("db")?);
    fs::create_dir_all(path.parent().ok_or("folder")?)?;
    let mut c = db(path, true)?;
    let t = c.transaction()?;
    let op = v["op"].as_str().ok_or("action")?;
    if op.len() > 30 || !op.chars().all(|c| c.is_ascii_lowercase() || c == '-') {
        return Err("invalid op".into());
    }
    let pid = std::process::id();
    if v["method"] == "begin" {
        let key = v["chat"].as_str().ok_or("chat")?;
        if !key.is_empty() && (key.len() != 24 || !key.chars().all(|c| c.is_ascii_hexdigit())) {
            return Err("invalid key".into());
        }
        t.execute_batch("CREATE TABLE IF NOT EXISTS actions(id integer primary key,stamp real,chat text,op text,ms integer,rc integer,hit integer,pid integer,raw integer,sent integer);CREATE TABLE IF NOT EXISTS estimates(id integer primary key,saved_us integer);")?;
        let ts = now();
        t.execute(
            "insert into actions values(null,?,?,?,0,null,0,?,0,0)",
            params![ts, key, op, pid],
        )?;
        let id = t.last_insert_rowid();
        if id % 50 == 1 {
            t.execute("delete from actions where stamp<?", [ts - 604800.])?;
            t.execute(
                "delete from estimates where id not in (select id from actions)",
                [],
            )?;
        }
        t.commit()?;
        return Ok(json!(id));
    }
    let int = |k: &str| v[k].as_i64().unwrap_or(0);
    let id = int("id");
    let rc = int("rc");
    let hit = int("hit");
    let n = t.execute(
        "update actions set stamp=?,op=?,ms=?,rc=?,hit=?,raw=?,sent=? where id=? and pid=?",
        params![
            now(),
            op,
            int("ms"),
            rc,
            hit,
            int("raw"),
            int("sent"),
            id,
            pid
        ],
    )?;
    if n == 1 && rc == 0 && hit != 0 {
        if let Some(us) = v["saved_us"].as_i64() {
            t.execute(
                "insert or replace into estimates values(?,?)",
                params![id, us],
            )?;
        }
    }
    t.commit()?;
    Ok(json!(n))
}
fn meta(m: &fs::Metadata) -> (String, u64) {
    let ns = (m.last_write_time() as i128 - 116444736000000000i128) * 100;
    (format!("{ns}/{}", m.len()), m.len())
}
fn files(v: &V) -> Any<V> {
    let mut result = Vec::new();
    if let Some(paths) = v["paths"].as_array() {
        let wanted: HashSet<PathBuf> = paths
            .iter()
            .filter_map(|s| s.as_str().map(PathBuf::from))
            .collect();
        let dirs: HashSet<&Path> = wanted.iter().filter_map(|p| p.parent()).collect();
        let mut batch = BTreeMap::new();
        for dir in dirs {
            for entry in fs::read_dir(dir)? {
                let e = entry?;
                if wanted.contains(&e.path()) {
                    batch.insert(e.path(), e.metadata()?);
                }
            }
        }
        for name in paths {
            let path = Path::new(name.as_str().ok_or("path")?);
            let m = batch.get(path).ok_or("missing source")?;
            if !m.is_file() || m.file_attributes() & 1024 != 0 {
                return Err("non-regular".into());
            }
            result.push(json!(meta(&m)))
        }
    } else {
        let base = PathBuf::from(v["base"].as_str().ok_or("root")?);
        let excluded: HashSet<String> = serde_json::from_value(v["skip"].clone())?;
        let types: HashSet<String> = serde_json::from_value(v["types"].clone())?;
        let privacy = regex::Regex::new(
            r"(?i)(?:^|[_. -])(secrets?|private[_-]?key|passwords?|credentials?|cookies?|access[_-]?token|api[_-]?key|auth[_-]?data|\.env)(?:[_. -]|$)",
        )?;
        let mut stack = vec![base.clone()];
        while let Some(dir) = stack.pop() {
            let mut entries = fs::read_dir(&dir)?.collect::<Result<Vec<_>, _>>()?;
            entries.sort_by_cached_key(|e| e.file_name().to_string_lossy().to_string());
            let mut children = vec![];
            for e in entries {
                let s = e
                    .file_name()
                    .into_string()
                    .map_err(|_| "invalid filename")?;
                let lower = s.to_lowercase();
                if [".", "~", "__pycache__", "backup-", "node_modules"]
                    .iter()
                    .any(|p| lower.starts_with(p))
                    || excluded.contains(&lower)
                    || privacy.is_match(&lower)
                {
                    continue;
                }
                let m = e.metadata()?;
                if m.file_attributes() & 1024 != 0 {
                    continue;
                }
                if m.is_dir() {
                    children.push(e.path());
                    continue;
                }
                if !m.is_file() || m.len() == 0 || m.len() > 2_000_000 {
                    continue;
                }
                if lower != "manifest.json"
                    && !types.contains(lower.rsplit('.').next().unwrap_or(""))
                {
                    continue;
                }
                let path = e.path();
                let rel = path
                    .strip_prefix(&base)?
                    .to_str()
                    .ok_or("path")?
                    .replace('\\', "/");
                let (sig, size) = meta(&m);
                result.push(json!([rel, path, sig, size]));
                if result.len() > 25000 {
                    return Err("size".into());
                }
            }
            stack.extend(children.into_iter().rev());
        }
    }
    Ok(V::Array(result))
}
fn comma(n: i64) -> String {
    let s = n.unsigned_abs().to_string();
    let mut out = String::new();
    if n < 0 {
        out.push('-')
    }
    for (i, c) in s.chars().enumerate() {
        if i > 0 && (s.len() - i) % 3 == 0 {
            out.push(',')
        }
        out.push(c)
    }
    out
}
fn median(t: &mut [i64]) -> i64 {
    t.sort_unstable();
    let n = t.len();
    if n == 0 {
        0
    } else {
        ((t[(n - 1) / 2] + t[n / 2]) as f64 / 2.).round_ties_even() as i64
    }
}
fn duration(us: i64) -> String {
    let x = us.unsigned_abs() as f64;
    if x == 0. {
        "0 ms".into()
    } else if x < 1000. {
        "<1 ms".into()
    } else if x < 1e6 {
        format!("{:.0} ms", x / 1e3)
    } else if x < 6e7 {
        format!("{:.2} s", x / 1e6)
    } else {
        format!("{:.1} min", x / 6e7)
    }
}
fn label_key(s: &str) -> String {
    format!("{:x}", Sha256::digest(s.to_lowercase().as_bytes()))[..24].to_string()
}
fn labels(index: &Path, groups: &BTreeMap<String, Vec<Action>>) -> BTreeMap<String, String> {
    use std::io::{BufRead, BufReader};
    let mut map = BTreeMap::new();
    if index.is_symlink() || groups.is_empty() {
        return map;
    }
    if let Ok(f) = fs::File::open(index) {
        let url = regex::Regex::new(r"https?://([^/?#\s]+)([^?#\s]*)[?#]\S+").unwrap();
        for line in BufReader::new(f).lines().map_while(Result::ok) {
            if let Ok(v) = serde_json::from_str::<V>(&line) {
                if let (Some(id), Some(s)) = (v["id"].as_str(), v["thread_name"].as_str()) {
                    let key = label_key(id);
                    if !groups.contains_key(&key) {
                        continue;
                    }
                    let name = s.split_whitespace().collect::<Vec<_>>().join(" ");
                    let name: String = url
                        .replace_all(&name, "$1$2")
                        .chars()
                        .filter(|c| {
                            !c.is_control()
                                && !matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}')
                        })
                        .take(104)
                        .collect();
                    if !name.is_empty() {
                        map.insert(key, name);
                    }
                }
            }
        }
    }
    map
}
struct Action {
    ts: f64,
    op: String,
    ms: i64,
    rc: Option<i64>,
    hit: i64,
    raw: i64,
    sent: i64,
    us: Option<i64>,
}
fn describe(key: &str, name: &str, g: &[Action]) -> V {
    let startup = g.iter().find(|r| r.op == "startup");
    let jobs: Vec<_> = g.iter().filter(|r| r.op != "startup").collect();
    let running = jobs.iter().copied().find(|r| r.rc.is_none());
    let latest = running
        .or_else(|| jobs.first().copied())
        .or(startup)
        .unwrap();
    let state = if running.is_some() {
        "Running"
    } else if latest.rc.unwrap_or(0) != 0 || startup.and_then(|r| r.rc).unwrap_or(0) != 0 {
        "Review"
    } else if !jobs.is_empty() {
        "Used"
    } else {
        "Checked"
    };
    let (mut raw, mut sent, mut bytes, mut us, mut timed, mut hit, mut done) =
        (0i64, 0i64, 0, 0i64, 0, 0i64, 0);
    let mut checks = vec![];
    for r in &jobs {
        if r.rc != Some(0) {
            continue;
        }
        done += 1;
        if r.raw > 0 {
            raw += r.raw;
            sent += r.sent;
            bytes += 1
        }
        if let Some(x) = r.us {
            us += x;
            timed += 1
        }
        if matches!(
            r.op.as_str(),
            "calls" | "structure" | "symbol" | "refs" | "context" | "outline"
        ) {
            hit += r.hit;
            checks.push(r.ms)
        }
    }
    let tokens = if bytes > 0 {
        Some(((raw - sent) as f64 / 4.).round_ties_even() as i64)
    } else {
        None
    };
    let tok = tokens
        .map(|n| {
            format!(
                "~{} tokens {}",
                comma(n.abs()),
                if n < 0 { "extra" } else { "saved" }
            )
        })
        .unwrap_or_else(|| "Tokens —".into());
    let sec = if timed > 0 {
        format!(
            "~{} {}",
            duration(us),
            if us >= 0 { "saved" } else { "slower" }
        )
    } else {
        "Time —".to_string()
    };
    let mut stats = vec![if jobs.is_empty() {
        "Startup check only".to_string()
    } else {
        format!("{done} successful")
    }];
    if !checks.is_empty() {
        stats.push(format!("{} ms median", comma(median(&mut checks))));
        stats.push(format!("{hit}/{} cached", checks.len()))
    }
    if raw > 0
        && jobs
            .iter()
            .filter(|r| r.rc == Some(0))
            .all(|r| matches!(r.op.as_str(), "run" | "compact"))
    {
        stats.push(format!(
            "{:.0}% {}",
            100. * (raw - sent).abs() as f64 / raw as f64,
            if raw >= sent { "smaller" } else { "larger" }
        ))
    }
    if let Some(s) = startup {
        if !jobs.is_empty() {
            stats.push(if s.rc == Some(0) {
                "Check passed".into()
            } else {
                "Check failed".into()
            })
        }
    }
    json!({"tag":key.chars().take(6).collect::<String>(),"name":name,"state":state,"op":latest.op,"stamp":clock(latest.ts),"sort":latest.ts,"detail":stats.join("   ·   "),"tokens":tokens,"saved_us":if timed>0{Some(us)}else{None},"tokenLabel":tok,"timeLabel":sec,"savings":format!("{tok}     ·     {sec}"),"basis":format!("{bytes} measured output{} · {timed} timed cache hit{}",if bytes==1{""}else{"s"},if timed==1{""}else{"s"})})
}
fn chat_data(path: &Path, index: &Path, ts: f64) -> Any<(Vec<V>, usize)> {
    if !path.exists() {
        return Ok((vec![], 0));
    }
    let c = db(path, false)?;
    let mut groups: BTreeMap<String, Vec<Action>> = BTreeMap::new();
    let mut anon = 0;
    let mut s=c.prepare("SELECT a.chat,a.stamp,a.op,a.ms,a.rc,a.hit,a.pid,a.raw,a.sent,e.saved_us FROM actions a LEFT JOIN estimates e ON a.id=e.id WHERE stamp BETWEEN ? AND ? ORDER BY stamp DESC,a.id DESC")?;
    let mut rows = s.query([ts - 86400., ts])?;
    while let Some(row) = rows.next()? {
        let rc: Option<i64> = row.get(4)?;
        if rc.is_none() && !alive(row.get(6)?) {
            continue;
        }
        let key: String = row.get(0)?;
        if key.is_empty() {
            anon += 1;
            continue;
        }
        if key.len() != 24 || !key.chars().all(|c| c.is_ascii_hexdigit()) {
            continue;
        }
        let op: String = row.get(2)?;
        if !op.chars().all(|c| c.is_ascii_lowercase() || c == '-') {
            continue;
        }
        groups.entry(key).or_default().push(Action {
            op,
            rc,
            ts: row.get(1)?,
            ms: row.get(3)?,
            hit: row.get(5)?,
            raw: row.get(7)?,
            sent: row.get(8)?,
            us: row.get(9)?,
        });
    }
    let names = labels(index, &groups);
    let mut result: Vec<V> = groups
        .iter()
        .map(|(key, g)| {
            describe(
                key,
                names.get(key).map(|s| s.as_str()).unwrap_or("Unnamed chat"),
                g,
            )
        })
        .collect();
    result.sort_by(|a, b| {
        (b["state"] == "Running")
            .cmp(&(a["state"] == "Running"))
            .then_with(|| {
                b["sort"]
                    .as_f64()
                    .partial_cmp(&a["sort"].as_f64())
                    .unwrap_or(std::cmp::Ordering::Equal)
            })
    });
    Ok((result, anon))
}
pub fn report(base: &Path, index: &Path, ts: f64) -> V {
    let mut o = json!({"chats":[],"anonymous":0,"speed":"—","cache":"—","saving":"—","detail":"No measured lookups","trim":"No compressed output recorded","warning":"","engine":"Rust v5"});
    match chat_data(&base.join("v4/chat-activity.sqlite"), index, ts) {
        Ok((rows, n)) => {
            o["chats"] = json!(rows);
            o["anonymous"] = json!(n)
        }
        Err(_) => o["warning"] = json!("Chat history unavailable"),
    }
    let stats = || -> Any<Vec<(i64, i64)>> {
        let c = db(&base.join("catalog.sqlite"), false)?;
        let mut s=c.prepare("select stamp,ms,hit from activity4 where op in ('calls','structure') and rc=0 union all select stamp,round(seconds*1000),cached from events where state='ok' and action in ('calls','structure','refs','symbol','outline','context') order by stamp desc limit 100")?;
        let mut r = s.query([])?;
        let mut data = vec![];
        while let Some(x) = r.next()? {
            data.push((x.get::<_, f64>(1)? as i64, x.get(2)?))
        }
        Ok(data)
    };
    if let Ok(samples) = stats() {
        let n = samples.len();
        if n > 0 {
            let mut times = samples.iter().map(|t| t.0).collect::<Vec<_>>();
            let hits: i64 = samples.iter().map(|t| t.1).sum();
            o["speed"] = json!(format!("{} ms", comma(median(&mut times))));
            o["cache"] = json!(format!("{:.0}%", 100. * hits as f64 / n as f64));
            o["detail"] = json!(format!(
                "{hits} cache hits in {n} recent lookups   ·   p95 {} ms",
                comma(times[(95 * n - 1) / 100])
            ));
        }
    } else {
        o["detail"] = json!("Lookup statistics unavailable")
    }
    if let Ok(c) = db(&base.join("trim.sqlite"), false) {
        if let Ok((n, a, b)) =
            c.query_row("select sum(n),sum(raw),sum(sent) from runs", [], |row| {
                Ok((
                    row.get::<_, i64>(0)?,
                    row.get::<_, i64>(1)?,
                    row.get::<_, i64>(2)?,
                ))
            })
        {
            if a > 0 {
                o["saving"] = json!(format!("{:.1}%", 100. * (a - b) as f64 / a as f64));
                o["trim"] = json!(format!(
                    "{} bytes saved over {} outputs   ·   all time",
                    comma(a - b),
                    comma(n)
                ))
            }
        }
        if let Ok((pairs, net, missed)) = c.query_row(
            "select sum(pairs),sum(before-after-returned),sum(missed) from token_days",
            [],
            |r| {
                Ok((
                    r.get::<_, i64>(0)?,
                    r.get::<_, i64>(1)?,
                    r.get::<_, i64>(2)?,
                ))
            },
        ) {
            if pairs > 0 && missed == 0 {
                o["trim"] = json!(format!(
                    "{} {} tokens · {} measured outputs incl. recalls",
                    comma(net.saturating_abs()),
                    if net < 0 { "extra" } else { "fewer" },
                    comma(pairs)
                ));
            } else if missed > 0 {
                o["trim"] = json!("Token counts incomplete · see dashboard");
            }
        }
    } else {
        o["trim"] = json!("Output statistics unavailable")
    }
    o
}
// The vocabulary is compiled into the DLL. Never treat literal text in a build
// log (including special-token spellings) as tokenizer control instructions.
fn token_counts(v: &V) -> Any<V> {
    let rows = v["texts"].as_array().ok_or("texts")?;
    if rows.is_empty() || rows.len() > 2 {
        return Err("expected one or two strings".into());
    }
    let mut counts = Vec::with_capacity(rows.len());
    for row in rows {
        let text = row.as_str().ok_or("text")?;
        if text.len() > 1024 * 1024 || text.split_whitespace().any(|s| s.len() > 8192) {
            return Err("outside measurement limits".into());
        }
        let mut spaces = 0;
        for ch in text.chars() {
            spaces = if ch.is_whitespace() { spaces + 1 } else { 0 };
            if spaces > 8192 {
                return Err("long whitespace sequence".into());
            }
        }
        counts.push(
            tiktoken_rs::o200k_base_singleton()
                .encode_ordinary(text)
                .len(),
        );
    }
    Ok(json!(counts))
}
fn service(v: V) -> Any<V> {
    match v["method"].as_str() {
        Some("version") => Ok(json!(VERSION)),
        Some("count_o200k") => token_counts(&v),
        Some("begin" | "finish") => receipt(&v),
        Some("inventory") => files(&v),
        Some("report") => Ok(report(
            Path::new(v["base"].as_str().ok_or("base")?),
            Path::new(v["index"].as_str().ok_or("index")?),
            v["now"].as_f64().unwrap_or_else(now),
        )),
        _ => Err("unknown method".into()),
    }
}
/// # Safety
/// Caller supplies a readable NUL-terminated UTF-8 request and must release the response with lw_free.
#[no_mangle]
pub unsafe extern "C" fn lw_json(input: *const c_char) -> *mut c_char {
    if input.is_null() {
        return ptr::null_mut();
    }
    std::panic::catch_unwind(|| {
        let val = serde_json::from_slice(CStr::from_ptr(input).to_bytes()).ok()?;
        let result = service(val).ok()?;
        Some(CString::new(result.to_string()).ok()?.into_raw())
    })
    .ok()
    .flatten()
    .unwrap_or(ptr::null_mut())
}
/// # Safety
/// p must be a non-null result of lw_json, released exactly once.
#[no_mangle]
pub unsafe extern "C" fn lw_free(p: *mut c_char) {
    if !p.is_null() {
        drop(CString::from_raw(p))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn token_inputs() {
        assert_eq!(
            service(json!({"method":"count_o200k","texts":["hello world",""]})).unwrap(),
            json!([2, 0])
        );
        for bad in [
            json!([]),
            json!(["a", "b", "c"]),
            json!([0]),
            json!(["x".repeat(8193)]),
            json!([" ".repeat(8193)]),
        ] {
            assert!(service(json!({"method":"count_o200k","texts":bad})).is_err());
        }
    }
    #[test]
    fn measured_text_in_report() {
        let dir = std::env::temp_dir().join(format!("lw-report-{}-{}", std::process::id(), now()));
        fs::create_dir(&dir).unwrap();
        let path = dir.join("trim.sqlite");
        let conn = Connection::open(&path).unwrap();
        conn.execute_batch(
            "CREATE TABLE token_days(pairs,before,after,returned,missed);
            INSERT INTO token_days VALUES(1,100,10,110,0);",
        )
        .unwrap();
        let render = || report(&dir, &dir.join("no-index"), now())["trim"].to_string();
        assert!(render().contains("20 extra tokens"));
        conn.execute("UPDATE token_days SET missed=1", []).unwrap();
        assert!(render().contains("incomplete"));
        drop(conn);
        fs::remove_file(path).unwrap();
        fs::remove_dir(dir).unwrap();
    }
    #[test]
    fn numbers() {
        assert_eq!(comma(45123), "45,123");
        assert_eq!(comma(-900), "-900");
        assert_eq!(duration(12345), "12 ms");
        assert_eq!(median(&mut [3, 0, 4, 11]), 4)
    }
    #[test]
    fn savings() {
        let r = Action {
            ts: now(),
            op: "calls".into(),
            ms: 30,
            rc: Some(0),
            hit: 1,
            raw: 1200,
            sent: 200,
            us: Some(1234),
        };
        let d = describe("ab1234", "sample", &[r]);
        assert_eq!(d["tokens"], 250);
        assert_eq!(d["saved_us"], 1234);
        assert_eq!(d["state"], "Used");
    }
    #[test]
    fn no_credit() {
        let r = Action {
            ts: now(),
            op: "test".into(),
            ms: 100,
            rc: Some(1),
            hit: 0,
            raw: 1200,
            sent: 200,
            us: Some(1234),
        };
        let d = describe("ab1234", "sample", &[r]);
        assert_eq!(d["tokens"], V::Null);
        assert_eq!(d["saved_us"], V::Null);
        assert_eq!(d["state"], "Review");
    }
    #[test]
    fn rejects_bad_requests() {
        assert!(service(json!({"method":"unknown"})).is_err())
    }
}
