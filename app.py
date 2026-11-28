import hashlib
import sys
import uuid
from io import BytesIO

try:  # Linux hosts may ship an SQLite too old for Chroma
    __import__("pysqlite3")
    sys.modules["sqlite3"] = sys.modules.pop("pysqlite3")
except ImportError:
    pass

import chromadb
import streamlit as st
from google import genai
from pypdf import PdfReader

DEFAULT_MODEL = "gemini-flash-lite-latest"


def secret(name, default=None):
    try:
        return st.secrets[name]
    except Exception:
        return default


def get_collection():
    # In memory, one collection per visitor, so uploads are not shared
    if "col_name" not in st.session_state:
        st.session_state.col_name = "docs-" + uuid.uuid4().hex
    return chromadb.EphemeralClient().get_or_create_collection(st.session_state.col_name)


def generate(prompt):
    client = genai.Client(api_key=secret("GEMINI_API_KEY"))
    return client.models.generate_content(
        model=secret("GEMINI_MODEL", DEFAULT_MODEL), contents=prompt).text


def read_text(name, data):
    if name.lower().endswith(".pdf"):
        return "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(data)).pages)
    return data.decode("utf-8", errors="ignore")


def chunk(text, size=800, overlap=100):
    return [text[i:i + size] for i in range(0, len(text), size - overlap)
            if text[i:i + size].strip()]


def ingest(col, name, data):
    chunks = chunk(read_text(name, data))
    if not chunks:
        return 0
    col.delete(where={"source": name})  # replace any older version
    key = hashlib.md5(name.encode()).hexdigest()
    col.add(ids=[f"{key}-{n}" for n in range(len(chunks))],
            documents=chunks,
            metadatas=[{"source": name}] * len(chunks))
    return len(chunks)


def answer(col, question):
    hits = col.query(query_texts=[question], n_results=4)
    docs, metas = hits["documents"][0], hits["metadatas"][0]
    context = "\n\n".join(f"[{m['source']}] {d}" for d, m in zip(docs, metas))
    prompt = ("Answer only from the context. If the answer isn't there, "
              f"say you don't know.\n\nContext:\n{context}\n\nQuestion: {question}")
    return generate(prompt), sorted({m["source"] for m in metas})


st.title("Ask my documents")
if not secret("GEMINI_API_KEY"):
    st.error("Add GEMINI_API_KEY in the app's secrets.")
    st.stop()
st.caption("Demo only: file excerpts are sent to Google. Use dummy files.")
col = get_collection()

with st.sidebar:
    files = st.file_uploader("Add files", type=["txt", "md", "pdf"],
                             accept_multiple_files=True)
    if st.button("Ingest") and files:
        for f in files:
            n = ingest(col, f.name, f.getvalue())
            if n:
                st.success(f"{f.name}: {n} chunks")
            else:
                st.warning(f"{f.name}: no readable text")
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
