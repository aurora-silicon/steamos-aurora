# Keys

- `valve-steamos-ca.pem`: Valve's public SteamOS image CA (`CN=steamdeck-images`, valid 2021-11-23 to 2038-04-28, SHA-256 fingerprint `D5:62:FE:FE:25:1B:76:EA:B0:E9:E9:99:35:4A:D1:86:B8:EB:2E:2F:B3:45:0F:AD:BE:C7:F6:AA:59:B6:02:D9`). Taken from `/etc/rauc/trusted_keys/ba942c60.0` in SteamOS for ARM 0.4.5 (build 20261022.6150929), whose RAUC bundle chains to it. A trust anchor only, not Valve software.
- `pacman/`: the public keys of the package repositories the builds install from, in pacman's keyring format, so a build trusts the same keys on every machine:
  - `archlinuxarm*`: Arch Linux ARM, from its package `archlinuxarm-keyring 20240419-2`: the build system key (`68B3537F39A313B3E574D06777193F152BDBE6A6`), which signs its packages and the root archive the builder container starts from.
  - `asahi-alarm*`: Asahi ALARM, from [asahi-alarm-keyring](https://github.com/asahi-alarm/asahi-alarm-keyring) `5103f1eb621b`.
  - `aurora*`: Aurora's `[aurora]` packages, from alarm-aurora's `aurora-keyring`.
