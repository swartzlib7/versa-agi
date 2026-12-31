"""Test package.

The model catalog a test reads is the repository's, not this machine's
installed one: `model_catalog` prefers /etc/versa-agi/models.ini, and an
install whose catalog differs from the source made three tests fail on that
machine only. An explicit VERSA_MODELS_INI still wins.
"""

import os
import tempfile

_REPO_MODELS_INI = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                 "..", "..", "..", "models.ini"))
if os.path.isfile(_REPO_MODELS_INI):
    os.environ.setdefault("VERSA_MODELS_INI", _REPO_MODELS_INI)

# VersaVoice AI's answer on its live calling is kept in COA's data folder
# (live_call_config.voice_offer_path). A test never reads or writes this
# machine's: unless it names a file of its own, the file is one in a folder
# that does not exist, so there is no answer and nothing is kept.
os.environ.setdefault("AGICTL_VV_VOICE_OFFER", os.path.join(
    tempfile.gettempdir(), "versa-agi-tests-no-such-folder", ".vv_live_call_voice"))
