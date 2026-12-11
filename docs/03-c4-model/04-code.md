# C4 Level 4: Code, the data classes from PDF to answer

There is no database model here; the core of the code is a chain of Python dataclasses that
carries the book from the PDF to an answer. This page shows them with the fields the code has.

```mermaid
classDiagram
    class Document {
        +list~Block~ blocks
        +list~Table~ tables
        +list~Figure~ figures
        +int page_count
        +Path path
    }
    class Block {
        +int page
        +str kind
        +str text
        +str section
        +str chapter
        +str label
        +list~str~ equations
    }
    class Table {
        +str label
        +str caption
        +int page
        +list~str~ header
        +list rows
        +str section
        +to_markdown()
        +to_row_sentences()
    }
    class Figure {
        +str label
        +str caption
        +int page
        +tuple bbox
        +str inner_text
        +str description
        +str section
        +slug()
    }
    class Chunk {
        +str id
        +str text
        +str section
        +int page
        +str type
        +str label
        +str chapter
        +dict extra
    }
    class Hit {
        +Chunk chunk
        +float score
        +float similarity
        +float bm25
        +bool forced
        +float image_similarity
    }
    class Retrieval {
        +str question
        +str query
        +list~Hit~ hits
        +float gate_similarity
        +bool named_label
        +list~str~ missing_labels
    }
    class Step {
        +str name
        +str expression
        +float value
        +str unit
    }
    class AnswerResult {
        +str answer
        +list~dict~ sources
        +bool answerable
        +list~Step~ steps
        +dict timings_ms
        +dict usage
        +list~str~ images
        +api_dict()
    }
    Document "1" *-- "*" Block : ordered blocks
    Document "1" *-- "15" Table
    Document "1" *-- "18" Figure
    Block "1" --> "0..1" Table : a table block
    Block "1" --> "0..1" Figure : a figure block
    Chunk ..> Block : made from one or more
    Hit "*" --> "1" Chunk : ranks
    Retrieval "1" *-- "6" Hit : top k
    AnswerResult "1" *-- "*" Step : calculation
    AnswerResult ..> Retrieval : built from
```

## Elements

| Class | Source path | What it holds |
|-------|-------------|---------------|
| `Document` | `app/parser.py` | Everything parsed from the PDF, in reading order |
| `Block` | `app/parser.py` | One paragraph, definition, worked example, key idea, equation, table or figure, with its PDF page and section |
| `Table` | `app/tables.py` | A repaired table grid with its number and caption |
| `Figure` | `app/figures.py` | A figure's region, caption, text printed inside it and its vision description |
| `Chunk` | `app/chunker.py` | What is embedded and shown to the LLM; `page` is the PDF page (1–48); `type` is text, table, figure or formula |
| `Hit` | `app/store.py` | A chunk found for a question, with its fused score and cosine similarity |
| `Retrieval` | `app/pipeline.py` | The hits for one question and what the "I don't know" gate needs |
| `Step` | `app/calculator.py` | One evaluated calculation step |
| `AnswerResult` | `app/pipeline.py` | The answer, sources, steps, timing and token use; `api_dict()` is the `/ask` reply |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| `Document` | `Block`, `Table`, `Figure` | Holds them; a table or figure is also one `Block` in reading order | Python dataclasses |
| `Chunk` | `Block` | Built from one table, figure or worked example block, or from several text blocks of one section and page | `chunk_document` |
| `Retrieval` | `Hit` | The top 6 hits of `VectorStore.search` | Python call |
| `AnswerResult` | `Step` | The steps Python evaluated, shown as the working | `run_steps` |

**Evidence:** `app/parser.py`, `app/tables.py`, `app/figures.py`, `app/chunker.py`,
`app/store.py`, `app/pipeline.py`, `app/calculator.py`
