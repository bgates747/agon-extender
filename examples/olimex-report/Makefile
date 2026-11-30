NAME = OLXRPT
AGONDEV_TOOLCHAIN ?= $(shell agondev-config --prefix)
include $(AGONDEV_TOOLCHAIN)/config/makefile.inc
CFLAGS += -Wall -Wextra -Werror
ifeq ($(REPORT_ONLY),1)
CFLAGS += -DOLX_REPORT_ONLY
endif
