# Testing the speakers without sound

For a run of the built-in speakers' protection ([design.md](design.md#built-in-speakers)) on a Mac that must stay silent.

**Some Macs may play nothing, zeros included, and have no volume raised.** On such a Mac only this is allowed:

| Step | On such a Mac |
| --- | --- |
| 1 | allowed |
| 2 | **only if its speakers do not report voltage and current**, as on the J773g. On every other Mac the self-check plays zeros to the amplifiers, powers them, and raises their own volume from mute to the kernel's limit while it does. There is no way around that: the test ends after step 1 |
| 3 | allowed after step 2, **without the zeros** |
| 4 | **not allowed**: it is there to play something, and with a volume above 0 |

**The speakers' output does not start silent by itself.** When no volume is saved for it, as on a new system, aurora-audio's `aurora-speaker-default.lua` sets 50 % and unmuted each time that output is made. Up to aurora-audio 4.1.aurora2-36 it does the same with a saved volume of 0, muted or not. It is made again at every restart of PipeWire, and `speakers-off` and speakerguardd restart PipeWire. So step 1 has a file with which PipeWire itself makes every output at 0 and muted and refuses every change, until the file is gone. That is not what keeps the speakers silent, though: no sound device is open to anybody but root.

Steam, browsers and everything else that could play stay closed from the first step to the last. Go on only when a step showed exactly what it says. If it did not, or if anything is heard, turn the Mac off.

## 1. Without speakerguardd

