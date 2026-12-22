# Hardware test kit

One kernel and one initramfs that test a SteamOS payload on a real Mac entirely from RAM: the installer's first boot onto a RAM disk laid out as a Mac's, then the installed SteamOS with Game Mode on the screen, an update into the other slot, and the way back. The Mac's own disk is never opened. When the test ends, or anything hangs, the Mac restarts into its own system.

It checks what CI cannot: Aurora's kernel and drivers with this layer, Game Mode on the screen, the GPU, and PipeWire's outputs. CI runs the same steps on a loop disk ([tests/lifecycle](../tests/lifecycle)).

## What keeps the Mac's own system safe

- The kernel refuses the drivers of internal storage for as long as it runs: `module_blacklist=nvme_apple,mmc_block,spi_nor` and `initcall_blacklist=nvme_init` ([cmdline](cmdline)). `spi_nor` is the chip that holds the Mac's boot settings. None of these drivers is in the kit's initramfs either.
- [storage-guard](storage-guard) is the first thing the kit runs, before any driver loads. It stops unless those arguments are in force, none of the drivers is in the kernel, and every disk is a RAM disk, a loop device or on USB. It runs again before each start, and in the installed SteamOS.
- A udev rule restarts the Mac at once if such a disk appears all the same.
- The test disk is never searched for: it is the RAM disk the kit made, or the one USB drive whose serial number you give. A USB drive that holds anything is refused.
- The kit changes nothing about how the Mac starts: no boot policy, no Stage 1, no EFI system partition.
- The sound drivers are refused the same way, so the kit is silent. A kit built with `--audio` has them, to check PipeWire with the Mac's card; every output is set to 0 and muted before anything else runs.
- The watchdog runs from the first second. A hang restarts the Mac within about a minute, a kernel panic after 10 seconds, and a start that takes longer than 90 minutes is ended.

## Which Mac

| Memory | What runs |
| --- | --- |
| 24 GB or more | everything |
| 16 or 18 GB | the install, then SteamOS in slot A; the update needs a USB drive |
| 8 GB | only with a USB drive |

The RAM disk is compressed and may take at most 60% of the memory. SteamOS's root filesystem takes about 3.9 GiB of it for each slot, Boot and the layer about 1 GiB. An 18 GB Mac may hold both slots, just: `kit.stages=all` tries. With `kit.disk=usb:SERIAL` the test disk is that USB drive, which must be empty and at least 48 GB; all of the test then runs on any Mac, and a second start of the kit goes on with the installation that is on it.

The Mac needs a wired network, built in or a USB adapter, for the 4.5 GB from Valve. Wi-Fi works too, but someone has to choose the network at the Mac (type the password as on a Belgian keyboard, the layout this test sets), and needs the Mac's own Wi-Fi firmware, which is normally on its disk; see below.

## Starting it

Download the `kit` artifact of a [Build run](../.github/workflows/build.yml), or build it with `kit/build-kit`, and check it with `sha256sum -c SHA256SUMS`. It has `vmlinuz`, `initramfs.img` and `cmdline`.

Start it from another computer through the m1n1 or aura proxy, over USB: the kernel, the Mac's device tree from the same Aurora kernel package, the initramfs, and the arguments in `cmdline`, all of them, with these behind them if you want them:

| Argument | Meaning |
| --- | --- |
| `kit.report=http://ADDRESS:PORT` | send the report there after each step |
| `kit.disk=usb:SERIAL` | use this USB drive instead of RAM (`lsblk -o NAME,SERIAL`) |
| `kit.mirror=http://ADDRESS:PORT` | get SteamOS from a `tools/valve-mirror` on the network; its signature is checked all the same |
| `kit.stages=install` | end after the first checks in slot A |
| `kit.stages=all` | update into slot B as well, whatever the memory |
| `kit.hold=MINUTES` | after the first checks, leave Game Mode to a person for so long |
| `kit.wait=SECONDS` | how long the summary stays on the screen (600) |

With m1n1's proxy client:

```
python3 proxyclient/tools/linux.py -b "$(cat cmdline) kit.report=http://ADDRESS:8099" vmlinuz MAC.dtb initramfs.img
```

No partition, boot entry or file on the Mac is needed, and none may be made for it.

For Wi-Fi, append the firmware the Aurora installer collected (`vendorfw/firmware.cpio` on the Mac's EFI system partition) to the initramfs:

```
mkdir kit && cp firmware.cpio kit/ && printf 'kit\nkit/firmware.cpio\n' | cpio -o -H newc >> initramfs.img
```

## What you see

1. `Aurora kit VERSION, kernel ...` and `storage-guard: no internal storage can be reached`. If it says `AURORA KIT: STOPPED` instead, it tells why, has done nothing, and restarts the Mac after a minute.
2. The SteamOS installer's first boot, as on any Mac: its checks, then the download with a progress bar.
3. SteamOS starts: Game Mode's welcome screen. The checks run behind it for about four minutes; do not touch the Mac.
4. With enough memory: the update (Game Mode stays on the screen), a restart into slot B, the same checks, and a restart back into slot A.
5. A text screen with one line per step and `RESULT: PASS` or `RESULT: FAIL (step)`. After ten minutes the Mac restarts into its own system. Holding the power button at any time does the same.

It takes about 45 minutes with everything, half of that for the download; 25 without the update. These are estimates until the first run on a Mac.

## The report

It lives in RAM, so take it off before the Mac restarts, one of these ways:

- `kit/receive-report DIRECTORY ADDRESS 8099` on a computer in the same network, and `kit.report=http://ADDRESS:8099` for the kit. Each step sends the whole report so far.
- A USB drive with a FAT or ext4 file system labelled `KITREPORT`: the kit writes an archive to it at the end.
- A photo of the summary, if nothing else worked.

`summary.txt` has the results. Each step has a directory with `result`, the journal, the kernel's messages and what its checks collected: `A/checks.txt` (the layer, FEX, Steam's client), `graphics.txt`, `sound.txt`, `screen.png`, `rauc.txt`. `disk.json` and `disk-before.json` are the partition tables.

## Games

Two games have never run on a Mac with this layer: Transport Fever 3 with 4x MSAA, which the layer's Mesa fix for multisampled render targets is for (M5 generation GPUs), and Balatro. They need a person who owns them, so start the kit with `kit.hold=60`, and with a USB drive as the test disk: Transport Fever 3 does not fit in RAM.

1. Wait until the welcome screen has been there for four minutes, then sign in to Steam. The account is on the test disk only. A RAM disk is gone after the restart; erase a USB drive.
2. Install Balatro and start it. Play a hand. Quit from its menu.
3. Install Transport Fever 3. In its settings, choose 4x MSAA, then load a map and move the camera for two minutes. Look for square blocks with wrong colours, which is what the fix is for.
4. Take a photo of anything wrong. The kit collects the rest when the time is up: the games' logs, crashes and GPU faults, in `games.txt`.

To go on before the time is up, `touch /run/kit-continue` as root.
