# cocotbext-frontpanel

A cocotb bus functional model (BFM) for the Opal Kelly okHost AXI-Lite, AXI-Full,
and AXI-Stream dataports. The API mirrors the FrontPanel Python host API one to
one, so a test written against the simulation reads like the Python code that runs
on hardware.

**Full documentation: [cocotb simulation guide](https://docs.opalkelly.com/fphdl/axi/simulation/cocotb/)**

## Install

```bash
pip install cocotbext-frontpanel \
  --extra-index-url https://opalkelly-opensource.github.io/cocotbext-frontpanel/simple/
```

Pre-built wheels for Linux (x86-64), Windows (x86-64), and macOS (Apple silicon and
Intel) on CPython 3.11 and newer. Full setup is in the guide above.

## Example

`example/` contains the PerfTest cocotb example; install its pinned
`requirements.txt` and follow the guide.

## Support

cocotb support is best-effort. Questions and feedback: support@opalkelly.com

---

Copyright (c) 2026 Opal Kelly Incorporated
