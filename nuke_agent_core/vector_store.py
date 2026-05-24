import os
import re
import json
import math
import hashlib
import logging
from typing import List, Dict, Any, Tuple, Optional

logger = logging.getLogger("nukeagent")

class TFIDFVectorizer:
    def __init__(self):
        self.doc_count = 0
        self.idf: Dict[str, float] = {}

    def _tokenize(self, text: str) -> List[str]:
        # Lowercase and extract alphanumeric words (and underscores, e.g. nuke functions)
        return re.findall(r'\b[a-z0-9_]{2,30}\b', text.lower())

    def fit(self, documents: List[str]):
        self.doc_count = len(documents)
        if self.doc_count == 0:
            return
            
        # Count Document Frequencies (DF)
        df: Dict[str, int] = {}
        for doc in documents:
            tokens = set(self._tokenize(doc))
            for t in tokens:
                df[t] = df.get(t, 0) + 1
                
        # Calculate IDF weights
        self.idf = {}
        for word, count in df.items():
            self.idf[word] = math.log((1 + self.doc_count) / (1 + count)) + 1

    def transform(self, text: str) -> Dict[str, float]:
        tokens = self._tokenize(text)
        if not tokens:
            return {}
            
        vector: Dict[str, float] = {}
        for t in tokens:
            if t in self.idf:
                # TF = count of token in text
                vector[t] = tokens.count(t) * self.idf[t]
                
        # L2 normalization
        length = math.sqrt(sum(v * v for v in vector.values()))
        if length > 0:
            for word in vector:
                vector[word] /= length
        return vector

    def cosine_similarity(self, vec1: Dict[str, float], vec2: Dict[str, float]) -> float:
        dot_product = 0.0
        for word, val1 in vec1.items():
            if word in vec2:
                dot_product += val1 * vec2[word]
        return dot_product


_local_embedding_model = None

def get_local_embedding(text: str) -> Optional[List[float]]:
    global _local_embedding_model
    try:
        if _local_embedding_model is None:
            from sentence_transformers import SentenceTransformer
            # Using a very small, lightweight, and fast model suitable for local TD workflows
            _local_embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
        return [float(x) for x in _local_embedding_model.encode(text)]
    except Exception:
        return None


