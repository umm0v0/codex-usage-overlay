import io
import unittest
from types import SimpleNamespace
import overlay as o


class ReaderRecovery(unittest.TestCase):
    def test_malformed_frame_does_not_kill_reader(self):
        worker=SimpleNamespace(stdout=io.StringIO('bad line\n[]\n[41,[["@title","ok"]]]\n'))
        o.proc=worker
        o.reader(worker)
        self.assertEqual(o.frame,[41,[["@title","ok"]]])

    def test_stale_worker_cannot_overwrite_current_frame(self):
        o.frame=[42,[]]
        o.proc=object()
        o.reader(SimpleNamespace(stdout=io.StringIO('[41,[]]\n')))
        self.assertEqual(o.frame,[42,[]])

    def test_old_frames_trigger_recovery_even_if_process_alive(self):
        self.assertTrue(o.reader_stalled(105,100,101))
        self.assertFalse(o.reader_stalled(105,100,104))
        self.assertFalse(o.reader_stalled(105,104,0))

    def test_title_only_does_not_count_as_healthy(self):
        self.assertFalse(o.has_composer([['@title','demo']]))
        self.assertFalse(o.has_composer([['@input',1,2,3,4]]))
        self.assertTrue(o.has_composer([['@input',1,2,3,4],['添加文件等内容',1,2,3,4]]))

    def test_recover_from_continuous_invalid_snapshots(self):
        self.assertTrue(o.reader_stalled(110,100,109.9,104))
        self.assertFalse(o.reader_stalled(110,100,109.9,109))