This layer turns the speakers on by itself at the first start with a network, and the installer restarts straight into Game Mode. So the Mac needs these kernel arguments before SteamOS starts for the first time. In macOS, once Aurora Installer is done and before the Mac starts the new system, put this one line into the file `aurora/steamos-cmdline` on the ESP (`diskutil mount` makes it readable, as for [the first boot's report](../README.md#testing-on-a-mac)):

```
systemd.unit=multi-user.target systemd.mask=speakerguardd-v2.service systemd.mask=aurora-speaker-upgrade.service module_blacklist=snd_soc_macaudio,snd_soc_apple_mca,snd_soc_aop,snd_soc_t8152_aop_audio,snd_usb_audio
```

The last one keeps the Mac's own sound card away. SteamOS sets the volumes that a card itself has when it appears, on a new system those with a usual name to -20 dB, or 75 % and more, and what stops that can only be installed after the first start.

The first boot stops if it cannot use the file. Every slot that is set up later gets the arguments too, so the file stays there until the end of the test. Where SteamOS is already installed, the file changes nothing by itself: there, also add the line to the end of the arguments after `linux /aurora/vmlinuz` in `/efi/EFI/steamos/grub.cfg`, and restart.

**An installed SteamOS without the speakers yet** gets them with an update, and the layer that is running does that update. If `grep steamos-cmdline /usr/lib/steamos-aurora/slot-setup` prints nothing, that layer ignores the file: the new slot would start Game Mode without the arguments. So before that update, as root:

```
systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
```

systemd says that it does not know them yet; the update keeps the masks. Install the update, but do not restart. First add the line to the new slot as well:

```
mount /dev/disk/by-partsets/other/efi /mnt
```

There it goes to the end of the arguments after `linux /aurora/vmlinuz` in `/mnt/EFI/steamos/grub.cfg`. Then `umount /mnt`, and restart.

`multi-user.target` starts neither Game Mode nor Steam, and stays until the test is over. Log in on the console as `steamos`, which has no password yet. `cat /proc/cmdline` must end with that line; otherwise turn the Mac off. As root, make the rest last. Always stop the two before masking them: a mask does not stop a service that runs.

```
systemctl stop speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service speakerguardd-v2-session.service
```

**Then close all sound devices to everyone but root**, and make PipeWire ignore every card. PipeWire opens the speakers' PCM for some milliseconds when it starts with speakerguardd's graph. That happens before anything plays, and the amplifiers may power up. The first file prevents it. The second one stops SteamOS from setting a card's own volumes, and the third keeps every output at 0 and muted. The last is for an update of SteamOS, which otherwise drops them:

```
echo 'SUBSYSTEM=="sound", OWNER:="root", GROUP:="root", MODE:="0600", TAG-="uaccess", ENV{ACP_IGNORE}="1"' > /etc/udev/rules.d/72-aurora-silent.rules
ln -s /dev/null /etc/udev/rules.d/90-alsa-restore.rules
mkdir -p /etc/pipewire/pipewire.conf.d
cat > /etc/pipewire/pipewire.conf.d/99-aurora-silent.conf <<'END'
node.rules = [
  {
    matches = [ { media.class = "~Audio/(Sink|Duplex).*" } ]
    actions = {
      update-props = {
        state.restore-props = false
        node.param.Props = {
          mute = true
          channelVolumes = [ 0.0 ]
          params = [ "channelmix.lock-volumes" true ]
        }
      }
    }
  }
]
END
printf '%s\n' /etc/udev/rules.d/{72-aurora-silent,90-alsa-restore}.rules /etc/pipewire/pipewire.conf.d/99-aurora-silent.conf > /etc/atomic-update.conf.d/aurora-silent.conf
```

As long as the first file is there, no program of the user's has any sound, on HDMI, DisplayPort and the headphone jack either. That is meant: on many Macs the driver sends the jack's PCM to the speakers too until something switches it over.

`systemctl unmask` cannot lift the two `systemd.mask=` arguments, and step 2 has to. It needs the sound card as well. So delete those two and `module_blacklist=` with what follows it from `/efi/EFI/steamos/grub.cfg`, not from the file on the ESP, and restart. No program can play now except directly through ALSA, and only root:

- `pgrep -a pipewire` prints nothing.
- `ls /run/speakerguardd-graph/pipewire` finds nothing.
- **The rule holds:** `stat -c '%a %U %n' /dev/snd/*C*` says `600 root` for every device, and there is a `D1p`, the speakers' own. As `steamos`, `for i in /dev/snd/*C*; do test -r $i && echo $i; done; echo looked` prints only `looked`. Look again after every restart. If it does not hold, udev may have missed the file: `udevadm control --reload`, then `udevadm trigger --settle --action=add --subsystem-match=sound`.

## 2. speakerguardd, without PipeWire

**On a Mac whose speakers report voltage and current, the self-check plays zeros to the amplifiers.** That powers them up, and by speakerguardd's sources the kernel holds the amplifiers' own volume at its limit meanwhile, not at mute. Whether this clicks is not known. Nothing from step 1 stops it, because it runs as root. So this step is not allowed on such a Mac if it may play nothing or have no volume raised. On a Mac without such a report, such as the J773g, nothing opens the speakers in this step, by the same sources.

Not yet on J716, K114 and J773g: `aurora-speaker-upgrade` cannot finish there before Aurora's packages contain aurora-silicon/speakerguardd#466.

```
systemctl unmask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl start aurora-speaker-upgrade.service
```

- `systemctl is-active speakerguardd-v2.service` says `active`, or the journal says why this Mac's speakers are refused. Then `ls /run/speakerguardd-graph/pipewire` finds nothing and the test ends here.
- The speakers' PCM is closed: `cat /proc/asound/Apple*/pcm1p/sub0/status` says `closed`. Look again after each of the following. This shows only the moment: it also says `closed` right after something had the PCM open.
- After `systemctl kill --kill-whom=main -s KILL speakerguardd-v2.service` it is active again within seconds, and `ls /run/speakerguardd-graph/pipewire` still finds the graph.
- After `systemctl stop speakerguardd-v2.service` the graph goes within a minute. After `systemctl start speakerguardd-v2.service` it is back.
- When it cannot start again, the graph goes within three minutes, and `systemctl is-failed steamos-aurora-speakers-off.service` does not say `failed`:

  ```
  mkdir -p /run/systemd/system/speakerguardd-v2.service.d
  printf '[Service]\nExecStart=\nExecStart=/usr/bin/false\n' > /run/systemd/system/speakerguardd-v2.service.d/90-test.conf
  systemctl daemon-reload; systemctl restart speakerguardd-v2.service
  ```

  Without that file the graph is back after this. systemd counts the failed starts of the last two minutes, and refuses another one until they are forgotten:

  ```
  systemctl daemon-reload; systemctl reset-failed speakerguardd-v2.service; systemctl restart speakerguardd-v2.service
  ```

## 3. With PipeWire, the amplifiers not connected

`speakerguardd-v2-session.service` stays masked. It alone connects the graph with the amplifiers, and without its report speakerguardd never asks the kernel to release them. The rule from step 1 stays too. Without it PipeWire opens the speakers' PCM in this step, and `/proc/asound` is too slow to show that. So first see again that the rule holds.

```
systemctl --global unmask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service
```

Restart, and see once more that the rule holds, before any of the commands below: `wpctl`, `pw-cli` and `pw-cat` start PipeWire if it is not running yet. As the user `steamos`:

- `journalctl --user -b -u pipewire.service | grep 'playback open failed'` says `No such device` or `Permission denied`: PipeWire tried the speakers and could not open them.
- `wpctl status` lists `sgv2.voicing.<model>`. This is the speakers' output, and programs can choose it. It and every other sink say `[vol: 0.00 MUTED]`. If one does not, turn the Mac off.
- It must lead nowhere yet:
- `pw-cli ls Node | grep -F sgv2.speaker.` prints nothing. That is the amplifiers' own node, past the protection, and PipeWire cannot make it while the rule is there.
- Not on a Mac that may play nothing: zeros into `sgv2.voicing.<model>` play to their end: `head -c 1920000 /dev/zero | pw-cat --playback --raw --target sgv2.voicing.<model> -`.
- As root, with speakerguardd taken away as in step 2: `wpctl status` has no speakers any more.

## 4. With the amplifiers

**Not allowed on a Mac that may play nothing or have no volume raised.** On any other only with the go-ahead of whoever is responsible for it. Everything that plays can be heard from here on, once a volume is above 0. **The udev rule goes first**, because with it nothing can reach the amplifiers. At the next start of PipeWire they may power up. As root:

```
rm /etc/udev/rules.d/72-aurora-silent.rules
systemctl --global unmask speakerguardd-v2-session.service
systemctl reboot
```

- `stat -c '%a %U %n' /dev/snd/*C*` no longer says `600` for the speakers' card.
- The first run plays zeros only, as in step 3. The PCM is open while they play, and closed some seconds later. PipeWire's outputs are still at 0 and muted.
- For anything after that, delete `/etc/pipewire/pipewire.conf.d/99-aurora-silent.conf` and restart. **The volume is then at 50 % and not muted.**
- Never name `sgv2.speaker.<model>` as a target. By speakerguardd's sources the kernel refuses to play there without its grant, but nobody has tested that here.

## Afterwards

These steps leave a Mac whose speakers stay silent. The order matters: masking a service does not stop one that runs, and Game Mode must not start before that is certain.

1. As root, stop the two services and mask everything of step 1 again. If step 4 took the udev rule or the file for PipeWire away, also run step 1's commands for the four files again. Then restart:

   ```
   systemctl stop speakerguardd-v2.service aurora-speaker-upgrade.service
   systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
   systemctl --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service speakerguardd-v2-session.service
   ls $(cat /etc/atomic-update.conf.d/aurora-silent.conf) && systemctl reboot
   ```

2. See that nothing is left. `pgrep -a pipewire` and `pgrep -af speakerguardd` print nothing, `systemctl is-active speakerguardd-v2.service` says `inactive`, `ls /run/speakerguardd-graph/pipewire` finds nothing, and the rule holds as in step 1.
3. Only then take the arguments out. Delete `systemd.unit=multi-user.target` from `/efi/EFI/steamos/grub.cfg`: removing the file on the ESP does not change a slot that is already set up. Leave `module_blacklist=` and the two `systemd.mask=` in `/esp/aurora/steamos-cmdline` if the Mac has to stay silent, so that a new installation does too; otherwise remove the file. Restart. Game Mode starts, without any sound.

**The files stay as long as the Mac has to be silent**, not only for the test. Without the udev rule any program can open the speakers' PCM, and PipeWire does so each time it starts with speakerguardd's graph. To give the speakers back, delete all that `/etc/atomic-update.conf.d/aurora-silent.conf` lists, and that file, and restart.

**PipeWire again needs its own go-ahead** from whoever is responsible for that Mac. With PipeWire's units unmasked, `speakerguardd-v2-session.service` still masked and the files in place, Steam and every other program find only outputs that lead nowhere, at 0 and muted. Without the files they play through HDMI and DisplayPort, a headphone jack, USB and Bluetooth, at the volume saved for each. **An update of SteamOS unmasks PipeWire's units too:** it keeps the two services masked, but not those (`/etc/systemd/user` is not on SteamOS's list of files to keep). The files are kept only because of the list; that is read from SteamOS's scripts and not tested, so see in the new slot that they are there. Mask PipeWire's units again before Game Mode starts there: with `systemd.unit=multi-user.target` in `/esp/aurora/steamos-cmdline` before the update, it does not start by itself. That needs a running layer that knows the file (step 1).
