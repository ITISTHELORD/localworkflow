use std::{collections::HashMap, mem::size_of, time::Instant};
use windows::{
    core::{w, BSTR},
    Win32::System::{Com::*, Variant::*, Wmi::*},
};
use windows_sys::Win32::{
    Foundation::*,
    System::{ProcessStatus::*, SystemInformation::*, Threading::*},
};
fn entry_path(input: &str) -> Option<String> {
    let path = std::path::Path::new(input);
    let normalized = input.replace('/', "\\").to_lowercase();
    (path.is_absolute() && normalized.ends_with(r"\@wonderwhy-er\desktop-commander\dist\index.js"))
        .then_some(normalized)
}
#[test]
fn filters_commander_entry() {
    assert!(entry_path("").is_none());
    assert!(entry_path("node_modules/@wonderwhy-er/desktop-commander/dist/index.js").is_none());
    assert!(entry_path("C:/tools/other/dist/index.js").is_none());
    assert!(entry_path("C:/tools/@wonderwhy-er/desktop-commander/dist/index.js").is_some());
}
pub fn servers() -> Result<Vec<u32>, String> {
    // Perf monitoring is optional. Do not query WMI without a configured local entry point.
    let Some(expected) = std::env::var("LW_COMMANDER_ENTRY").ok().and_then(|s| entry_path(&s)) else {
        return Ok(vec![]);
    };
    unsafe {
        CoInitializeEx(None, COINIT_MULTITHREADED)
            .ok()
            .map_err(|e| e.to_string())?;
        let result = discover(&expected).map_err(|e| e.to_string());
        CoUninitialize();
        result
    }
}
unsafe fn discover(expected: &str) -> windows::core::Result<Vec<u32>> {
    let l: IWbemLocator = CoCreateInstance(&WbemLocator, None, CLSCTX_INPROC_SERVER)?;
    let none = BSTR::default();
    let service = l.ConnectServer(
        &BSTR::from("ROOT\\CIMV2"),
        &none,
        &none,
        &none,
        0,
        &none,
        None,
    )?;
    // Use the current Windows identity for this local WMI proxy.
    CoSetProxyBlanket(
        &service,
        10,
        0,
        None,
        RPC_C_AUTHN_LEVEL_CALL,
        RPC_C_IMP_LEVEL_IMPERSONATE,
        None,
        EOAC_NONE,
    )?;
    let rows = service.ExecQuery(
        &BSTR::from("WQL"),
        &BSTR::from("SELECT ProcessId,CommandLine FROM Win32_Process WHERE Name='node.exe'"),
        WBEM_FLAG_FORWARD_ONLY | WBEM_FLAG_RETURN_IMMEDIATELY,
        None,
    )?;
    let mut ids = vec![];
    loop {
        let mut count = 0;
        let mut r = [None];
        rows.Next(2000, &mut r, &mut count).ok()?;
        let Some(row) = r[0].take() else { break };
        let mut v = VARIANT::default();
        let mut buf = vec![0u16; 32768];
        if row.Get(w!("CommandLine"), 0, &mut v, None, None).is_err() {
            continue;
        }
        let ok = VariantToString(&v, &mut buf).is_ok();
        let _ = VariantClear(&mut v);
        if !ok {
            continue;
        }
        let line =
            String::from_utf16_lossy(&buf[..buf.iter().position(|v| *v == 0).unwrap_or(buf.len())]);
        if !line.replace('/', "\\").to_lowercase().contains(expected) {
            continue;
        }
        row.Get(w!("ProcessId"), 0, &mut v, None, None)?;
        let pid = VariantToUInt32(&v);
        let _ = VariantClear(&mut v);
        ids.push(pid?);
    }
    Ok(ids)
}
fn ticks(t: FILETIME) -> u64 {
    (t.dwHighDateTime as u64) << 32 | t.dwLowDateTime as u64
}
unsafe fn usage(h: HANDLE) -> (u64, usize) {
    let mut ts = [FILETIME::default(); 4];
    let p = ts.as_mut_ptr();
    GetProcessTimes(h, p, p.add(1), p.add(2), p.add(3));
    let mut info = PROCESS_MEMORY_COUNTERS::default();
    K32GetProcessMemoryInfo(h, &mut info, size_of::<PROCESS_MEMORY_COUNTERS>() as u32);
    (ticks(ts[2]) + ticks(ts[3]), info.WorkingSetSize)
}
#[derive(Default, Clone)]
pub struct Sample {
    pub cpu: f64,
    pub ram: f64,
    pub total: f64,
    pub commander: usize,
    pub busy: f64,
    pub own: usize,
    last: Option<(u64, u64, Instant, HashMap<u32, u64>)>,
}
impl Sample {
    pub fn refresh(&mut self, ids: &[u32]) {
        unsafe {
            let mut mem = MEMORYSTATUSEX {
                dwLength: size_of::<MEMORYSTATUSEX>() as u32,
                ..Default::default()
            };
            GlobalMemoryStatusEx(&mut mem);
            self.total = mem.ullTotalPhys as f64 / 1073741824.;
            self.ram = self.total - mem.ullAvailPhys as f64 / 1073741824.;
            let (mut i, mut k, mut u) = (
                FILETIME::default(),
                FILETIME::default(),
                FILETIME::default(),
            );
            GetSystemTimes(&mut i, &mut k, &mut u);
            let total = ticks(k) + ticks(u);
            let idle = ticks(i);
            let mut current = HashMap::new();
            self.commander = 0;
            for id in ids {
                let h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, 0, *id);
                if !h.is_null() {
                    let (cpu, m) = usage(h);
                    CloseHandle(h);
                    self.commander += m;
                    current.insert(*id, cpu);
                }
            }
            self.own = usage(GetCurrentProcess()).1;
            if let Some((prev, old, at, last)) = &self.last {
                let delta = total.saturating_sub(*prev) as f64;
                if delta > 0. {
                    self.cpu =
                        (100. - 100. * (idle.saturating_sub(*old) as f64) / delta).clamp(0., 100.);
                }
                let change: u64 = current
                    .iter()
                    .map(|(pid, n)| n.saturating_sub(*last.get(pid).unwrap_or(n)))
                    .sum();
                self.busy = change as f64
                    / 100000.
                    / at.elapsed().as_secs_f64().max(0.01)
                    / std::thread::available_parallelism()
                        .map(|n| n.get())
                        .unwrap_or(1) as f64;
            }
            self.last = Some((total, idle, Instant::now(), current));
        }
    }
}
