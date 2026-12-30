bundle = build/ToobAmp-blood.lv2
plugin = $(bundle)/toob.so
.PHONY: all check clean
all: $(plugin)

build/ports.h $(bundle)/manifest.ttl &: metadata.py
	python3 metadata.py

build/libtoob.a: lib.blood package.blood
	mkdir -p build
	blood build --emit staticlib -o $@

$(plugin): adapter.c build/ports.h $(bundle)/manifest.ttl build/libtoob.a
	$(CC) -std=c11 -O3 -Wall -Wextra -Ibuild -fPIC -shared -Wl,-z,defs -Wl,--exclude-libs,ALL -o $@ adapter.c build/libtoob.a -lm -ldl -pthread

check: all
	blood check
	blood lint
	blood test --engine native
	lv2_validate $(bundle)/manifest.ttl
	python3 verify.py

clean:
	rm -rf build
