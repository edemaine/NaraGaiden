# Nara Gaiden iOS Widget

This folder contains a minimal iOS app with a lock screen widget that reads the `/json` endpoint from `nara_web.py`.

Load `NaraGaiden.xcodeproj` with Xcode.

## Sync the iOS folder with Unison

If you develop on a non-Mac and need to sync the iOS files to your Mac, one easy way is to use [Unison](https://github.com/bcpierce00/unison).

The example below connects from a Mac to a Windows checkout over Cygwin SSH. For this setup, install Unison on the Mac with `brew install unison` and on Windows with the Cygwin `unison` package. Save the profile as `~/Library/Application Support/Unison/naragaiden-ios.prf` on the Mac. Replace the usernames, host, and checkout paths with your own. Both roots should end in `/ios`. The double slash after the SSH host marks an absolute Cygwin path.

```ini
root = /Users/mac-user/Projects/NaraGaiden/ios
root = ssh://windows-user@windows-host//cygdrive/c/Users/windows-user/Projects/NaraGaiden/ios
servercmd = /usr/bin/unison

auto = false
batch = false

ignore = Path Config/Local.xcconfig
ignore = Name {build,DerivedData,xcuserdata,.build,Pods,.DS_Store}
ignore = Name {*.xcuserstate,*.swp}
ignore = Path Carthage/Build
ignore = Path error.txt
```

Run `unison naragaiden-ios` on the Mac. Review the direction of each change and confirm before applying it. The profile keeps `Config/Local.xcconfig` and per-user Xcode settings local and syncs shared schemes in `xcshareddata`.

## Configuration

- Copy `ios/Config/Local.xcconfig.example` to `ios/Config/Local.xcconfig` and set `NARAGAIDEN_SERVER_URL` to your server base URL, for example `https:/$()/example.com`.
- Use `/$()/` in place of `//` because `.xcconfig` treats `//` as a comment.
- `ios/Config/Local.xcconfig` is ignored by Git, so this stays local.
- Optional: set `NARA_PASSWORD` on the server, for example by copying `.env.example` to `.env` at the repo root and editing the password there.
- If you use HTTP instead of HTTPS, add an ATS exception in both the app and widget extension Info.plist. The simplest dev option is:
  - NSAppTransportSecurity -> NSAllowsArbitraryLoads = YES
- The app and widget share the saved password through the `group.org.erikdemaine.NaraGaiden` app group. If you change bundle identifiers or signing setup, keep that app group enabled for both targets.

## Run

- Start the server: `python nara_web.py --host 0.0.0.0 --port 8787`
- Confirm the endpoint is reachable from your device: `http://<host>:8787/json`
- If `NARA_PASSWORD` is set, the iOS app prompts after the first `401` and then reuses the password for the widget too.

## Deploy to a Phone

- Connect your iPhone via USB and unlock it; trust the computer if prompted.
- On the phone: Settings -> Privacy & Security -> Developer Mode -> enable it (required on recent iOS).
- Open `ios/NaraGaiden.xcodeproj` in Xcode.
- Select the `NaraGaidenApp` target -> "Signing & Capabilities" -> set Team to your Apple ID and choose a unique Bundle Identifier.
- In the scheme selector, choose your iPhone (not a simulator).
- Press Run (Cmd+R) to install the app on your phone.
- Add the widget: long-press the Home Screen -> "+" -> search "Nara Gaiden" -> add.

If Xcode complains about signing:

- Xcode -> Settings -> Accounts -> add your Apple ID.
- In the target's "Signing & Capabilities", make sure "Automatically manage signing" is on.

If the phone says "Untrusted Developer":

- Settings -> General -> VPN & Device Management (or Profiles & Device Management).
- Under "Developer App", tap your Apple ID.
- Tap "Trust" and confirm, then relaunch the app.

## Install and refresh with SideStore

When you install Nara Gaiden from Xcode with a free Apple Account, iOS uses a development provisioning profile that expires after seven days. The app stops opening once that profile expires. SideStore can renew the profile before it expires, so you can automate signing refreshes and avoid reinstalling from Xcode every week. [Apple's free-account signing limits](https://developer.apple.com/help/account/basics/about-your-developer-account)

### Build the IPA

1. Sync the latest iOS files to the Mac and set the server URL in `ios/Config/Local.xcconfig`. In Xcode, enable **Automatically manage signing** and select the same team for the app and widget targets.
2. Run the [build script](build-ipa.sh) from the repo root on the Mac.

   ```sh
   bash ios/build-ipa.sh
   ```

   The script saves `ios/NaraGaiden.ipa` and selects it in Finder. Git ignores the IPA. AirDrop it to the iPhone or transfer it to another location the iPhone's **Files** app can browse.

### Set up SideStore

1. Install LocalDevVPN on the iPhone and iloader on a Mac or Windows PC. Connect the iPhone by USB, unlock it, and tap **Trust** if prompted. In iloader, sign in with a free Apple Account, select the iPhone, and choose **SideStore (Stable)**. iloader installs SideStore and copies the pairing file. [Prerequisites](https://docs.sidestore.io/docs/installation/prerequisites) · [SideStore setup guide](https://docs.sidestore.io/docs/installation/install.html)
2. Follow the setup guide to trust the developer and enable Developer Mode if iOS prompts. Connect **LocalDevVPN**, open SideStore, and sign in with the same account you used in iloader. The iPhone can stay signed into its usual iCloud account. A separate free Apple Account for SideStore is optional and keeps its development certificates separate from Xcode's.
3. In **SideStore → My Apps**, tap the **7 Days** counter next to SideStore to complete the first refresh. If SideStore offers to revoke a certificate and you still use that account in Xcode, choose **Continue Without Revoking** if available or check which certificate it would revoke before proceeding.

#### If SideStore sign-in fails with ADI or HTTP 503

On iOS 27.2.1 with SideStore `0.7.0-20260911.328+6032424a`, iloader could sign in while SideStore failed. This sequence restored sign-in on the phone. [SideStore issue for this build](https://github.com/SideStore/SideStore/issues/1761)

1. In **SideStore → Settings → User Customizations**, turn off **On-Device Anisette**. In **Settings → Anisette Servers**, select **Jkcoxson** and turn off **Enable Auto Rotation**.
2. In **User Customizations → Anisette Client Configuration**, scroll to **Remote Server Sync**. Tap **Fetch**, then **Save as Overrides** in that section.
3. Under **User Customizations → Reset adi.pb**, leave **Keep Headers** checked and tap **Reset & Sign Out**. Force-close SideStore, reopen it with LocalDevVPN connected, and sign in again.

### Install or update Nara Gaiden

1. With LocalDevVPN connected, tap **+** at the top left of **SideStore → My Apps** and select the IPA. If **+** is missing, long-press the IPA in **Files**, tap **Share**, and choose **SideStore**. Look under **More** if needed. Choose **Keep App Extensions** when prompted to include the widget. [Sharing from Files](https://github.com/SideStore/SideStore/issues/193)
2. Keep the default bundle ID settings. If both the Xcode and SideStore copies are installed, open the latter from **SideStore → My Apps → long-press NaraGaiden → Open**.
3. Open Nara Gaiden, enter the server password if prompted, and [add its Lock Screen widget](#lock-screen-widget-phone). The app and widget detect SideStore's renamed App Group. Fresh data from a password-protected server confirms that they share the password.

For future updates, rebuild and transfer the new IPA, then import it over the existing SideStore copy. Keep the same signing account and bundle ID settings and retain the widget extension. The in-place update should preserve the password and widgets. [SideStore guidance on importing updated IPAs](https://docs.sidestore.io/docs/faq.html#can-i-transfer-my-altstoresideloadly-apps)

### Schedule and test automatic refresh

After setup, the iPhone can renew the signing profiles over Wi-Fi with LocalDevVPN while the computer is off. The widget fetches its data separately. [SideStore FAQ](https://docs.sidestore.io/docs/faq)

1. On the iPhone, open **Shortcuts → Automation → + → Time of Day**. Pick a daily time when the phone is usually on Wi-Fi and select **Run Immediately**. [Apple's Shortcuts guide](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios)
2. Add **Enable LocalDevVPN**, **Wait** a few seconds, then **SideStore → Refresh All Apps**. If you only use the tunnel for SideStore, add **Disable LocalDevVPN** as the final action to disconnect after the refresh. [LocalDevVPN shortcut implementation](https://github.com/jkcoxson/LocalDevVPN/blob/main/LocalDevVPN/VPNShortcuts.swift#L94-L102)
3. Turn off LocalDevVPN and tap **▶ Run** in the action editor to check that the shortcut connects it and runs the refresh. To test unattended operation, temporarily schedule the automation a few minutes ahead and lock the phone before it runs. Once the expiry counters have dropped below seven days, check that a scheduled run returns **both SideStore and NaraGaiden** to about seven days. Check that the widget still shows fresh data without asking for the password again, then restore the daily time you want.
4. If the scheduled run fails, connect LocalDevVPN and try **Refresh All** directly in SideStore before the profiles expire. A successful manual refresh narrows the problem to the shortcut or its trigger. [SideStore shortcut issue](https://github.com/SideStore/SideStore/issues/1613)

## Lock Screen Widget (Simulator)

- Lock the device: Hardware -> Lock (or Cmd+L).
- Wake/unlock: press the Home button or click the screen, then swipe up.
- If a passcode is set, type it with your keyboard and press Enter.
- Long-press the lock screen -> Customize -> Lock Screen -> tap the widget area under the clock -> add "Nara Gaiden".

## Lock Screen Widget (Phone)

- Wake and unlock the phone, then long-press the lock screen.
- Tap Customize -> Lock Screen.
- Tap the widget area under the clock.
- Add "Nara Gaiden", then tap Done.
