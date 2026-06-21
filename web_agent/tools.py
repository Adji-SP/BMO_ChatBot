
import json
import os
import datetime
import logging
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from duckduckgo_search import DDGS

logger = logging.getLogger(__name__)

class Tool(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        pass

    @property
    @abstractmethod
    def usage(self) -> str:
        pass

    @abstractmethod
    def execute(self, value: str) -> str:
        pass

    def to_dict(self) -> Dict[str, str]:
        return {
            "name": self.name,
            "description": self.description,
            "usage": self.usage
        }

class TimeTool(Tool):
    @property
    def name(self) -> str:
        return "get_time"

    @property
    def description(self) -> str:
        return "Get the current system time."

    @property
    def usage(self) -> str:
        return '{"action": "get_time", "value": "now"}'

    def execute(self, value: str) -> str:
        return f"Current time is {datetime.datetime.now().strftime('%I:%M %p')}"

class SearchTool(Tool):
    @property
    def name(self) -> str:
        return "search_web"

    @property
    def description(self) -> str:
        return "Search the internet for real-time information."

    @property
    def usage(self) -> str:
        return '{"action": "search_web", "value": "<query>"}'

    def execute(self, value: str) -> str:
        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(value, max_results=2))
                if results:
                    summary = "\n".join([f"- {r.get('title')}: {r.get('body')}" for r in results])
                    return f"Search Results:\n{summary}"
                return "No results found."
        except Exception as e:
            return f"Search failed: {e}"

class WriteFileTool(Tool):
    @property
    def name(self) -> str:
        return "write_file"

    @property
    def description(self) -> str:
        return "Write text to a file. CAUTION: Overwrites existing files."

    @property
    def usage(self) -> str:
        return '{"action": "write_file", "value": {"filename": "<name>", "content": "<text>"}}'

    def execute(self, value: str) -> str:
        try:
            if isinstance(value, str):
                data = json.loads(value)
            else:
                data = value
            
            filename = data.get("filename")
            content = data.get("content")
            
            if not filename or not content:
                return "Error: Missing filename or content."
            
            
            with open(filename, "w", encoding="utf-8") as f:
                f.write(content)
            
            abs_path = os.path.abspath(filename)
            return f"File saved successfully to: {abs_path}"
        except json.JSONDecodeError:
            return "Error: 'value' must be valid JSON with 'filename' and 'content'."
        except Exception as e:
            return f"File write error: {e}"

class ReadFileTool(Tool):
    @property
    def name(self) -> str:
        return "read_file"

    @property
    def description(self) -> str:
        return "Read the contents of a file."

    @property
    def usage(self) -> str:
        return '{"action": "read_file", "value": "<filename>"}'

    def execute(self, value: str) -> str:
        try:
            filename = value.strip()
            if not os.path.exists(filename):
                return f"Error: File '{filename}' not found."
            
            with open(filename, "r", encoding="utf-8") as f:
                content = f.read()
            
            return f"File Content of '{filename}':\n{content}"
        except Exception as e:
            return f"File read error: {e}"

class MemoryTool(Tool):
    """
    Explicitly saves facts to memory.json under a 'facts' key.
    """
    def __init__(self, memory_path: str):
        self.memory_path = memory_path

    @property
    def name(self) -> str:
        return "save_memory"

    @property
    def description(self) -> str:
        return "Save a permanent fact about the user or world."

    @property
    def usage(self) -> str:
        return '{"action": "save_memory", "value": "<fact>"}'

    def execute(self, value: str) -> str:
        try:
            if os.path.exists(self.memory_path):
                with open(self.memory_path, "r") as f:
                    memory = json.load(f)
            else:
                memory = {}

            if "facts" not in memory:
                memory["facts"] = []

            timestamp = datetime.datetime.now().isoformat()
            memory["facts"].append({"fact": value, "timestamp": timestamp})

            with open(self.memory_path, "w") as f:
                json.dump(memory, f, indent=2)

            return f"Memory saved: {value}"
        except Exception as e:
            return f"Memory save error: {e}"

class ToolRegistry:
    def __init__(self):
        self.tools: Dict[str, Tool] = {}

    def register(self, tool: Tool):
        self.tools[tool.name] = tool

    def get_tool(self, name: str) -> Optional[Tool]:
        return self.tools.get(name)

    def get_system_prompt_addendum(self) -> str:
        descriptions = []
        for tool in self.tools.values():
            descriptions.append(f"- {tool.name}: {tool.description}\n  Usage: {tool.usage}")
        
        return "\nTOOLS:\n" + "\n".join(descriptions)
