"""LLM fallback — uses DeepSeek API (OpenAI-compatible) for context-aware sentence rewriting."""

import os

import httpx
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """You are a writing coach who helps non-native English speakers sound more natural.

Your job: rewrite the given sentence using everyday American English.

Rules:
- Use common phrasal verbs (look into, figure out, come up with) over formal Latinate verbs
- Use contractions (it's, don't, can't, won't) — this is casual writing
- Keep the exact same meaning — do NOT add or remove information
- Do NOT add filler words, hedges, or unnecessary transitions
- Do NOT use AI-sounding words: delve, leverage, foster, utilize, facilitate, enhance, robust, seamless, multifaceted, tapestry, landscape, realm, paradigm
- Aim for how a college-educated American would naturally say it
- Return ONLY the rewritten sentence, nothing else — no quotes, no explanation"""


async def llm_rewrite(sentence: str) -> str:
    """
    Rewrite a single sentence using DeepSeek API for more natural phrasing.

    Args:
        sentence: The sentence to rewrite.

    Returns:
        The rewritten sentence, or the original if API fails.
    """
    api_key = os.getenv("DEEPSEEK_API_KEY")
    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    if not api_key:
        return sentence

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "deepseek-chat",
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": f"Rewrite this sentence:\n\n{sentence}"},
                    ],
                    "max_tokens": 1024,
                    "temperature": 0.7,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            result = data["choices"][0]["message"]["content"].strip()
            # Remove surrounding quotes if present
            if (result.startswith('"') and result.endswith('"')) or \
               (result.startswith("'") and result.endswith("'")):
                result = result[1:-1]
            return result
    except Exception:
        return sentence
