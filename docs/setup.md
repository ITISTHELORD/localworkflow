# Setup and troubleshooting

[LocalWorkflow](../README.md) · [Benchmarks](benchmarks.md)

## Windows setup wizard

Look under [Releases](https://github.com/ITISTHELORD/localworkflow/releases) for the Windows x64 setup. The unsigned installer uses the Windows .NET Framework 4.8 runtime. For a source-only distribution, use the manual instructions below or [build the wizard](release.md).

1. Compare the SHA-256 printed by `Get-FileHash -LiteralPath .\LocalWorkflow-Setup-5.1.0-x64.exe` with the release checksum. If it differs, stop. Check that the release and executable came from the expected project. Windows may warn about the unsigned publisher.
2. Run setup from your own Windows account. Choose a parent folder on a local fixed drive. Setup creates a **new** `LocalWorkflow-5.1.0` folder. The default parent is `%LOCALAPPDATA%\Programs`.
3. Leave both choices off to count tokens only on demand and skip the desktop shortcut. The optional shortcut opens the local dashboard. The token meter adds CPU time. It does not import Codex usage.
4. Choose **Install**. Setup verifies the embedded files and tests a temporary project. Choose **Open quick start** for an offline comparison or **Open folder** for the CLI.

The installation includes its own Python runtime, Rust library and monitor. It makes no PATH, global Python, startup, Codex or system-wide changes. The monitor is started manually. No model or external formatter is required. Double-click `LocalWorkflow.cmd` to refresh the dashboard.

**Upgrade or removal.** Keep the previous folder until you have tested the new one. Reinstalling into an existing version folder is refused. Review your settings before migrating them. To remove an isolated installation, exit its monitor and close any jobs, save any personal files you need, then remove its versioned folder and the optional desktop shortcut. Remove any project guidance you added by hand. Indexes and recovered logs are inside that versioned folder.

## CLI and configuration

Python 3.14 on Windows x64 is the primary environment. The example configuration loads when no local configuration exists. To use your own settings, copy the example files only when the corresponding local files are absent.

~~~powershell
if (!(Test-Path -LiteralPath settings.json)) { Copy-Item -LiteralPath settings.example.json -Destination settings.json }
if (!(Test-Path -LiteralPath profiles.json)) { Copy-Item -LiteralPath profiles.example.json -Destination profiles.json }
py -3.14 -I -B flow.py status
~~~

For a local model, set `engine` and `model` to absolute paths for a compatible executable and GGUF file. Check your RAM and VRAM limits. For project aliases, the matching entry in `profiles.json` can look like this.

~~~json
{
  "Example": { "path": "C:\\Projects\\Example" }
}
~~~

Do not index a whole user profile. Pick a source directory, check the project revision and review any configured test actions before running them.

## Rust library and monitor

Install stable Rust with MSVC, Visual Studio C++ Build Tools and a Windows SDK. Run the following in a fresh checkout. The paths assume Cargo's default target directory.

~~~powershell
cargo test --locked --release --manifest-path rust/Cargo.toml
cargo build --locked --release --manifest-path rust/Cargo.toml
Copy-Item -LiteralPath rust/target/release/lw5.dll -Destination activation/
Copy-Item -LiteralPath rust/target/release/LocalWorkflowMonitor.exe -Destination activation/
~~~

The CLI can use the library directly from this checkout. To compare the fallback manually, set `$env:LW_V4_FALLBACK = '1'` for that PowerShell session. Clear it with `Remove-Item Env:LW_V4_FALLBACK` before measuring the native backend.

The monitor looks for `flow.py` and `activation/activate.py` next to its installation and prefers the bundled runtime. Run it from the activation folder. A loose monitor outside that layout can fall back to `%LOCALAPPDATA%\LocalWorkflow`. Only one tray monitor can run at a time. No watcher or login job is installed. The optional Desktop Commander meter looks for a configured `LW_COMMANDER_ENTRY` ending in `@wonderwhy-er\desktop-commander\dist\index.js`.

![Native monitor showing a sample environment with optional dependencies absent](images/monitor.png)

*Example of the monitor with generated chat activity and an incomplete local setup. “Check required” means one or more optional checks still need attention. Use `flow.py status` to identify the missing tools. CPU and memory figures are a single UI snapshot.*

## Optional integrations

| Component | Expected location or check |
| --- | --- |
| Tokrim 1.27.0 | `tkr.exe` at the root. [trim.py](../trim.py) checks its SHA-256. |
| C# and structural search | Tree-sitter packages in `integrations/v31/code` and `ast-grep.exe` in `integrations/v4` |
| Symbol and reference lookups | Serena Python environment and C# language server under `integrations/v31`. See [lenses.py](../lenses.py) for exact locations. |
| Context and outline lookups | Node.js, the local Context Mode package, Headroom and its language pack |
| Additional checks | Pester, PSScriptAnalyzer, Hyperfine, Watchexec, Pillow and the structured log viewer are detected individually. |

Missing adapters can limit particular commands. Start with the CLI and check availability before installing optional tools. The repository excludes local dependency folders and project-specific automation.

## Test

For the test suite use Python 3.14 and Node.js. The JavaScript syntax check uses the standard Program Files location or the absolute path specified by `LW_NODE_EXE`. A model and Codex sign-in are unnecessary.

~~~powershell
py -3.14 -I -B -X utf8 -m unittest discover -v
~~~

Seven checks depend on optional tools. Five require the verified Tokrim executable, one needs Tree-sitter with its C# grammar and one needs ast-grep. Without the Rust DLL the reference token test also skips. Other tests cover the fallback paths. An installed tool that fails a check needs investigation.

To include the integrations, place the tools as listed above and repeat the Python command. The source checks used Tokrim 1.27.0, tree-sitter 0.26.1 and tree-sitter-c-sharp 0.25.1. Run the separate PowerShell checks in PowerShell 7 with Pester available. The Rust checks are in the [native build instructions](#rust-library-and-monitor).

~~~powershell
Invoke-Pester -Path .\Workflow.Tests.ps1
~~~

Report the failing command and missing component using a small example project. Redact personal paths, local chat labels and command output before sharing a report.
