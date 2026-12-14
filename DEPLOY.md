# SEO board: deploy on an Oracle Cloud VM (all in Docker)

Address: `https://seo.tomlowndes.co.uk`. Login via `https://auth.tomlowndes.co.uk` with password plus 2FA.
Everything runs in Docker: Caddy (HTTPS), the board, and Authelia (login). Only ports 80 and 443 are public.

You need: an Oracle Cloud VM (Ubuntu 22.04 or 24.04), your domain, an Ahrefs API v3 key (free), and a password you choose.

## Quick install (after steps 1 to 3 and the code is on the VM)
From `~/seo-board`, run `bash install.sh`. It asks for your email and a login password, sets up the secrets and starts everything. Add your Ahrefs key afterwards on the Settings page. The steps below are the same work done by hand.

## 1. Create the VM
1. Oracle Cloud Console, Compute, Instances, Create instance.
2. Image: Ubuntu 24.04. Shape: any Always Free option.
3. Tick "Assign a public IPv4 address". Add your SSH key. Create. Note the public IP.

## 2. Open ports 80 and 443
1. Instance, Subnet, Security List: add ingress rules for TCP 80 and TCP 443 from 0.0.0.0/0.
2. On the VM:
```
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo apt install -y iptables-persistent
sudo netfilter-persistent save
```

## 3. DNS
Two A records at your registrar, both pointing at the VM's public IP: `seo` and `auth` (for tomlowndes.co.uk).

## 4. Install Docker and GitHub CLI
```
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git gh
sudo usermod -aG docker $USER
```
Log out and back in so the Docker group applies.

## 5. Get the code
```
gh auth login            # choose GitHub.com, HTTPS, and log in with your browser
gh repo clone tlowndes/seo-board ~/seo-board
cd ~/seo-board
```

## 6. Prepare the settings file
```
cp .env.example .env
```
You don't add the Ahrefs key here. You add it on the board's Settings page after you log in (step 9).

## 7. Set up login with 2FA (Authelia)
1. Password hash (type your password when asked):
```
docker run --rm authelia/authelia:latest authelia crypto hash generate argon2 --password 'YOUR_PASSWORD'
```
Copy the line starting `$argon2id$`.
2. Make three secrets. Run this three times and keep the results:
```
openssl rand -hex 32
```
3. Edit the config:
```
nano authelia/configuration.yml     # replace the three REPLACE_WITH_LONG_RANDOM_HEX values with your secrets (each different)
nano authelia/users_database.yml    # replace REPLACE_WITH_ARGON2_HASH and your email
```

## 8. Start everything
```
docker compose up -d --build
docker compose ps        # all three services should say "running"
```
Caddy gets the HTTPS certificates automatically on first visit.

## 9. First login and 2FA
1. Open `https://seo.tomlowndes.co.uk` and log in as `tom`.
2. Authelia asks you to register 2FA. The code is written to a file: `cat ~/seo-board/authelia/notification.txt`. Enter the code it shows.
3. Scan the QR code with an authenticator app, then enter the 6-digit code.
4. Click Settings at the top of the board, paste your Ahrefs key and press Save. The key is stored on the VM. The page only shows its last four characters.
5. Type a domain and press Check to see live Domain Rating.

## Option: test through a Cloudflare Tunnel (no open ports)
Use this to try the site through Cloudflare first. Your domain's DNS must be managed by Cloudflare.
1. Cloudflare dashboard, Zero Trust, Networks, Tunnels, Create a tunnel (Cloudflared). Copy the token.
2. Delete the `seo` and `auth` A records at your registrar if you've added them. Cloudflare creates them for you.
3. In the tunnel's Public hostnames, add two: `seo.tomlowndes.co.uk` and `auth.tomlowndes.co.uk`. Both: service type HTTP, URL `caddy:80`.
4. On the VM, add the token to `.env`: `CLOUDFLARE_TUNNEL_TOKEN=paste_here`
5. Start with both files: `docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d --build`
6. Open `https://seo.tomlowndes.co.uk`. The Oracle ports 80 and 443 can stay closed.

## Updating
```
cd ~/seo-board
git pull
docker compose up -d --build
```

## Using the board
- **Print or save as PDF:** the "Print or save as PDF" button.
- **Save snapshot:** the "Save snapshot (HTML)" button downloads a standalone copy of the board.

## Client share links (no login, expiring)
1. Click "Save snapshot (HTML)" and note where the file is saved.
2. Copy it to the VM (`scp` from your computer), then on the VM, from `~/seo-board`:
```
python3 share.py create ~/seo-board-2026-12-13.html --days 7 --label "Client name"
```
It prints a link like `https://seo.tomlowndes.co.uk/s/...`. Send that link.
3. Manage links:
```
python3 share.py list          # active and expired links
python3 share.py revoke TOKEN  # cut off a link now
```
Share links are random and expire after the days you set. They show only the snapshot, not the board or the login.

## Troubleshooting
- **Page does not load:** check ports 80 and 443 are open (Oracle and the VM firewall), and `docker compose ps`.
- **Login page does not load:** check the `auth` A record and `docker compose logs -f caddy`.
- **"No Ahrefs key saved yet":** open Settings on the board and paste your key.
- **Logs:** `docker compose logs -f seo-board`, `docker compose logs -f authelia`, `docker compose logs -f caddy`.

## Notes
- `.env`, the Authelia database and notification file, and `shares/` stay on the VM and git ignores them. The Authelia config files are in the repo as templates. Edit them on the VM and keep a private backup of your filled-in copies.
- Exports are uploaded in the browser each visit and are not saved on the server.
