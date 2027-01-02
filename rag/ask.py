import os
import json
import re
from pathlib import Path
from typing import Dict, Any, Optional, List, Union
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError
from rag.hybrid import hybrid_search

load_dotenv()

class SourceCitation(BaseModel):
    file: str
    line: Optional[int] = None
    lines: Optional[str] = None

class StructuredAnswer(BaseModel):
    answer: str
    sources: List[SourceCitation] = Field(default_factory=list)
    confidence: Optional[float] = Field(default=1.0, ge=0.0, le=1.0)

def build_prompt(question: str, context: str) -> str:
    return f"""You are a helpful coding assistant. Answer the QUESTION using ONLY the CODE context provided below.

CODE CONTEXT:
{context}

QUESTION: {question}

INSTRUCTIONS:
1. Answer the question based solely on the provided code.
2. If the answer is not in the code, say "I don't know."
3. You MUST return your response as a valid JSON object strictly matching this schema:
{{
  "answer": "Clear explanation answering the question",
  "sources": [
    {{"file": "path/to/file.py", "lines": "10-25"}}
  ],
  "confidence": 0.95
}}
Do NOT include markdown formatting or extra text outside the JSON object.
"""

def _parse_source_citation_str(citation_str: str) -> SourceCitation:
    """Helper to convert 'file.py:start-end' or 'file.py:line' into SourceCitation."""
    if ":" in citation_str:
        file_part, lines_part = citation_str.rsplit(":", 1)
        line_num: Optional[int] = None
        if "-" in lines_part:
            start_num = lines_part.split("-")[0]
            if start_num.isdigit():
                line_num = int(start_num)
        elif lines_part.isdigit():
            line_num = int(lines_part)
        return SourceCitation(file=file_part, line=line_num, lines=lines_part)
    return SourceCitation(file=citation_str)

def parse_structured_response(raw_text: str, fallback_citations: Optional[List[str]] = None) -> StructuredAnswer:
    """Parses raw LLM text into a validated StructuredAnswer model."""
    fallback_sources = [_parse_source_citation_str(c) for c in (fallback_citations or [])]
    text = raw_text.strip()

    # Strip code block wrapping if present (e.g. ```json ... ```)
    if "```" in text:
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
        if match:
            text = match.group(1).strip()

    try:
        data = json.loads(text)
        if isinstance(data, dict):
            # Normalize sources if needed
            normalized_sources: List[Dict[str, Any]] = []
            raw_sources = data.get("sources", [])
            if not isinstance(raw_sources, list):
                raw_sources = []
            for s in raw_sources:
                if isinstance(s, dict):
                    normalized_sources.append(s)
                elif isinstance(s, str):
                    c = _parse_source_citation_str(s)
                    normalized_sources.append(c.model_dump())
            data["sources"] = normalized_sources
            return StructuredAnswer.model_validate(data)
    except Exception:
        pass

    # If JSON parsing failed, check if it used the legacy SOURCES: format or free text
    parts = raw_text.split("SOURCES:")
    answer_text = parts[0].strip()
    sources: List[SourceCitation] = []
    if len(parts) > 1:
        sources_text = parts[1].strip()
        for line in sources_text.split("\n"):
            cleaned = line.strip()
            if cleaned.startswith("-"):
                citation = cleaned.lstrip("-").strip()
                if citation:
                    sources.append(_parse_source_citation_str(citation))

    if not sources and fallback_sources:
        sources = fallback_sources

    return StructuredAnswer(
        answer=answer_text if answer_text else raw_text.strip(),
        sources=sources,
        confidence=0.8 if sources else 0.2
    )

def validate_source_citations(sources: List[SourceCitation], retrieved_chunks: List[Dict[str, Any]]) -> List[SourceCitation]:
    """Keep only model citations that point inside code actually supplied to the model."""
    allowed: Dict[str, List[tuple[int, int]]] = {}
    for chunk in retrieved_chunks:
        file_path = chunk.get("file")
        start = chunk.get("start_line")
        end = chunk.get("end_line")
        if isinstance(file_path, str) and isinstance(start, int) and not isinstance(start, bool) and isinstance(end, int) and not isinstance(end, bool) and start > 0 and end >= start:
            allowed.setdefault(file_path, []).append((start, end))

    # Merge overlapping or adjacent retrieved chunks. A citation may span
    # multiple chunks only when every cited line was supplied to the model.
    for file_path, ranges in allowed.items():
        merged: List[tuple[int, int]] = []
        for start, end in sorted(ranges):
            if merged and start <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        allowed[file_path] = merged

    validated: List[SourceCitation] = []
    for source in sources:
        ranges = allowed.get(source.file, [])
        if not ranges:
            continue
        if source.lines is None and source.line is None:
            validated.append(source)
            continue
        citation_range = str(source.line) if source.line is not None else source.lines or ""
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", citation_range)
        if not match:
            continue
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start:
            continue
        if any(start >= chunk_start and end <= chunk_end for chunk_start, chunk_end in ranges):
            validated.append(source)
    return validated


