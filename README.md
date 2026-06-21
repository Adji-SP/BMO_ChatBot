# BMO Agent Configuration

## How to Change the AI Model

BMO uses [Ollama](https://ollama.com/) to run AI models locally. By default, it uses `gemma3:1b` for a fast, responsive experience.

 To change the model:

1.  **Open `config.json`** in this folder.
2.  **Edit the `text_model` field** to the name of the model you want to use.
    ```json
    {
        "text_model": "llama3", 
        "vision_model": "moondream",
        "system_prompt_extras": ""
    }
    ```
3.  **Restart the BMO application**.

### Important: Pull the Model First
Before using a new model, you must ensure it is installed on your system. Open a terminal and run:

```powershell
ollama pull <model_name>
```

**Examples:**
- `ollama pull llama3`
- `ollama pull mistral`
- `ollama pull gemma:2b`

## Idle Animation
BMO now features a gentle breathing animation when idle. This is automatic and requires no configuration.
