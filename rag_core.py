from io import BytesIO

from pypdf import PdfReader

BATCH = 500  # Chroma limits how many chunks one add() call may carry


def read_text(name, data):
    if name.lower().endswith(".pdf"):
        return "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(data)).pages)
    if isinstance(data, str):
        return data
    return data.decode("utf-8", errors="ignore")


def chunk(text, size=800, overlap=100):
    return [text[i:i + size] for i in range(0, len(text), size - overlap)
            if text[i:i + size].strip()]


def add_document(col, doc_id, name, text, extra=None):
    """Replace any older chunks of this document, then store the new ones."""
    chunks = chunk(text)
    col.delete(where={"doc_id": doc_id})
    if not chunks:
        return 0
    meta = {"source": name, "doc_id": doc_id, **(extra or {})}
    for start in range(0, len(chunks), BATCH):
        part = chunks[start:start + BATCH]
        col.add(ids=[f"{doc_id}-{start + n}" for n in range(len(part))],
                documents=part,
                metadatas=[meta] * len(part))
    return len(chunks)
