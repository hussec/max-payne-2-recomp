# mp2host: the native loader/HLE host for the lifted Max Payne 2 library.
# Needs only the Xcode Command Line Tools and Homebrew SDL3 for the window/input/audio path.
CC      = clang
SDL    ?= $(shell brew --prefix sdl3 2>/dev/null || echo /opt/homebrew)
CFLAGS  = -O2 -Wall -Wextra -Wno-unused-parameter -std=gnu11 -I../lift/runtime -I$(SDL)/include
OUT     = ../build
SRC     = mp2host.c hle_kernel32.c hle_files.c hle_user32.c hle_winsys.c hle_advapi32.c hle_shlwapi.c hle_ole32.c hle_comctl32.c \
          hle_d3d8.c hle_dshow_stub.c hle_dinput.c hle_dsound.c live.c gamepad.c
all: $(OUT)/mp2host

$(OUT)/libmprender.dylib:
	$(MAKE) -C ../render

$(OUT)/libmpaudio.dylib:
	$(MAKE) -C ../audio

$(OUT)/mp2host: $(SRC) $(OUT)/libmprender.dylib $(OUT)/libmpaudio.dylib host.h ../lift/runtime/cpu.h ../lift/runtime/runtime.h
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -o $@ $(SRC) -L$(OUT) -lmprender -lmpaudio -lz -lobjc -L$(SDL)/lib -lSDL3 \
		-Wl,-rpath,@executable_path -Wl,-rpath,$(SDL)/lib

clean:
	rm -f $(OUT)/mp2host
.PHONY: all clean
