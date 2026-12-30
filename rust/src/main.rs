#![windows_subsystem = "windows"]
mod panel;
mod perf;
mod watch;
use std::{env, path::PathBuf};
fn root() -> PathBuf {
    PathBuf::from(env::var_os("LOCALAPPDATA").unwrap()).join("LocalWorkflow")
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
