# Gloria Sync Manager employee guide

## Install and connect

1. Run the Gloria Sync Manager Setup installer provided by your administrator. Open **Gloria Sync Manager** from Start if it does not open automatically.
2. Sign in to Google Drive for desktop with your company account. In File Explorer, check that `Gloria_Brain` and your assigned destination folder are available.
3. Click **Settings** to enter your name and choose the copy interval. The default interval is five minutes.
4. Click **Add Folder**. Choose your assigned destination: **Owner** or **Member1–Member5**. Owner is a separate destination; the five member folders remain unchanged. Use **FROM → Browse** to choose the company work folder. **TO** fills in by itself: Gloria finds `Gloria_Brain` on Google Drive and selects the folder for the member you chose. If it shows an orange note instead, open Drive for desktop, sign in, and use **TO → Browse** from **This PC**.
5. Leave **Enable Smart File Organization** checked to sort files by category and date. Clear it to keep the original folder structure. Use Advanced settings only if you need a different date option or extra exclusions.
6. Review the preview, then select **Preview & Save**. The first 500 eligible paths are shown. If a file should stay local, cancel and add an exclusion or choose a smaller source folder.
7. Click **Start Sync**. Gloria starts a local copy and schedules later runs. The blue progress bar and rotating arrow show bytes copied locally; the file count reports files copied or already present. Google Drive upload progress is separate.

Smart organization uses paths such as `Member2/Desktop/Images/2026/12-December/photo.jpg`. A different file with the same name gets a version suffix. Photo capture date, if selected, uses supported image EXIF and falls back to modification date.

## Day-to-day use

- Click **Pause** to pause all connections and turn off the background schedule. A file already being copied may finish. Click **Start Sync** to resume and copy now.
- Use **Edit** to change a connection. Review and save the new preview, then click **Start Sync**.
- **Remove** keeps source files and files already copied to the destination.
- Use **Open Source**, **Open Destination**, or **View History** to inspect a connection and its results.
- While a copy runs, the dashboard shows files done, data copied, percent, speed and time left, and each copied file appears in **Live activity**.
- **Sync History** has its own screen: totals, every file with its status (filter and search), and every run.
- Closing the window leaves Gloria in the system tray. Scheduled runs continue after quitting the window and after you sign back in to Windows, while Drive for desktop is available.
- Gloria confirms local copies to the Drive folder. Cloud upload is separate; check Drive for desktop activity or open the file on drive.google.com to confirm upload.
