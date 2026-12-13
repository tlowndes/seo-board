# SEO board: deploy on an Oracle Cloud VM with Docker

Address: `https://seo.tomlowndes.co.uk`. Login via Authelia at `https://auth.tomlowndes.co.uk` with password plus 2FA.
The app runs in Docker on localhost ports 8080 and 9091. Caddy on the VM is the only thing on the public internet (ports 80 and 443). Port 3000 is not used.

You need: an Oracle Cloud VM (Ubuntu 22.04 or 24.04), your domain, an Ahrefs API v3 key (free), and a password you choose.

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

## 4. Install Docker, Git, GitHub CLI and Caddy
```
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git curl gh debian-keyring debian-archive-keyring apt-transport-https
sudo usermod -aG docker $USER
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```
Log out and back in so the Docker group applies.

## 5. Get the code from GitHub
```
gh auth login            # choose GitHub.com, HTTPS, and log in with your browser
gh repo clone tlowndes/seo-board ~/seo-board
cd ~/seo-board
```

## 6. Add your Ahrefs key
```
cp .env.example .env
nano .env                # paste your key after AHREFS_API_KEY=
```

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
docker compose ps        # both services should say "running"
```

## 9. Set up HTTPS and routing (Caddy)
```
sudo cp ~/seo-board/Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
Caddy gets the HTTPS certificates automatically on first visit.

## 10. First login and 2FA
1. Open `https://seo.tomlowndes.co.uk` and log in as `tom`.
2. Authelia asks you to register 2FA. The code is written to a file: `cat ~/seo-board/authelia/notification.txt`. Enter the code it shows.
3. Scan the QR code with an authenticator app, then enter the 6-digit code.
4. Type a domain and press Check to see live Domain Rating.

## Using the board
- **Print or save as PDF:** the "Print or save as PDF" button.
- **Save snapshot:** the "Save snapshot (HTML)" button downloads a standalone copy with the current numbers. You can send it to a client, and they can open it in any browser without logging in.

## Client share links (no login, expiring)
Use these to send a client a report without giving them access to the board.
1. Click "Save snapshot (HTML)" and note where the file is saved.
2. On the VM, from `~/seo-board`:
```
python3 share.py create ~/Downloads/seo-board-2026-12-13.html --days 7 --label "Client name"
```
It prints a link like `https://seo.tomlowndes.co.uk/s/...`. Send that link.
3. Manage links:
```
python3 share.py list          # active and expired links
python3 share.py revoke TOKEN  # cut off a link now
```
Links are random and expire after the days you set. Only the snapshot is shared, not the live board or the login page. Upload the snapshot with `scp` from your computer first.

## Updating later
```
cd ~/seo-board
git pull
docker compose up -d --build
```

## Troubleshooting
- **Page does not load:** check ports 80 and 443 are open (Oracle and the VM firewall), and `sudo systemctl status caddy`.
- **Login page does not load:** check the `auth` A record and `docker compose ps`.
- **"AHREFS_API_KEY is not set":** check `.env`, then `docker compose up -d`.
- **Logs:** `docker compose logs -f seo-board` or `docker compose logs -f authelia`.

## Notes
- `.env` and the Authelia database and notification file stay on the VM, and git ignores them. The Authelia config files are in the repo as templates. Edit them on the VM, and keep a private backup of your filled-in copies.
- Exports are uploaded in the browser each visit and are not saved on the server.
