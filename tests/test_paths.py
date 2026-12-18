import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tts_enhance.paths import TTSDirError, resolve_tts_dir


def make_tts(d: Path, mod: int | None = None) -> Path:
    (d / "Mods" / "Workshop").mkdir(parents=True)
    if mod is not None:
        (d / "Mods" / "Workshop" / f"{mod}.json").write_text("{}")
    return d


class PathsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def win_env(self, **extra):
        env = {"USERPROFILE": str(self.home / "profile"), "PROGRAMFILES(X86)": str(self.home / "pf")}
        env.update(extra)
        return env

    def test_linux_default(self):
        d = make_tts(self.home / ".local/share/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_linux_snap_steam(self):
        d = make_tts(self.home / "snap/steam/common/.local/share/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_linux_flatpak_steam(self):
        d = make_tts(self.home / ".var/app/com.valvesoftware.Steam/.local/share/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_macos(self):
        d = make_tts(self.home / "Library/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("darwin", self.home, {}), d)

    def test_windows_documents(self):
        d = make_tts(self.home / "profile/Documents/My Games/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("win32", self.home, self.win_env()), d)

    def test_windows_onedrive_documents(self):
        d = make_tts(self.home / "od/Documents/My Games/Tabletop Simulator")
        env = self.win_env(OneDrive=str(self.home / "od"))
        self.assertEqual(resolve_tts_dir("win32", self.home, env), d)

    def test_env_keys_are_case_insensitive(self):
        d = make_tts(self.home / "od/Documents/My Games/Tabletop Simulator")
        env = self.win_env(ONEDRIVE=str(self.home / "od"))
        self.assertEqual(resolve_tts_dir("win32", self.home, env), d)

    def test_game_data_folder_in_extra_steam_library(self):
        lib2 = self.home / "games" / "SteamLibrary"
        vdf = self.home / ".local/share/Steam/steamapps/libraryfolders.vdf"
        vdf.parent.mkdir(parents=True)
        escaped = str(lib2).replace("\\", "\\\\")
        vdf.write_text('"libraryfolders"\n{\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % escaped)
        d = make_tts(lib2 / "steamapps/common/Tabletop Simulator/Tabletop Simulator_Data")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_two_folders_prefers_the_one_with_the_mod(self):
        make_tts(self.home / ".local/share/Tabletop Simulator")
        d = make_tts(self.home / "snap/steam/common/.local/share/Tabletop Simulator", mod=123)
        self.assertEqual(resolve_tts_dir("linux", self.home, {}, mod_ids={123}), d)

    def test_two_folders_without_a_tiebreak_asks_for_tts_dir(self):
        make_tts(self.home / ".local/share/Tabletop Simulator")
        make_tts(self.home / "snap/steam/common/.local/share/Tabletop Simulator")
        with self.assertRaisesRegex(TTSDirError, "TTS_DIR"):
            resolve_tts_dir("linux", self.home, {})

    def test_nothing_found(self):
        with self.assertRaisesRegex(TTSDirError, "Couldn't find"):
            resolve_tts_dir("linux", self.home, {})

    def test_explicit_and_env_override(self):
        d = make_tts(self.home / "custom")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}, explicit=str(d)), d)
        self.assertEqual(resolve_tts_dir("linux", self.home, {"TTS_DIR": str(d)}), d)
        with self.assertRaisesRegex(TTSDirError, "no Mods/Workshop"):
            resolve_tts_dir("linux", self.home, {}, explicit=str(self.home / "nope"))

    @unittest.skipIf(sys.platform == "win32", "needs a symlink")
    def test_symlinked_steam_root_is_one_folder(self):
        root = self.home / ".local/share/Steam"
        d = make_tts(root / "steamapps/common/Tabletop Simulator/Tabletop Simulator_Data")
        (self.home / ".steam").mkdir()
        os.symlink(root, self.home / ".steam/steam")  # how Steam on Linux sets itself up
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_unreadable_candidate_is_skipped(self):
        d = make_tts(self.home / ".local/share/Tabletop Simulator")
        blocked = self.home / ".var"
        real_is_dir = Path.is_dir

        def is_dir(path, *args, **kwargs):
            if blocked in path.parents:
                raise PermissionError(13, "Permission denied", str(path))
            return real_is_dir(path, *args, **kwargs)
        with mock.patch.object(Path, "is_dir", is_dir):
            self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)
            d.joinpath("Mods", "Workshop").rmdir()
            with self.assertRaisesRegex(TTSDirError, "Couldn't find"):
                resolve_tts_dir("linux", self.home, {})
