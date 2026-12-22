# Secure Mobile Paired Mode (Mode B)

Off by default. The app listens on 127.0.0.1 only until you opt in. It never opens router ports and never falls back to HTTP.

## One-time setup (Windows PC)
1. `winget install FiloSottile.mkcert`, reopen PowerShell.
2. `.\scripts\local_https_setup.ps1` (creates `storage\certs\medplain.pem` and `medplain-key.pem`).
3. `cd frontend; npm run build; cd ..`
4. `.\run.ps1 -Lan`, sign in at https://127.0.0.1:8443, open Privacy & Security, switch network pairing on.
If step 2 was skipped, pairing shows **Not Ready** and the switch is refused.

## Trusting the certificate on your phone
Copy only `rootCA.pem` (path printed by the script; never `rootCA-key.pem`).
- **Android:** Settings > Security > Encryption & credentials > Install a certificate > CA certificate > choose the file. Chrome on Android trusts user-installed CAs.
- **iOS:** AirDrop/email the file, open it, Settings > Profile Downloaded > Install, then Settings > General > About > Certificate Trust Settings > enable full trust.
- **Windows:** `mkcert -install` already did this.
Remove the CA from phones when you stop using pairing.

## Pairing
Privacy & Security > Create pairing code. A QR and an 8-digit code appear for 2 minutes and work once. Scan the QR, or open the address and enter the code. After 5 wrong tries from one device, it is blocked for 5 minutes.

## Controls
Paired devices are listed with a Revoke button. The kill switch turns network access off and signs out every paired device at once. Paired sessions expire after 12 hours. Only private addresses (10.x, 172.16-31.x, 192.168.x) over HTTPS are accepted.
