"""
NetNabız Yerel Ollama İstemcisi (llm/ollama_client.py).

Yalnızca yerel Ollama API'si (http://127.0.0.1:11434) ile konuşur.
Dış ağlara asla istek atmaz.
Stream=False, temperature=0, sabit seed kullanır.
<think>...</think> bloklarını otomatik temizler.
Süre ve token/saniye metriklerini ölçer.
"""

import re
import time
from typing import Any
from urllib.parse import urlsplit
import httpx

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3:4b"
TIMEOUT_SECONDS = 300.0
FIXED_SEED = 42

_THINK_REGEX = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


class OllamaClientError(Exception):
    """Ollama bağlantı ve çalıştırma hataları."""
    pass


class OllamaClient:
    """Yerel Ollama REST API istemcisi."""

    def __init__(
        self,
        base_url: str = OLLAMA_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = TIMEOUT_SECONDS,
        seed: int = FIXED_SEED,
    ):
        parsed_url = urlsplit(base_url)
        if (
            parsed_url.scheme != "http"
            or parsed_url.hostname != "127.0.0.1"
            or parsed_url.port != 11434
            or parsed_url.path not in {"", "/"}
            or parsed_url.username is not None
            or parsed_url.password is not None
        ):
            raise OllamaClientError("Ollama yalnızca http://127.0.0.1:11434 adresinde kullanılabilir.")
        self.base_url = OLLAMA_BASE_URL
        self.model = model
        self.timeout = timeout
        self.seed = seed

    @staticmethod
    def clean_thinking(text: str) -> str:
        """Model çıktısındaki <think>...</think> bloklarını temizler."""
        if not text:
            return ""
        cleaned = _THINK_REGEX.sub("", text).strip()
        # Qwen3:4b bazı Ollama sürümlerinde açılış etiketini gizleyip kapanışı bırakır.
        if "</think>" in cleaned.lower():
            end = cleaned.lower().rfind("</think>")
            cleaned = cleaned[end + len("</think>"):].strip()
        # Kapanmamış <think> varsa onu da temizle
        if "<think>" in cleaned.lower():
            idx = cleaned.lower().find("<think>")
            cleaned = cleaned[:idx].strip()
        return cleaned

    def check_health_and_model(self) -> None:
        """Ollama servisinin açık olduğunu ve modelin kurulu olduğunu doğrular."""
        url = f"{self.base_url}/api/tags"
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.get(url)
                if res.status_code != 200:
                    raise OllamaClientError(
                        f"Ollama yanıt vermedi (HTTP {res.status_code}). Ollama açık mı? 'ollama list' ile kontrol et."
                    )
                data = res.json()
        except httpx.ConnectError as exc:
            raise OllamaClientError(
                "Ollama servisine bağlanılamadı. Ollama açık mı? 'ollama list' ile kontrol et."
            ) from exc
        except Exception as exc:
            raise OllamaClientError(
                f"Ollama kontrolünde hata oluştu: {exc}. Ollama açık mı? 'ollama list' ile kontrol et."
            ) from exc

        model_names = {m.get("name", "") for m in data.get("models", [])}
        if self.model not in model_names:
            raise OllamaClientError(
                f"'{self.model}' modeli Ollama'da kurulu değil. 'ollama list' ile tam model etiketini kontrol et."
            )

    def generate(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """
        Yerel modele sistem ve kullanıcı prompt'unu gönderir.
        Dönüş:
            {
                "response": temiz_metin,
                "raw_response": ham_metin,
                "duration_seconds": float,
                "tokens_per_second": float | None,
                "eval_count": int | None,
                "model": str,
            }
        """
        self.check_health_and_model()

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {
                "temperature": 0.0,
                "seed": self.seed,
                # Qwen3:4b bazen düşünce bloğunu cevapla aynı metinde döndürür.
                # Kapanış ve kısa rapor için sınırlı ama yeterli alan bırakılır.
                "num_predict": 3072,
            },
            "think": False,
        }
        url = f"{self.base_url}/api/chat"
        t0 = time.perf_counter()

        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.post(url, json=payload)
                if res.status_code != 200:
                    raise OllamaClientError(
                        f"Ollama modeli çalıştırma hatası verdi (HTTP {res.status_code}): {res.text}"
                    )
                data = res.json()
        except httpx.ConnectError as exc:
            raise OllamaClientError(
                "Ollama servisiyle iletişim koptu. Ollama açık mı? 'ollama list' ile kontrol et."
            ) from exc
        except Exception as exc:
            raise OllamaClientError(f"Model yanıtı alınırken hata: {exc}") from exc

        duration = time.perf_counter() - t0

        if data.get("done_reason") == "length":
            raise OllamaClientError(
                "Model yanıt sınırına ulaştı ve rapor tamamlanmadı. Daha kısa içerik veya farklı bir model deneyin."
            )

        message = data.get("message", {})
        raw_content = message.get("content", "")
        cleaned_content = self.clean_thinking(raw_content)

        eval_count = data.get("eval_count")
        eval_duration_ns = data.get("eval_duration")
        tps = None
        if eval_count and eval_duration_ns:
            tps = round(eval_count / (eval_duration_ns / 1e9), 2)
        elif eval_count and duration > 0:
            tps = round(eval_count / duration, 2)

        return {
            "response": cleaned_content,
            "raw_response": raw_content,
            "duration_seconds": round(duration, 2),
            "tokens_per_second": tps,
            "eval_count": eval_count,
            "model": self.model,
        }
