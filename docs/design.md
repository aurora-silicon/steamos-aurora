# SteamOS on Aurora: design

Status: proof of concept. Nothing here has run on hardware yet.

## Goal

Valve's SteamOS for ARM on every Apple silicon Mac Aurora supports (M1 to M4, A18 Pro), installed by the Aurora installer, kept up to date by SteamOS's own A/B updater. Aurora never hosts, signs or redistributes Valve software: the Mac downloads it from Valve and checks Valve's signature. Aurora supplies only its own hardware support.

## Pieces

| Piece | What it is | Where it runs |
|---|---|---|
| Installer payload (`steamos-gamemode`, layout `steamos-ab-v1`) | The normal Aurora three-partition payload: ESP boot chain, `Boot` with the first-boot installer, `Root` as an ext4 placeholder | Written by the macOS installer |
| First-boot installer | A small Aurora Linux system that runs from RAM | First boot, and later as SteamOS recovery from `Boot` |
| Hardware layer | Signed Aurora packages (kernel, modules, Mesa, audio, firmware loading, 4K user pages, session) installed into a SteamOS slot | First-boot installer, then SteamOS's update finalizer on every update |

## First boot

1. GRUB on the ESP boots the first-boot installer from `Boot`. It copies itself to RAM, so nothing it needs lives on `Root`.
2. It reads `omarchy/install.conf` from the ESP. SteamOS has no disk encryption, so it requires `encrypt=0` and stops otherwise.
3. It loads the Mac's firmware from the ESP with Aurora's `load-vendor-firmware`, brings up Wi-Fi and asks for a network.
4. It identifies `Root`: the partition directly after `Boot` on the same disk, holding the placeholder filesystem whose UUID the image recorded. Anything else stops the install.
5. It downloads Valve's RAUC bundle, verifies its CMS signature against Valve's CA pinned in this repo, and checks `[update] compatible=steamos-aarch64`.
6. It chooses new partition UUIDs and writes `aurora/replaced-root.json` on the ESP first (Root's UUID and the new UUIDs), then replaces `Root` with SteamOS's partitions in the same extent, contiguous, all with the GPT Linux filesystem type: `efi-A`, `rootfs-A`, `var-A`, `efi-B`, `rootfs-B`, `var-B`, `home`. Writing the record first means removal from macOS works at every later step; an interrupted install reruns from `Boot`.
7. It rebuilds `rootfs-A` straight onto the partition with desync from Valve's chunk store and checks the SHA-256 and size in the signed manifest.
8. It installs the hardware layer into `rootfs-A` (below), writes the partsets on both `efi` partitions, installs `steamcl.efi` and slot A's boot configuration, and reboots into SteamOS.

## Updates

SteamOS's updater writes Valve's next root filesystem into the other slot, then runs the update finalizer for that slot. The hardware layer's hook installs the matching Aurora packages into the new slot there. If they can't be installed, the update is not finalized and the current slot keeps booting. Valve's boot counting and rollback stay as they are.

## Hardware layer

The same signed packages Aurora's other distributions use, from the `[aurora]` repository, verified with `aurora-keyring`: `linux-aurora`, `aura`, `asahi-scripts`, `aurora-boot`, `aurora-firmware`, `aurora-userpages`, `mesa-aurora`, `vulkan-aurora`, `aurora-audio`, `speakerguardd-v2`, plus one package from this repository with the SteamOS integration (update hook, Game Mode session, unit conditions). This depends on SteamOS's glibc being at least as new as the one the packages are built against; that is checked per SteamOS release.

Valve's Steam Frame services stay installed and are kept off by their own hardware conditions (device tree compatible), not by a list of chips.

## Rules this design keeps

- One kernel tree and one command line for every Mac. No `user4k=on` or `arm64.nosme`: those are fixed in the kernel and in FEX/Wine before release.
- Safety values come from the machine: speakers stay muted unless speakerguardd v2 has the machine's limits.
- No Valve software in any Aurora artifact or repository. Valve's public CA certificate is pinned as a trust anchor only.

## Open questions

- Valve's update channel: SteamOS for ARM 0.4.5 updates from the Steam Frame (`vr`) channel. Ask Valve for a generic arm64 build or channel once the proof of concept works.
- How `/var` and `/home` are first populated without the Steam Frame recovery image.
- How `steamos-finalize-install` calls a slot's kernel setup hook (arguments, environment).
