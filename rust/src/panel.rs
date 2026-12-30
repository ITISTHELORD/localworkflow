use crate::{perf::Sample, report, root};
use serde_json::Value;
use std::{
    fs,
    mem::size_of,
    os::windows::process::CommandExt,
    process::Command,
    ptr::{null, null_mut},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex, OnceLock,
    },
    thread,
    time::{Duration, Instant},
};
use windows_sys::Win32::{
    Foundation::*,
    Graphics::{Dwm::*, Gdi::*},
    System::{LibraryLoader::GetModuleHandleW, Threading::*},
    UI::{HiDpi::*, Shell::*, WindowsAndMessaging::*},
};
const W: i32 = 520;
const H: i32 = 671;
const MSG: u32 = WM_APP + 12;
const REDRAW: u32 = WM_APP + 13;
const BG: u32 = 0x1d130d;
const CARD: u32 = 0x302318;
const TRACK: u32 = 0x4a3927;
const WHITE: u32 = 0xf9f4ed;
const MUTED: u32 = 0xd0bca8;
const TEAL: u32 = 0xc4e45e;
const BLUE: u32 = 0xfec189;
const WARN: u32 = 0x72bcff;
const RED: u32 = 0x7780ff;
fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}
fn px(v: i32) -> i32 {
    (v as f64 * *SCALE.get().unwrap_or(&1.)).round() as i32
}
static SCALE: OnceLock<f64> = OnceLock::new();
static MODEL: OnceLock<Arc<Mutex<Model>>> = OnceLock::new();
static VERIFY: AtomicBool = AtomicBool::new(true);
static TASKBAR: OnceLock<u32> = OnceLock::new();
fn lock() -> std::sync::MutexGuard<'static, Model> {
    MODEL
        .get()
        .unwrap()
        .lock()
        .unwrap_or_else(|e| e.into_inner())
}
#[derive(Default)]
struct Model {
    report: Value,
    s: Sample,
    ids: Option<Vec<u32>>,
    verified: Option<bool>,
    check: String,
    stamp: String,
    page: usize,
    hover: i32,
    icon: usize,
}
impl Model {
    fn color(&self) -> u32 {
        match (self.verified, self.ids.as_ref()) {
            (Some(false), _) => RED,
            (Some(true), Some(ids)) if !ids.is_empty() => TEAL,
            _ => WARN,
        }
    }
    fn connection(&self) -> String {
        match &self.ids {
            Some(v) if !v.is_empty() => format!("Running    /    {} local processes", v.len()),
            Some(_) => "Idle".into(),
            None => "Checking local processes".into(),
        }
    }
    fn status(&self) -> String {
        match self.verified {
            Some(true) => "Workflow verified",
            Some(false) => "Check required",
            None => "Verifying workflow…",
        }
        .into()
    }
    fn val(&self, k: &str) -> &str {
        self.report[k].as_str().unwrap_or("—")
    }
    fn count(&self) -> usize {
        self.report["chats"]
            .as_array()
            .map(|a| a.len())
            .unwrap_or_default()
    }
    fn update(&mut self, v: Value) {
        self.report = v;
        if self.page >= self.count() {
            self.page = 0
        }
    }
}
struct Canvas(HDC);
impl Canvas {
    unsafe fn rect(&self, x: i32, y: i32, w: i32, h: i32, color: u32) {
        let brush = CreateSolidBrush(color);
        let r = RECT {
            left: px(x),
            top: px(y),
            right: px(x + w),
            bottom: px(y + h),
        };
        FillRect(self.0, &r, brush);
        DeleteObject(brush);
    }
    unsafe fn text(
        &self,
        x: i32,
        y: i32,
        w: i32,
        h: i32,
        s: &str,
        size: i32,
        color: u32,
        bold: bool,
        align: u32,
    ) {
        let font = CreateFontW(
            -px(size),
            0,
            0,
            0,
            if bold { 650 } else { 400 },
            0,
            0,
            0,
            1,
            0,
            0,
            5,
            0,
            wide("Segoe UI").as_ptr(),
        );
        let old = SelectObject(self.0, font);
        SetBkMode(self.0, TRANSPARENT as i32);
        SetTextColor(self.0, color);
        let mut r = RECT {
            left: px(x),
            top: px(y),
            right: px(x + w),
            bottom: px(y + h),
        };
        let mut text = wide(s);
        DrawTextW(
            self.0,
            text.as_mut_ptr(),
            -1,
            &mut r,
            DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS | DT_NOPREFIX | align,
        );
        SelectObject(self.0, old);
        DeleteObject(font);
    }
    unsafe fn line(&self, x: i32, y: i32, w: i32, s: &str, size: i32, color: u32, bold: bool) {
        self.text(x, y, w, size + 7, s, size, color, bold, 0)
    }
    unsafe fn button(&self, x: i32, y: i32, w: i32, h: i32, t: &str, primary: bool, focus: bool) {
        self.rect(
            x,
            y,
            w,
            h,
            if primary {
                if focus {
                    0xdbf583
                } else {
                    TEAL
                }
            } else if focus {
                0x67513a
            } else {
                TRACK
            },
        );
        self.text(
            x,
            y,
            w,
            h,
            t,
            14,
            if primary { BG } else { WHITE },
            true,
            DT_CENTER,
        );
    }
    unsafe fn draw(&self, m: &Model) {
        self.rect(0, 0, W, H, BG);
        self.line(20, 10, 285, "LocalWorkflow", 25, WHITE, true);
        self.text(
            290,
            10,
            210,
            32,
            &format!("v5    /    Rust + Python"),
            13,
            TEAL,
            true,
            DT_RIGHT,
        );
        for (y, h) in [(55, 71), (136, 125), (271, 123), (404, 193)] {
            self.rect(18, y, 484, h, CARD);
        }
        self.rect(18, 55, 4, 71, m.color());
        self.line(35, 65, 257, &m.status(), 17, m.color(), true);
        self.text(273, 64, 211, 25, &m.check, 13, MUTED, false, DT_RIGHT);
        self.line(
            35,
            94,
            452,
            &format!("Desktop Commander    ·    {}", m.connection()),
            14,
            MUTED,
            false,
        );
        let s = &m.s;
        for (x, label, value, ratio, color) in [
            (
                35,
                "SYSTEM CPU",
                format!("{:.1}%", s.cpu),
                s.cpu / 100.,
                TEAL,
            ),
            (
                275,
                "SYSTEM MEMORY",
                format!("{:.1} / {:.1} GB", s.ram, s.total),
                s.ram / s.total.max(1.),
                BLUE,
            ),
        ] {
            self.line(x, 146, 209, label, 12, MUTED, true);
            self.line(x, 168, 209, &value, 21, WHITE, true);
            self.rect(x, 204, 209, 5, TRACK);
            self.rect(x, 204, (209. * ratio.clamp(0., 1.)) as i32, 5, color);
        }
        self.line(
            35,
            224,
            310,
            &format!(
                "Commander   {} MB   /   {:.1}% CPU",
                s.commander / 1048576,
                s.busy
            ),
            13,
            WHITE,
            true,
        );
        self.text(
            342,
            223,
            142,
            22,
            &format!("Tray   {} MB", s.own / 1048576),
            13,
            MUTED,
            false,
            DT_RIGHT,
        );
        for (x, w, t, key, c) in [
            (35, 164, "LOOKUP MEDIAN", "speed", WHITE),
            (207, 130, "CACHE HITS", "cache", BLUE),
            (348, 140, "OUTPUT SAVED", "saving", TEAL),
        ] {
            self.line(x, 280, w, t, 12, MUTED, true);
            self.line(x, 301, w, m.val(key), 21, c, true);
        }
        self.line(35, 340, 450, m.val("detail"), 13, MUTED, false);
        self.line(35, 362, 451, m.val("trim"), 13, MUTED, false);
        let count = m.count();
        let pages = if count == 0 {
            String::new()
        } else {
            format!(
                "     {}–{} of {}",
                m.page + 1,
                (m.page + 2).min(count),
                count
            )
        };
        self.line(
            35,
            414,
            358,
            &format!("Chats   /   last 24 hours{pages}"),
            15,
            WHITE,
            true,
        );
        if count > 2 {
            self.button(409, 411, 34, 26, "‹", false, m.hover == 4);
            self.button(450, 411, 34, 26, "›", false, m.hover == 5);
        }
        if count == 0 {
            self.line(
                35,
                458,
                439,
                "No chat-linked commands yet.",
                14,
                MUTED,
                false,
            );
        }
        for i in 0..2 {
            let row = &m.report["chats"][m.page + i];
            if row.is_null() {
                continue;
            }
            let get = |k: &str| row[k].as_str().unwrap_or("");
            let y = 444 + i as i32 * 65;
            let state = get("state");
            self.line(
                35,
                y,
                72,
                state,
                13,
                match state {
                    "Review" => WARN,
                    "Checked" => BLUE,
                    _ => TEAL,
                },
                true,
            );
            let name = get("name")
                .trim_start_matches("https://")
                .trim_start_matches("github.com/");
            self.line(109, y, 231, name, 13, WHITE, true);
            self.text(
                342,
                y,
                142,
                20,
                &format!("{}   {}", get("op"), get("stamp")),
                12,
                MUTED,
                false,
                DT_RIGHT,
            );
            self.line(35, y + 19, 450, get("detail"), 12, MUTED, false);
            self.line(35, y + 37, 450, get("savings"), 13, BLUE, true);
        }
        let warn = m.report["warning"].as_str().unwrap_or_default();
        let note = if warn.is_empty() {
            format!(
                "{} operations without a chat ID   ·   Checked = startup only",
                m.report["anonymous"].as_u64().unwrap_or(0)
            )
        } else {
            warn.into()
        };
        self.line(35, 574, 455, &note, 12, MUTED, false);
        for (x, w, name, id) in [
            (18, 144, "Dashboard", 1),
            (170, 187, "Commander console", 2),
            (365, 137, "Verify", 3),
        ] {
            self.button(x, 607, w, 37, name, id == 1, m.hover == id)
        }
        let foot = match m.hover {
            6 | 7 | 8 | 9 => {
                let r = &m.report["chats"][m.page + ((m.hover - 6) / 2) as usize];
                r[if m.hover % 2 == 0 { "name" } else { "basis" }]
                    .as_str()
                    .unwrap_or_default()
                    .into()
            }
            10 => "Output savings measure UTF-8 bytes, not account usage.".into(),
            _ => format!("Live every 2 seconds while open     ·     {}", m.stamp),
        };
        self.text(20, 647, 480, 21, &foot, 12, MUTED, false, DT_CENTER);
    }
}
unsafe fn hit(x: i32, y: i32) -> i32 {
    if (607..644).contains(&y) {
        for (a, b, i) in [(18, 162, 1), (170, 357, 2), (365, 502, 3)] {
            if (a..b).contains(&x) {
                return i;
            }
        }
    }
    if (411..437).contains(&y) && lock().count() > 2 {
        if (409..443).contains(&x) {
            return 4;
        }
        if (450..484).contains(&x) {
            return 5;
        }
    }
    if (444..574).contains(&y) {
        return 6 + (y - 444) / 65 * 2 + ((y - 444) % 65 >= 37) as i32;
    }
    if (271..394).contains(&y) {
        return 10;
    }
    0
}
unsafe fn icon(dot: u32) -> HICON {
    let mut px = [0u32; 32 * 32];
    let mask = [0u8; 128];
    for y in 0..32i32 {
        for x in 0..32i32 {
            let mut p = if (x - 15).pow(2) + (y - 15).pow(2) < 224 {
                0xff096e72
            } else {
                0
            };
            if ((y - 15).abs() + x - 14).abs() <= 2 && x >= 6 && x < 16
                || (16..=23).contains(&x) && (15..=17).contains(&y)
            {
                p = 0xffffffff
            }
            let d = (x - 25).pow(2) + (y - 25).pow(2);
            if d < 50 {
                p = 0xff0d131e
            }
            if d < 32 {
                p = 0xff000000 | (dot & 255) << 16 | (dot & 0xff00) | dot >> 16
            }
            px[(y * 32 + x) as usize] = p;
        }
    }
    CreateIcon(null_mut(), 32, 32, 1, 32, mask.as_ptr(), px.as_ptr().cast())
}
unsafe fn tray(hwnd: HWND, msg: u32) {
    let mut n = NOTIFYICONDATAW::default();
    n.cbSize = size_of::<NOTIFYICONDATAW>() as u32;
    n.hWnd = hwnd;
    n.uID = 1;
    let mut m = lock();
    let old = m.icon as HICON;
    if msg != NIM_DELETE {
        n.uFlags = NIF_ICON | NIF_TIP | NIF_MESSAGE;
        n.uCallbackMessage = MSG;
        n.hIcon = icon(m.color());
        m.icon = n.hIcon as usize;
        let tip = wide(&format!(
            "LocalWorkflow v5 | {} | Commander {}",
            m.status(),
            m.connection()
        ));
        for (dst, src) in n.szTip.iter_mut().zip(tip) {
            *dst = src
        }
    }
    Shell_NotifyIconW(msg, &n);
    if !old.is_null() {
        DestroyIcon(old);
    }
}
fn launch(console: bool) {
    let mut command = if console {
        Command::new(
            root()
                .parent()
                .unwrap()
                .join("Programs/Python/Python314/python.exe"),
        )
    } else {
        Command::new(
            root()
                .parent()
                .unwrap()
                .join("Programs/Python/Python314/pythonw.exe"),
        )
    };
    command.args(["-I", "-B"]).current_dir(root());
    if console {
        command
            .arg(root().join("activation/commander.py"))
            .creation_flags(0x10);
    } else {
        command
            .arg(root().join("activation/activate.py"))
            .arg("open")
            .creation_flags(0x08000000);
    }
    let _ = command.spawn();
}
unsafe fn action(h: HWND, id: i32) {
    match id {
        1 => launch(false),
        2 => launch(true),
        3 => {
            VERIFY.store(true, Ordering::Relaxed);
            lock().check = "Checking…".into();
        }
        4 => {
            let mut m = lock();
            m.page = m.page.saturating_sub(2)
        }
        5 => {
            let mut m = lock();
            if m.page + 2 < m.count() {
                m.page += 2
            }
        }
        11 => {
            DestroyWindow(h);
            return;
        }
        12 => reveal(h),
        _ => {}
    }
    InvalidateRect(h, null(), 0);
}
unsafe fn reveal(h: HWND) {
    let mut p = POINT::default();
    GetCursorPos(&mut p);
    let mut mon = MONITORINFO {
        cbSize: size_of::<MONITORINFO>() as u32,
        ..Default::default()
    };
    GetMonitorInfoW(MonitorFromPoint(p, MONITOR_DEFAULTTONEAREST), &mut mon);
    let mut r = RECT::default();
    GetWindowRect(h, &mut r);
    SetWindowPos(
        h,
        null_mut(),
        (mon.rcWork.right - (r.right - r.left) - 10).max(mon.rcWork.left),
        (mon.rcWork.bottom - (r.bottom - r.top) - 10).max(mon.rcWork.top),
        0,
        0,
        SWP_NOSIZE | SWP_SHOWWINDOW,
    );
    SetForegroundWindow(h);
    InvalidateRect(h, null(), 0);
}
unsafe fn menu(h: HWND) {
    let popup = CreatePopupMenu();
    let mut p = POINT::default();
    GetCursorPos(&mut p);
    for (i, t) in [
        (12, "Performance"),
        (3, "Verify now"),
        (1, "Open dashboard"),
        (2, "Commander console"),
        (11, "Exit monitor"),
    ] {
        AppendMenuW(popup, MF_STRING, i, wide(t).as_ptr());
    }
    SetForegroundWindow(h);
    let i = TrackPopupMenu(
        popup,
        TPM_RETURNCMD | TPM_RIGHTBUTTON,
        p.x,
        p.y,
        0,
        h,
        null(),
    );
    DestroyMenu(popup);
    if i == 3 {
        reveal(h)
    }
    action(h, i);
}
unsafe extern "system" fn proc(h: HWND, msg: u32, wp: WPARAM, lp: LPARAM) -> LRESULT {
    if msg != 0 && TASKBAR.get() == Some(&msg) {
        tray(h, NIM_ADD);
        return 0;
    }
    match msg {
        WM_CLOSE => {
            ShowWindow(h, SW_HIDE);
        }
        WM_DESTROY => {
            tray(h, NIM_DELETE);
            PostQuitMessage(0);
        }
        WM_ERASEBKGND => return 1,
        WM_PAINT => {
            let mut ps = PAINTSTRUCT::default();
            let dc = BeginPaint(h, &mut ps);
            let back = CreateCompatibleDC(dc);
            let bmp = CreateCompatibleBitmap(dc, px(W), px(H));
            let prev = SelectObject(back, bmp);
            Canvas(back).draw(&lock());
            BitBlt(dc, 0, 0, px(W), px(H), back, 0, 0, SRCCOPY);
            SelectObject(back, prev);
            DeleteObject(bmp);
            DeleteDC(back);
            EndPaint(h, &ps);
        }
        WM_MOUSEMOVE | WM_LBUTTONUP => {
            let x = (lp & 65535) as i32 * W / px(W);
            let y = ((lp >> 16) & 65535) as i32 * H / px(H);
            let id = hit(x, y);
            if msg == WM_LBUTTONUP {
                action(h, id)
            } else {
                let mut m = lock();
                if m.hover != id {
                    m.hover = id;
                    InvalidateRect(h, null(), 0);
                }
                if (1..=5).contains(&id) {
                    SetCursor(LoadCursorW(null_mut(), IDC_HAND));
                }
            }
        }
        WM_KEYDOWN => match wp {
            27 => {
                ShowWindow(h, SW_HIDE);
            }
            37 => action(h, 4),
            39 => action(h, 5),
            68 => action(h, 1),
            67 => action(h, 2),
            86 => action(h, 3),
            _ => {}
        },
        MSG => match lp as u32 {
            WM_LBUTTONUP => {
                if IsWindowVisible(h) != 0 && GetForegroundWindow() == h {
                    ShowWindow(h, SW_HIDE);
                } else {
                    reveal(h)
                }
            }
            WM_RBUTTONUP => menu(h),
            _ => {}
        },
        REDRAW => {
            if wp != 0 {
                tray(h, NIM_MODIFY)
            }
            if IsWindowVisible(h) != 0 {
                InvalidateRect(h, null(), 0);
            }
        }
        _ => return DefWindowProcW(h, msg, wp, lp),
    }
    0
}
fn probe() -> bool {
    let py = root()
        .parent()
        .unwrap()
        .join("Programs/Python/Python314/python.exe");
    Command::new(py)
        .args(["-I", "-B"])
        .arg(root().join("activation/activate.py"))
        .arg("health")
        .creation_flags(0x08000000)
        .output()
        .is_ok_and(|r| r.status.success() && r.stdout.starts_with(b"LocalWorkflow v5 verified"))
}
fn worker(h: usize, quit: usize) {
    let h = h as HWND;
    let mut verify = None;
    let mut servers = None;
    let mut sampled = None;
    let mut stats = None;
    let mut last = None;
    let mut visible = false;
    let due = |v: Option<Instant>, s: u64| v.is_none_or(|t| t.elapsed() >= Duration::from_secs(s));
    loop {
        let showing = unsafe { IsWindowVisible(h) != 0 };
        let open = showing && !visible;
        visible = showing;
        let mut notify = false;
        let mut paint = false;
        if due(servers, 60) || open {
            let ids = crate::perf::servers().ok();
            let mut m = lock();
            notify = m.ids != ids;
            m.ids = ids;
            servers = Some(Instant::now());
        }
        if VERIFY.swap(false, Ordering::Relaxed) || (open && due(verify, 300)) {
            let ok = probe();
            let mut m = lock();
            m.verified = Some(ok);
            m.check = format!("Checked {}", lw5::clock(lw5::now()));
            verify = Some(Instant::now());
            notify = true;
        }
        if notify {
            let m = lock();
            let text = format!(
                "LocalWorkflow v5 | {} | Commander {}\n{}\nRust monitor",
                m.status(),
                m.connection(),
                m.check
            );
            let _ = fs::write(root().join("local/v4/monitor-status.txt"), text);
        }
        if showing && (open || due(sampled, 2)) {
            let mut m = lock();
            let ids = m.ids.clone().unwrap_or_default();
            m.s.refresh(&ids);
            m.stamp = lw5::clock(lw5::now());
            sampled = Some(Instant::now());
            paint = true;
        }
        if showing && (open || due(stats, 2)) {
            let stamp = fs::metadata(root().join("local/v4/chat-activity.sqlite"))
                .and_then(|x| x.modified())
                .ok();
            if open || stamp != last || due(stats, 60) {
                let v = report();
                lock().update(v);
                last = stamp;
                stats = Some(Instant::now());
                paint = true
            }
        }
        if notify || paint {
            unsafe {
                PostMessageW(h, REDRAW, notify as usize, 0);
            }
        }
        if unsafe { WaitForSingleObject(quit as HANDLE, if showing { 250 } else { 500 }) }
            == WAIT_OBJECT_0
        {
            unsafe {
                PostMessageW(h, WM_APP + 14, 0, 0);
            }
            break;
        }
    }
}
pub unsafe fn run() -> Result<(), String> {
    let singleton = CreateMutexW(null(), 0, wide(r"Local\LocalWorkflow4TrayMonitor").as_ptr());
    if singleton.is_null() {
        return Err("mutex".into());
    }
    if GetLastError() == ERROR_ALREADY_EXISTS {
        CloseHandle(singleton);
        return Ok(());
    }
    let quit = CreateEventW(
        null(),
        0,
        0,
        wide(r"Local\LocalWorkflow5MonitorExit").as_ptr(),
    );
    if quit.is_null() {
        return Err("event".into());
    }
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_SYSTEM_AWARE);
    let scale = (GetDpiForSystem() as f64 / 96.)
        .min((GetSystemMetrics(SM_CYFULLSCREEN) - 34) as f64 / H as f64)
        .max(0.65);
    let _ = SCALE.set(scale);
    let _ = MODEL.set(Arc::new(Mutex::new(Model::default())));
    let _ = TASKBAR.set(RegisterWindowMessageW(wide("TaskbarCreated").as_ptr()));
    let name = wide("LocalWorkflow5Panel");
    let inst = GetModuleHandleW(null());
    let class = WNDCLASSW {
        lpfnWndProc: Some(proc),
        hInstance: inst,
        hCursor: LoadCursorW(null_mut(), IDC_ARROW),
        lpszClassName: name.as_ptr(),
        ..Default::default()
    };
    if RegisterClassW(&class) == 0 {
        return Err("class".into());
    }
    let style = WS_CAPTION | WS_SYSMENU;
    let mut r = RECT {
        left: 0,
        top: 0,
        right: px(W),
        bottom: px(H),
    };
    AdjustWindowRectEx(&mut r, style, 0, WS_EX_TOOLWINDOW);
    let h = CreateWindowExW(
        WS_EX_TOOLWINDOW,
        name.as_ptr(),
        wide("LocalWorkflow Monitor").as_ptr(),
        style,
        0,
        0,
        r.right - r.left,
        r.bottom - r.top,
        null_mut(),
        null_mut(),
        inst,
        null(),
    );
    if h.is_null() {
        return Err("window".into());
    }
    let dark = 1i32;
    DwmSetWindowAttribute(h, 20, (&dark as *const i32).cast(), 4);
    tray(h, NIM_ADD);
    let (a, b) = (h as usize, quit as usize);
    thread::spawn(move || worker(a, b));
    let mut msg = MSG::default();
    while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
        if msg.message == WM_APP + 14 {
            DestroyWindow(h);
            continue;
        }
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    CloseHandle(singleton);
    Ok(())
}
pub unsafe fn preview() -> Result<(), String> {
    let mut m = Model::default();
    m.ids = crate::perf::servers().ok();
    m.s.refresh(&m.ids.clone().unwrap_or_default());
    m.verified = Some(probe());
    m.check = format!("Checked {}", lw5::clock(lw5::now()));
    m.stamp = lw5::clock(lw5::now());
    m.update(report());
    thread::sleep(Duration::from_millis(330));
    m.s.refresh(&m.ids.clone().unwrap_or_default());
    let screen = GetDC(null_mut());
    let dc = CreateCompatibleDC(screen);
    let mut bi = BITMAPINFO::default();
    bi.bmiHeader = BITMAPINFOHEADER {
        biSize: 40,
        biWidth: W,
        biHeight: H,
        biPlanes: 1,
        biBitCount: 32,
        biCompression: BI_RGB,
        ..Default::default()
    };
    let mut bits = null_mut();
    let bmp = CreateDIBSection(screen, &bi, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
    if bits.is_null() {
        return Err("pixel buffer".into());
    }
    let old = SelectObject(dc, bmp);
    Canvas(dc).draw(&m);
    GdiFlush();
    let len = (W * H * 4) as u32;
    let mut bytes = Vec::new();
    bytes.extend(b"BM");
    bytes.extend((54 + len).to_le_bytes());
    bytes.extend([0; 4]);
    bytes.extend(54u32.to_le_bytes());
    bytes.extend_from_slice(std::slice::from_raw_parts(
        (&bi.bmiHeader as *const BITMAPINFOHEADER).cast::<u8>(),
        40,
    ));
    bytes.extend_from_slice(std::slice::from_raw_parts(bits.cast::<u8>(), len as usize));
    SelectObject(dc, old);
    DeleteObject(bmp);
    DeleteDC(dc);
    ReleaseDC(null_mut(), screen);
    fs::write("monitor-v5.bmp", bytes).map_err(|e| e.to_string())?;
    println!(
        "{} | {} | {} chats | {} bytes",
        m.status(),
        m.connection(),
        m.count(),
        m.s.own
    );
    Ok(())
}
