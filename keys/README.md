# Keys

- `valve-steamos-ca.pem`: Valve's public SteamOS image CA (`CN=steamdeck-images`, valid 2021-11-23 to 2038-04-28, SHA-256 fingerprint `D5:62:FE:FE:25:1B:76:EA:B0:E9:E9:99:35:4A:D1:86:B8:EB:2E:2F:B3:45:0F:AD:BE:C7:F6:AA:59:B6:02:D9`). Taken from `/etc/rauc/trusted_keys/ba942c60.0` in SteamOS for ARM 0.4.5 (build 20261022.6150929), whose RAUC bundle chains to it. A trust anchor only, not Valve software.
