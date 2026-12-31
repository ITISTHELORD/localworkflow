# What the token meter counts

[LocalWorkflow](../README.md) · [Interactive example](demo.html) · [Raw captures](evidence/) · [Nine-round samples](benchmarks/tool-output.json)

The meter compares ordinary text at the command boundary. It tokenizes the original log and the actual returned text, including the recovery marker. Each requested retrieval adds its own tokens, including line numbers. It uses the `o200k_base` encoding locally through [tiktoken-rs](https://github.com/zurawiki/tiktoken-rs). Independent validation used [OpenAI tiktoken](https://github.com/openai/tiktoken) 0.14.0 with `encode_ordinary`.

**Net reduction = original tokens − returned tokens − retrieved tokens.** A full retrieval can produce a negative result. This comparison assumes the caller would otherwise have supplied the whole log. A caller that already truncates or filters output may receive a smaller benefit.

## Comparing the releases

The fixed input is one verbose Python test run and one short Rust library test run on Windows x64. These two logs have 1,982 tokens in total. The requested task is to keep both test summaries and skipped checks visible, then look up the Python test named `test_negative_net_is_visible`. For shortened output we count the requested lookup once. An independent full-recovery check is a validation step outside that task. The unchanged output already contains that name.

| Configuration | Median tokens returned, including retrieval | Range | Fewer than raw | Python log, median ms | Short log, median ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 5.0.0 clean | 1,982 | 1,982–1,982 | 0 | 296.25 | 288.91 |
| 5.0.0 with Tokrim | 1,157 | 1,156–1,160 | 825 | 346.96 | 295.43 |
| 5.1.0 built-in | 319 | 316–322 | 1,663 | 302.67 | 290.80 |
| 5.1.0 built-in with live counting | 319 | 318–322 | 1,663 | 438.35 | 433.13 |
| 5.1.0 with Tokrim | 319 | 317–322 | 1,663 | 352.69 | 293.19 |

The same Tokrim 1.27.0 configuration returned **838 fewer tokens (72.4%)** with 5.1.0. The main change on this workload was recognising Python unittest success lines before optional formatting. The short Rust run produced no reduction. This is a small workload, with many similar passing lines. Logs full of errors, short answers and JSON can yield zero savings.

One warm-up and nine recorded pairs ran per configuration. Order rotated each round. Each timed interval starts before launching a fresh Python 3.14.7 process and ends after the compact command returns. It includes formatter and ledger work, excludes source compilation and retrieval verification, and covers one file. Measurements of output tokens outside that process are excluded from the timing. The 5.0 source replay uses the Python fallback, 5.1 uses its compiled library. The timer therefore includes startup differences. Byte-identical recovery is checked wherever output is shortened. Recovery IDs are random, so output token counts vary slightly. See the [complete timings](benchmarks/tool-output.json).

Live counting added about **136 ms** to this verbose command compared with the built-in formatter alone. Counting is opt-in. If the command is fast and you only want a one-time comparison, use `--tokens` on that run.

## Inspect a single captured run

| Workload | Source | Returned | Retrieved | Net reduction |
| --- | ---: | ---: | ---: | ---: |
| [Python suite](evidence/01-raw.txt) | 1,890 | [205](evidence/01-result.txt) | [21](evidence/01-recall.txt) | 1,664 |
| [Rust library](evidence/02-raw.txt) | 92 | 92 | 0 | 0 |
| **Two real logs** | **1,982** | **297** | **21** | **1,664** |
| Generated Rust tests | 1,351 | 56 | 13 | 1,282 |
| Generated build | 1,051 | 37 | 0 | 1,014 |
| Generated Python tests | 793 | 41 | 0 | 752 |
| Generated test failure | 1,351 | 1,351 | 0 | 0 |
| Generated structured JSON | 1,444 | 1,444 | 0 | 0 |
| Generated short response | 3 | 3 | 0 | 0 |
| **Six generated examples** | **5,993** | **2,932** | **13** | **3,048** |

This fixed Python capture was recorded during development with 105 tests, including seven optional skips. Two subsequent tests cover the current-chat counter. The capture remains fixed to let others reproduce the comparison. The Rust log is stdout from the library tests only. Cargo’s path-bearing build messages on stderr and the two monitor tests are outside the sample. The [machine-readable report](evidence/report.json) records SHA-256, UTF-8 bytes and reference counts for each part. The synthetic rows exercise both favourable and unchanged cases. No personal session data appears in these captures.

## Reproduce the experiment

From the repository root, [build the Rust library](setup.md#rust-library-and-monitor) and put the DLL in `activation`. Run the fixed check first. It needs no Python package download. The optional second check requires Python `tiktoken==0.14.0` in your environment. Its initial vocabulary download may need a connection.

~~~powershell
py -3.14 -I -B tools/evidence.py
py -3.14 -B tools/evidence.py --reference
py -3.14 -I -B tools/render_demo.py --check
node tools/check_demo.cjs
~~~

To repeat the measurement on new logs, use an unused output path outside the source tree. Run only on a trusted checkout. Install Cargo dependencies first. The capture uses the built-in formatter. It stops on a failed suite or a suspected private path.

~~~powershell
py -3.14 -I -B -X utf8 tools/evidence.py --capture ..\new-samples
git worktree add --detach ..\localworkflow-v5 v5.0.0
py -3.14 -I -B tools/compare_output.py --previous ..\localworkflow-v5 --rounds 9 --out ..\comparison.json
~~~

Supply `--tokrim PATH_TO_TKR.EXE` for the two additional rows. The comparison checks the executable digest before using it. Do not mix in RTK output filtering. The capture and comparison scripts run offline after the dependencies are present.

## Measure your own checks

Run `LocalWorkflow.cmd run --tokens -- PROGRAM ARGUMENTS`, then `LocalWorkflow.cmd savings --days 7`. For a saved log, use `compact --tokens --file PATH`. The optional `tokens --file PATH` command counts a text file without creating a recovery copy. The meter requires the 5.1 Rust DLL. The installer and `settings.json` key `measure_tokens` can enable automatic measurement. The `LW_COUNT_TOKENS=1` environment variable enables it for a shell.

- The meter stores daily totals and hashed receipt references for associating subsequent lookups. The original log is handled by the separate recovery feature. Stored text may contain private information. Keep the local directory private.
- Only measured output pairs count. Historical byte-only data stays separate. Repeated lookups are charged to the original UTC day. Missing counts suppress the net figure for the affected period.
- A sample over 1 MiB or with an uninterrupted word longer than 8,192 bytes or a whitespace run over 8,192 characters is left unmeasured. Use smaller samples. The formatter itself accepts up to 16 MiB. The meter counts decoded ordinary text, not the encoding of an original file on disk.
- With `usage --current-chat` the program reads only the current thread’s latest available cumulative Codex counter. No other session is selected and this command performs no usage import. [Details and limits](codex.md).

**Account-level savings remain unknown.** Tool wrappers, context truncation, caching, repeated model calls, compaction, prompts, other tools and the model vocabulary can change actual usage. A real user’s saved counter reports consumption. It cannot say how the same conversation would have unfolded without LocalWorkflow. Older dashboard estimates using four bytes per token are labelled separately and are excluded here.
