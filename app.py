import hashlib
import hmac
import sys
import uuid

try:  # Linux hosts may ship an SQLite too old for Chroma
    __import__("pysqlite3")
    sys.modules["sqlite3"] = sys.modules.pop("pysqlite3")
except ImportError:
    pass

import chromadb
import streamlit as st
from google import genai

from drive_sync import MAX_FILES, build_service, parse_folder_id, sync_folder
from rag_core import add_document, read_text

DEFAULT_MODEL = "gemini-flash-lite-latest"


def secret(name, default=None):
    try:
        return st.secrets[name]
    except Exception:
        return default


drive_info = secret("gcp_service_account")
drive_folder = secret("DRIVE_FOLDER_ID")
drive_on = bool(drive_info and drive_folder)


@st.cache_resource
def shared_collection():
    return chromadb.PersistentClient(path="vectordb").get_or_create_collection("docs")


def get_collection():
    if drive_on:
        # One saved collection for everyone who knows the password
        return shared_collection()
    # No Drive: in memory, one collection per visitor, so uploads are not shared
    if "col_name" not in st.session_state:
        st.session_state.col_name = "docs-" + uuid.uuid4().hex
    return chromadb.EphemeralClient().get_or_create_collection(st.session_state.col_name)


def generate(prompt):
    # The -latest model aliases only exist on v1beta, and google-genai now defaults to v1
    client = genai.Client(api_key=secret("GEMINI_API_KEY"),
                          http_options={"api_version": "v1beta"})
    return client.models.generate_content(
        model=secret("GEMINI_MODEL", DEFAULT_MODEL), contents=prompt).text


def ingest(col, name, data):
    doc_id = hashlib.md5(name.encode()).hexdigest()
    return add_document(col, doc_id, name, read_text(name, data), {"origin": "upload"})


def answer(col, question):
    hits = col.query(query_texts=[question], n_results=4)
    docs, metas = hits["documents"][0], hits["metadatas"][0]
    context = "\n\n".join(f"[{m['source']}] {d}" for d, m in zip(docs, metas))
    prompt = ("Answer only from the context. If the answer isn't there, "
              f"say you don't know.\n\nContext:\n{context}\n\nQuestion: {question}")
    return generate(prompt), sorted({m["source"] for m in metas})


def run_drive_sync(col):
    bar = st.progress(0.0, text="Listing files...")

    def progress(i, total, name):
        bar.progress(i / max(total, 1), text=f"{i + 1}/{total}: {name}")

    try:
        stats = sync_folder(col, build_service(drive_info), parse_folder_id(drive_folder),
                            int(secret("DRIVE_MAX_FILES", MAX_FILES)), progress)
    except Exception as e:
        bar.empty()
        st.error(f"Drive sync failed: {type(e).__name__}: {str(e)[:200]}")
        return
    bar.empty()
    st.success(f"Added {stats['added']}, updated {stats['updated']}, "
               f"unchanged {stats['unchanged']}, removed {stats['removed']}")
    if stats["skipped"] or stats["too_large"]:
        st.caption(f"Skipped {stats['skipped']} unsupported or empty files "
                   f"and {stats['too_large']} files over 20 MB.")
    if stats["truncated"]:
        st.warning("The folder has more files than the limit, so only some were synced "
                   "and nothing was removed. Raise DRIVE_MAX_FILES in the secrets.")
    for line in stats["errors"][:5]:
        st.warning(line)


st.title("Ask my documents")
if not secret("GEMINI_API_KEY"):
    st.error("Add GEMINI_API_KEY in the app's secrets.")
    st.stop()

app_password = secret("APP_PASSWORD")
if drive_on and not app_password:
    st.error("Google Drive is connected, so add APP_PASSWORD in the app's secrets.")
    st.stop()
if app_password and not st.session_state.get("authed"):
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered.encode(), str(app_password).encode()):
            st.session_state.authed = True
            st.rerun()
        st.error("Wrong password.")
    st.stop()

st.caption("Demo only: file excerpts are sent to Google. Use dummy files.")
col = get_collection()

with st.sidebar:
    files = st.file_uploader("Add files", type=["txt", "md", "pdf"],
                             accept_multiple_files=True)
    if st.button("Ingest") and files:
        for f in files:
            try:
                n = ingest(col, f.name, f.getvalue())
            except Exception as e:
                st.error(f"{f.name}: could not read it ({type(e).__name__})")
                continue
            if n:
                st.success(f"{f.name}: {n} chunks")
            else:
                st.warning(f"{f.name}: no readable text")
    if drive_on:
        st.divider()
        st.subheader("Google Drive")
        if st.button("Sync Drive folder"):
            run_drive_sync(col)
    st.caption(f"Chunks stored: {col.count()}")

question = st.chat_input("Ask a question")
if question:
    st.chat_message("user").write(question)
    if col.count() == 0:
        st.chat_message("assistant").write("Add and ingest a file first.")
    else:
        try:
            with st.spinner("Thinking..."):
                text, sources = answer(col, question)
            with st.chat_message("assistant"):
                st.write(text)
                st.caption("Searched in: " + ", ".join(sources))
        except Exception as e:
            st.error(f"Could not get an answer. Check the key, model or rate limit. ({e})")
