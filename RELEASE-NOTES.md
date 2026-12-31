# LocalWorkflow 5.1.0

## What changed

- Try a disposable project with `LocalWorkflow.cmd codex --check`. The [walkthrough](docs/demo.html) works offline and shows original logs, shortened output and the cost of retrieving omitted text.
- Collapse repeated Python test successes with the built-in formatter. Keep an unshortened failure log within the runner’s limits. Use `recall` for context on demand.
- Measure tool output locally with the Rust `o200k_base` counter. Use `run --tokens` or `compact --tokens`, then `savings`. The totals include subsequent lookups. A costly full retrieval can produce a negative net saving.
- Inspect the most recent available Codex counter with `usage --current-chat` when a local session is available. The operation is explicit and the results stay local.
- Build an offline per-user Windows wizard, with a bundled runtime and optional shortcut. New installations keep background token counting and usage import off. Existing installations remain separate.
- Run the Python fallback, Rust tests, measurement checks and clean installer checks on Windows through GitHub Actions.

## Measured result

On two recorded test logs, with the same optional Tokrim executable, median output fell from 1,157 to 319 tokens over nine rounds, including a targeted lookup. That is **838 fewer tool-output tokens (72.4%)**. The unchanged input was 1,982 tokens. The short Rust log alone showed no savings. On this machine, enabling live token counting added about 136 ms to the verbose built-in command.

These are local output measurements. The experiment cannot determine an account’s billing or usage-limit savings. Review [the complete results, timings and limitations](docs/tokens.md).

## Before upgrading

Follow [Windows setup](docs/setup.md) or [build from source](docs/release.md). Keep your previous folder and review any settings you choose to migrate. Setup is unsigned. No automatic changes are made to your Codex instructions. Recovery copies can contain the original log, so use the raw command for sensitive or interactive work.

---

# LocalWorkflow 5.0.0

- Python project routing, indexed source lookups, compact diagnostics and local model adapters.
- Optional Rust inventory, activity reporting and tray monitor. The Python inventory fallback remains available.
- Includes an example configuration, portable source checks and an inventory benchmark. External integrations, chat history and personal projects stay outside this source distribution.

## Source review update

- Clean checkouts handle a missing local profile and report missing optional tools. The suite also checks unfiltered output when the formatter is absent.
- Updated the bundled SQLite dependency and refreshed the inventory measurements.

[Setup](docs/setup.md) · [Measurements](docs/benchmarks.md)
