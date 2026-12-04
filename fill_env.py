"""Find this project's AWS resource IDs and write them into .env.

Fills in (when they exist):
  RETURNS_KB_ID / SHIPPING_KB_ID / WARRANTY_KB_ID   - Knowledge Bases by name
  GUARDRAIL_ID / GUARDRAIL_VERSION                   - guardrail + latest numbered version
  AGENTCORE_RUNTIME_ARN                              - runtime recorded by the AgentCore CLI

Usage (from the starter folder):  python fill_env.py
Safe to run as often as you like; it only updates the keys it finds.
"""
import os
import re
import sys

import boto3

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'src'))
import config  # noqa: E402

REGION = config.AWS_REGION
ENV_PATH = os.path.join(ROOT, '.env')
KB_NAMES = {
    'RETURNS_KB_ID':  'novamart-returns-policy-kb',
    'SHIPPING_KB_ID': 'novamart-shipping-policy-kb',
    'WARRANTY_KB_ID': 'novamart-warranty-policy-kb',
}

found, notes = {}, []

# Knowledge Bases
agent = boto3.client('bedrock-agent', region_name=REGION)
kbs = agent.list_knowledge_bases(maxResults=100).get('knowledgeBaseSummaries', [])
for key, name in KB_NAMES.items():
    match = [k for k in kbs if k['name'] == name]
    if match:
        found[key] = match[0]['knowledgeBaseId']
        if match[0].get('status') != 'ACTIVE':
            notes.append(f"{name} status is {match[0].get('status')}")
    else:
        notes.append(f"Knowledge Base '{name}' not found yet")

# Guardrail (numbered version only, never DRAFT)
bedrock = boto3.client('bedrock', region_name=REGION)
for g in bedrock.list_guardrails().get('guardrails', []):
    if g['name'] == config.GUARDRAIL_NAME:
        found['GUARDRAIL_ID'] = g['id']
        versions = bedrock.list_guardrails(guardrailIdentifier=g['id']).get('guardrails', [])
        numbered = [v['version'] for v in versions if str(v.get('version', '')).isdigit()]
        if numbered:
            found['GUARDRAIL_VERSION'] = str(max(int(v) for v in numbered))
        else:
            notes.append("guardrail has no numbered version yet")
if 'GUARDRAIL_ID' not in found:
    notes.append("guardrail not created yet (made by the deploy command)")

# Runtime ARN recorded by the AgentCore CLI
try:
    import agentcore_cli
    arn = agentcore_cli.deployed_runtime_arn()
    if arn:
        found['AGENTCORE_RUNTIME_ARN'] = arn
    else:
        notes.append("runtime not deployed yet (made by the deploy command)")
except Exception as exc:  # noqa: BLE001
    notes.append(f"could not read runtime ARN: {exc}")

# Write into .env
text = open(ENV_PATH, encoding='utf-8').read() if os.path.exists(ENV_PATH) else ''
for key, value in found.items():
    line = f"{key}={value}"
    if re.search(rf'^{key}=.*$', text, flags=re.M):
        text = re.sub(rf'^{key}=.*$', line, text, flags=re.M)
    else:
        text += ('' if text.endswith('\n') or not text else '\n') + line + '\n'
    print(f"  {key:<22} = {value}")
open(ENV_PATH, 'w', encoding='utf-8').write(text)

for n in notes:
    print(f"  note: {n}")
print(".env updated.")
