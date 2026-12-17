# ShieldHer

Trip check-ins for women travelling alone. You start a trip and pick one person you trust. If you stop moving, head the wrong way or run late, ShieldHer asks "Are you safe?". If you don't answer, your contact gets an SMS with your last location. The server keeps the trip clock, so the SMS still goes out when your phone loses internet.

Stack: Python, Flask, SQLite, vanilla JavaScript, Leaflet with OpenStreetMap. No build step.

## Run it on your laptop

You need Python 3.10 or newer.

```bash
cd shieldher
python -m venv .venv
# Windows:   .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The demo trip is at http://127.0.0.1:5000/app?demo=1.

Run the tests:

```bash
pip install pytest
python -m pytest -q
```

Note: browsers only share location on `https://` sites or on `localhost`. A real trip opened on your phone through your laptop's IP address (like `http://192.168.1.5:5000`) can't read your location. The demo trip doesn't need location, so it works anywhere. For real trips on a phone, deploy first (see below).

## The live demo, step by step

Use two screens: your laptop for the trip, and a second device (phone or second laptop) for the contact.

| Your demo step | What you do | What the audience sees |
|---|---|---|
| 1. A girl starts her journey | Open `/app?demo=1`, type the contact's number, press Start trip | Trip page with the map. Contact's screen gets the "started a trip" SMS |
| 2. AI detects an unexpected delay | Nothing. The auto stops by itself halfway (about 35 s in) | About 20 s later the server notices she hasn't moved |
| 3. App asks her to confirm she is safe | Nothing | "Are you safe?" dialog, beep, vibration, 30 s countdown |
| 4. She doesn't respond | Don't tap anything | Countdown runs |
| 5 and 6. Internet is switched off | Press "Demo: cut this page's internet" in the dialog, or turn off Wi-Fi | Page shows "No internet on this phone" and when the server will text |
| 7. SMS fallback | Wait for the countdown to end | The server raises the alert and sends the SMS itself |
| 8. Trusted contact receives the alert | Show the second screen | Live status page turns red, the SMS arrives |

Finish by bringing the internet back and tapping "I'm safe now": the contact gets a follow-up SMS. The whole flow takes about 90 seconds.

On the second screen open the "live status page" link from the trip page. With no SMS provider connected, also open "Open the demo SMS inbox" to show the messages.

Other things you can show: "Drive the wrong way" (detects moving away from the destination) and "I need help" (instant alert).

## How detection works

All rules live in `core/risk.py`.

| Signal | Rule | Real trip | Demo |
|---|---|---|---|
| Stopped | No movement over 60 m | 8 min auto/cab, 5 min walk, 10 min bus, off for metro | 20 s |
| Wrong way | 500 m (or a quarter of the trip) further from the destination than the closest point so far | same | same |
| Late | Past expected time plus 30 percent (at least 5 min) | yes | yes |
| Phone silent | No contact from the phone | 10 min, 20 min metro | 25 s |
| Time to answer | Countdown on "Are you safe?" | 2 min | 30 s |

Positions with accuracy worse than 100 m are stored but not used for these rules. After "I'm safe" there is a quiet period before the next question. These are rules on live location data, not a trained model. A model would need real trip data first, which the app starts collecting.

## Real SMS

By default `SMS_PROVIDER=demo`: nothing is sent, messages show on the demo inbox and a yellow notice says so on every page. There are two ways to send real SMS.

### Free: your own Android phone sends them

The open source app SMS Gateway for Android (github.com/capcom6/android-sms-gateway, Apache-2.0) turns an Android phone into an SMS sender. ShieldHer asks the app to send each SMS, and it goes out from that phone's SIM. If your plan includes SMS, it costs nothing extra.

