import json
import os

import boto3
import psycopg2
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(usecwd=True))

REGION = os.environ.get("AWS_REGION", "us-east-1")
EMBED_MODEL_ID = os.environ.get("BEDROCK_EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0")
EMBED_DIM = 1024

def connect():
    url = os.environ.get("MAYA_DATABASE_URL")
    if not url:
        raise RuntimeError("Set MAYA_DATABASE_URL in .env")
    return psycopg2.connect(url, connect_timeout=5)

def embed_text(text: str) -> list[float]:
    # Documents and questions must use the same model, or cores mean nothing
    bedrock = boto3.client("bedrock-runtime", region_name=REGION)
    response = bedrock.invoke_model(
        modelId=EMBED_MODEL_ID,
        body=json.dumps({"inputText": text, "dimensions": EMBED_DIM, "normalize": True}),
    )
    return json.loads(response["body"].read())["embedding"]

def to_pgvector(vector: list[float]) -> str:
    return json.dumps(vector) # pgvector reads text like "[0.1, 0.2]"

