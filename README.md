# LocalWorkflow 5

Windows tools for indexing local projects, finding symbols and references, keeping diagnostics short, and optionally asking a local model for a draft. The command-line router is written in Python. A Rust library accelerates inventory and activity reporting, and a separate native executable provides the tray and file watcher.

## Try it locally

Use a Windows x64 machine with Python 3.14. Run the commands from this directory. Choose a small code folder you trust outside this checkout.

```powershell
py -3.14 -I -B flow.py --help
py -3.14 -I -B flow.py brief C:\Projects\Example
py -3.14 -I -B flow.py find C:\Projects\Example "search term"
```

The example settings load automatically if no local settings exist. To customise them, copy `settings.example.json` to `settings.json`. Point `engine` and `model` at your own compatible local executable and model using absolute paths. Optional project aliases go in `profiles.json` as a mapping from a project name to an object containing a `path`. Only index folders you own or may inspect. Local state and user configuration are ignored by Git.

## Optional native components

Use a current stable Rust MSVC toolchain with Visual C++ build tools and the Windows SDK.

```powershell
cargo test --locked --manifest-path rust/Cargo.toml
cargo build --locked --release --manifest-path rust/Cargo.toml
Copy-Item -LiteralPath rust/target/release/lw5.dll -Destination activation/
Copy-Item -LiteralPath rust/target/release/LocalWorkflowMonitor.exe -Destination activation/
```

The Python CLI can use its fallback when the native DLL is missing. The tray and native watcher expect the full application layout under the Windows local application data folder. Building this checkout does not install a monitor or configure startup. In PowerShell set `$env:LW_V4_FALLBACK='1'` to exercise Python-only behaviour. The optional Desktop Commander performance display stays idle until `LW_COMMANDER_ENTRY` points to the absolute path of its local `@wonderwhy-er/desktop-commander/dist/index.js` entry point.

## Tests and optional dependencies

Run `py -3.14 -B -m unittest discover` from the repository root. The full integration suite also needs locally provisioned tools. Output compaction expects Tokrim 1.27.0 with the digest in `trim.py`. The C# and structural tests use the external tools referenced in `lenses.py` and `v4source.py`. The PowerShell checks use Pester and ScriptAnalyzer. See `flow.py status` for dependency availability. Third-party binaries and model weights are excluded. The [Tokrim notice](Tokrim-LICENSE.txt) is retained.

## What stays on the machine

The catalog, run history, chat activity, diagnostics, optional command logs and local configuration can contain private text and paths. Keep them out of source control. The local dashboard and optional tray can read local session labels. Usage import defaults to off in this snapshot. Use the command runner only for non-sensitive output. Project-specific test harnesses, private build paths, aliases, hooks, live settings and install backups are omitted. The generic project checks and optional pinned Unity build path remain available. No project-wide public licence is granted by this private snapshot.
