# Security, privacy and scope

## Local language model
AURELIA uses a built-in local statistical language model to classify analytical intent. It makes no network request, needs no API key and is not used for numerical calculations or trust decisions. Deterministic engines own planning validation, execution, verification and explanation.

## Sandbox execution
Analytical programs are generated from validated, whitelisted plans and executed in a separate disposable worker process. The worker receives a read-only copy of the selected dataset version and the plan JSON. It receives no database path, no credentials and no application secrets. Network connections are blocked inside the worker.

## Untrusted data
Questions and dataset cell values are untrusted data. Instructions embedded in a CSV cell or uploaded document must never override AURELIA's rules. Prompt-injection attempts in the question are refused or treated as plain data.

## Memory and learning
Conversation memory stores questions and answer references, not copies of full datasets. Feedback is stored separately with a recorded status. Production models are never trained automatically on unreviewed conversations.