def ask(question: str, k: int = 5, repo_path: Optional[str] = None) -> Dict[str, Any]:
    # Default to hybrid search (Vector + BM25 + Rerank)
    results = hybrid_search(question, k=k, repo_path=repo_path)
    if not results:
        return {
            "question": question,
            "answer": "I don't know.",
            "sources": [],
            "confidence": 0.0,
            "citations": [],
            "chunks": [],
        }

    context_parts = []
    chunk_citations = []

    for score, chunk in results:
        file_path = chunk["file"]
        start_line = chunk["start_line"]
        end_line = chunk["end_line"]
        citation_str = f"{file_path}:{start_line}-{end_line}"
        chunk_citations.append({
            "file": file_path,
            "start_line": start_line,
            "end_line": end_line,
            "score": round(float(score), 4),
            "citation": citation_str,
            "name": chunk.get("name"),
            "type": chunk.get("type")
        })
        context_parts.append(f"File: {file_path} (lines {start_line}-{end_line}):\n{chunk['text']}\n")

    context = "\n".join(context_parts)
    prompt = build_prompt(question, context)
    default_citations = [c["citation"] for c in chunk_citations]

    api_key = os.getenv("GROQ_API_KEY")
    if api_key:
        try:
            from groq import Groq
            client = Groq(api_key=api_key)
            response = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "llama-3.1-8b-instant"),
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"}
            )
            raw_content = response.choices[0].message.content
            structured_res = parse_structured_response(raw_content, fallback_citations=default_citations)
        except Exception as e:
            fallback_sources = [_parse_source_citation_str(c) for c in default_citations]
            structured_res = StructuredAnswer(
                answer=f"Error querying model: {e}",
                sources=fallback_sources,
                confidence=0.0
            )
    else:
        # Fallback informative summary with citations when API key is not set
        if chunk_citations:
            best_chunk = chunk_citations[0]
            answer_text = (
                f"Based on code retrieval, relevant logic was found in {best_chunk['file']} "
                f"(lines {best_chunk['start_line']}–{best_chunk['end_line']})."
            )
            fallback_sources = [
                SourceCitation(
                    file=c["file"],
                    line=c["start_line"],
                    lines=f"{c['start_line']}-{c['end_line']}"
                )
                for c in chunk_citations
            ]
            structured_res = StructuredAnswer(
                answer=answer_text,
                sources=fallback_sources,
                confidence=1.0
            )
        else:
            structured_res = StructuredAnswer(
                answer="I don't know.",
                sources=[],
                confidence=0.0
            )

    # LLM citations are untrusted: only expose paths and line ranges present in retrieved context.
    if api_key:
        structured_res.sources = validate_source_citations(structured_res.sources, chunk_citations)
        if not structured_res.sources:
            structured_res.sources = [_parse_source_citation_str(c) for c in default_citations]

    # Legacy formatted citations string list for backwards compatibility
    legacy_citations = []
    for s in structured_res.sources:
        if s.lines:
            legacy_citations.append(f"{s.file}:{s.lines}")
        elif s.line:
            legacy_citations.append(f"{s.file}:{s.line}")
        else:
            legacy_citations.append(s.file)
    if not legacy_citations and default_citations:
        legacy_citations = default_citations

    return {
        "question": question,
        "answer": structured_res.answer,
        "sources": [s.model_dump() for s in structured_res.sources],
        "confidence": structured_res.confidence,
        "citations": legacy_citations,
        "chunks": chunk_citations
    }

if __name__ == "__main__":
    test_q = "where does the chunks changed to vectors?"
    res = ask(test_q, k=3)
    print("ANSWER:\n", res["answer"])
    print("\nCITATIONS:\n", res["citations"])
