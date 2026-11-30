# ForkCast: local app, class demo, and phone access

**Start here if you just want to try ForkCast.** This guide explains the two versions without assuming any technical knowledge.

> **Group members:** ask the presenter for the current demo link and shared entrance code. You do not need to install ForkCast, Python, cloudflared, or Hermes to use the demo in your browser.
>
> **Do not put the entrance code, account passwords, `access.json`, `.env`, or databases on GitHub.** The presenter shares access privately. This guide deliberately contains no live link or secret: the link normally changes when the demo restarts.

## 1. What is the difference?

The local version and demo version are the **same ForkCast app running as two separate copies on the presenting computer**.

| | Local version | Class demo version |
|---|---|---|
| Who can open it? | Someone using the computer running it | People with the current internet link and shared entrance code |
| Address | `http://127.0.0.1:8014` | A temporary HTTPS link supplied by the presenter |
| Where does the app run? | On the presenter's computer | Also on the presenter's computer—not permanently in the cloud |
| Saved information | Existing local profiles, reviews, accounts and menus | A separate set of sample demo data |
| Does it need the presenting computer? | Yes | Yes, even when someone opens it on a phone or another laptop |

Think of the local version as a **private practice room**, and the demo version as a **second room with a temporary entrance over the internet**.

Your local data is not automatically copied into the demo. An account created only in the local version will not automatically work in the demo; create a separate demo account. Different teammates' local installations also have separate databases.

**Uploading this project to GitHub does not keep the demo running.** GitHub holds the project files and these instructions. The presenter still needs to run the app and temporary connection on their computer.

## 2. Group members: open the demo

1. Ask the presenter for the **current demo link**, the shared username, and the entrance code.
2. Open the link in Safari, Chrome, or another normal browser.
3. A small browser username/password prompt appears **before ForkCast opens**. Enter:
   - **Username:** `demo`
   - **Password:** the shared entrance code supplied privately by the presenter.
4. Once inside, use guest mode or create an individual ForkCast account.

### There are two different sign-ins

- **Shared browser entrance:** everyone uses username `demo` and the presenter's shared code. This limits who can reach the classroom demo.
- **Personal ForkCast account:** your own sample email/password inside the app. This saves your workspace separately from other people using the same demo server.

Sharing the entrance code does not make everyone use the same ForkCast account. Do not share personal account passwords unless you deliberately created a shared, fictional presentation account. Signing out of ForkCast does not necessarily clear the browser's remembered entrance code.

## 3. Presenter: find the entrance code on a Mac

The default demo folder is `~/.local/share/forkcast/demo/`. The `~` means your own home folder. If you started with a custom data directory, use the private access-file location printed by the launcher instead.

1. Open **Finder**.
2. Press **Command + Shift + G**.
3. Paste this folder location and press **Return**:
   ```text
   ~/.local/share/forkcast/demo/
   ```
4. Find **`access.json`**.
5. Right-click it, choose **Open With**, then **TextEdit** if necessary.
6. Find the text beside **`access_code`**. Copy the characters **inside the quotation marks**, without the quotation marks.
7. Use those characters as the shared browser entrance password. Do not edit or upload the file.

The file exists while an active demo has prepared its access details. If it is missing, check/start the demo as described below. Do not invent a code or reuse a code from an earlier run.

## 4. Presenter: start, check, or stop the demo

