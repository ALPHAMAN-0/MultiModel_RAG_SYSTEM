# 12. Glossary

Terms used in the code and in these documents.

| Term | Definition |
|------|------------|
| ADR | Architecture Decision Record: one file describing one significant decision ([docs/04-adr](../04-adr/README.md)) |
| arc42 | A 12-section template for describing a software architecture (this folder) |
| BM25 | A keyword ranking function; here it catches exact names such as "lasso" or "Table 3.5.1" |
| C4 model | Architecture diagrams at four zoom levels: context, container, component, code ([docs/03-c4-model](../03-c4-model/README.md)) |
| Chunk | A piece of the book that is embedded and shown to the LLM: one table, one figure, one worked example, or up to ~1200 characters of text from one section and page |
| Evidence | In the `/chat` reply: the table (markdown) or figure (PNG URL) used by the answer, shown on the web page |
| FAISS | A vector search library; here an exact inner-product index (`IndexFlatIP`) |
| Gate (similarity gate) | Answering "I don't know" without the LLM when no chunk reaches cosine similarity 0.50 |
| Label | The number of a table, figure or equation, for example "Figure 7.1.1" |
| LLM | Large language model; here Gemini, Llama on Groq, or Nemotron on NVIDIA NIM |
| MADR | Markdown Architectural Decision Records, the ADR format used here |
| NIM | NVIDIA Inference Microservices, the hosted (or self-hosted) API used for the evaluation |
| Page | Always the PDF page, 1 to 48, as the task's API format requires |
| Passage | A retrieved chunk as numbered for the LLM: `[S1]`, `[S2]`, ... |
| Placeholder | `{{step_name}}` in the LLM's answer, replaced by the value Python computed |
| RAG | Retrieval-augmented generation: find passages first, then let the LLM answer from them |
| RRF | Reciprocal rank fusion: merges several rankings by their ranks, not their scores |
| RTM | Requirements traceability matrix ([docs/05-rtm](../05-rtm/README.md)) |
| SSE | Server-sent events, used by `POST /ask/stream` |
| Step | One calculation step written by the LLM as an expression and evaluated by Python |
| Vision model | An LLM that reads images; here it reads the figure PNGs |
| Worked example | A boxed example in the book with real numbers; always one chunk |

**Evidence:** `app/`, `README.md`
