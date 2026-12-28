# Privacy

_Last updated: 26 December 2026_

UniHarness runs on your own computer. It has no server of its own, no analytics and no ads. The people who make it can't see your data.

## What's stored on your computer

Your subjects, files, chats, memory, progress and profile are plain files in the `data/` folder. If you connect Moodle, Telegram or Google Drive, the access tokens for them are stored there too. You can open, copy or delete that folder at any time.

You sign in to Claude, ChatGPT or Google Gemini with the provider's own tool, which keeps that login itself. UniHarness never sees your password.

## What leaves your computer, and when

| Service | What it gets | When |
|---|---|---|
| The AI you connect | Your messages, your learning profile, and the parts of your files and memory it needs to answer | When you chat, and when UniHarness works in the background, for example to update memory |
| Web search and web pages | The search words, or the address of the page | When the tutor looks something up. You can turn this off in the 🤖 agent settings |
| Your browser's speech service | Your voice, if your browser handles speech online (Chrome does) | Only when you use the 🎤 button before 🎧 Talk is set up for that language |
| Moodle, Telegram | What's needed to sync your courses, or to send and answer your messages | Only if you connect them |
| Hugging Face, GitHub | A request to download the search model or the voice models | Only if you turn on search by meaning, or press Download in 🎧 Talk |
| Google Drive | Your backups | Only if you connect it (see below) |

With 🎧 Talk, listening and speaking happen on your computer. The sound isn't sent anywhere or saved. The words you said are then treated like a typed message, so they go to the AI you connected.

Each service handles what it receives under its own privacy policy.

## Google Drive backup

Connecting Google Drive is optional. If you do:

- **Access:** UniHarness asks only for the `drive.file` permission. It can see and change only the files it created in your Drive, not anything else there. It also reads your account's email address, to show you which account is connected.
- **Use:** only to save, list, restore and replace your backups. Your Google data isn't used for anything else, isn't sold, and isn't shared with anyone, including the makers of UniHarness and the AI you connect.
- **Where it goes:** straight from your computer to your own Drive. If you set a passphrase, backups are encrypted before they're uploaded.
- **What's in a backup:** your `data/` folder, without sign-in tokens, API keys and agent settings.
- **Keeping and deleting:** each backup replaces the previous one, which moves to Drive's trash. You can delete backups in Drive at any time.
- **Disconnecting:** click **Disconnect Google Drive** in 📚 Library → ☁ Backup, or remove UniHarness at [myaccount.google.com/connections](https://myaccount.google.com/connections). Your existing backups stay in your Drive until you delete them.

UniHarness's use of information received from Google APIs follows the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## Questions

Open an issue at [github.com/BrainCodex-e/uniharness](https://github.com/BrainCodex-e/uniharness/issues). Issues are public, so please don't include personal details.
