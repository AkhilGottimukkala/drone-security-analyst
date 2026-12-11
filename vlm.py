"""OpenRouter API wrapper with automatic 429 retry + fallback Qwen VLM models."""
import base64, io, os, time
from openai import OpenAI, RateLimitError

FALLBACK_MODELS = [
    "qwen/qwen3-vl-30b-a3b-instruct",
    "qwen/qwen3-vl-8b-instruct",
    "qwen/qwen2.5-vl-72b-instruct:free",
    "qwen/qwen2.5-vl-32b-instruct:free",
]

class QwenVLM:
    def __init__(self, model_id="qwen/qwen3-vl-30b-a3b-instruct", load4bit=False, max_side=512):
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY not found in environment. Load it from Kaggle Secrets first.")
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            default_headers={
                "HTTP-Referer": "https://flytbase-drone-agent.streamlit.app",
                "X-Title": "Drone Security Analyst Agent",
            },
        )
        self.model_id = "qwen/qwen3-vl-30b-a3b-instruct" if model_id == "Qwen/Qwen3-VL-4B-Instruct" else model_id
        self.max_side = max_side

    def _prep(self, item):
        if item["type"] == "image":
            im = item["image"]
            s = self.max_side / max(im.size)
            if s < 1:
                im = im.resize((int(im.width * s), int(im.height * s)))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=80)
            b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
            return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
        return {"type": "text", "text": item["text"]}

    def chat(self, system, content, max_new_tokens=900):
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": [self._prep(c) for c in content]},
        ]
        candidates = [self.model_id] + [m for m in FALLBACK_MODELS if m != self.model_id]
        last_err = None
        for attempt in range(4):
            for m in candidates:
                try:
                    resp = self.client.chat.completions.create(
                        model=m,
                        messages=messages,
                        max_tokens=max_new_tokens,
                        temperature=0.0,
                    )
                    time.sleep(1.5)  # gentle pacing between windows to prevent 429s
                    return (resp.choices[0].message.content or "").strip()
                except RateLimitError as e:
                    last_err = e
                    continue
                except Exception as e:
                    last_err = e
                    continue
            wait = 5 * (attempt + 1)
            print(f"[RateLimit] All models busy, retrying in {wait}s...")
            time.sleep(wait)
        raise last_err
