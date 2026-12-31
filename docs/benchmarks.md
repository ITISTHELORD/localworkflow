# LocalWorkflow 5 file inventory

[Overview](../README.md) · [Raw CSV](benchmarks/windows.csv) · [Run script](../tools/benchmark.py)

## Results

| Source files | Python median | Rust median | Rust range | Median ratio |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 26.044 ms | 3.362 ms | 2.431–3.944 ms | 7.75× |
| 1,000 | 232.243 ms | 15.741 ms | 15.226–17.271 ms | 14.75× |
| 5,000 | 1,033.115 ms | 65.110 ms | 50.437–84.113 ms | 15.87× |

## Method

The script calls the same catalog.files function with and without its Rust backend. Each tree contains 50 generated Python files per directory and three additional excluded directories. One warm-up pair precedes nine recorded pairs. The first backend alternates on each pass.

The clock includes traversal, the native bridge where applicable, and collecting the returned records. The script checks that the requested backend actually ran. After timing, it sorts the results and compares file names, references, modification signatures and byte counts exactly. The ratio is the Python median divided by the Rust median. The CSV stores microseconds.

The 31 December 2026 run used one Windows 11 Home Insider Preview PC, build 26320, with an AMD Ryzen 9 7900 and 31.1 GiB of usable RAM. Rust 1.100.1, the Windows x64 MSVC target and Python 3.14.7 were used. The system was in normal use. These local results reflect a warm filesystem. Performance varies with background load and hardware.

The test exercises inventory only. It does not include parsing file contents, SQLite indexing, model generation, cache savings or a network filesystem. The monitor screenshots use example activity and do not supply these figures.

## Reproduce

Run from the root of a fresh checkout. The script creates temporary fixtures and refuses to overwrite an existing CSV. Choose a fresh output name for another run.

~~~powershell
cargo build --release --locked --manifest-path rust/Cargo.toml
Copy-Item -LiteralPath rust/target/release/lw5.dll -Destination activation/
py -3.14 -I -B tools/benchmark.py --output inventory-samples.csv
~~~

## Verification for the original 5.0 release

The standard Python suite passed 83 tests and skipped seven optional checks in a fresh checkout. With the optional tools installed, all 90 Python checks passed, along with six Rust and four Pester checks. These tests are separate from the benchmark.

See the [5.1 measurements](tokens.md) for a separate experiment on terminal output and retrieval costs.
