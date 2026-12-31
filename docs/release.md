# Build and verify LocalWorkflow 5.1.0

[Setup](setup.md) · [Test logs and token counts](tokens.md) · [Windows checks](../.github/workflows/windows.yml) · [Third-party notices](../THIRD-PARTY-NOTICES.md)

The project supports a manual checkout and a standalone Windows x64 setup. The manual route needs Python 3.14. Building the installer also requires a stable Rust MSVC toolchain with the Rust documentation component, Visual Studio C++ Build Tools, a Windows SDK and .NET Framework 4.8. The walkthrough test uses Node.js 24. Use PowerShell from a clean checkout. Do not copy personal settings, local logs or model files into the build tree.

## Check the fallback first

~~~powershell
$env:LW_NODE_EXE = (Get-Command node.exe).Source
py -3.14 -I -B -X utf8 -m unittest discover -v
py -3.14 -I -B flow.py codex --check
~~~

Some checks require the optional native components or third-party integrations. Read the skipped-test messages. A missing external integration should not prevent the core commands working. If Pester 5 is installed, run `Invoke-Pester -Path .\Workflow.Tests.ps1` too.

## Build the native tools

The first fetch uses the network. The build and tests use the locked dependency set. These commands assume Cargo’s default target folder. Use a standard x64 MSVC installation. Confirm that `rustc -vV` reports the expected host. If the documentation component is missing, install `rust-docs` for that toolchain.

~~~powershell
$root = (Get-Location).Path
$flags = @("--remap-path-prefix=$env:USERPROFILE=/developer", "--remap-path-prefix=$root=/localworkflow")
if ($env:CARGO_HOME) { $flags += "--remap-path-prefix=$env:CARGO_HOME=/cargo" }
$env:CARGO_ENCODED_RUSTFLAGS = $flags -join [char]31
cargo fetch --locked --target x86_64-pc-windows-msvc --manifest-path rust/Cargo.toml
cargo test --release --locked --offline --manifest-path rust/Cargo.toml
cargo build --release --locked --offline --manifest-path rust/Cargo.toml
Copy-Item rust/target/release/lw5.dll,rust/target/release/LocalWorkflowMonitor.exe -Destination activation
~~~

Stop on a failure before proceeding. The prefix mappings reduce developer-specific paths in the release files. Review any extra toolchain or workspace roots in a custom environment. The packager rejects binaries that include known local build paths.

## Verify the native release

~~~powershell
py -3.14 -I -B -X utf8 -m unittest discover -v
py -3.14 -I -B tools/evidence.py
py -3.14 -I -B tools/render_demo.py --check
node tools/check_demo.cjs
~~~

The tests use disposable data. See [the measurement protocol](tokens.md) for a separate Python tokenizer cross-check, regenerated captures and the previous-release comparison. After a dependency change, review the lockfile and refreshed `docs/dependencies.md` using `py -3.14 -I -B tools/windows/package.py --update-inventory`. Keep the upstream notices.

## Assemble and smoke-test setup

Use an empty output folder. The first run can download the official CPython 3.14.11 embeddable distribution. To work offline, place `python-3.14.11-embed-amd64.zip` in the cache ahead of time and omit `--download-runtime`. Setup uses that runtime without changing the user’s Python installation.

~~~powershell
$cache = Join-Path $env:TEMP 'LocalWorkflow-release-cache'
py -3.14 -I -B tools/windows/package.py --out dist --cache $cache --download-runtime
py -3.14 -I -B -X utf8 tools/windows/verify_install.py .\dist\LocalWorkflow-Setup-5.1.0-x64.exe
Get-FileHash -Algorithm SHA256 -LiteralPath .\dist\LocalWorkflow-Setup-5.1.0-x64.exe
~~~

The expected SHA-256 of the **CPython ZIP** is `52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964`. The installer has its own checksum. Setup is unsigned. Compiler versions, the .NET executable header and Rust notices can differ between machines, so an independent rebuild can produce a different installer digest.

The packager uses an explicit input list and embeds a payload digest. The verification script performs isolated installs with the meter off and on, including a path with spaces and non-ASCII characters. It checks every payload file, refusal to overwrite an existing folder, indexing, the dashboard, recovery and token accounting. It creates no permanent shortcuts. The Windows workflow runs checks only. It has read access to repository contents and cannot publish a release.

## Review a release

1. Confirm the tested commit and version. Check the README and release notes against the committed measurements.
2. Build from a clean checkout. Review the source archive, dependency notices and any screenshots for personal data. Keep the local installation and its activity history separate.
3. Compute a SHA-256 for each distributed asset. Read the checksums back after download. A checksum detects changes to a file. It does not establish a publisher’s identity.
4. Include the known limitations, the manual route and a link to the public checks. No application, model, credentials or account connection is required to run the bundled demo.
