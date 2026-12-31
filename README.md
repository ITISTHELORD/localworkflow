# LocalWorkflow 5

Search a local codebase, inspect a small part of a file and keep test output manageable. The Python CLI indexes source and routes requests. An optional Rust library accelerates file inventory and activity reporting.

**Windows x64** · [Setup and troubleshooting](docs/setup.md) · [Measured performance](docs/benchmarks.md) · [MIT licence](LICENSE)

![Development overview showing example activity, lookup time and cache hits](docs/images/dashboard.png)

*The dashboard uses synthetic projects and activity. Its illustrative estimates are separate from the benchmark results.*

## Try a project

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

## Local data

Keep `local/`, `settings.json` and `profiles.json` private. The index, terminal receipts, cached output and reports can contain paths, source fragments or identifiers. Reports can resolve chat labels from a local session index. Usage import defaults to off. Inspect generated reports before sharing them and keep sensitive commands out of the runner.

This checkout contains no live project aliases, login tasks, model weights, chat history or integration binaries. [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](THIRD-PARTY-NOTICES.md) · [Rust dependency inventory](docs/dependencies.md)
