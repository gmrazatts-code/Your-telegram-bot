SAFE TELEGRAM BOT - RENDER DEPLOYMENT

This version uses the official Telegram Bot API and a BotFather token.
It does not request Telegram account phone numbers, login OTPs, 2FA passwords,
or personal-account session strings. Broadcasts go only to users who started
(/start) the bot and have not opted out (/stop).

FILES
- bot.py
- requirements.txt
- .env.example (reference only; do not upload real secrets)

GITHUB
1. Create/open your GitHub repository.
2. Upload bot.py and requirements.txt in the repository ROOT (not inside an
   extra folder unless you configure Render Root Directory accordingly).
3. Commit the files.
4. Do not commit .env or any real API keys/tokens.

RENDER SETTINGS
- New -> Web Service -> connect the repository.
- Runtime: Python 3
- Root Directory: leave blank if the two files are at repository root.
- Build Command: pip install -r requirements.txt
- Start Command: python bot.py
- Add environment variables listed below in Render -> Environment.

REQUIRED ENVIRONMENT VARIABLES
BOT_TOKEN = token from BotFather (keep private)
OWNER_ID = your own numeric Telegram user ID
MONGO_URI = recommended; MongoDB connection string for persistent opt-in users

OPTIONAL ENVIRONMENT VARIABLES
GROQ_API_KEY = enables /ai (user prompts are sent to the configured AI provider)
WEATHER_API_KEY = enables /weather
NEWS_API_KEY = enables /news
PORT = Render normally supplies this automatically; do not hardcode a different
port in Render.

AFTER ADDING VARIABLES
Save changes, then Manual Deploy -> Deploy latest commit. Open Logs. A healthy
startup should show "MongoDB connected" (if configured), "Health server...",
and "Starting bot polling". Visit https://YOUR-SERVICE.onrender.com/health; it
should return JSON with ok=true.

BOT COMMANDS
/start /stop /help /ping /id /ai /weather /news
Owner only: /stats and /broadcast <message>

IMPORTANT HOSTING NOTE
Render Free web services can spin down after inactivity. A Telegram polling bot
may therefore be delayed while the service is asleep. For reliable 24/7 polling,
use an always-on paid instance or a host that explicitly supports always-on
background processes. The health endpoint is for monitoring; it is not a
promise that a free instance will stay awake.

SECURITY
- Never send BOT_TOKEN, MongoDB URI, AI keys, OTPs, 2FA passwords, or session
  strings to anyone.
- If a token/key was exposed in a public repository or chat, revoke/rotate it.
- Use a strong MongoDB password and restrict database network access where
  possible.
- Test with your own account first. Users must choose /start to opt in and
  /stop to opt out of broadcasts.
