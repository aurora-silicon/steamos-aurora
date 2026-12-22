# steamos-aurora

Valve's SteamOS for ARM on Apple silicon Macs with Aurora's hardware support. Proof of concept, not yet run on hardware. See [docs/design.md](docs/design.md).

This is not a Valve product: Valve does not provide, endorse or support it. This repository contains no Valve software. Its tools download SteamOS from Valve and verify Valve's signature on it.

- `lib/valve-bundle.sh`: split, verify, unpack and rebuild Valve's RAUC bundles.
- `tools/fetch-steamos RELEASE DIR`: fetch and verify one release (`releases/`) on a development machine.
- `tools/check-layer ROOTFS CACHE PACKAGE...`: which `[aurora]` packages run on a SteamOS release as built.
- `tools/build-layer ROOTFS MESA GAMESCOPE FEX DIR`: rebuild the packages that don't (Mesa for arm64 and for x86 games, FEX, alsa-lib, lsp-plugins) and the patched gamescope inside the release, with its toolchain.
- `tools/assemble-layer ROOTFS BUILD CACHE KEY DIR`: the signed Aurora layer (a systemd system extension) for the release.
- `tools/test-slot-layers ROOTFS`: update two small slots with different layers, with SteamOS's own scripts, and go back.
- `tools/test-slot-arguments`: check that every slot gets the Mac's own kernel arguments (`aurora/steamos-cmdline` on the ESP), or is not set up at all.
- `tools/build-image RELEASE LAYER DIR`: build the first-boot image bundle (Linux, aarch64, no root needed).
- `tools/test-mac-settings`: check which computer name and time zone the first boot gives SteamOS.
- `tools/check-image BUNDLE`: check an image bundle: its images, scripts, layer signature, and that nothing in it is Valve's.
- `tools/test-boot-menu [GRUB_EMU]`: run a slot's GRUB configuration in GRUB's emulator: failed starts, the other slot, recovery.
- `tools/test-reinstall`: run the first-boot installer over a finished install, with stand-ins for the disk and the network, and stop it at every step.
- `tools/test-speaker-guard [UNITS]`: check that the built-in speakers go away whenever speakerguardd does not protect them, also when systemd or speakerguardd fail; with speakerguardd's units, in containers under systemd.
- `tools/test-speaker-rule`: check that no built-in speaker gets an output of its own, whatever its card is called and in every audio profile.
- `tools/vm-test BUNDLE EDK2 DIR`: install from the bundle in a KVM VM, boot SteamOS and update it.
- `sudo tools/test-partitions [WORK]`: replace `Root` on a loop disk with a table like a Mac's, and cut the power at every step and inside each write of the table.
- `tests/lifecycle BUNDLE PAYLOAD_DIR DIR CACHE`: without a VM, install from the bundle, with the ESP of the installer payload, on a loop disk with interruptions, update, go back and remove it, on an arm64 machine with docker.
- `tools/assemble-payload INSTALLER BUNDLE DIR`: turn the bundle into the installer payload with the installer's own assembler.
- `tools/check-payload PAYLOAD_DIR BUNDLE INSTALLER`: check a payload against its bundle and the installer's catalog generator.
- `kit/build-kit BUNDLE PAYLOAD_DIR DIR`: a kernel and initramfs that test the bundle on a real Mac from RAM, without its internal disk. [kit/README.md](kit/README.md) is the runbook.
- `tools/macos-developer-build INSTALLER PAYLOAD_DIR DIR`: on macOS, build an ad-hoc developer installer that trusts a throwaway test key and installs the local payload.

`layer/` is the hardware layer: the packages and paths it takes (`packages`), the SteamOS files it may replace (`overrides`), the SteamOS scripts it is written against (`valve-interfaces`), the rebuilt sources (`sources`) and its own files (`files/`). `firstboot/` is the first-boot installer.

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
