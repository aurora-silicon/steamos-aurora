# steamos-aurora

Valve's SteamOS for ARM on Apple silicon Macs with Aurora's hardware support. Proof of concept, not yet run on hardware. See [docs/design.md](docs/design.md).

This repository contains no Valve software. Its tools download SteamOS from Valve and verify Valve's signature on it.

- `lib/valve-bundle.sh`: split, verify, unpack and rebuild Valve's RAUC bundles.
- `tools/fetch-steamos RELEASE DIR`: fetch and verify one release (`releases/`) on a development machine.
- `tools/build-image DIR`: build the first-boot image bundle (Linux, aarch64, no root needed).
- `tools/assemble-payload INSTALLER BUNDLE DIR`: turn the bundle into the installer payload with the installer's own assembler.
- `tools/macos-developer-build INSTALLER PAYLOAD_DIR DIR`: on macOS, build an ad-hoc developer installer that trusts a throwaway test key and installs the local payload.

## Testing on a Mac

1. On Linux: `tools/build-image OUT/image`, then `tools/assemble-payload ~/aurora-installer OUT/image/bundle OUT/payload`. The installer checkout must be on a revision that knows `steamos-gamemode` (aurora-installer#224).
2. Copy `OUT/payload` and this repository to the Mac's macOS.
3. In macOS, with Xcode and `brew install openssl@3`: `PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" tools/macos-developer-build ~/aurora-installer ~/payload ~/steamos-dev`, then install the `.pkg` it prints.
4. Run Aurora Installer, choose SteamOS (unofficial, Aurora) and install. After the reboot into Linux, the first boot writes `aurora/steamos-firstboot-report.txt` to the ESP; macOS can read it with `diskutil mount` on the ESP.

Build roots are owned by the account's subordinate IDs; remove them with `unshare --map-auto --map-root-user rm -r -- DIR`.
