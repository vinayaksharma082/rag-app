# Ask my documents (hosted demo)

Upload files, or sync a Google Drive folder, then ask questions about them.
Supported: `.txt`, `.md`, `.pdf` with selectable text. From Drive also Google Docs,
Slides and Sheets (first sheet only) and `.csv`.

## Run it on Streamlit Community Cloud

1. Create a free API key: https://aistudio.google.com/apikey
2. At https://share.streamlit.io create an app from this repo with `app.py` as the entry file.
3. In the app's Secrets settings add:

       GEMINI_API_KEY = "your-key"

   Optional: `GEMINI_MODEL = "another-model-id"`

Without the Drive settings below, uploads are kept in memory per browser session
and are lost on refresh or restart.

## Connect a Google Drive folder (optional)

1. In https://console.cloud.google.com create a project and enable **Google Drive API**.
   Use a personal Google account: work accounts often block key creation.
2. Create a **service account** and add a **JSON key** to it. The app only asks for read-only access.
3. In Drive, share the folder you want with the service account's email address as **Viewer**.
   The app can only see what you share with it, including subfolders.
4. Add these to the app's Secrets, copying the values from the JSON key:

       APP_PASSWORD = "a-long-password"
       DRIVE_FOLDER_ID = "folder ID or the folder's link"

       [gcp_service_account]
       type = "service_account"
       project_id = "..."
       private_key_id = "..."
       private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
       client_email = "...@....iam.gserviceaccount.com"
       client_id = "..."
       token_uri = "https://oauth2.googleapis.com/token"

   `APP_PASSWORD` is required with Drive: anyone who opens the app and knows it can read
   answers drawn from the folder. Optional: `DRIVE_MAX_FILES = 300` (default 300).
5. Open the app, enter the password and click **Sync Drive folder**.

How syncing works:
- The first sync reads every supported file in the folder. Later syncs only handle new,
  changed or deleted files, and a sync that stops halfway carries on where it left off.
- Files over 20 MB, scanned PDFs, images and videos are skipped.
- The saved index lives in a `vectordb` folder on the host. Streamlit Community Cloud
  can wipe it on a restart, and then you just sync again.
- If the folder has more files than `DRIVE_MAX_FILES`, only some are synced and nothing is removed.

## Safety

- Never commit the API key, the JSON key or `secrets.toml`. This repo's `.gitignore` blocks them.
- Anyone who can open a public app uses your Gemini quota.
- File excerpts and questions go to Google's Gemini API. Free-tier data may be used by Google,
  so do not connect work or customer files.
- Answers follow the documents, but the model can still add outside knowledge.
  Check anything important against the source file.
