import json
import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from uuid import uuid4

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"local-ai"))
import worker

class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.queue=Mock()
        self.queue.heartbeat.return_value=True
        self.queue.finish.return_value=True
        self.storage=Mock()
        self.row=(uuid4(),uuid4(),uuid4(),{"story":"synthetic test plan"})
        self.args=SimpleNamespace(wan="/test/wan",weights="/test/weights",voice_device="cpu",
                                  max_shots=12,resolution="720p",timeout=60,max_output_bytes=10000)
    def fixture_render(self,command,lease,timeout):
        folder=pathlib.Path(command[command.index("--out")+1])
        folder.mkdir()
        (folder/"privi-cinematic.mp4").write_bytes(b"synthetic output; ffprobe mocked")
    def run_job(self):
        with patch.object(worker,"run_render",side_effect=self.fixture_render),patch.object(worker.subprocess,"check_output",return_value=json.dumps({"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}).encode()):
            return worker.process_job(self.queue,self.storage,"private-test",self.row,self.args)
    def test_completed_only_after_upload(self):
        self.assertTrue(self.run_job())
        job,token,customer,_=self.row
        self.queue.finish.assert_called_once_with(job,token,"completed",f"{customer}/{job}/{token}.mp4")
        self.storage.upload_file.assert_called_once()
        self.storage.delete_object.assert_not_called()
    def test_failed_upload_refunds(self):
        self.storage.upload_file.side_effect=OSError("storage down")
        self.assertFalse(self.run_job())
        job,token,_,_=self.row
        self.queue.finish.assert_called_once_with(job,token,"failed",None,"renderer_or_storage_failed")
    def test_ambiguous_db_commit_retains_output(self):
        self.queue.finish.side_effect=OSError("acknowledgement lost")
        self.assertFalse(self.run_job())
        self.queue.finish.assert_called_once()
        self.storage.delete_object.assert_not_called()
    def test_rejected_lease_discards_output(self):
        self.queue.finish.return_value=False
        self.assertFalse(self.run_job())
        self.storage.delete_object.assert_called_once()
        self.queue.finish.assert_called_once()

if __name__=="__main__":unittest.main(verbosity=2)
