# Source credits and third-party notices

LocalWorkflow 5.1.0 is offered under the [MIT licence](LICENSE). Copyright (c) 2026 ITISTHELORD.

- The Windows installer embeds the [CPython 3.14.11 Windows x64 embeddable distribution](https://www.python.org/downloads/release/python-31411/). Its licence and third-party notices are in `runtime/LICENSE.txt`. The unmodified runtime is separate from the source checkout.
- The Rust tokenizer uses [tiktoken-rs 0.12.1](docs/licenses/tiktoken-rs.txt) with the [OpenAI tiktoken](docs/licenses/openai-tiktoken.txt) vocabulary. Both are MIT licensed. The independent Python tokenizer is a validation dependency only.
- Packaged builds include dependency notices in `licences/dependencies.txt` and the Rust standard library notices in `licences/rust-library.html` and `licences/rust/`. The SQLite amalgamation is [dedicated to the public domain](https://sqlite.org/copyright.html). The operating system provides .NET Framework for setup.

- The source retains the separate [Tokrim licence](Tokrim-LICENSE.txt), copyright (c) 2026 devxdh. Tokrim is an optional external tool. The executable is excluded from this source release.
- The [Cargo inventory](docs/dependencies.md) records dependency metadata for the Windows x64 native library and monitor. SQLite is enabled through the bundled feature of rusqlite. Consult the corresponding crate and SQLite notices for binary distribution.
- External adapters can use RTK, Desktop Commander, Tree-sitter, ast-grep, Serena, a C# language server, Context Mode, Headroom, Watchexec, Hyperfine, Pester, PSScriptAnalyzer, a structured log viewer and Pillow. Their software and licences are separate.
- A model executable and weights must be supplied separately under their own terms. No model or training data is included.

Check the licence and attribution requirements of every added component before packaging a binary distribution.
