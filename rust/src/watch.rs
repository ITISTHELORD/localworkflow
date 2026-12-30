use std::{
    io::{self, Write},
    os::windows::ffi::OsStrExt,
    path::PathBuf,
    ptr::{null, null_mut},
    sync::mpsc::{self, RecvTimeoutError},
    thread,
    time::{Duration, Instant},
};
use windows_sys::Win32::{Foundation::*, Storage::FileSystem::*, System::Threading::*};
fn relevant(s: &str) -> bool {
    let s = s.to_lowercase();
    if s.split('\\').any(|p| {
        p.starts_with('.')
            || matches!(
                p,
                "node_modules"
                    | "obj"
                    | "bin"
                    | "vendor"
                    | "target"
                    | "temp"
                    | "library"
                    | "secrets"
                    | "private"
                    | "logs"
                    | "credentials"
            )
    }) {
        return false;
    }
    matches!(
        s.rsplit('.').next(),
        Some(
            "cs" | "shader"
                | "ps1"
                | "js"
                | "py"
                | "csproj"
                | "json"
                | "axaml"
                | "ts"
                | "rs"
                | "mjs"
                | "cjs"
                | "tsx"
                | "jsx"
                | "hlsl"
                | "rsp"
        )
    )
}
fn changed(buf: &[u32], size: usize) -> bool {
    let mut pos = 0;
    while pos + 12 <= size {
        let at = pos / 4;
        let next = buf[at] as usize;
        let n = buf[at + 2] as usize;
        if pos + n + 12 > size || n % 2 != 0 {
            return true;
        }
        let mut v = Vec::with_capacity(n / 2);
        for i in 0..n / 2 {
            let word = buf[at + 3 + i / 2];
            v.push((word >> (16 * (i % 2))) as u16)
        }
        if relevant(&String::from_utf16_lossy(&v)) {
            return true;
        }
        if next == 0 {
            break;
        }
        if next < 12 || next % 4 != 0 {
            return true;
        }
        pos += next;
    }
    size == 0
}
pub fn run(args: &[String]) -> Result<(), String> {
    let pid: u32 = args
        .first()
        .ok_or("parent")?
        .parse()
        .map_err(|_| "invalid parent")?;
    if !(2..=129).contains(&args.len()) {
        return Err("select 1–128 directories".into());
    }
    let parent = unsafe { OpenProcess(0x100000, 0, pid) };
    if parent.is_null() {
        return Err("unknown parent".into());
    }
    let (tx, rx) = mpsc::sync_channel::<u8>(512);
    for arg in &args[1..] {
        let folder = PathBuf::from(arg);
        if !folder.is_absolute() || !folder.is_dir() || arg.starts_with(r"\\") {
            return Err("local directories required".into());
        }
        let name = folder
            .as_os_str()
            .encode_wide()
            .chain([0])
            .collect::<Vec<_>>();
        let send = tx.clone();
        thread::spawn(move || unsafe {
            let h = CreateFileW(
                name.as_ptr(),
                FILE_LIST_DIRECTORY,
                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                null(),
                OPEN_EXISTING,
                FILE_FLAG_BACKUP_SEMANTICS,
                null_mut(),
            );
            if h == INVALID_HANDLE_VALUE {
                let _ = send.send(2);
                return;
            }
            let _ = send.send(0);
            let mut buf = vec![0u32; 16384];
            loop {
                let mut count = 0;
                if ReadDirectoryChangesW(
                    h,
                    buf.as_mut_ptr().cast(),
                    65536,
                    1,
                    FILE_NOTIFY_CHANGE_FILE_NAME
                        | FILE_NOTIFY_CHANGE_SIZE
                        | FILE_NOTIFY_CHANGE_LAST_WRITE
                        | FILE_NOTIFY_CHANGE_DIR_NAME,
                    &mut count,
                    null_mut(),
                    None,
                ) == 0
                {
                    let _ = send.send(2);
                    break;
                }
                if changed(&buf, count as usize) {
                    let _ = send.try_send(1);
                }
            }
            CloseHandle(h);
        });
    }
    drop(tx);
    let mut ready = 0;
    let mut at = None;
    let start = Instant::now();
    loop {
        if unsafe { WaitForSingleObject(parent, 0) } != WAIT_TIMEOUT {
            break;
        }
        match rx.recv_timeout(Duration::from_millis(100)) {
            Ok(0) => {
                ready += 1;
                if ready == args.len() - 1 {
                    println!("READY");
                    let _ = io::stdout().flush();
                }
            }
            Ok(1) => at = Some(Instant::now()),
            Ok(_) | Err(RecvTimeoutError::Disconnected) => {
                return Err("directory watch failed".into())
            }
            Err(RecvTimeoutError::Timeout) => {}
        }
        if ready != args.len() - 1 && start.elapsed() > Duration::from_secs(10) {
            return Err("watcher startup timeout".into());
        }
        if ready == args.len() - 1 && at.is_some_and(|t| t.elapsed() >= Duration::from_millis(400))
        {
            if writeln!(io::stdout(), "CHANGE")
                .and_then(|_| io::stdout().flush())
                .is_err()
            {
                break;
            }
            at = None;
        }
    }
    unsafe {
        CloseHandle(parent);
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    #[test]
    fn filters() {
        assert!(super::relevant(r"Source\Helpers.cs"));
        assert!(!super::relevant(r".git\file.cs"));
        assert!(!super::relevant(r"src\Bin\file.cs"));
        assert!(!super::relevant("out.log"));
    }
}
