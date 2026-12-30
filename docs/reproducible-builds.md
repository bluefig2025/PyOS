# Reproducing a build

Use the same source contents, Debian amd64 environment, cache inputs, profile, build type and logging choice. Pin a timestamp in UTC seconds and optionally a short human-readable revision identifier.

~~~sh
SOURCE_DATE_EPOCH=1798156800 BUILD_ID=lab-26-a make -j4
make OFFLINE=1 SOURCE_DATE_EPOCH=1798156800 BUILD_ID=lab-26-a checksum
~~~

Without an override, the ID contains a UTC timestamp and a hash suffix derived from inputs and configuration. The ISO name and version stay fixed. The same build ID may describe independently regenerated files. Always compare the whole-image SHA-256 for byte identity.

Stable elements include the download hashes, file ordering, relative frozen filenames, compiler prefix mapping, invariant FAT formatting and ISO timestamps when the epoch is set. The package repository intentionally generates a new signing key on assembly. Its private key is temporary. Build paths, host libraries, tool versions, firmware filesystem timestamps and generated interpreter metadata may also vary. Bit-for-bit equality has not been established. A no-op incremental build preserving an existing ISO is a separate property.

To audit a fresh build, start with a new source copy, empty cache, empty build and output directories, run `make -j4`, save `sha256sum dist/*.iso` outside dist, then try `make OFFLINE=1`. Compare `/proc/build`, `/licenses/host-packages.txt` and the locked inputs across machines.
