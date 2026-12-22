# Testing the speakers without sound

For a run of the built-in speakers' protection ([design.md](design.md#built-in-speakers)) on a Mac that must stay silent. No step may depend on the volume.

**"0.00 and muted" protects nothing here.** aurora-audio's `aurora-speaker-default.lua` takes a saved volume of 0 for a fault, muted or not, and sets 50 % and unmuted each time the speakers' output is made. It is made again at every restart of PipeWire, and `speakers-off` and speakerguardd restart PipeWire.

Steam, browsers and everything else that could play stay closed from the first step to the last. Go on only when a step showed exactly what it says. If it did not, or if anything is heard, turn the Mac off.

## 1. Without speakerguardd

This layer turns the speakers on by itself at the first start with a network. So before the very first start, add this to the end of the `linux` line in `EFI/steamos/grub.cfg`, on the EFI partition of SteamOS's slot:

```
systemd.unit=multi-user.target systemd.mask=speakerguardd-v2.service systemd.mask=aurora-speaker-upgrade.service
```

`multi-user.target` starts neither Game Mode nor Steam, and stays on that line until the test is over. As root, make the rest last:

```
systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service speakerguardd-v2-session.service
```

Take the two `systemd.mask=` out of the line again and restart. No program can play now except directly through ALSA:

- `pgrep -a pipewire` prints nothing.
- `ls /run/speakerguardd-graph/pipewire` finds nothing.

## 2. speakerguardd, without PipeWire

The self-check sends zeros to the amplifiers, on Macs whose speakers report voltage and current. That powers them up. Whether this clicks is not known. On a Mac without such a report, such as the J773g, nothing opens the speakers in this step.

Not yet on J716, K114 and J773g: `aurora-speaker-upgrade` cannot finish there before Aurora's packages contain aurora-silicon/speakerguardd#466.

```
systemctl unmask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl start aurora-speaker-upgrade.service
```

- `systemctl is-active speakerguardd-v2.service` says `active`, or the journal says why this Mac's speakers are refused. Then `ls /run/speakerguardd-graph/pipewire` finds nothing and the test ends here.
- The speakers' PCM is closed: `cat /proc/asound/Apple*/pcm1p/sub0/status` says `closed`. Look again after each of the following.
- After `systemctl kill --kill-whom=main -s KILL speakerguardd-v2.service` it is active again within seconds, and `ls /run/speakerguardd-graph/pipewire` still finds the graph.
- When it cannot start again, the graph goes within three minutes, and `systemctl is-failed steamos-aurora-speakers-off.service` does not say `failed`:

  ```
  mkdir -p /run/systemd/system/speakerguardd-v2.service.d
  printf '[Service]\nExecStart=\nExecStart=/usr/bin/false\n' > /run/systemd/system/speakerguardd-v2.service.d/90-test.conf
  systemctl daemon-reload; systemctl restart speakerguardd-v2.service
  ```

  Without that file, after `systemctl daemon-reload` and `systemctl restart speakerguardd-v2.service`, the graph is back.

## 3. With PipeWire, the amplifiers not connected

`speakerguardd-v2-session.service` stays masked. It alone connects the graph with the amplifiers, and without its report speakerguardd never asks the kernel to release them.

```
systemctl --global unmask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service
```

Restart. As the user `steamos`:

- `wpctl status` lists `sgv2.voicing.<model>`. This is the speakers' output, and programs can choose it. It must lead nowhere yet:
- `pw-link -l | grep sgv2.speaker` prints nothing, and the PCM is closed.
- Zeros into it, `head -c 1920000 /dev/zero | pw-cat --playback --raw --target sgv2.voicing.<model> -`: the PCM stays closed while they play.
- Never name `sgv2.speaker.<model>` as a target. It is the amplifiers' own node, past the protection. By speakerguardd's sources the kernel refuses to play there without its grant, but nobody has tested that here.
- As root, with speakerguardd taken away as in step 2: `wpctl status` has no speakers any more.

## 4. With the amplifiers

Only with the go-ahead of whoever is responsible for that Mac. From here on everything that plays is heard, and the volume starts at 50 %. The first run plays zeros only, as in step 3, with `speakerguardd-v2-session.service` unmasked and the Mac restarted. The PCM is then open while they play, and closed some seconds later.

## Afterwards

To leave the Mac silent, mask the two services of step 1 again before Game Mode starts.
