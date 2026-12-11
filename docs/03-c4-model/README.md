# C4 model

The C4 model (https://c4model.com, by Simon Brown) shows a software architecture as maps at
different zoom levels. These pages are the single source of the architecture diagrams; arc42 links
here instead of copying them.

| Level | Diagram | Shows | Audience |
|-------|---------|-------|----------|
| 1 | [System Context](01-system-context.md) | The PDF Chatbot as one box, its users and the external systems it talks to | Everyone |
| 2 | [Container](02-container.md) | The runnable parts and data stores (API Server, Web Page, Search Index, ...) and how they talk | Technical people |
| 3 | [Component](03-component.md) | The main modules inside the API Server | Developers |
| 4 | [Code](04-code.md) | The data classes that carry the book from PDF to answer | Developers |
| + | [Deployment](05-deployment.md) | Where the containers run: a local machine, Docker Compose, Kaggle | Developers, operators |

## Legend

```mermaid
flowchart LR
    p(["<b>Person</b>"])
    s["<b>Software system</b><br/>this one"]
    c["<b>Container</b>"]
    k["<b>Component</b>"]
    x["<b>External system</b>"]
    d[("<b>Data store</b>")]
    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class p c4person
    class s c4system
    class c,d c4container
    class k c4component
    class x c4external
```

A dashed white box in the deployment diagram is a built artifact (the Docker image).

## Notation rules

1. Every element shows its name, its type in brackets, its technology and a one-line responsibility.
2. Every arrow points one way and is labelled with what it does and the protocol or technology.
3. Every diagram has a heading with its level and scope.
4. At most about 15–20 elements per diagram; larger views are split by area.
5. The same names are used on every level, in arc42, in the ADRs and in the RTM.
6. Only what exists: every element and arrow is backed by code or config; anything inferred is
   marked `(inferred)`.
