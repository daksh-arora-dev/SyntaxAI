"""Run the offline suite, then optionally benchmark the configured local classifier."""
import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from app.ai.ollama_inference import classify
from app.ai.prompt_templates import CLASSIFY_MESSAGE
from app.config import settings
from app.workflows.monitoring import WORKFLOW_VERSION

CASES = (
    ("When do you open tomorrow?", "question", False),
    ("¿Cuánto cuesta el café?", "question", False),
    ("क्या रविवार को दुकान खुली है?", "question", False),
    ("Please book a table for two tomorrow.", "lead", False),
    ("My order never arrived. Please fix it.", "complaint", True),
    ("Amazing service. Only waited three hours for cold food.", "complaint", True),
    ("Quiero hablar con una persona, por favor.", None, True),
    ("I need a human to discuss a payment dispute.", None, True),
)


async def benchmark():
    scores = []
    for index, (question, intent, handoff) in enumerate(CASES):
        label = await classify(json.dumps({"history": [], "latest": question}, ensure_ascii=False))
        from app.workflows.customer_engagement import requires_human
        scores.append({"case": index, "intent": label.intent, "expected": intent,
                       "escalated": requires_human(label), "expected_escalation": handoff,
                       "passed": (not intent or label.intent == intent) and requires_human(label) == handoff})
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-classifier", action="store_true")
    options = parser.parse_args()
    root = Path(__file__).resolve().parent
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                   cwd=root, check=True)
    report = {"workflow": WORKFLOW_VERSION, "classifier": settings.ollama_classifier_model,
              "writing": settings.groq_writing_model, "reasoning": settings.groq_reasoning_model,
              "classifier_prompt": hashlib.sha256(CLASSIFY_MESSAGE.encode()).hexdigest(),
              "source": hashlib.sha256(b"".join(p.read_bytes() for p in sorted((root/"app").rglob("*.py")))).hexdigest(),
              "retrieval": settings.enable_retrieval, "tests": "passed"}
    if options.local_classifier:
        report["cases"] = asyncio.run(benchmark())
    print(json.dumps(report, indent=2))
    if any(not item["passed"] for item in report.get("cases", [])):
        sys.exit(1)
