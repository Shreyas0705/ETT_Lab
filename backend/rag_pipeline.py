import os
from typing import List, Tuple

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.llms import HuggingFacePipeline
from langchain.prompts import PromptTemplate
from langchain.chains import LLMChain

from transformers import pipeline

PERSIST_DIR = os.path.join("data", "chroma")
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
LLM_MODEL = "google/flan-t5-base"

_vector_store = None
_llm_chain = None


def ensure_vector_store():
    global _vector_store, _llm_chain

    if _vector_store is None:
        os.makedirs(PERSIST_DIR, exist_ok=True)
        embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
        _vector_store = Chroma(
            persist_directory=PERSIST_DIR,
            embedding_function=embeddings,
        )

    if _llm_chain is None:
        # Local, free model via Hugging Face Transformers
        hf_pipe = pipeline(
            "text2text-generation",
            model=LLM_MODEL,
            max_new_tokens=256,
        )
        llm = HuggingFacePipeline(pipeline=hf_pipe)

        prompt = PromptTemplate(
            input_variables=["context", "question"],
            template=(
                "You are an assistant for engineering students. "
                "Answer the question using ONLY the provided context. "
                "If the answer is not in the context, respond exactly with: "
                "Answer not found in uploaded documents\n\n"
                "Context:\n{context}\n\n"
                "Question: {question}\n"
                "Answer:"
            ),
        )
        _llm_chain = LLMChain(llm=llm, prompt=prompt)


def _load_and_split_pdf(pdf_path: str) -> List[str]:
    loader = PyPDFLoader(pdf_path)
    docs = loader.load()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1800,
        chunk_overlap=200,
    )
    chunks = splitter.split_documents(docs)
    return chunks


def add_pdfs_to_vector_store(pdf_paths: List[str]) -> int:
    ensure_vector_store()
    total_chunks = 0

    for path in pdf_paths:
        chunks = _load_and_split_pdf(path)
        if chunks:
            _vector_store.add_documents(chunks)
            total_chunks += len(chunks)

    _vector_store.persist()
    return total_chunks


def _retrieve_context(question: str, k: int = 6) -> Tuple[str, float, List[str]]:
    # Use relevance scores to avoid hallucinations
    results = _vector_store.similarity_search_with_relevance_scores(question, k=k)
    if not results:
        return "", 0.0, []

    # Build context from best matches
    context_parts = []
    best_score = 0.0
    raw_docs = []
    for doc, score in results:
        if score > best_score:
            best_score = score
        context_parts.append(doc.page_content)
        raw_docs.append(doc.page_content)

    return "\n\n".join(context_parts), best_score, raw_docs


def answer_question(question: str) -> str:
    ensure_vector_store()

    # If there are no documents yet, fail fast
    count = _vector_store._collection.count()  # Chroma internal count
    if count == 0:
        return "Answer not found in uploaded documents"

    context, best_score, raw_docs = _retrieve_context(question)

    # Conservative threshold; tune as needed
    if not context or best_score < 0.05:
        return "Answer not found in uploaded documents"

    response = _llm_chain.run({"context": context, "question": question}).strip()

    # Ensure strict fallback
    if not response or "Answer not found in uploaded documents" in response:
        # Fallback to a short extract from the top match
        top_doc = raw_docs[0] if raw_docs else ""
        if not top_doc:
            return "Answer not found in uploaded documents"

        # Simple sentence split; keep it brief
        sentences = [s.strip() for s in top_doc.replace("\n", " ").split(".") if s.strip()]
        extract = ". ".join(sentences[:2])
        if extract:
            return extract + "."
        return "Answer not found in uploaded documents"

    return response
