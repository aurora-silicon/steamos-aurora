# steamos-aurora

Valve's SteamOS for ARM on Apple silicon Macs with Aurora's hardware support. Proof of concept, not yet run on hardware. See [docs/design.md](docs/design.md).

This is not a Valve product: Valve does not provide, endorse or support it. This repository contains no Valve software. Its tools download SteamOS from Valve and verify Valve's signature on it.

- `lib/valve-bundle.sh`: split, verify, unpack and rebuild Valve's RAUC bundles.
- `tools/fetch-steamos RELEASE DIR`: fetch and verify one release (`releases/`) on a development machine.
- `tools/check-layer ROOTFS CACHE PACKAGE...`: which `[aurora]` packages run on a SteamOS release as built.
- `tools/build-layer ROOTFS MESA GAMESCOPE FEX DIR`: rebuild the packages that don't (Mesa for arm64 and for x86 games, FEX, alsa-lib, lsp-plugins) and the patched gamescope inside the release, with its toolchain.
- `tools/source-licenses`: collect the licence texts and copyright notices of the source files a build read, and check that the full text of each licence they name is there. `build-layer` runs it.
- `tools/image-licences`: put the licence texts and sources into the first-boot image. `build-image` runs it.
- `tools/assemble-layer ROOTFS BUILD CACHE KEY DIR`: the signed Aurora layer (a systemd system extension) for the release.
- `tools/build-image RELEASE LAYER DIR`: build the first-boot image bundle (Linux, aarch64, no root needed).
- `tools/check-steamos-files list|layer|stage|packages|image ...`: list a release's files by SHA-256, and look for them in what is uploaded, whatever they are called there. `layer/shared-files` and `image/shared-files` name the files that are the same because both come from the same public source.
- `tools/check-image BUNDLE LIST PACKAGES`: check an image bundle: its images, scripts, layer signature, and that none of SteamOS's files is in it.
- `tools/test-boot-menu [GRUB_EMU]`: run a slot's GRUB configuration in GRUB's emulator: failed starts, the other slot, recovery.
- `tools/test-reinstall`: run the first-boot installer over a finished install, with stand-ins for the disk and the network, and stop it at every step.
- `tools/vm-test BUNDLE EDK2 DIR`: install from the bundle in a KVM VM, boot SteamOS and update it.
- `sudo tools/test-partitions [WORK]`: replace `Root` on a loop disk with a table like a Mac's, and cut the power at every step and inside each write of the table.
- `tools/assemble-payload INSTALLER BUNDLE DIR`: turn the bundle into the installer payload with the installer's own assembler.
- `tools/check-payload PAYLOAD_DIR BUNDLE INSTALLER LIST`: check a payload against its bundle, SteamOS's files and the installer's catalog generator.
- `tools/macos-developer-build INSTALLER PAYLOAD_DIR DIR`: on macOS, build an ad-hoc developer installer that trusts a throwaway test key and installs the local payload.

`layer/` is the hardware layer: the packages and paths it takes (`packages`), the SteamOS files it may replace (`overrides`), the SteamOS scripts it is written against (`valve-interfaces`), the rebuilt sources (`sources`) and its own files (`files/`). `firstboot/` is the first-boot installer.

## Licences and sources

The layer has the licence texts of everything in it below `/usr/share/licenses/steamos-aurora/`, one directory for each package. `SOURCES` there names each package's licence and its exact public source, by commit or version. For the packages built here, `NOTICES` has the copyright notices of the source files the build read, those of bundled projects too.

The first-boot system has the same at `/usr/share/licenses/`, with `steamos-aurora/SOURCES` and, for desync, the texts of its Go modules. The ESP has them at `aurora/licenses/` for aura, U-Boot, GRUB and the device trees, because those stay when the first-boot system is gone.

- Most packages come with their texts. What is missing there is in `layer/licenses/` and `image/licenses/`, copied from the source it belongs to. `incomplete` in either directory lists the packages whose texts are known to be incomplete, and why.
- `cpio` and `alsa-ucm-conf` are Arch Linux ARM's packages. `SOURCES` names the upstream source and Arch Linux's PKGBUILD; Arch Linux ARM's own PKGBUILDs for these builds were not found. The same goes for most packages of the first-boot system, whose `SOURCES` names Arch Linux's PKGBUILDs.
- The parts under the GPL or LGPL: the kernel with its modules, `aurora-userpages`, `cpio`, `triforce-lv2` and `alsa-lib`, and in FEX four of Wine's header files (`Source/Windows/include`). The kernel's exact source, configuration and build script are in alarm-aurora's `packages/linux-aurora` at `ALARM_AURORA_COMMIT` (`layer/sources`), which names the commits of [aurora-silicon/linux](https://github.com/aurora-silicon/linux) and [aurora-silicon/apfs](https://github.com/aurora-silicon/apfs).
- A build stops when a package, a bundled project or a Rust crate compiled into a package has no licence text and is not listed as incomplete, when a compiled source file names a licence by its SPDX identifier whose full text is not in the package's directory, when a package's PKGBUILD is not public, and when an Aurora package was built with another one than the one named.

## Building

On an aarch64 Linux machine, with the release's root filesystem from `tools/fetch-steamos` (restored with `btrfs restore`) and clean checkouts of [Mesa](https://github.com/aurora-silicon/mesa), [gamescope](https://github.com/ValveSoftware/gamescope) and [FEX](https://github.com/aurora-silicon/fex) at `layer/sources`' `MESA_COMMIT`, `GAMESCOPE_COMMIT` and `FEX_COMMIT`, the last two with their submodules (`git submodule update --init --recursive`):

```
tools/build-layer ROOTFS MESA GAMESCOPE FEX OUT/layer-build
tools/assemble-layer ROOTFS OUT/layer-build CACHE KEY.pem OUT/layer
tools/build-image 0.4.5 OUT/layer OUT/image
tools/vm-test OUT/image/bundle QEMU_EFI.fd OUT/vm
```

## Testing on a Mac

1. On Linux: build the image as above, then `tools/assemble-payload ~/aurora-installer OUT/image/bundle OUT/payload`. The installer checkout must be on a revision that knows `steamos-gamemode` (aurora-installer#224).
2. Copy `OUT/payload` and this repository to the Mac's macOS.
3. In macOS, with Xcode and `brew install openssl@3`: `PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" tools/macos-developer-build ~/aurora-installer ~/payload ~/steamos-dev`, then install the `.pkg` it prints.
4. Run Aurora Installer, choose Aurora SteamOS and install. After the reboot into Linux, the first boot checks the Mac, asks for a Wi-Fi network if there is no wired one, downloads SteamOS from Valve and installs it, then restarts into SteamOS. It writes `aurora/steamos-firstboot-report.txt` to the ESP either way; macOS can read it with `diskutil mount` on the ESP.

Build roots are owned by the account's subordinate IDs; remove them with `unshare --map-auto --map-root-user rm -r -- DIR`.
