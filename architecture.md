# Architecture - Multi-Agent Customer Support Analysis System

## 1. Overview

The system is designed as a Multi-Agent pipeline to analyze customer support cases using the Olist E-commerce dataset. Each customer case is processed independently through a sequence of specialized agents. Every agent is responsible for a specific business domain and passes structured information to the next agent.

The architecture follows a Coordinator-based workflow where the Coordinator manages communication between domain-specific agents before generating the final output.

---

## 2. System Architecture

```
                 +----------------------+
                 |   Input EC_xxx.json  |
                 +----------+-----------+
                            |
                            v
                  +----------------------+
                  | Coordinator Agent    |
                  +----------+-----------+
                             |
      --------------------------------------------------------
      |            |              |            |              |
      v            v              v            v              v
+--------------+ +--------------+ +---------+ +---------+ +--------------+
| Customer     | | Order &      | | Payment | |Delivery | | Policy       |
| Agent        | | ProductAgent | | Agent   | | Agent   | | Agent        |
+--------------+ +--------------+ +---------+ +---------+ +--------------+
      \             |               |             /              /
       \            |               |            /              /
        \-----------+---------------+-----------+-------------/
                            |
                            v
                  +----------------------+
                  | Verifier Agent       |
                  +----------+-----------+
                             |
                             v
                  Output EC_xxx.json
                             |
                             v
                     trace.jsonl
```

---

## 3. Agent Responsibilities

### 3.1 Coordinator Agent

Responsibilities

- Load one customer case.
- Initialize workflow state.
- Dispatch tasks to specialized agents.
- Merge intermediate results.
- Send final state to Verifier Agent.

Input

- EC_xxx.json

Output

- Shared workflow state.

---

### 3.2 Customer Agent

Responsibilities

- Retrieve customer information.
- Identify customer city and state.
- Determine customer history if required.

Data Source

- olist_customers_dataset.csv

Output

- Customer profile.

---

### 3.3 Order & Product Agent

Responsibilities

- Retrieve order information.
- Retrieve ordered products.
- Retrieve sellers.
- Translate product category.
- Build order-related evidence.

Data Sources

- olist_orders_dataset.csv
- olist_order_items_dataset.csv
- olist_products_dataset.csv
- product_category_name_translation.csv

Output

- Order summary
- Products
- Categories
- Seller IDs
- Item IDs

---

### 3.4 Payment Agent

Responsibilities

- Analyze payment records.
- Detect split payment.
- Collect payment evidence.

Data Source

- olist_order_payments_dataset.csv

Output

- Payment summary
- Payment evidence

---

### 3.5 Delivery Agent

Responsibilities

- Analyze delivery timeline.
- Compare estimated and delivered dates.
- Detect delivery delay.

Data Sources

- olist_orders_dataset.csv
- olist_sellers_dataset.csv
- olist_geolocation_dataset.csv

Output

- Delivery analysis

---

### 3.6 Policy Agent

Responsibilities

Apply EC_POLICY_V2 business rules.

Determine

- Primary Issue
- Secondary Issues
- Root Causes
- Responsible Parties
- Recommended Actions

Output

- Case decision

---

### 3.7 Verifier Agent

Responsibilities

Validate

- Output schema
- Confidence score
- Evidence IDs
- Maximum entity limits
- Timestamp format
- Action ordering

If validation fails, the workflow returns to the Coordinator.

---

## 4. Workflow

```
START

↓

Coordinator

↓

Customer Agent

↓

Order & Product Agent

↓

Payment Agent

↓

Delivery Agent

↓

Policy Agent

↓

Verifier Agent

↓

END
```

Each agent receives the updated workflow state and appends only its own analysis without modifying previous results.

---

## 5. Shared State

The workflow maintains a shared state containing:

- Input Case
- Customer Information
- Order Information
- Payment Information
- Delivery Information
- Policy Analysis
- Evidence
- Trace
- Final Output

---

## 6. Data Sources

The system uses the Olist public dataset.

Datasets

- olist_customers_dataset.csv
- olist_orders_dataset.csv
- olist_order_items_dataset.csv
- olist_order_payments_dataset.csv
- olist_products_dataset.csv
- olist_sellers_dataset.csv
- olist_geolocation_dataset.csv
- product_category_name_translation.csv

---

## 7. Evidence Construction

Only evidence existing in the original dataset is generated.

Supported evidence identifiers

- order:<order_id>
- item:<order_id>:<order_item_id>
- payment:<order_id>:<payment_sequential>
- seller:<seller_id>
- policy:<root_cause_code>

No inferred evidence is generated.

---

## 8. Logging

The system records execution traces for every processed case.

Each trace contains

- Case ID
- Agent Name
- Execution Status
- Processing Time

The trace is exported as

```
logging/trace.jsonl
```

---

## 9. Output Generation

For each input case

```
input/
    EC_001.json
```

The system produces

```
output/
    EC_001.json
```

All outputs conform to the required JSON schema.

---

## 10. Metadata

The system exports metadata describing

- Framework
- Runtime
- Model Name
- Parameter Size

Output

```
logging/metadata.json
```

---

## 11. Design Principles

The architecture follows several principles:

- Modular Multi-Agent design
- Separation of business domains
- Deterministic workflow
- Schema-first validation
- Evidence-based reasoning
- No unsupported inference
- Stable and reproducible outputs

## 12. AI Model Configuration

Each agent is designed to support lightweight language models with parameter sizes not exceeding 10B, complying with the project requirements.

Recommended models include:

- Google Gemma 3 4B Instruct
- Qwen2.5 7B Instruct

The Coordinator orchestrates communication between agents, while each specialized agent performs reasoning only within its assigned business domain.