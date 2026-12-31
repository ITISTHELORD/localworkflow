# Try LocalWorkflow with Codex

[Setup](setup.md) · [Token measurements](tokens.md) · [Offline walkthrough](demo.html)

LocalWorkflow is an independent command-line utility. It has no need for an OpenAI API key. The [Codex project instructions guide](https://developers.openai.com/codex/guides/agents-md/) describes how to scope instructions to a project.

## Check the local tools first

In PowerShell, open the installation folder and run the following. The check copies the public CLI modules to a disposable directory and indexes a one-file project containing `delivery_total`. It tests six log examples, checks the recovery route and removes its temporary project. It does not open a second Codex session.

~~~powershell
$lw = (Resolve-Path .\LocalWorkflow.cmd).Path
& $lw codex --check
~~~

Look for `cart.py:1 delivery_total` and the recovery confirmation. A source-only installation can show byte counts. Build the Rust library for token counts.

## Try it in one project

1. Run `& $lw codex`. Read the suggested instructions. This command only prints text.
2. Copy the parts you want into a trusted project’s local `AGENTS.md`, keeping its existing instructions. Your personal installation path belongs in local settings. Avoid committing it to a shared repository.
3. In a Codex conversation for that project, try the request below. Choose a real function name in your code.

> Use LocalWorkflow to check the revision, find delivery_total and read the matching lines. Tell me where it is defined and how you checked it. Leave files unchanged.

Verify that the command output points to the right file. Tooling, prompts and sandbox policies can vary between installations. Remove your added paragraph to undo the project guidance. Setup never adds an automatic hook, changes tool permissions or requests access to your account.

## Measure one command

For a project with an existing Rust test suite and downloaded dependencies, the example below records the actual decoded output length and local token count.

~~~powershell
& $lw run --tokens -- cargo test --offline
& $lw savings --days 1
~~~

If a recovery marker appears, use the displayed ID in `& $lw recall ID --match test_name`. Check the totals again to see what the lookup cost. Avoid this path for exact output, private logs, authentication or interactive commands. The recovery feature may keep a local log for up to 24 hours before the next cleanup.

## Inspect the current chat privately

When a Codex terminal supplies `CODEX_THREAD_ID` and a local session file, `& $lw usage --current-chat` displays the most recent saved total, input, cached input, uncached input and output. Add `--json` for numeric output. A cached input token is already part of the input count. The current request may not appear until a later snapshot.

This is an explicit one-time operation. It searches for matching rollout filenames under the local `CODEX_HOME/sessions` or `.codex/sessions` directory, checks structured counter records, and prints totals and the snapshot time. It does not store prompts, responses, session IDs or subscription information. Formats vary between Codex versions. If the file or a compatible counter is absent the command reports that limitation.

The separate `codex_usage` setting enables the older multi-session dashboard import. It defaults to off. The local dashboard can resolve recorded activity labels even with that import off. Review reports privately before sharing anything. Never subtract LocalWorkflow’s saved output count from a Codex cumulative usage total to estimate a quota balance.
