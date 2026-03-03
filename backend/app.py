from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List
import os
import shutil

from rag_pipeline import (
    ensure_vector_store,
    add_pdfs_to_vector_store,
    answer_question,
)

APP_NAME = "AI Study Buddy"
UPLOAD_DIR = os.path.join("data", "uploads")

os.makedirs(UPLOAD_DIR, exist_ok=True)

app = FastAPI(title=APP_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    question: str


@app.on_event("startup")
def preload_models():
    # Preload in background so startup doesn't block health checks
    import threading

    threading.Thread(target=ensure_vector_store, daemon=True).start()


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/upload")
async def upload_pdfs(files: List[UploadFile] = File(...)):
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    saved_files = []
    for file in files:
        if not file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Only PDFs are allowed: {file.filename}")
        safe_name = os.path.basename(file.filename)
        dest_path = os.path.join(UPLOAD_DIR, safe_name)
        with open(dest_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        saved_files.append(dest_path)

    # Initialize vector store if needed and add documents
    ensure_vector_store()
    added = add_pdfs_to_vector_store(saved_files)

    return {"message": "Files uploaded", "files": [os.path.basename(p) for p in saved_files], "chunks_added": added}


@app.post("/query")
async def query_docs(payload: QueryRequest):
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    ensure_vector_store()
    answer = answer_question(question)
    return {"answer": answer}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
