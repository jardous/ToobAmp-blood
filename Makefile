bundle = build/ToobAmp-blood.lv2
plugin = $(bundle)/toob.so
native_src = native/toob_native.cpp native/Fft.cpp native/LsMath.cpp native/PitchDetector.cpp
native_obj = $(patsubst native/%.cpp,build/native/%.o,$(native_src))
.PHONY: all check clean check-ui
all: $(plugin) $(bundle)/editor.so

$(bundle)/editor.so: editor.c build/ports.h
	$(CC) -std=c11 -O2 -Wall -Wextra -Ibuild -fPIC -shared -Wl,-z,defs -o $@ editor.c -lX11 -lm

build/ports.h $(bundle)/manifest.ttl &: metadata.py
	python3 metadata.py

build/libtoob.a: $(wildcard *.blood)
	mkdir -p build
	blood build --emit staticlib -o $@

build/native/%.o: native/%.cpp $(wildcard native/*.hpp)
	mkdir -p build/native
	$(CXX) -std=c++20 -O2 -fPIC -Wall -Wextra -c $< -o $@

$(plugin): adapter.c build/ports.h $(bundle)/manifest.ttl build/libtoob.a $(native_obj)
	$(CC) -std=c11 -O3 -Wall -Wextra -Ibuild -fPIC -shared -Wl,-z,defs -Wl,--exclude-libs,ALL -o $@ adapter.c build/libtoob.a $(native_obj) -lstdc++ -lm -ldl -pthread

check: all
	blood check
	blood lint
	blood test --engine native
	lv2_validate $(bundle)/manifest.ttl
	python3 verify.py

clean:
	rm -rf build

check-ui: all
	$(CC) -std=c11 -Ibuild editor_test.c -o build/editor_test -lX11 -ldl
	PATH="$(CURDIR)/build/usr/bin:$$PATH" python3 ui_test.py
