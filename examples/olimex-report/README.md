# Olimex report writer example

This example writes a short report using the proposed BENCH-025 protocol.
It is a host-qualified reference for fixture authors. Physical qualification
and the Nurples pilot are separate.

Build the executable using the project AgonDev SDK and inspect its linked
map. Call `olx_report_token(argv[1])` before starting the workload. Call
`olx_report_save()` outside the timed region. The helper exclusively opens
the absolute path, writes the attempt envelope and the payload, closes the
file, and prints the status line. It needs no firmware changes.

```bash
make -C examples/olimex-report AGONDEV_TOOLCHAIN=/path/to/agondev
```

See the [packet contract](../../docs/operations/olimex-bench/REPORT-LIFECYCLE.md)
for the manifest, serial grammar, validator arguments and recovery commands.
Use the installed firmware receipts from the actual approved pilot when
preparing its manifest. Keep build outputs and physical evidence outside Git.

# Report-only variant

Build with `make REPORT_ONLY=1` in a fresh build directory or checkout. Pair
that binary with the `"verdict": "report"` setting in the report lifecycle
and a UART job. The fixture reports its save status and any error, and the
pinned validator decides the workload verdict from the report.
