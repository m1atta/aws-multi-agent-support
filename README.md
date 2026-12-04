# NovaMart Multi-Agent Customer Support on Amazon Bedrock AgentCore

A production-style multi-agent customer support system for a fictional e-commerce company, built with the **Strands Agents SDK** and deployed to **Amazon Bedrock AgentCore Runtime**. An orchestrator routes each customer request to specialist agents, which share their findings through a DynamoDB workflow record, answer policy questions with parallel multi-agent RAG over three Knowledge Bases, and pass every model call through a Bedrock Guardrail. Every request is traced in AWS X-Ray.

**Result: 120 / 120 on the project test suite.**

![Architecture](diagrams/architecture-overview.png)

## The agents

| Agent | Model | Job | Tools |
|---|---|---|---|
| OrchestratorAgent | Claude Haiku 4.5, temp 0.0 | Routes requests and manages WorkflowState; never writes the reply itself | `initialize_session`, `route_to_inventory_agent`, `route_to_policy_agent`, `route_to_refund_agent`, `route_to_communication_agent` |
| InventoryAgent | Claude Sonnet 4.5, temp 0.1 | Looks up orders and customer tier in DynamoDB; reports facts only | `check_order_status`, `get_customer_tier`, `list_customer_orders` |
| RefundAgent | Claude Sonnet 4.5, temp 0.1 | Decides return eligibility (Standard 30 days, Premium 60 days) and initiates the return | `get_inventory_context`, `initiate_refund` |
| PolicyAgent | Claude Sonnet 4.5, temp 0.2 | Runs three retriever sub-agents in parallel and writes a grounded answer | `search_all_policies` |
| CommunicationAgent | Claude Sonnet 4.5, temp 0.3 | Reads the full WorkflowState and writes the final customer reply | `get_full_workflow_context` |

### Routing rules
1. Every request starts with `initialize_session`.
2. Order status, return and refund requests go to InventoryAgent, then RefundAgent.
3. Policy questions go to PolicyAgent.
4. Account questions ("what is my tier?") go to InventoryAgent, never PolicyAgent.
5. Maths questions skip straight to CommunicationAgent.
6. Every request ends with CommunicationAgent.

## Key design points

- **Parallel multi-agent RAG.** `search_all_policies` runs ReturnsPolicyRetrieverAgent, ShippingPolicyRetrieverAgent and WarrantyPolicyRetrieverAgent at the same time with `ThreadPoolExecutor(max_workers=3)` and `as_completed()`, each querying its own Bedrock Knowledge Base backed by S3 Vectors.
- **Shared state with optimistic locking.** Each worker writes its result to its own column of a DynamoDB WorkflowState record, using an `expected_version` check so concurrent writes can't overwrite each other.
- **Ordered routing.** The orchestrator runs its tools sequentially, so the RefundAgent never starts before the InventoryAgent has finished.
- **Bedrock Guardrail.** Content filters (sexual, violence, hate at HIGH; insults, misconduct at MEDIUM), PII handling (block card numbers and SSNs, anonymise emails and phones), denied topics (competitor products, price haggling, legal threats) and a managed profanity list, published as a numbered version.
- **AgentCore Memory** with a session-summary strategy and 7-day retention.
- **Observability.** CloudWatch logging at INFO and X-Ray tracing at 100% sampling.

## Deployment

Everything below is live in AWS (`us-east-1`).

### Three Knowledge Bases on S3 Vectors
Each Knowledge Base uses Titan Text Embeddings v2, is backed by the stack's S3 Vectors bucket with its own index, and has a synced data source.

| Returns (`returns-policy-index`) | Shipping (`shipping-policy-index`) | Warranty (`warranty-policy-index`) |
|---|---|---|
| ![Returns KB](screenshots/kb_returns.png) | ![Shipping KB](screenshots/kb_shipping.png) | ![Warranty KB](screenshots/kb_warranty.png) |

### AgentCore Runtime
The multi-agent system is deployed as `udacity_agentcore_runtime`, status Active.

![AgentCore runtime](screenshots/agentcore_runtime_active.png)

## Results

### End-to-end run: `python src/agent_orchestrator.py test`
The orchestrator routes each request through the worker agents; every run publishes an X-Ray trace.

![Test run start](screenshots/test_run_start.png)

![Test run end](screenshots/test_run_end.png)


### Test suite: 120 / 120
![Test score](screenshots/test_score_120.png)

### X-Ray trace map
The live trace shows NovaMart-Orchestrator calling every worker agent and all three Knowledge Bases.

![X-Ray service map](screenshots/xray_service_map_closeup.png)

![X-Ray console](screenshots/xray_service_map.png)

## Repository layout

| Path | Purpose |
|---|---|
| `src/agent_orchestrator.py` | All five agents, routing tools, guardrail, deployment, memory and observability |
| `src/agent_utils.py`, `src/agent_observability.py`, `src/bedrock_kb_retrieval.py`, `src/agentcore_cli.py` | Supplied helpers: trace UI, X-Ray wrapper, KB retrieval, AgentCore CLI wrapper |
| `infrastructure/` | CloudFormation stack, seed data and cleanup script |
| `tests/test_agent.py` | Automated test suite |
| `fill_env.py` | Looks up the KB IDs, guardrail and runtime ARN and writes them into `.env` |
| `diagrams/`, `screenshots/` | Architecture diagrams and results |

## How to run

All resources are in `us-east-1`.

```bash
pip install -r requirements.txt
aws cloudformation deploy --template-file infrastructure/starter_stack.yaml \
  --stack-name udacity-agentcore --capabilities CAPABILITY_NAMED_IAM --region us-east-1
python infrastructure/seed_data.py
cp .env.example .env
# Create the three Knowledge Bases (Returns, Shipping, Warranty) on the stack's S3 Vectors bucket and sync them
python fill_env.py
python src/agent_orchestrator.py deploy
python fill_env.py
python src/agent_orchestrator.py test     # three end-to-end scenarios
python tests/test_agent.py all            # full test suite
python infrastructure/cleanup.py --yes    # delete everything
```

`.env` is not committed; it only holds resource IDs created in your own account.

## Acknowledgements

Built as the capstone project of Udacity's *Multi-Agent Systems and Protocol Integration on AWS* course, from Udacity's starter code (CC BY-NC-ND 4.0). I used an AI assistant (Claude) for help with the implementation and debugging.
