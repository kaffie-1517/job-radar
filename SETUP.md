# Setting up Job Radar on your Mac

About 15 minutes, most of it waiting. You need a Mac and the internet. Google Chrome is optional: if it's installed, Job Radar opens in its own window; if not, it opens in your normal browser.

When you're done you'll have a **Job Radar** app. It collects new roles twice a day (09:00 and 18:00), scores them against your résumé, and can ask Claude to rank your top 30.

---

## 1. Install

1. Unzip **Job Radar installer.zip**. You get a folder called `job-radar`.
2. Open it and double-click **Install Job Radar.command**.
   - If macOS says it can't be opened, go to **System Settings → Privacy & Security**, scroll down, click **Open Anyway** next to "Install Job Radar.command", then double-click it again.
   - Or open **Terminal** and run this instead (drag the `job-radar` folder into Terminal after `cd ` to fill in its path):
     ```bash
     cd ~/Downloads/job-radar && zsh scripts/install.sh anshika
     ```
3. Answer the questions in the Terminal window:
   - **Whose Mac is this?** Type `anshika`.
   - If a window asks to install **Command Line Tools**, click **Install**, wait for it to finish, then double-click **Install Job Radar.command** again.
   - **Install Claude Code?** Press Return (yes).
4. When it says **Done**, the Job Radar app opens. You can close the Terminal window.

The installer copies everything to `~/job-radar`, so you can delete the unzipped folder and the zip afterwards. The app is in your **Applications** folder (in your home folder); drag it to the Dock if you like.

## 2. Sign in to Claude Code (once)

This lets **Rank top 30 with Claude** use our Claude plan.

1. Open **Terminal** and run:
   ```bash
   ~/.local/bin/claude
   ```
2. Type `/login` and press Return. Pick **Claude account**, sign in with our shared Claude account in the browser window that opens, then come back to Terminal.
3. Type `/exit`.

## 3. Add the Grok key (optional, recommended)

With the key, every role gets a smarter score and the **X posts** page fills up with hiring posts. Without it you get keyword scores only.

1. Ask Jasmeet for the key in person or over a private message.
2. In Finder press **Cmd + Shift + G**, type `~/job-radar` and press Return. Press **Cmd + Shift + .** to show hidden files, then open `.env` with TextEdit.
3. Paste the key right after `XAI_API_KEY=` (no spaces), save and close.

## 4. First run

In the app, press **Fetch now** (bottom left). The first run takes about 10 minutes; the app updates when it's done. After that it runs by itself at 09:00 and 18:00 whenever the Mac is awake.

---

## Using it

**Views**

| View | What's there |
| --- | --- |
| **Anshika** | Your roles, best match first |
| **Jasmeet** | Jasmeet's roles |
| **Both of you** | Companies hiring for both of you |
| **Just raised** | Companies that just raised money and are hiring |
| **X posts** | Hiring posts from X (needs the Grok key) |
| **Repo check** | Paste a company or GitHub link to see if outside contributors get PRs merged |

**Scores**: solid green is 70 and up (apply), light green is 55–69 (worth a look), grey is below 55. A blue ring means Claude scored it; click the role to see why.

**Marks**: on each role, **Save** keeps it under the **Saved** filter. **Mark applied** and **Mark seen** take it off the list; **Show handled** brings those back. Marks stay on your Mac.

## Update your résumé

1. Open your view (**Anshika**) and click **Résumé**.
2. Paste your latest résumé summary: skills, projects, experience, what you want. Add keywords (comma separated) for skills you want ranked higher.
3. Click **Save**.

Claude ranking uses the new résumé straight away. Keyword scores update at the next fetch, or press **Fetch now**.

## Rank with Claude

In your view, click **Rank top 30 with Claude**. In about 20 seconds your top 30 roles get Claude's score (blue ring) and a one-line reason, and the list re-sorts. Do it again after you update your résumé or after a new fetch.

---

## If something's wrong

- **The app shows a blank page or "can't connect"**: quit and reopen the **Job Radar** app; it restarts the server.
- **"Claude Code isn't signed in"**: do step 2 again.
- **No new roles for a day**: the Mac was probably asleep at 09:00 and 18:00. Press **Fetch now**.
- **Anything else**: send Jasmeet the log, from **View log** in the app or the files in `~/Library/Logs/job-radar`.

To update Job Radar later, unzip the new version and run **Install Job Radar.command** again. Your marks, résumé and results are kept.

**To remove it completely**, run in Terminal:

```bash
launchctl bootout gui/$(id -u)/com.jobradar.server; launchctl bootout gui/$(id -u)/com.jobradar.fetch; rm -f ~/Library/LaunchAgents/com.jobradar.*.plist; rm -rf ~/job-radar ~/Applications/"Job Radar.app" ~/Library/Logs/job-radar
```
