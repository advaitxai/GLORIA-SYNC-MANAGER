import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from gloria.platform import MEMBERS, schedule, target_for_member, member_suffix

NAMESPACE = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


class ScheduleTests(unittest.TestCase):
    def test_owner_is_a_supported_shared_drive_member(self):
        self.assertEqual(MEMBERS, ("Owner", "Member1", "Member2", "Member3", "Member4", "Member5"))
        self.assertEqual(
            member_suffix(Path("/tmp/Shared drives/Gloria_Brain/Owner/Files"), "Owner"),
            ("Files",),
        )

    def test_retarget_member_preserves_destination_subfolder(self):
        target = Path("/tmp/Shared drives/Gloria_Brain/Member1/Design/Assets")
        self.assertEqual(
            target_for_member(target, "Member1", "Member4"),
            str(Path("/tmp/Shared drives/Gloria_Brain/Member4/Design/Assets")),
        )

    def test_install_replace_and_remove_same_interactive_task(self):
        installed = {}
        document = None

        def scheduler(args):
            nonlocal document
            executable, action, *options = args
            if executable.name == "whoami.exe":
                return CompletedProcess(args, 0, '"test-user","S-1-5-21-100"\n', '')
            task = options[options.index("/TN") + 1]
            if action == "/Create":
                self.assertIn("/F", options)
                document = ET.parse(options[options.index("/XML") + 1])
                installed[task] = document
            elif action == "/Query":
                return CompletedProcess(args, 0 if task in installed else 1, "", "")
            elif action == "/Delete":
                del installed[task]
            return CompletedProcess(args, 0, "", "")

        with patch("gloria.platform.WINDOWS", True), patch("gloria.platform.MAC", False), patch("gloria.platform.command", side_effect=scheduler):
            executable = Path("/fake path/Gloria&Sync.exe")
            schedule(executable, 5)
            schedule(executable, 1)
            self.assertEqual(len(installed), 1)
            self.assertEqual(document.findtext(".//t:LogonType", namespaces=NAMESPACE), "InteractiveToken")
            self.assertEqual(document.findtext(".//t:Interval", namespaces=NAMESPACE), "PT1M")
            self.assertIsNone(document.find(".//t:Duration", NAMESPACE))
            self.assertEqual(document.findtext(".//t:Command", namespaces=NAMESPACE), str(executable))
            schedule(None, None)
            self.assertFalse(installed)


class MacPlatformTests(unittest.TestCase):
    def test_launch_agent_plist_runs_background_on_interval(self):
        import plistlib
        from gloria.platform import LAUNCH_AGENT, launch_agent_plist
        data = plistlib.loads(launch_agent_plist("/Applications/Gloria Sync Manager.app/Contents/MacOS/G & S", 5).encode())
        self.assertEqual(data["Label"], LAUNCH_AGENT)
        self.assertEqual(data["ProgramArguments"][1], "--background")
        self.assertTrue(data["ProgramArguments"][0].endswith("G & S"))
        self.assertEqual(data["StartInterval"], 300)
        self.assertTrue(data["RunAtLoad"])

    def test_mac_finds_gloria_brain_in_cloudstorage(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from gloria import platform
        with tempfile.TemporaryDirectory() as home:
            brain = Path(home) / "Library/CloudStorage/GoogleDrive-team@gloria.in/Shared drives/Gloria_Brain"
            (brain / "Member2").mkdir(parents=True)
            with patch("gloria.platform.Path.home", return_value=Path(home)), \
                    patch("gloria.platform.MAC", True):
                self.assertEqual(platform.shared_drives(), [brain])
                self.assertEqual(platform.detect_member_folder("Member2"), brain / "Member2")
                self.assertIsNone(platform.detect_member_folder("Member4"))


class LetterCaseTests(unittest.TestCase):
    def same(self, actual, expected):
        # Windows and macOS disks ignore capitals; Linux does not. Compare the way a user's disk would.
        self.assertIsNotNone(actual)
        self.assertEqual(str(actual).casefold(), str(expected).casefold())
        self.assertTrue(Path(actual).is_dir())

    def test_owner_and_members_found_whatever_the_capitals(self):
        import tempfile
        from gloria import platform
        with tempfile.TemporaryDirectory() as drive:
            brain = Path(drive) / "Shared drives" / "Gloria_Brain"
            for name in ("OWNER", "member1", "member2"):
                (brain / name / "Projects").mkdir(parents=True)
            found = platform.brain_under(Path(drive))
            self.assertEqual(len(found), 1)
            self.same(found[0], brain)
            with patch("gloria.platform.shared_drives", return_value=[brain]):
                self.same(platform.detect_member_folder("Owner"), brain / "OWNER")
                self.same(platform.detect_member_folder("Member2"), brain / "member2")
                self.assertIsNone(platform.detect_member_folder("Member4"))
                moved = platform.destination_for(str(Path("/gone/Gloria_Brain/Member1/Projects")), "Member1")
                self.same(moved, brain / "member1" / "Projects")
            # Path comparison follows the OS: exact on Linux and macOS test hosts, ignoring capitals on Windows.
            self.same(platform.target_for_member(brain / "OWNER" / "Projects", "Owner", "Member2"),
                      brain / "member2" / "Projects")
            self.assertTrue(Path(platform.target_for_member(brain / "OWNER", "Owner", "Member2")).is_dir())
