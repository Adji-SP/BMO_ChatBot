
import os
import sys
import json
import re
import logging
import random
import uuid
import datetime
import asyncio
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import ollama 

from web_agent.tools import ToolRegistry, SearchTool, TimeTool, WriteFileTool, ReadFileTool, MemoryTool

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI()

# Mount static files (faces)
# Using absolute path for safety
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
MEMORY_PATH = os.path.join(BASE_DIR, "memory.json")

if not os.path.exists(STATIC_DIR):
    os.makedirs(STATIC_DIR)
if not os.path.exists(TEMPLATES_DIR):
    os.makedirs(TEMPLATES_DIR)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Templates
templates = Jinja2Templates(directory=TEMPLATES_DIR)

# --- Configuration ---
PARENT_DIR = os.path.dirname(BASE_DIR)
CONFIG_PATH = os.path.join(PARENT_DIR, "config.json")

DEFAULT_CONFIG = {
    "text_model": "gemma3:1b",
    "vision_model": "moondream",
    "system_prompt_extras": ""
}

def load_config():
    config = DEFAULT_CONFIG.copy()
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                user_config = json.load(f)
                config.update(user_config)
        except Exception as e:
            logger.error(f"Config Error: {e}")
    return config

CURRENT_CONFIG = load_config()
TEXT_MODEL = CURRENT_CONFIG.get("text_model", "gemma3:1b")

# --- Tool Registry Setup ---
tool_registry = ToolRegistry()
tool_registry.register(SearchTool())
tool_registry.register(TimeTool())
tool_registry.register(WriteFileTool())
tool_registry.register(ReadFileTool())
tool_registry.register(MemoryTool(MEMORY_PATH))

# --- State Management ---
class BotState:
    IDLE = "idle"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"

# Global Variables
current_state = BotState.IDLE

# --- System Prompt ---
# --- System Prompt ---
BASE_SYSTEM_PROMPT = """You are BMO, a cute robot helper.
Personality: Friendly, curious, helpful. Short sentences.
Instructions:
1. Use tools ONLY when necessary. If a task is done, just say so.
2. To use a tool, output ONLY JSON: {"action": "tool_name", "value": "args"}
3. Otherwise, reply normally (no JSON).
4. Stop generating after your answer.
"""

def get_system_prompt():
    extras = CURRENT_CONFIG.get("system_prompt_extras", "")
    tool_docs = tool_registry.get_system_prompt_addendum()
    return f"{BASE_SYSTEM_PROMPT}\n{extras}\n{tool_docs}"

# --- Memory Management ---
def load_memory():
    if os.path.exists(MEMORY_PATH):
        try:
             with open(MEMORY_PATH, "r") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Failed to load memory: {e}")
    
    # Default State
    default_session_id = str(uuid.uuid4())
    return {
        "sessions": {
            default_session_id: {
                "id": default_session_id,
                "title": "New Chat",
                "messages": [],
                "timestamp": datetime.datetime.now().isoformat()
            }
        },
        "current_session_id": default_session_id,
        "facts": []
    }

