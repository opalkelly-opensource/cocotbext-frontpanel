# Copyright (c) 2026 Opal Kelly Incorporated
#
# Usage:
#   make           - run all modes (1-7)
#   make <n>       - run mode n only, where n is one of 1,2,3,4,5,6,7
#   make clean     - remove all build and results directories

SIM ?= icarus
TOPLEVEL_LANG ?= verilog

# okHost.v ships inside the installed cocotbext-frontpanel package, so ask the
# package where it is (once) instead of reaching into the repo by relative path:
# the Verilog BFM then always matches the Python BFM the test imports, and this
# example still builds when copied out of the repo.
PYTHON_BIN ?= $(shell cocotb-config --python-bin)
OKHOST_V := $(shell $(PYTHON_BIN) -c "from importlib.resources import files; print(files('cocotbext.frontpanel') / 'okHost.v')")

# $(CURDIR), not $(PWD): CURDIR is maintained by make itself and follows `make -C`,
# while PWD is inherited from the shell and would point at the wrong directory.
VERILOG_SOURCES = \
    $(OKHOST_V) \
    $(CURDIR)/perftest/perftest_top.v \
    $(CURDIR)/perftest/perftest_csr.v \
    $(CURDIR)/perftest/perftest_core.v \
    $(CURDIR)/perftest/perftest_logic/perftest_logic.v \
    $(CURDIR)/perftest/perftest_logic/axi_full_checker.v \
    $(CURDIR)/perftest/perftest_logic/axi_full_generator.v \
    $(CURDIR)/perftest/perftest_logic/axi_stream_checker.v \
    $(CURDIR)/perftest/perftest_logic/axi_stream_generator.v \
    $(CURDIR)/perftest/perftest_logic/pattern_gen.v

COCOTB_TOPLEVEL = perftest_top
COCOTB_TEST_MODULES = test_perftest
MODES := 1 2 3 4 5 6 7

.PHONY: all $(MODES) clean
all: $(MODES)

$(MODES):
	@echo "=============================="
	@echo " Running simulation for SIM_BWMODE=$@"
	@echo "=============================="
	$(MAKE) -f $(shell cocotb-config --makefiles)/Makefile.sim \
		COMPILE_ARGS="-P$(COCOTB_TOPLEVEL).SIM_BWMODE=$@" \
		SIM_BUILD=sim_build_makefile_MODE$@ \
		COCOTB_RESULTS_FILE=sim_build_makefile_MODE$@/results.xml \
		SIM=$(SIM) \
		MAKEFLAGS="WAVES=1" \
		TOPLEVEL_LANG=$(TOPLEVEL_LANG) \
		VERILOG_SOURCES="$(VERILOG_SOURCES)" \
		COCOTB_TOPLEVEL=$(COCOTB_TOPLEVEL) \
		COCOTB_TEST_MODULES=$(COCOTB_TEST_MODULES)

clean:
	@echo "Cleaning all build directories..."
	@rm -rf sim_build_makefile_MODE* sim_build_pytest_MODE_*
	@echo "Done."
