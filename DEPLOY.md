# SEO board: deploy on an Oracle Cloud VM (all in Docker)

Address: `https://seo.tomlowndes.co.uk`. Login via `https://auth.tomlowndes.co.uk` with password plus 2FA.
Everything runs in Docker: Caddy (HTTPS), the board, and Authelia (login). Only ports 80 and 443 are public.

You need: an Oracle Cloud VM (Ubuntu 22.04 or 24.04), your domain, and a password you choose. An Ahrefs API key is optional.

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
4. Open the menu, then Settings. Add Google, Clarity and, if you have one, an optional Ahrefs key. Secrets stay on the VM. Pages only show the last four characters.
5. On Overview, type a domain and press Check to see live Domain Rating when an Ahrefs key is saved.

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

## Live sources
Open the burger menu, then Settings.

**Google Analytics 4 and Search Console**
1. In Google Cloud Console, create an OAuth client of type Web application. Enable the Google Analytics Data API, Google Analytics Admin API and Google Search Console API.
2. Copy the redirect URI shown on the Settings page (for the live site it is `https://seo.tomlowndes.co.uk/api/google/callback`) into the client's authorised redirect URIs.
3. Save the client ID and secret, then press Connect with Google. Use a Google account that already has access to the GA4 property and Search Console site. A service account is not used.
4. Pick or type the GA4 property ID (`442284862` or `properties/442284862`) and the Search Console site (`sc-domain:example.co.uk`).

**Microsoft Clarity**
1. In the Clarity project, open Settings, Data Export, and generate an API token.
2. Save the token and the project ID (the ID in the Clarity URL). Heatmap images stay in Clarity; the board links to `https://clarity.microsoft.com/projects/view/<project_id>/heatmaps`.
3. Clarity allows 10 API requests per project per day. The board caches results on disk for 6 hours.

**Ahrefs**
Optional. Save a key only if you want live Domain Rating.

## Using the board
- **Menu:** the burger button opens Overview, Traffic, Search, Reports, Heatmaps & UX, Tools and Settings.
- **Print or save as PDF:** the "Print or save as PDF" button.
- **Save snapshot:** the "Save snapshot (HTML)" button downloads a standalone copy of the board.
- **Tools:** upload Semrush or Screaming Frog CSV exports. Files stay in the browser tab.

## ZimaOS
If the NAS already uses ports 80 and 443, start with the ZimaOS overlay so Caddy does not bind those ports:
```
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml -f docker-compose.zimaos.yml up -d --build
```
Point Cloudflare Tunnel at Caddy on the `seo-board` Docker network, port 80. The Oracle `docker-compose.yml` flow is unchanged if you do not add this overlay.

Monthly PDFs are listed on the Reports page. Mount the n8n reports folder read-only into the app as `/reports`, and set `REPORTS_DIR=/reports`. To enable **Generate PDF now**, set `N8N_PDF_WEBHOOK_URL` and `N8N_PDF_WEBHOOK_SECRET` on the app container. Keep those values private; they are never shown in the board.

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
- **"No Ahrefs key saved yet":** Ahrefs is optional. Open Settings from the menu and paste a key if you want Domain Rating.
- **Google will not connect:** check the redirect URI matches Settings exactly, including `https://`.
- **Clarity figures look old:** the board reuses a saved copy for 6 hours to stay inside the daily limit.
- **Logs:** `docker compose logs -f seo-board`, `docker compose logs -f authelia`, `docker compose logs -f caddy`.

## Notes
- `.env`, the Authelia database and notification file, and `shares/` stay on the VM and git ignores them. The Authelia config files are in the repo as templates. Edit them on the VM and keep a private backup of your filled-in copies.
- Exports are uploaded in the browser each visit and are not saved on the server.