1. On an Android phone (Android 5 or newer), download the latest APK from the app's GitHub Releases page and install it. Allow installing from this source when Android asks.
2. Open the app and allow it to send SMS.
3. Pick one mode:
   - **Local server** (laptop and phone on the same Wi-Fi or the phone's hotspot): turn on Local Server. The app shows the phone's address, a username and a password. Your URL is `http://PHONE-IP:8080/message`.
   - **Cloud server** (works across networks, needed if ShieldHer is deployed online): turn on Cloud Server. The app shows a username and password. Leave the URL empty.
4. Create a `.env` file next to `app.py` (copy `.env.example`) and fill in:
   ```
   SMS_PROVIDER=android
   ANDROID_SMS_URL=http://192.168.1.20:8080/message
   ANDROID_SMS_USER=username-from-the-app
   ANDROID_SMS_PASSWORD=password-from-the-app
   ```
   For cloud mode, leave `ANDROID_SMS_URL=` empty.
5. Restart with `python app.py`. The yellow demo notice disappears. Start a demo trip with a real mobile number as the contact.

Things to know:
- The SMS comes from that phone's number. Keep the phone switched on, with the app running and mobile signal available.
- The gateway phone is the sender, not the traveller. In the demo, the laptop is the traveller. Use the "Demo: cut this page's internet" button, not the laptop's Wi-Fi switch: when ShieldHer runs on your laptop, the laptop needs internet to reach the gateway.
- The live status link inside the SMS uses the site's address. When running on your laptop, set `PUBLIC_BASE_URL=http://LAPTOP-IP:5000` (find it with `ipconfig`) so the link opens on a phone on the same Wi-Fi. After deploying, set it to your domain.
- If an SMS fails, the trip page and trip log show why (wrong password, phone not reachable).

### Paid: Twilio

Set `SMS_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM`. Twilio's free trial only sends pre-written templates, not custom text, so ShieldHer's messages need an upgraded (paid) account. Indian telecom rules (DLT) can also delay or block SMS from international senders, so test well before any live demo.

## Deploy on Render

1. Push this folder to a GitHub repository. Don't commit `.env`.
2. On render.com: New, Web Service, pick the repository.
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app --workers 1 --threads 8 --timeout 60 --bind 0.0.0.0:$PORT`
   - Add the environment variables from `.env.example`.
   `render.yaml` has the same settings if you use a Blueprint.
3. Keep `--workers 1`. The background clock runs inside the web process. More workers are safe (alerts are never sent twice) but they add nothing here.

Free instances go to sleep after a while with no visits and take up to a minute to wake. Open the site a few minutes before your demo. The free disk is also wiped on every deploy and restart, which is fine for a demo but means trips don't survive a restart.

## Launch checklist

- [ ] **Custom domain.** Buy a domain. In Render: Settings, Custom Domains, add it, then add the DNS record Render shows you at your domain registrar. HTTPS is set up automatically. Then set `PUBLIC_BASE_URL=https://yourdomain.in` so SMS links use your domain.
- [x] **Favicon.** `static/icons/` has the SVG, ICO and Apple touch icons, plus a web manifest.
- [x] **No "Made with AI" tag.** There is none in the code. If your host adds a badge, turn it off there.
- [x] **Privacy policy** at `/privacy` and **Terms and conditions** at `/terms`. Deletion requests go to `MAKER_EMAIL` unless you set `PRIVACY_CONTACT`. Set `POLICY_UPDATED` (for example `1 March 2027`) if you want a "Last updated" line on both pages. Read both before launch; they are not legal advice.
- [ ] Set up real SMS (free Android gateway or Twilio) and test it on your own phone.
- [ ] Do one real trip on your phone over HTTPS, outdoors, and one demo run on the projector.

## Design rules this site follows

No purple gradients, no glowing buttons, no fake reviews, metrics or customer counters, no stock or AI photos, no emoji icons, no em dashes, no cursor effects.

Look: a solid berry header and hero (no gradient) with two tilted phones showing the app's real screens and the real SMS text, then light pastel sections (pink, sky, butter, mint). Type is Poppins, with a small Noto Sans Devanagari subset for the Hindi line, both served from this site.

Motion: a short entrance when the page opens, the hero phones drifting gently, sections fading in once as you scroll to them, hover lifts on buttons and cards, and the walkthrough stepping through its four screens while it is on screen (it stops as soon as someone taps a step). All of it is switched off for people who set their device to reduce motion.

## Real photos

The home page shows four real photos from Unsplash, all free to use under the Unsplash License. The site loads them straight from Unsplash's image server (images.unsplash.com), and each one has a small credit line:

| Where | Photo | Photographer |
|---|---|---|
| "For the ride home" | A young woman talking on her phone | Vishal Bhutani |
| Auto rides card | An auto-rickshaw on a market street, Khajuraho | Belle Maluf |
| Cabs card | A yellow taxi in Kolkata | Vidisha Negi |
| Metro and trains card | A woman travelling on a train, Karnataka | davide ragusa |

The photo IDs live in `app.py` (`FEATURE_PHOTO` and `PHOTO_SLOTS`).

To use your own photo instead, put it in `static/photos/` as `ride.jpg`, `auto.jpg`, `cab.jpg` or `metro.jpg` (`.jpeg`, `.png` and `.webp` work too) and restart. A local file always replaces the Unsplash one and its credit line. If a photo can't load, the page hides it and the card still looks complete.

## Files

```
app.py              routes, settings, security headers
core/risk.py        timing and detection rules
core/journeys.py    trip lifecycle, alerts, the server clock (tick)
core/watcher.py     background thread that runs tick every 2 s
core/messages.py    the SMS texts
core/sms.py         demo inbox and Twilio
core/db.py          SQLite tables
templates/          pages
static/js/app.js    the trip page
static/js/track.js  the contact's live page
static/js/inbox.js  demo SMS inbox
static/js/landing.js  home page walkthrough
templates/_art.html mini map and relay icons
tests/              pytest suite
```

## Known limits of the website version

- The trip page has to stay open with the screen on. ShieldHer asks the browser to keep the screen awake where it can (Wake Lock). An Android app could track in the background and send SMS from the phone's own SIM.
- If the server is down, no alerts go out. A production setup needs monitoring and a paid always-on instance.
- Location is only as good as the phone's GPS.

## Contributing

ShieldHer is made by Mahima Yadav. For suggestions, bug reports or to contribute, write to mahimayadav6627@gmail.com or reach out on GitHub: https://github.com/mahima032004

The name, email and GitHub link shown on the site come from `MAKER_NAME`, `MAKER_EMAIL` and `MAKER_GITHUB`.

## Credits

Fonts: Poppins and Noto Sans Devanagari, SIL Open Font License (`static/fonts/`). Map: Leaflet (BSD-2-Clause) with data from OpenStreetMap contributors.
