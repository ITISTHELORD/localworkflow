# LocalWorkflow 5.1

LocalWorkflow helps you find the relevant lines of code and keep long test logs out of a coding assistant’s context. It runs locally on Windows x64. Search, log compaction and token counting work offline.

[**Get LocalWorkflow**](https://github.com/ITISTHELORD/localworkflow/releases/latest) · [Codex walkthrough](docs/codex.md) · [Token measurements](docs/tokens.md) · [Build guide](docs/release.md) · [MIT licence](LICENSE)

[![Windows checks](https://github.com/ITISTHELORD/localworkflow/actions/workflows/windows.yml/badge.svg)](https://github.com/ITISTHELORD/localworkflow/actions/workflows/windows.yml)

## Try it in a minute

1. Follow [Windows setup](docs/setup.md) or use a clean source checkout with Python 3.14.
2. Open PowerShell in the installation folder. Run the command below to check search, formatting and recovery on disposable data.
3. Open the [interactive walkthrough](docs/demo.html) locally to compare original and compacted logs. GitHub displays the source, so download the HTML before opening it.

~~~powershell
.\LocalWorkflow.cmd codex --check
~~~

The demo requires no account. It leaves your project and Codex instructions unchanged.

![LocalWorkflow setup with both optional choices unchecked](docs/images/setup.png)

## What changed in 5.1

The built-in formatter can collapse repetitive passing test rows without installing an external formatter. It keeps a local recovery copy when it shortens a log. A nonzero exit passes the full decoded output through within the size and sensitive-data limits. Use the original command for private logs or exact byte streams.

In a [nine-round comparison](docs/tokens.md), two test logs contained **1,982 tokens**. With the same optional Tokrim executable, 5.0 returned a median of **1,157** tokens and 5.1 returned **319**, including one retrieved line. The short Rust log stayed unchanged. Counts use `o200k_base` on tool text. Account usage, billing and quota effects depend on the caller.

~~~powershell
$lw = (Resolve-Path .\LocalWorkflow.cmd).Path
& $lw demo
& $lw savings --days 7
~~~

The demo has its own disposable ledger. To record your own check, run `& $lw run --tokens -- PROGRAM ARGUMENTS` from your project. [See the measured examples and limitations](docs/tokens.md).

## Try a project from source

Use Python 3.14. Run from the repository root in PowerShell. Choose a small code folder you trust. This example creates a disposable Python project.

~~~powershell
$sample = Join-Path $env:TEMP ('workflow-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $sample | Out-Null
Set-Content -LiteralPath (Join-Path $sample 'example.py') -Value 'def format_summary(): return "ready"'
py -3.14 -I -B flow.py brief $sample
py -3.14 -I -B flow.py find $sample format_summary
py -3.14 -I -B flow.py changes $sample
~~~

Check the displayed project and revision first. Lookups and the example above require no model. Use `py -3.14 -I -B flow.py status` for an inventory of optional components. To generate a static overview, run `py -3.14 -I -B flow.py dashboard` and open the HTML file it reports.

## What to use when

| Need | Command family |
| --- | --- |
| Test a disposable project or print local guidance | `codex --check`, `codex`, `demo` |
| Count local tool text or inspect current usage | `tokens`, `savings`, `usage --current-chat` |
| Identify a project and inspect changes | `brief`, `changes` |
| Find a file or inspect a small range | `find`, `read` |
| Inspect code structure with optional adapters | `calls`, `structure`, `symbol`, `refs`, `outline`, `context` |
| Select checks for a trusted project | `plan-tests`, `test` |
| Keep non-sensitive command output compact | `run`, `compact`, `recall` |
| Request a local draft with an installed model | `docs`, `review`, `repair` |

Use `flow.py COMMAND --help` for arguments. Review drafts and commands before applying them. A local model does not replace tests or review.

## Native acceleration

The [inventory benchmark](docs/benchmarks.md) enumerated a generated 5,000-file tree in a median **65.1 ms** with the Rust library and **1,033.1 ms** with the Python fallback. The measurements include the Python bridge and record collection. Search ranking, indexing file contents and model inference are different operations.

Go to [setup](docs/setup.md) to build the DLL, run the checks or use the standalone monitor.

![Development overview showing example activity, lookup time and cache hits](docs/images/dashboard.png)

*The overview image uses synthetic projects from 5.0. The new terminal section reports measured pairs independently of the older byte estimates.*

## Local data

Keep `local/`, `settings.json` and `profiles.json` private. The index, terminal receipts, cached output and reports can contain paths, source fragments or identifiers. Reports can resolve chat labels from a local session index. Usage import defaults to off. Inspect generated reports before sharing them and keep sensitive commands out of the runner.

This checkout contains no live project aliases, login tasks, model weights, chat history or integration binaries. [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](THIRD-PARTY-NOTICES.md) · [Rust dependency inventory](docs/dependencies.md)

## Help improve the examples

Try a familiar test command with a disposable project. If a useful line went missing or a log became harder to read, [open an issue](https://github.com/ITISTHELORD/localworkflow/issues/new/choose) with the tool version, the outcome you expected and a tiny synthetic example. Keep personal paths, chat records and original logs private.
