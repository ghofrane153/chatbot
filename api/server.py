import os
import sys
import json
import uuid
import threading
from typing import Literal
from datetime import datetime
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from agent.chatbot_agent import create_chatbot
from guardrails.input_guardrails import check_input
from guardrails.output_guardrails import check_output
from cache.semantic_cache import semantic_cache
from api.auth import verify_admin_token

load_dotenv()

app = FastAPI(title="Suffelkopie Chatbot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

agent = create_chatbot()
conversations = {}
LOG_FILE = "logs/chat_logs.json"
# Les routes tournent dans un pool de threads : on sérialise l'accès au fichier de logs
_log_lock = threading.Lock()

def load_logs():
    with _log_lock:
        return _read_logs()

def _read_logs():
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def _write_logs(logs: list):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

def save_log(entry: dict):
    with _log_lock:
        logs = _read_logs()
        logs.append(entry)
        _write_logs(logs)

class MessageRequest(BaseModel):
    message: str
    session_id: str = "default"

class MessageResponse(BaseModel):
    response: str
    message_id: str
    cached: bool = False
    blocked: bool = False
    block_reason: str = ""

class FeedbackRequest(BaseModel):
    message_id: str
    session_id: str
    rating: Literal["positive", "negative"]

@app.get("/")
def root():
    return {"status": "Suffelkopie Chatbot API is running"}

@app.get("/stats", dependencies=[Depends(verify_admin_token)])
def stats():
    logs = load_logs()
    total = len(logs)
    cached = sum(1 for l in logs if l.get("cached"))
    blocked = sum(1 for l in logs if l.get("blocked"))
    positive = sum(1 for l in logs if l.get("rating") == "positive")
    negative = sum(1 for l in logs if l.get("rating") == "negative")
    return {
        "total_messages": total,
        "cached_responses": cached,
        "blocked_requests": blocked,
        "positive_ratings": positive,
        "negative_ratings": negative,
        "cache_stats": semantic_cache.stats(),
        "active_sessions": len(conversations)
    }

@app.post("/chat", response_model=MessageResponse)
def chat(request: MessageRequest):
    question = request.message.strip()
    session_id = request.session_id
    message_id = str(uuid.uuid4())

    if not question:
        return MessageResponse(
            response="Veuillez entrer un message.",
            message_id=message_id,
            blocked=True
        )

    input_check = check_input(question)
    if not input_check.allowed:
        save_log({
            "message_id": message_id,
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "question": question,
            "response": "BLOCKED",
            "blocked": True,
            "block_reason": input_check.reason,
            "cached": False,
            "rating": None
        })
        return MessageResponse(
            response="Je suis désolé, je ne peux pas répondre à cette question. Je suis ici pour vous aider concernant nos produits et services. 😊",
            message_id=message_id,
            blocked=True,
            block_reason=input_check.reason
        )

    if session_id not in conversations:
        conversations[session_id] = []

    cached_response, score = semantic_cache.get(question)
    if cached_response:
        # Garder la réponse du cache dans l'historique pour les questions de suivi
        conversations[session_id].append({"role": "user", "content": question})
        conversations[session_id].append({"role": "assistant", "content": cached_response})
        conversations[session_id] = conversations[session_id][-10:]
        save_log({
            "message_id": message_id,
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "question": question,
            "response": cached_response,
            "blocked": False,
            "cached": True,
            "cache_score": round(score, 3),
            "rating": None
        })
        return MessageResponse(
            response=cached_response,
            message_id=message_id,
            cached=True
        )

    conversations[session_id].append({"role": "user", "content": question})
    if len(conversations[session_id]) > 10:
        conversations[session_id] = conversations[session_id][-10:]

    try:
        response = agent.invoke({"messages": conversations[session_id]})
        raw_answer = response["messages"][-1].content
        output_check = check_output(raw_answer)
        final_answer = output_check.final_response

        conversations[session_id].append({"role": "assistant", "content": final_answer})
        # Ne jamais mettre en cache une réponse d'erreur / filtrée
        if output_check.allowed:
            semantic_cache.set(question, final_answer)

        save_log({
            "message_id": message_id,
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "question": question,
            "response": final_answer,
            "blocked": False,
            "cached": False,
            "rating": None
        })

        return MessageResponse(
            response=final_answer,
            message_id=message_id,
            cached=False
        )

    except Exception as e:
        return MessageResponse(
            response="Une erreur est survenue. Veuillez réessayer.",
            message_id=message_id,
            blocked=True,
            block_reason=str(e)
        )

@app.post("/feedback")
def feedback(request: FeedbackRequest):
    with _log_lock:
        logs = _read_logs()
        # Un client ne peut noter que les messages de sa propre session
        log = next(
            (l for l in logs
             if l.get("message_id") == request.message_id
             and l.get("session_id") == request.session_id),
            None,
        )
        if log is None:
            raise HTTPException(status_code=404, detail="Message introuvable")
        log["rating"] = request.rating
        _write_logs(logs)
    return {"status": "Feedback enregistré"}

@app.get("/logs", dependencies=[Depends(verify_admin_token)])
def get_logs():
    return load_logs()

@app.delete("/session/{session_id}")
def clear_session(session_id: str):
    if session_id in conversations:
        del conversations[session_id]
    return {"status": "Session cleared"}