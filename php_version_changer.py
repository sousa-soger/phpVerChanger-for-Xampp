r"""Simple XAMPP PHP version switcher for this installation.

Keep each selectable version in: C:\xampp\!PHP ver\<version>\php
The script discovers version folders automatically.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk


# A PyInstaller one-file executable runs its code from a temporary folder.
# Use the executable's real location instead, so the version folders remain discoverable.
if getattr(sys, "frozen", False):
    executable_folder = Path(sys.executable).resolve().parent
    APP_FOLDER = executable_folder.parent if executable_folder.name.lower() == "dist" else executable_folder
else:
    APP_FOLDER = Path(__file__).resolve().parent
VERSION_ROOT = APP_FOLDER.parent
XAMPP_ROOT = VERSION_ROOT.parent
ACTIVE_PHP = XAMPP_ROOT / "php"


def discover_versions() -> dict[str, Path]:
    """Return version names whose folders contain a usable php.exe."""
    versions: dict[str, Path] = {}
    try:
        candidates = VERSION_ROOT.iterdir()
    except OSError:
        return versions

    for folder in candidates:
        source = folder / "php"
        if folder.is_dir() and source.is_dir() and (source / "php.exe").is_file():
            versions[folder.name] = source
    return dict(sorted(versions.items(), key=lambda item: item[0]))


def apache_is_running() -> bool:
    """Apache loads PHP DLLs, so its files must not be replaced while it runs."""
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq httpd.exe", "/NH"],
            capture_output=True,
            text=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return "httpd.exe" in result.stdout.lower()
    except OSError:
        return False


def php_version(folder: Path) -> str:
    executable = folder / "php.exe"
    if not executable.is_file():
        return "not installed"

    try:
        result = subprocess.run(
            [str(executable), "-r", "echo PHP_VERSION;"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


class VersionChanger(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("XAMPP PHP Version Changer")
        self.resizable(False, False)
        self.versions = discover_versions()
        self.selected = tk.StringVar()
        self.current_text = tk.StringVar(value=f"Current PHP: {php_version(ACTIVE_PHP)}")
        self.status_text = tk.StringVar(value="Choose a version, then click Change.")
        self._build_window()

    def _build_window(self) -> None:
        content = ttk.Frame(self, padding=18)
        content.grid(sticky="nsew")
        ttk.Label(content, text="XAMPP PHP Version Changer", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
        )
        ttk.Label(content, textvariable=self.current_text).grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(content, text="Available version:").grid(row=2, column=0, sticky="w", pady=(14, 0))

        self.version_picker = ttk.Combobox(
            content,
            textvariable=self.selected,
            values=list(self.versions),
            state="readonly",
            width=28,
        )
        self.version_picker.grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=(14, 0))
        if self.versions:
            self.version_picker.current(0)

        self.change_button = ttk.Button(content, text="Change", command=self.change_version)
        self.change_button.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 10))
        if not self.versions:
            self.change_button.configure(state="disabled")
            self.status_text.set(f"No valid folders found in {VERSION_ROOT}")

        ttk.Separator(content).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ttk.Label(content, textvariable=self.status_text, wraplength=360, justify="left").grid(
            row=5, column=0, columnspan=2, sticky="w"
        )

    def change_version(self) -> None:
        version_name = self.selected.get()
        source = self.versions.get(version_name)
        if source is None:
            messagebox.showerror("No version selected", "Select a PHP version first.", parent=self)
            return

        if apache_is_running():
            messagebox.showwarning(
                "Stop Apache first",
                "Apache is running and may be using PHP files. Stop Apache in the XAMPP Control Panel, then try again.",
                parent=self,
            )
            return

        if not messagebox.askyesno(
            "Replace active PHP folder?",
            f"Replace:\n{ACTIVE_PHP}\n\nWith PHP {version_name} from:\n{source}\n\n"
            "A rollback backup will be left in C:\\xampp after a successful change.",
            parent=self,
        ):
            return

        self.change_button.configure(state="disabled")
        self.status_text.set("Copying the selected PHP version...")
        self.update_idletasks()

        staging = XAMPP_ROOT / f"php.staging-{uuid.uuid4().hex}"
        backup = XAMPP_ROOT / f"php.rollback-{datetime.now():%Y%m%d-%H%M%S}"
        original_moved = False

        try:
            # Copy before altering the working installation, so a bad source cannot remove it.
            shutil.copytree(source, staging, copy_function=shutil.copy2)
            if ACTIVE_PHP.exists():
                os.replace(ACTIVE_PHP, backup)
                original_moved = True
            os.replace(staging, ACTIVE_PHP)
        except Exception as error:  # Show Windows file-lock and permission errors plainly.
            if original_moved and not ACTIVE_PHP.exists() and backup.exists():
                try:
                    os.replace(backup, ACTIVE_PHP)
                except OSError as rollback_error:
                    messagebox.showerror(
                        "Change and rollback failed",
                        f"PHP could not be switched: {error}\n\nRollback also failed: {rollback_error}\n"
                        f"Your old PHP folder is at:\n{backup}",
                        parent=self,
                    )
                    return
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            self.status_text.set("No change was made.")
            messagebox.showerror("PHP version was not changed", str(error), parent=self)
            return
        finally:
            self.change_button.configure(state="normal")

        backup_message = f"\nRollback backup: {backup}" if original_moved else ""
        self.current_text.set(f"Current PHP: {php_version(ACTIVE_PHP)}")
        self.status_text.set(f"PHP {version_name} is now active. Restart Apache before using it.")
        messagebox.showinfo(
            "PHP version changed",
            f"PHP {version_name} is now active. Restart Apache before using it.{backup_message}",
            parent=self,
        )


if __name__ == "__main__":
    try:
        VersionChanger().mainloop()
    except tk.TclError as error:
        print(f"Could not open the interface: {error}", file=sys.stderr)
        raise
