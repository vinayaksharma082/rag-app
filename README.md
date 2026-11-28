# Ask my documents (hosted demo)

1. Create a free API key: https://aistudio.google.com/apikey
2. Push app.py, requirements.txt, .gitignore and README.md to a GitHub repo.
3. At https://share.streamlit.io, create an app from that repo with app.py as the entry file.
4. In the app's Secrets settings add:

       GEMINI_API_KEY = "your-key"

   Optional: GEMINI_MODEL = "another-model-id"

Never commit the key. Anyone who can open the app uses your free quota.
Uploads are kept in memory per browser session and are lost on refresh or restart.
Use dummy files only: free-tier data may be used by Google.
