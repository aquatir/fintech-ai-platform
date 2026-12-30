from uuid import UUID

from opentelemetry import trace
from opentelemetry.trace import Tracer
from pydantic import BaseModel, ConfigDict, Field, field_validator

from rag_service.chat import ChatClient
from rag_service.tracing import json_attr
from rag_service.vector_store import Document, PgVectorStore

NO_CONTEXT_ANSWER = "I cannot answer that based on the available documents."

SYSTEM_PROMPT = (
    "You are a helpful assistant answering questions using only the provided "
    "regulatory document chunks.\n"
    "Rules:\n"
    "- Use only the information in the provided chunks.\n"
    "- Cite supporting chunks inline using their chunk_id in square brackets, "
    "for example [chunk-00001].\n"
    "- If the chunks do not contain enough information to answer, say that you "
    "cannot answer based on the available documents.\n"
    "- Do not make up facts or citations."
)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("question must not be blank")
        return stripped


class Citation(BaseModel):
    chunk_id: str
    file_id: UUID
    page: int | None = None
    section_title: str | None = None
    similarity: float | None = None
    excerpt: str


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    model: str


def _format_document(document: Document) -> str:
    metadata = document.metadata
    header_parts = [f"[{metadata.chunk_id}]"]
    if metadata.page is not None:
        header_parts.append(f"(page {metadata.page}")
        if metadata.section_title:
            header_parts.append(f", section: {metadata.section_title}")
        header_parts.append(")")
    elif metadata.section_title:
        header_parts.append(f"(section: {metadata.section_title})")
    header = " ".join(header_parts)
    return f"{header}\n{document.content}"


def build_messages(question: str, documents: list[Document]) -> list[dict[str, str]]:
    context = "\n\n".join(_format_document(document) for document in documents)
    user_prompt = f"Question: {question}\n\nContext chunks:\n{context}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


class QaService:
    def __init__(
        self,
        vector_store: PgVectorStore,
        chat_client: ChatClient,
        default_top_k: int = 5,
        tracer: Tracer | None = None,
    ) -> None:
        self._vector_store = vector_store
        self._chat_client = chat_client
        self._default_top_k = default_top_k
        self._tracer = tracer or trace.get_tracer("rag_service.qa")

    def ask(self, question: str, top_k: int | None = None) -> AskResponse:
        limit = top_k if top_k is not None else self._default_top_k
        with self._tracer.start_as_current_span("ask") as ask_span:
            ask_span.set_attribute("langfuse.trace.name", "ask")
            ask_span.set_attribute("langfuse.observation.type", "span")
            ask_span.set_attribute(
                "langfuse.observation.input",
                json_attr({"question": question, "top_k": limit}),
            )

            with self._tracer.start_as_current_span("rag.embed") as embed_span:
                embed_span.set_attribute("langfuse.trace.name", "ask")
                embed_span.set_attribute("langfuse.observation.type", "embedding")
                embed_span.set_attribute("langfuse.observation.input", question)
                embedding_model = getattr(
                    self._vector_store, "embedding_model", None
                )
                if isinstance(embedding_model, str) and embedding_model:
                    embed_span.set_attribute(
                        "langfuse.observation.model.name", embedding_model
                    )
                query_embedding = self._vector_store.embed_query(question)

            with self._tracer.start_as_current_span("rag.retrieve") as retrieve_span:
                retrieve_span.set_attribute("langfuse.trace.name", "ask")
                retrieve_span.set_attribute("langfuse.observation.type", "retriever")
                retrieve_span.set_attribute(
                    "langfuse.observation.input",
                    json_attr({"query": question, "top_k": limit}),
                )
                documents = self._vector_store.search_by_embedding(
                    query_embedding, top_k=limit
                )
                retrieve_span.set_attribute(
                    "langfuse.observation.output",
                    json_attr(
                        [
                            {
                                "chunk_id": document.metadata.chunk_id,
                                "page": document.metadata.page,
                                "section_title": document.metadata.section_title,
                                "similarity": document.similarity,
                            }
                            for document in documents
                        ]
                    ),
                )

            if not documents:
                response = AskResponse(
                    answer=NO_CONTEXT_ANSWER,
                    citations=[],
                    model=self._chat_client.model,
                )
                ask_span.set_attribute(
                    "langfuse.observation.output",
                    json_attr(response.model_dump(mode="json")),
                )
                return response

            messages = build_messages(question, documents)
            with self._tracer.start_as_current_span("rag.generate") as generate_span:
                generate_span.set_attribute("langfuse.trace.name", "ask")
                generate_span.set_attribute(
                    "langfuse.observation.type", "generation"
                )
                generate_span.set_attribute("gen_ai.system", "ollama")
                generate_span.set_attribute(
                    "gen_ai.request.model", self._chat_client.model
                )
                generate_span.set_attribute(
                    "langfuse.observation.input", json_attr(messages)
                )
                result = self._chat_client.chat(messages)
                generate_span.set_attribute(
                    "langfuse.observation.output", result.content
                )
                if result.input_tokens is not None:
                    generate_span.set_attribute(
                        "gen_ai.usage.input_tokens", result.input_tokens
                    )
                if result.output_tokens is not None:
                    generate_span.set_attribute(
                        "gen_ai.usage.output_tokens", result.output_tokens
                    )

            citations = [
                Citation(
                    chunk_id=document.metadata.chunk_id,
                    file_id=document.metadata.file_id,
                    page=document.metadata.page,
                    section_title=document.metadata.section_title,
                    similarity=document.similarity,
                    excerpt=document.content[:240],
                )
                for document in documents
            ]
            response = AskResponse(
                answer=result.content,
                citations=citations,
                model=self._chat_client.model,
            )
            ask_span.set_attribute(
                "langfuse.observation.output",
                json_attr(response.model_dump(mode="json")),
            )
            return response
