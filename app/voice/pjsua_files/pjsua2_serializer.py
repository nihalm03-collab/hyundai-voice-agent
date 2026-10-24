"""
PJSUA2Serializer

Twilio's TwilioFrameSerializer exists because Twilio sends audio as
base64-encoded mulaw wrapped in a JSON envelope, over a text WebSocket
message. PJSUA2 hands us plain PCM16 8kHz bytes directly (no mulaw, no
JSON, no envelope) - so this serializer is just a passthrough. It exists
only to satisfy FastAPIWebsocketTransport's interface, which requires
*some* FrameSerializer to be configured.
"""

from pipecat.frames.frames import Frame, InputAudioRawFrame, OutputAudioRawFrame
from pipecat.serializers.base_serializer import FrameSerializer


class PJSUA2Serializer(FrameSerializer):
    def __init__(self, params: FrameSerializer.InputParams | None = None):
        super().__init__(params)

    async def serialize(self, frame: Frame):
        if self.should_ignore_frame(frame):
            return None
        if isinstance(frame, OutputAudioRawFrame):
            return frame.audio
        return None

    async def deserialize(self, data):
        if isinstance(data, (bytes, bytearray)):
            return InputAudioRawFrame(audio=bytes(data), sample_rate=8000, num_channels=1)
        return None