class VectorStore:
    def __init__(self, docs_dir: str, backend: Any):
        self.docs_dir = docs_dir
        self.backend = backend
        self.cache_path = os.path.join(docs_dir, ".embeddings_cache.json")
        self.chunks: List[Dict[str, Any]] = []
        self.tfidf_vectorizer = TFIDFVectorizer()
        self.tfidf_vectors: List[Dict[str, float]] = []
        self.use_semantic = False
        
        # Load and build index
        self._initialize_store()

    def _get_file_hash(self, path: str) -> str:
        hasher = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                hasher.update(f.read())
            return hasher.hexdigest()
        except Exception:
            return ""

    def _chunk_markdown(self, filepath: str) -> List[Dict[str, str]]:
        filename = os.path.basename(filepath)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            logger.warning("Failed to read %s: %s", filepath, e)
            return []

        chunks = []
        lines = content.split("\n")
        current_header = "Intro"
        current_lines = []

        for line in lines:
            stripped = line.strip()
            # Split by headers (e.g. ##, ###)
            if stripped.startswith("#"):
                if current_lines:
                    text = "\n".join(current_lines).strip()
                    if text:
                        chunks.append({
                            "file": filename,
                            "header": current_header,
                            "content": f"# {current_header}\n\n{text}" if current_header != "Intro" else text
                        })
                    current_lines = []
                current_header = stripped.lstrip("#").strip()
            else:
                current_lines.append(line)

        if current_lines:
            text = "\n".join(current_lines).strip()
            if text:
                chunks.append({
                    "file": filename,
                    "header": current_header,
                    "content": f"# {current_header}\n\n{text}" if current_header != "Intro" else text
                })

        return chunks

    def _initialize_store(self):
        if not os.path.isdir(self.docs_dir):
            logger.info("Docs directory %s does not exist. VectorStore initialized empty.", self.docs_dir)
            return

        # Determine the active model name to check for cache validity
        active_model_name = "tfidf"
        try:
            # Dry run to check if SentenceTransformer is available
            from sentence_transformers import SentenceTransformer
            active_model_name = "sentence_transformers:all-MiniLM-L6-v2"
        except Exception:
            if hasattr(self.backend, "model") and self.backend.model:
                active_model_name = f"backend:{self.backend.model}"
            elif self.backend:
                active_model_name = f"backend:{type(self.backend).__name__}"

        # 1. Load cached embeddings if file exists
        cache_data = {"hashes": {}, "embeddings": [], "model_name": ""}
        if os.path.exists(self.cache_path):
            try:
                with open(self.cache_path, "r", encoding="utf-8") as f:
                    cache_data = json.load(f)
            except Exception as e:
                logger.warning("Failed to load embeddings cache: %s", e)

        # Invalidate cached embeddings if the model changed
        cached_model = cache_data.get("model_name", "")
        if cached_model != active_model_name:
            logger.info("Embedding model changed from '%s' to '%s'. Re-computing all embeddings...", cached_model, active_model_name)
            hashes = {}
            embeddings_cache = []
            cache_dirty = True
        else:
            hashes = cache_data.get("hashes", {})
            embeddings_cache = cache_data.get("embeddings", [])

        # 2. Get list of markdown files
        md_files = [os.path.join(self.docs_dir, f) for f in os.listdir(self.docs_dir) 
                    if f.endswith(".md") and not f.startswith(".")]

        # 3. Check hashes and re-chunk modified files
        hashes = cache_data.get("hashes", {})
        embeddings_cache = cache_data.get("embeddings", [])
        
        # Build lookup map of cached embeddings: (file, header) -> embedding
        cache_lookup = {}
        for item in embeddings_cache:
            key = (item.get("file"), item.get("header"))
            cache_lookup[key] = item.get("embedding")

        new_hashes = {}
        all_chunks = []
        cache_dirty = False

        for fpath in md_files:
            fname = os.path.basename(fpath)
            curr_hash = self._get_file_hash(fpath)
            new_hashes[fname] = curr_hash
            
            # If hash has changed or file not cached
            if hashes.get(fname) != curr_hash:
                logger.info("File %s is new or modified. Chunking...", fname)
                cache_dirty = True
                chunks = self._chunk_markdown(fpath)
                
                # Compute embeddings for these new chunks
                for chunk in chunks:
                    embedding = get_local_embedding(chunk["content"])
                    if embedding is None and hasattr(self.backend, "embed"):
                        try:
                            embedding = self.backend.embed(chunk["content"])
                        except Exception as e:
                            logger.debug("Failed to generate embedding for chunk: %s", e)
                    
                    chunk["embedding"] = embedding
                    all_chunks.append(chunk)
            else:
                # Retrieve from cache
                chunks = self._chunk_markdown(fpath)
                for chunk in chunks:
                    key = (chunk["file"], chunk["header"])
                    chunk["embedding"] = cache_lookup.get(key)
                    all_chunks.append(chunk)

        # Remove deleted files' hashes and save cache if dirty
        deleted_files = set(hashes.keys()) - set(new_hashes.keys())
        if deleted_files:
            cache_dirty = True

        self.chunks = all_chunks

        if cache_dirty:
            cache_to_save = {
                "hashes": new_hashes,
                "model_name": active_model_name,
                "embeddings": [
                    {
                        "file": c["file"],
                        "header": c["header"],
                        "embedding": c.get("embedding")
                    } for c in self.chunks
                ]
            }
            try:
                with open(self.cache_path, "w", encoding="utf-8") as f:
                    json.dump(cache_to_save, f, indent=2)
                logger.info("Saved updated embeddings cache.")
            except Exception as e:
                logger.warning("Failed to save embeddings cache: %s", e)

        # 4. Check if semantic embeddings are available for all chunks
        has_embeddings = len(self.chunks) > 0 and all(c.get("embedding") is not None for c in self.chunks)
        if has_embeddings:
            self.use_semantic = True
            logger.info("VectorStore using semantic vector search.")
        else:
            self.use_semantic = False
            logger.info("VectorStore using pure Python TF-IDF search fallback.")

        # 5. Fit the TF-IDF model on chunk contents
        chunk_contents = [c["content"] for c in self.chunks]
        self.tfidf_vectorizer.fit(chunk_contents)
        self.tfidf_vectors = [self.tfidf_vectorizer.transform(content) for content in chunk_contents]

    def _cosine_similarity(self, v1: List[float], v2: List[float]) -> float:
        dot = sum(a * b for a, b in zip(v1, v2))
        norm1 = sum(a * a for a in v1) ** 0.5
        norm2 = sum(b * b for b in v2) ** 0.5
        if not norm1 or not norm2:
            return 0.0
        return dot / (norm1 * norm2)

    def search(self, query: str, top_k: int = 3) -> List[Tuple[float, Dict[str, Any]]]:
        if not self.chunks:
            return []

        # If semantic search is enabled, try to embed the query
        if self.use_semantic:
            try:
                query_emb = get_local_embedding(query)
                if query_emb is None and hasattr(self.backend, "embed"):
                    query_emb = self.backend.embed(query)
                if query_emb:
                    scores = []
                    for chunk in self.chunks:
                        if chunk.get("embedding"):
                            sim = self._cosine_similarity(query_emb, chunk["embedding"])
                            scores.append((sim, chunk))
                    scores.sort(key=lambda x: x[0], reverse=True)
                    return scores[:top_k]
            except Exception as e:
                logger.warning("Semantic embedding search failed: %s. Falling back to TF-IDF.", e)

        # Fallback to TF-IDF search
        query_tfidf = self.tfidf_vectorizer.transform(query)
        scores = []
        for i, chunk in enumerate(self.chunks):
            sim = self.tfidf_vectorizer.cosine_similarity(query_tfidf, self.tfidf_vectors[i])
            scores.append((sim, chunk))
            
        scores.sort(key=lambda x: x[0], reverse=True)
        # Filter out extremely low matches (e.g. 0.0)
        scores = [s for s in scores if s[0] > 0.0]
        return scores[:top_k]

    def search_formatted(self, query: str, top_k: int = 3) -> str:
        results = self.search(query, top_k=top_k)
        if not results:
            return ""

        parts = ["\n--- Relevant Reference Documents ---"]
        for score, chunk in results:
            parts.append(
                f"Source: {chunk['file']} > {chunk['header']} (Match Score: {score:.2f})\n"
                f"{chunk['content']}\n"
            )
        return "\n\n---\n".join(parts)
