from dataclasses import dataclass, field
from datetime import datetime
import time
import pytz

IST = pytz.timezone("Asia/Kolkata")

@dataclass
class CallBuffer:
    call_sid: str
    extension_number: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(IST))
    transcript: list[dict] = field(default_factory=list)
    call_start_ms: float = field(default_factory=time.monotonic)
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    tts_characters: int = 0
    stt_audio_seconds: float = 0.0
    end_reason: str = "completed"

    def add_turn(self, speaker: str, text: str):
        ms = int((time.monotonic() - self.call_start_ms) * 1000)
        self.transcript.append({
            "speaker": speaker,
            "text": text.strip(),
            "timestamp_ms": ms,
        })

    def record_llm_usage(self, input_tokens: int, output_tokens: int):
        self.llm_input_tokens += input_tokens
        self.llm_output_tokens += output_tokens

    def record_tts_usage(self, characters: int):
        self.tts_characters += characters

    def record_stt_usage(self, audio_seconds: float):
        self.stt_audio_seconds += audio_seconds

    def build_transcript_text(self) -> str:
        lines = []
        for turn in self.transcript:
            speaker = "Customer" if turn["speaker"] == "customer" else "Agent"
            lines.append(f"{speaker}: {turn['text']}")
        return "\n".join(lines)
