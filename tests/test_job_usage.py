"""Job cost: factory/bin/job ties subagent transcripts to a job by the prompt's `Job folder:` line.

The operator writes that line itself, so the match must not depend on slash
style, drive-letter case or quoting. Each test builds a throwaway Claude Code
config directory (CLAUDE_CONFIG_DIR) holding one subagent transcript.
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

REAL_REPO = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("job_bin_usage", str(REAL_REPO / "factory" / "bin" / "job"))
spec = importlib.util.spec_from_loader("job_bin_usage", loader)
job = importlib.util.module_from_spec(spec)
loader.exec_module(job)

JOB_ID = "1001-fast-path"
MODEL = "claude-sonnet-5-5"


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="job-usage-"))
        self.repo = self.tmp / "My Repo"
        self.jobs = self.repo / "factory" / "jobs"
        (self.jobs / JOB_ID).mkdir(parents=True)
        self.config = self.tmp / "claude"
        self._saved = {k: getattr(job, k) for k in ("REPO", "JOBS")}
        job.REPO, job.JOBS = self.repo, self.jobs
        self._env = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.config)
        self.slug = re.sub(r"[^A-Za-z0-9]", "-", str(self.repo))

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(job, k, v)
        if self._env is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def transcript(self, prompt, project=None, writes=None):
        d = self.config / "projects" / (project or self.slug) / "session-1" / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        content = [{"type": "text", "text": "Working."}]
        if writes:
            content.append({"type": "tool_use", "name": "Write", "input": {"file_path": writes}})
        lines = [
            {"type": "user", "message": {"role": "user", "content": prompt}},
            {"type": "assistant", "message": {"id": "msg_1", "model": MODEL, "content": content,
                                              "usage": {"input_tokens": 1000, "output_tokens": 500}}},
        ]
        (d / "agent-a1.jsonl").write_text("\n".join(json.dumps(l) for l in lines) + "\n", encoding="utf-8")

    def cost(self):
        return job.cost_usd({"id": JOB_ID})

    def folder(self, sep="/"):
        return str(self.jobs / JOB_ID).replace("\\", "/").replace("/", sep)

    def test_forward_slashes_are_counted(self):
        self.transcript(f"Job folder: {self.folder('/')}/\nDo the triage.")
        self.assertGreater(self.cost(), 0)

    def test_backslashes_are_counted(self):
        self.transcript(f"Job folder: {self.folder(chr(92))}/\nDo the triage.")
        self.assertGreater(self.cost(), 0)

    def test_drive_case_backticks_and_trailing_text(self):
        self.transcript(f"Job folder: `{self.folder('/').swapcase()}/`. Step: build\nGo.")
        self.assertGreater(self.cost(), 0)

    def test_relative_folder_is_counted(self):
        self.transcript(f"Job folder: factory/jobs/{JOB_ID}/\nGo.")
        self.assertGreater(self.cost(), 0)

    def test_other_jobs_and_missing_line_are_not_counted(self):
        self.transcript(f"Job folder: {self.folder()}-other/\nGo.")
        self.assertEqual(self.cost(), 0)
        self.transcript("Please triage factory/jobs/1001-fast-path.")
        self.assertEqual(self.cost(), 0)

    def test_project_folder_with_different_case_is_found(self):
        self.transcript(f"Job folder: {self.folder()}/\nGo.", project=self.slug.swapcase())
        self.assertGreater(self.cost(), 0)

    def test_step_is_found_whatever_the_slashes(self):
        self.transcript(f"Job folder: {self.folder('/')}/\nGo.", writes=self.folder("\\") + "\\triage.md")
        rows = job.usage_by_step({"id": JOB_ID})
        self.assertEqual([r["step"] for r in rows], ["triage"])


if __name__ == "__main__":
    unittest.main()
