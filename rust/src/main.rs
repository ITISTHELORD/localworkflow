#![windows_subsystem = "windows"]
mod panel;
mod perf;
mod watch;
use std::{env, path::PathBuf};
fn root() -> PathBuf {
    if let Some(dir) = env::current_exe()
        .ok()
        .and_then(|p| p.parent()?.parent().map(PathBuf::from))
    {
        if dir.join("flow.py").is_file() && dir.join("activation/activate.py").is_file() {
            return dir;
        }
    }
    PathBuf::from(env::var_os("LOCALAPPDATA").unwrap()).join("LocalWorkflow")
}
fn python(console: bool) -> PathBuf {
    let exe = if console { "python.exe" } else { "pythonw.exe" };
    let bundled = root().join("runtime").join(exe);
    if bundled.is_file() {
        return bundled;
    }
    PathBuf::from(env::var_os("LOCALAPPDATA").unwrap())
        .join("Programs/Python/Python314")
        .join(exe)
}
fn index() -> PathBuf {
    PathBuf::from(env::var_os("USERPROFILE").unwrap()).join(".codex/session_index.jsonl")
}
fn report() -> serde_json::Value {
    lw5::report(&root().join("local"), &index(), lw5::now())
}
fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("--report") => println!("{}", report()),
        Some("--watch") => {
            if let Err(e) = watch::run(&args[1..]) {
                eprintln!("{e}");
                std::process::exit(2)
            }
        }
        Some("--probe") => {
            let ids = perf::servers().unwrap();
            let mut s = perf::Sample::default();
            s.refresh(&ids);
            println!("{} servers {} bytes", ids.len(), s.own)
        }
        Some("--test") => unsafe { panel::preview().unwrap() },
        None => unsafe {
            if panel::run().is_err() {
                std::process::exit(2)
            }
        },
        _ => std::process::exit(2),
    }
}
