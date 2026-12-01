from pathlib import Path
from types import SimpleNamespace as Obj
import sys

import pytest
from sqlalchemy.orm import Session

from app.core.resources import ResourceManager
from app.models import Recording
from app.schemas.transcription import TranscriptionOptions
from app.services.ai.providers.local import FasterWhisper
from app.services.transcription import whisper
from app.services.transcription.chunks import Chunk, parse_response
from app.services.transcription.media import recover_files, owner_marker
from test_cloud_transcription import audio


def test_real_sdk_annotations(tmp_path):
    interactions = pytest.importorskip("google.genai.interactions")
    reply = interactions.Interaction.model_validate({"status":"completed","steps":[{"type":"model_output",
        "content":[{"type":"text","text":"hello","annotations":[{"type":"word_info","text":"hello",
            "speaker":"spk_1","start_offset":"0.125s","end_offset":"0.625s"}]}]}]})
    words,lang,text=parse_response(reply,Chunk(audio(tmp_path/"a.wav"),5000,1000,3))
    assert (words[0].start_ms,words[0].speaker,lang,text)==(5125,"Chunk 3 · spk_1",None,"hello")


def test_cuda_retry_releases_partial_results_and_offsets_local_windows(settings, tmp_path, monkeypatch):
    devices=[]
    class Model:
        def __init__(self, path, device, compute_type, **kwargs):
            devices.append((device,compute_type))
            self.device=device
        def transcribe(self,path,**kwargs):
            assert kwargs["vad_filter"] and kwargs["word_timestamps"]
            def segments():
                word=Obj(start=.1,end=.2,word="word")
                yield Obj(start=.1,end=.2,text="word",words=[word])
                if self.device=="cuda": raise RuntimeError("Could not load cublas64_12.dll")
            return segments(),Obj(language="hi")
    monkeypatch.setitem(sys.modules,"ctranslate2",Obj(get_cuda_device_count=lambda:1,
        get_supported_compute_types=lambda d:{"int8_float16"}))
    monkeypatch.setitem(sys.modules,"faster_whisper",Obj(WhisperModel=Model))
    monkeypatch.setattr(whisper,"WINDOW_SECONDS",2)
    adapter=FasterWhisper(settings,ResourceManager(tmp_path))
    monkeypatch.setattr(adapter,"model_directory",lambda model:tmp_path)
    result=adapter.recognize(audio(tmp_path/"a.wav",3),1,3000,TranscriptionOptions(),lambda n:None)
    assert devices==[("cuda","int8_float16"),("cpu","int8")]
    assert result.device=="cpu" and result.language=="hi" and "cublas64_12.dll" in result.fallback_reason
    assert [s.start_ms for s in result.segments]==[100,2100]


def test_file_recovery_only_touches_owned_directories(settings,engine):
    root=settings.data_dir/"recordings"
    root.mkdir()
    key="a"*32
    with Session(engine) as db, db.begin():
        db.add(Recording(title="retained",media_path=key))
    restored=root/(".delete-"+key)
    orphan=root/("b"*32)
    other=root/(".upload-other")
    for directory in (restored,orphan,other):
        directory.mkdir()
        (directory/".meetintel-owner").write_text(owner_marker(engine) if directory!=other else "other workspace")
    recover_files(engine,settings.data_dir)
    assert (root/key).exists() and not orphan.exists() and other.exists()
