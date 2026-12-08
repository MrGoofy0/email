# GoofyMail

A rootless Termux email dashboard using Flask, SQLite and Gmail SMTP.

## Features

- Local web dashboard on port **9001**, accessible from devices on the same private Wi-Fi network.
- Gmail SMTP over SSL (port 465).
- HTML email editor with sandboxed live preview.
- CSV recipient import and duplicate filtering.
- Sends one separate email per recipient; recipient addresses are not exposed to other recipients.
- Campaign progress and SQLite sent/failed history.
- SMTP connection test.
- No admin login, as requested.

## Important safety notes

- Send only to people who have explicitly agreed to receive your messages.
- Use only the Gmail account configured for SMTP. The app does not support spoofing arbitrary From addresses.
- A campaign is limited to 50 recipients and sends with a 2-second pause between messages. Gmail may enforce lower limits or block suspicious activity.
- SMTP acceptance is not a guarantee of inbox delivery.
- This app has no login. Anyone on the same private Wi-Fi can access the dashboard and trigger email sends. Do not use it on public Wi-Fi, expose it to the internet, or put it behind a public tunnel.
- Keep your Google App Password private. Never commit the `.env` file to GitHub.
- Use a dedicated Google App Password and revoke it when no longer needed.

## 1. Install Termux packages

Use a current Termux installation, then run:

```bash
pkg update && pkg upgrade -y
pkg install python git -y
```

## 2. Download the project

```bash
git clone https://github.com/MrGoofy0/email.git
cd email
```

## 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

## 4. Configure Gmail

Create a local environment file:

```bash
cp .env.example .env
nano .env
```

Set your Gmail address, Google App Password and sender display name:

```env
GMAIL_ADDRESS=youraddress@gmail.com
GMAIL_APP_PASSWORD=your-16-character-app-password
SENDER_NAME=Your Name
```

Do not use your normal Gmail password. Google App Passwords require 2-Step Verification and may not be available for every account. Do not share the App Password.

## 5. Start GoofyMail

```bash
python app.py
```

Open on the same phone:

`http://127.0.0.1:9001`

Open from another device on the same Wi-Fi:

`http://PHONE_LAN_IP:9001`

Find the phone's Wi-Fi IP in Android Wi-Fi network details. Both devices must be on the same network.

## 6. Use

1. Check the SMTP status and click **Test Gmail SMTP**.
2. Add recipients manually or import a CSV file containing email addresses.
3. Enter a subject and write/paste your HTML email.
4. Confirm that every recipient agreed to receive the email.
5. Start the campaign and monitor progress.
6. Review sent/failed records in history.

## Stop the server

Press `CTRL + C` in Termux.

## Notes

- SQLite database is created locally at `instance/goofymail.db`.
- Runtime database and credentials are excluded from Git.
- HTML email rendering differs between Gmail, Outlook and other mail apps. Prefer simple tables and inline CSS.
