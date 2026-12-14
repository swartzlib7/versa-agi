# Local AI Server on Windows (WSL)

A **Local AI Server** runs the models for other Versa AGi machines. Those machines reach it over SSH: each one keeps an SSH tunnel to the server and uses the inference port through it. So the only thing the server has to offer the network is its SSH port, 22.

On Windows the server runs inside WSL, and Windows does not pass a port on to WSL for other devices by itself. This page sets that up by hand.

> **A machine made by the Versa AGi Installer and Runner** ("Ubuntu on This PC") does not offer Local AI Server yet. This page is for a WSL you set up yourself. For a page or service an agent runs on such a machine, open its port in the app: **Settings**, "Reachable on the Network".

## What you need

- Windows 11 with WSL 2 and Ubuntu 24.04 (`wsl --install`)
- WSL in its default network mode. Do not switch on mirrored networking for this: it changes every WSL machine on the PC.
- PowerShell as Administrator
- Windows' own OpenSSH Server switched off, if you installed it: it would hold port 22 (`Stop-Service sshd; Set-Service sshd -StartupType Disabled`)

## 1. SSH inside WSL

```bash
sudo apt update && sudo apt install -y openssh-server
sudo service ssh start
```

Check from Windows that WSL passes it to this PC:

```powershell
ssh USER@127.0.0.1 echo ok
```

## 2. Pass the port on from the PC's network address

Find the PC's address on your network (`ipconfig`, the IPv4 address of the Wi-Fi or Ethernet adapter). Then, in PowerShell as Administrator:

```powershell
netsh interface portproxy add v4tov4 listenaddress=192.168.x.x listenport=22 connectaddress=127.0.0.1 connectport=22
netsh interface portproxy show v4tov4
```

- Use the PC's own address, never `0.0.0.0`. A forward from `0.0.0.0` also takes `127.0.0.1:22` on the PC, and WSL then loses it.
- The forward belongs to that address. When the PC gets another address, delete the forward and add it again. A fixed address for the PC in your router avoids this.

## 3. Windows firewall

```powershell
New-NetFirewallRule -DisplayName "Versa AGi Server SSH" -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow -Profile Private,Domain -RemoteAddress LocalSubnet
```

The rule lets in devices on your own network only, and only while Windows calls the network Private or Domain. On a network Windows calls Public the port stays closed.

The inference port (8080, or 11434 for Ollama) is **not** opened. Clients use it through the SSH tunnel, so the model traffic and its key are encrypted on the network.

## 4. Connect a client

On the **client** (the machine with the agents):

```bash
WIN_IP="192.168.x.x"
ssh-copy-id -i ~/.ssh/id_ed25519.pub USER@$WIN_IP
ssh -o ConnectTimeout=5 USER@$WIN_IP echo "SSH works"
ssh -N -L 8080:localhost:8080 USER@$WIN_IP &
curl -sf --connect-timeout 5 -H "Authorization: Bearer versa-sk" http://localhost:8080/v1/models
```

> **Too many authentication failures:** `ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 USER@$WIN_IP`.

> **The PC ran Linux on the same address before:** `ssh-keygen -R 192.168.x.x`.

Setup on the client creates `versa-agi-tunnel.service` for the standing tunnel. Inference location defaults to **this machine**; choose **Remote server** only for this setup.

## Good to know

- Through the forward, the SSH server in WSL sees every device on the network as `127.0.0.1`. Keep login by key only.
- WSL stops when nothing runs in it. Keep a WSL window open, or start WSL at sign-in, so the server stays up.

## Take it away again

```powershell
netsh interface portproxy delete v4tov4 listenaddress=192.168.x.x listenport=22
Remove-NetFirewallRule -DisplayName "Versa AGi Server SSH"
```

## Related

- [Models](models.md) — client `model refresh`
- [Backup and restore](backup-restore.md)
