"""Fixture: a Pipecat + Plivo + Gemini Live outbound bot with deliberate configuration bugs."""
import os

from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import EndTaskFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.frame_processor import FrameDirection
from pipecat.serializers.plivo import PlivoFrameSerializer
from pipecat.services.gemini_multimodal_live.gemini import GeminiMultimodalLiveLLMService
from pipecat.transports.network.fastapi_websocket import FastAPIWebsocketParams, FastAPIWebsocketTransport

PROMPT = open(os.path.join(os.path.dirname(__file__), "prompts", "feedback.md")).read()


async def end_call(params):
    await params.llm.push_frame(EndTaskFrame(), FrameDirection.UPSTREAM)
    await params.result_callback({"status": "ended"})


async def run_bot(websocket, stream_id, call_id):
    serializer = PlivoFrameSerializer(
        stream_id=stream_id,
        call_id=call_id,
        auth_id=os.getenv("PLIVO_AUTH_ID"),
        auth_token=os.getenv("PLIVO_AUTH_TOKEN"),
        params=PlivoFrameSerializer.InputParams(auto_hang_up=False),
    )
    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(params=VADParams(confidence=0.9, start_secs=0.5, stop_secs=0.2, min_volume=0.8)),
            serializer=serializer,
        ),
    )
    end_call_fn = FunctionSchema(
        name="end_call",
        description="End the call after the farewell.",
        properties={"end_call_reason": {"type": "string", "enum": ["completed_feedback", "wrong_number", "callback_requested"]}},
        required=["end_call_reason"],
    )
    llm = GeminiMultimodalLiveLLMService(
        api_key=os.getenv("GOOGLE_API_KEY"),
        model="models/gemini-2.5-flash-native-audio-preview",
        system_instruction=PROMPT,
        tools=ToolsSchema(standard_tools=[end_call_fn]),
    )
    llm.register_function("end_call", end_call)
    pipeline = Pipeline([transport.input(), llm, transport.output()])
    task = PipelineTask(pipeline, params=PipelineParams(audio_in_sample_rate=8000, audio_out_sample_rate=8000, allow_interruptions=True))
    return task