Only the person hosting the demonstration needs these steps. First follow the [README's local setup and cloudflared installation instructions](../README.md#free-temporary-class-demo-step-6--not-production-hosting). The launcher supports macOS/Linux, not Windows.

Open Terminal in your ForkCast project folder. On a Mac, use these commands:

### Check whether it is already running

```sh
.venv/bin/python scripts/demo.py status
```

If it reports a ready demo, use the link it prints; do not start a second copy. Status also shows where to find the private access file, without printing the code.

### Start when it is not running

```sh
.venv/bin/python scripts/demo.py start
```

If cloudflared was installed in the project's private user-tools location rather than on PATH, use:

```sh
.venv/bin/python scripts/demo.py start --cloudflared "$HOME/.local/share/forkcast/tools/cloudflared"
```

Keep that Terminal window open. Wait for the launcher to print the temporary HTTPS link, then find the entrance code using the Finder steps above. If startup fails, do not share a stale link or disable security settings to force it to work.

### Stop after the demonstration

Press **Control + C** in the Terminal window where you started it, or run this from another Terminal opened in the project folder:

```sh
.venv/bin/python scripts/demo.py stop
```

Stopping the demo should withdraw its public access, preserve its saved demo database, and leave the separate normal local app alone. If shutdown cannot be confirmed, the launcher reports that explicitly; do not assume it is closed or kill unrelated processes.

## 5. Share with your group privately

Send a message like this in your private group chat. Replace the bracketed placeholders before sending:

```text
ForkCast classroom demo
Link: [paste the CURRENT demo link here]
Shared entrance username: demo
Shared entrance password: [paste the current access code here]

My computer must stay awake, online, and running the demo.
After entering, use guest mode or create your own sample ForkCast account.
```

Do not paste the completed message with its password into a GitHub issue, README, public chat, or screenshot. Classmates do not need to install anything to visit the running demo. If they want to host their own copy instead, they must follow the README setup and privately configure their own authorized service access.

## 6. Test on your phone

1. Keep the host computer **plugged in, awake, online, and with its lid open**.
2. Send yourself the current demo link and entrance credentials privately.
3. Open the link in Safari or Chrome on your phone.
4. Enter username `demo` and the shared code.
5. Save a fictional craving, reload, and check that it remains.
6. Try selecting a sample menu image from the gallery or camera, including cancelling the selection. Choosing an image alone should not run AI; analyzing is a separate explicit action.
7. Try reviewing a menu, generating recommendations, and signing in/out.
8. Turn off the phone's Wi-Fi and try on cellular data. This checks access from outside the host's local Wi-Fi network.

**Use the internet demo link on your phone—not `127.0.0.1` or `localhost`.** Those addresses mean “this device.” On a phone, they point to the phone, not the hosting computer.

If you sign into the same demo account on your phone and laptop through the same server, saved account work should return. Guest mode is browser-specific and does not automatically follow you to another device.

## 7. Presentation checklist

- [ ] Start/check the demo before class and privately share the **current** link/code.
- [ ] Open it on the presenting computer and an actual phone.
- [ ] If possible, test on the classroom network; successful testing at home does not guarantee campus access.
- [ ] Have a sample menu image and fictional demo account ready.
- [ ] Run one sample recommendation before presenting, rather than discovering a service outage during the presentation.
- [ ] Keep the hosting computer plugged in, awake, online, with its lid open, and keep the launcher running.
- [ ] Stop the demo after class when public access is no longer needed.

## 8. Limits and simple troubleshooting

- **The link is temporary.** Restarting normally creates a new link and a new entrance code. Ask the presenter for current details rather than relying on an old group message.
- **The host must stay running.** Sleep, closing the lid, losing internet, stopping the app, or stopping the tunnel can make it unavailable to everyone. This is not permanent hosting or a mobile App Store app.
- **The link will not open:** check with the presenter that status is ready, confirm the current link, and try Wi-Fi versus cellular or another browser. DNS/campus filtering can interfere. Do not bypass certificate warnings or change security settings.
- **The entrance code fails:** confirm you are using the current code without quotation marks or extra spaces. A fresh private browser session can help test credentials the browser has remembered.
- **A local account fails in the demo:** the versions have separate data. Create a demo account instead. After a demo restart, sign in again to restore an existing demo account on that same persistent demo database; the new hostname may start with fresh guest cookies.
- **AI is unavailable:** configured services can still fail or time out. Do not repeatedly click Analyze/Generate; preserve your input and retry when the service returns. A readable app page is not proof that AI is available.
- **Privacy:** use fictional profiles, sample notes, nonpersonal photos, and passwords you do not reuse. The website has HTTPS, but the existing class AI services still use unencrypted HTTP. Do not enter private health information.
- **Known remaining risk:** a large-menu search has intermittently reset just after reload. Wait for startup to finish and retry the search if this occurs; it is documented, not established as fixed.
- Real-phone camera/gallery behavior, Safari, classroom-network access, and independent group-member setup still require your own acceptance checks. Automated desktop tests do not replace them.

For more detailed bug testing, see the [demo checklist](step-6-manual-tests.md), [full dining-workflow checklist](manual-bug-checklist.md), [account checklist](step-5-manual-tests.md), and [verification report](step-6-verification.md).
