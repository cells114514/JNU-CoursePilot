import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import jnu_service
import registration
from registration import Target, load_targets, save_targets
from courses import ServiceError


class TargetOrderTests(unittest.TestCase):
    def test_save_order_and_reject_stale_edit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(registration, "ROOT", Path(tmp)), patch.object(jnu_service, "ROOT", Path(tmp)):
            targets = {"1": Target("1", "a"), "2": Target("2", "b", "FAWKC")}
            save_targets(targets)
            save_targets(dict(reversed(targets.items())), expected=targets)
            self.assertEqual(list(load_targets().values()), list(reversed(targets.values())))
            with self.assertRaises(ServiceError):
                save_targets(targets, expected=targets)