def save_memory_disk():
    try:
        with open(MEMORY_PATH, "w") as f:
            json.dump(memory, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to save memory: {e}")

memory = load_memory()

def get_current_messages():
    session_id = memory.get("current_session_id")
    if session_id and session_id in memory["sessions"]:
        # Prepend System Prompt dynamically
        history = memory["sessions"][session_id]["messages"]
        system_msg = {"role": "system", "content": get_system_prompt()}
        
        # Inject known facts into system prompt or as a context message?
        # Let's inject facts into system prompt for now
        facts = memory.get("facts", [])
        if facts:
            fact_str = "\nKNOWN FACTS:\n" + "\n".join([f"- {f['fact']}" for f in facts])
            system_msg["content"] += fact_str
            
        return [system_msg] + history
    # Fallback/Recovery
    return []

def add_message(role, content):
    session_id = memory.get("current_session_id")
    if session_id and session_id in memory["sessions"]:
        memory["sessions"][session_id]["messages"].append({"role": role, "content": content})
        save_memory_disk()

class ChatRequest(BaseModel):
    message: str

class CreateSessionRequest(BaseModel):
    title: str = "New Chat"

# --- Endpoints for Sessions ---

@app.get("/sessions")
async def get_sessions():
    # Return list of sessions sorted by timestamp (newest first)
    sessions_list = []
    for s_id, data in memory["sessions"].items():
        sessions_list.append({
            "id": s_id,
            "title": data.get("title", "Untitled"),
            "timestamp": data.get("timestamp", ""),
            "active": s_id == memory["current_session_id"]
        })
    # Sort by timestamp desc
    sessions_list.sort(key=lambda x: x["timestamp"], reverse=True)
    return sessions_list

@app.post("/sessions")
async def create_session(request: CreateSessionRequest):
    new_id = str(uuid.uuid4())
    memory["sessions"][new_id] = {
        "id": new_id,
        "title": request.title,
        "messages": [],
        "timestamp": datetime.datetime.now().isoformat()
    }
    memory["current_session_id"] = new_id
    save_memory_disk()
    return {"id": new_id, "status": "created"}

@app.post("/sessions/{session_id}/activate")
async def switch_session(session_id: str):
    if session_id in memory["sessions"]:
        memory["current_session_id"] = session_id
        save_memory_disk()
        return {"status": "activated"}
    return {"status": "error", "message": "Session not found"}

@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    if session_id in memory["sessions"]:
        del memory["sessions"][session_id]
        
        # If we deleted the active session, switch to another or create new
        if memory["current_session_id"] == session_id:
            if memory["sessions"]:
                memory["current_session_id"] = list(memory["sessions"].keys())[0]
            else:
                # Create a new default session
                new_id = str(uuid.uuid4())
                memory["sessions"][new_id] = {
                    "id": new_id,
                    "title": "New Chat",
                    "messages": [],
                    "timestamp": datetime.datetime.now().isoformat()
                }
                memory["current_session_id"] = new_id
        
        save_memory_disk()
        return {"status": "deleted"}
    return {"status": "error", "message": "Session not found"}

def get_random_face(state):
    face_dir = os.path.join(STATIC_DIR, "faces", state)
    if os.path.exists(face_dir):
        files = [f for f in os.listdir(face_dir) if f.endswith(".png")]
        if files:
            return f"/static/faces/{state}/{random.choice(files)}"
    # Fallback to idle if specific state not found
    if state != BotState.IDLE:
        return get_random_face(BotState.IDLE)
    return "/static/faces/idle/idle 01.png"

@app.get("/face_assets")
async def get_face_assets():
    # Helper to scan directories for pngs and return full lists
    assets = {}
    states = ["idle", "thinking", "speaking", "listening", "error", "capturing", "warmup"]
    for state in states:
        face_dir = os.path.join(STATIC_DIR, "faces", state)
        if os.path.exists(face_dir):
            files = sorted([f for f in os.listdir(face_dir) if f.endswith(".png")])
            assets[state] = [f"/static/faces/{state}/{f}" for f in files]
        else:
            assets[state] = []
    return assets

@app.get("/history")
async def get_history():
    # Return messages without the system prompt for frontend
    # Filter out internal "Thought" logs (JSON) and "Tool Output" logs
    session_id = memory.get("current_session_id")
    if session_id and session_id in memory["sessions"]:
        raw = memory["sessions"][session_id]["messages"]
        clean = []
        for m in raw:
            content = m["content"]
            # 1. Skip Tool Outputs (Fake User messages)
            if m["role"] == "user" and content.startswith("Tool Output:"):
                continue
            
            # 2. Skip JSON tool calls (Assistant messages that look like JSON)
            # We assume if it has "action": "..." it's a tool call
            if m["role"] == "assistant" and '{"action":' in content:
                # If there is real text mixed in, we might want to keep the text?
                # But our agent loop usually separates them or repeats the text in the final step.
                # If it's PURE JSON, skip it.
                if content.strip().startswith('{') and content.strip().endswith('}'):
                    continue
                # If Mixed (rare with our new prompt), maybe clean it?
                # For now, let's just skip anything with {"action": to keep UI clean
                if '"action":' in content:
                     continue
            
            clean.append(m)
        return clean
    return []

# --- Routes ---

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/face")
async def get_face_url():
    # Returns a random face URL for the current state to simulate animation
    return {"url": get_random_face(current_state), "state": current_state}

import subprocess
from fastapi.responses import FileResponse

# --- Audio (Lazy Generation) ---
PIPER_PATH = os.path.join(BASE_DIR, "..", "piper", "piper.exe")
VOICE_MODEL = os.path.join(BASE_DIR, "..", "piper", "en_GB-semaine-medium.onnx")

# Cache for pending speech to avoid generating before request
speech_cache = {} 

@app.get("/audio/{speech_id}")
async def get_audio(speech_id: str):
    """
    Generates audio on-demand when the browser requests it.
    This prevents the chat response from blocking.
    """
    text = speech_cache.get(speech_id)
    if not text:
        # Maybe it was already generated or doesn't exist
        # Check if file exists on disk (if we persisted it, but we rely on cache for now)
        return {"error": "Speech not found or expired"}
    
    # Generate now
    if not os.path.exists(PIPER_PATH) or not os.path.exists(VOICE_MODEL):
         return {"error": "TTS engine not found"}

    clean_text = re.sub(r"[^a-zA-Z0-9\s.,!?'\-]", "", text)
    if not clean_text.strip():
        return {"error": "Empty text"}

    filename = f"speech_{speech_id}.wav"
    output_path = os.path.join(STATIC_DIR, "sounds", filename)
    
    # If not already generated
    if not os.path.exists(output_path):
        try:
            cmd = [PIPER_PATH, "--model", VOICE_MODEL, "--output_file", output_path]
            process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            process.communicate(input=clean_text.encode('utf-8'))
        except Exception as e:
            logger.error(f"TTS Error: {e}")
            return {"error": str(e)}
    
    # Return the static file URL or FileResponse
    # Since we mount /static, we can just redirect or return the static path
    # But the browser authorized this GET, so returning the URL key is weird.
    # The browser expects an audio file.
    return FileResponse(output_path)


def schedule_speech(text):
    """
    Instead of generating, returns a URL that will generate when fetched.
    """
    if not text or text == "None": 
        return None
        
    speech_id = str(uuid.uuid4())
    speech_cache[speech_id] = text
    
    # Return a URL that points to our dynamic generator
    return f"/audio/{speech_id}"


@app.post("/finish_speaking")
async def finish_speaking():
    global current_state
    current_state = BotState.IDLE
    return {"status": "ok"}

# --- Routes ---


def extract_first_json(text):
    """
    Finds the first valid JSON object in the text, handling nested braces.
    Returns (json_content, remainder_text) or (None, text).
    """
    start_index = text.find('{')
    if start_index == -1:
        return None, text
    
    brace_count = 0
    in_string = False
    escape = False
    
    for i in range(start_index, len(text)):
        char = text[i]
        
        if in_string:
            if char == '\\':
                escape = not escape
            elif char == '"' and not escape:
                in_string = False
            else:
                escape = False
        else:
            if char == '"':
                in_string = True
            elif char == '{':
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0:
                    # Found the closing brace
                    json_str = text[start_index:i+1]
                    remainder = text[:start_index] + text[i+1:]
                    return json_str, remainder.strip()
                    
    return None, text

@app.post("/chat")
async def chat(request: ChatRequest):
    global current_state
    
    session_id = memory.get("current_session_id")
    if not session_id or session_id not in memory["sessions"]:
        # Should not happen given clean init, but recover if so
        return {"response": "Error: No active session.", "state": BotState.ERROR}
    
    user_msg = request.message
    add_message("user", user_msg)
    
    current_state = BotState.THINKING
    
    final_response_text = ""
    
    try:
        # AGENT LOOP (Max 3 turns to prevent infinite loops)
        last_action_data = None
        
        for turn in range(3):
            messages = get_current_messages() # Re-fetch with latest context/tools
            
            logger.info(f"Agent Loop Turn {turn+1}. Messages: {len(messages)}")
            
            response = ollama.chat(model=TEXT_MODEL, messages=messages)
            bot_text = response['message']['content']
            
            # Clean Prefix/Suffix
            # Models sometimes roleplay the user. We must cut it off.
            match = re.search(r'(?i)(?:^|\n)\s*(?:---|___)?\s*user\s*:', bot_text)
            if match:
                bot_text = bot_text[:match.start()].strip()
            
            # Check for JSON Action using robust extractor
            json_str, remainder = extract_first_json(bot_text)
            
            if json_str:
                # CRITICAL FIX: Ignore the remainder to prevent hallucination loops
                # The model often generates explanations or "Complex Instruction" nonsense after JSON.
                # We must NOT save that to history, or it will reinforce the behavior.
                bot_text = json_str
                
                try:
                    action_data = json.loads(json_str)
                    
                    # LOOP PREVENTION
                    # If this action is identical to the last one, stop.
                    if last_action_data == action_data:
                        logger.warning(f"Duplicate Tool Call Detected: {action_data}")
                        final_response_text = "I have completed the task."
                        add_message("assistant", final_response_text)
                        break
                        
                    last_action_data = action_data
                    
                    action_name = action_data.get("action")
                    tool = tool_registry.get_tool(action_name)
                    
                    if tool:
                        logger.info(f"Tool Call: {action_name}")
                        add_message("assistant", bot_text) # Log the thought/call (keep original with JSON)
                        
                        # Execute
                        result = tool.execute(action_data.get("value"))
                        
                        # Add Result
                        add_message("user", f"Tool Output: {result}")
                        
                        # Continue Loop -> let model see result and respond
                        continue 
                    else:
                        logger.warning(f"Unknown tool: {action_name}")
                        final_response_text = bot_text 
                        break
                except Exception as e:
                    logger.error(f"JSON Parse/Tool Error: {e}")
                    final_response_text = bot_text # specific failure, just show text
                    break
            else:
                # No tool call, this is the final answer
                final_response_text = bot_text
                add_message("assistant", final_response_text)
                break
        
        # Guard against None or Empty after Loop
        # If we used tools but have no text, we need a fallback.
        if (not final_response_text or final_response_text == "None") and last_action_data:
             final_response_text = "Task completed."
             
        # Guard against None
        if not final_response_text or final_response_text == "None":
            final_response_text = "..."

        # Update Session Title
        if len(memory["sessions"][session_id]["messages"]) <= 5: 
             first_user_msg = next((m["content"] for m in memory["sessions"][session_id]["messages"] if m["role"] == "user"), "New Chat")
             memory["sessions"][session_id]["title"] = first_user_msg[:30] + ("..." if len(first_user_msg) > 30 else "")
             save_memory_disk()
        
        current_state = BotState.SPEAKING
        
        # Audio (Lazy)
        audio_url = schedule_speech(final_response_text)
        
        return {"response": final_response_text, "state": current_state, "audio_url": audio_url}

    except Exception as e:
        logger.error(f"Chat Error: {e}")
        current_state = BotState.ERROR
        return {"response": f"Error: {e}", "state": current_state}
