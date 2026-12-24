"""Use the previously verified bounded admission path, replacing only the worker command."""
from pathlib import Path
import sys
PACKAGE=Path(__file__).resolve().parent
sys.path.insert(0,str(PACKAGE))
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
class PurelineModalFilter(PurelineVerifiedFilter):
    name="purelineverifiedfilter"
    def worker_command(self):
        return ["/srv/pureline-poc/modal-client/.venv/bin/python",str(PACKAGE/"downstream/modal_pipe_worker.py"),str(self.runtime.settings.source_path or "")]
addons=[PurelineModalFilter()]
