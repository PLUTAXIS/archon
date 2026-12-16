import json
import os
import shutil
import threading
import time
import uuid

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from archon.ingest.ingestion_core import (
    analyze_workbook_structure,
    extract_access_db,
    extract_formulas,
    extract_vba_macros,
    is_password_protected,
)

SUPPORTED_EXTENSIONS = (".xlsx", ".xlsm", ".accdb")
_CLAIM_LOCK = threading.Lock()
_IN_FLIGHT: set[str] = set()


def wait_for_file_transfer(
    file_path: str,
    timeout: float = 60,
    *,
    stable_checks: int = 3,
    poll_interval: float = 1.0,
) -> bool:
    """Wait until a file has non-zero size, stable (size, mtime) across
    ``stable_checks`` consecutive reads, and can be opened for reading.
    """
    deadline = time.monotonic() + timeout
    last_sig: tuple[int, int] | None = None
    consecutive = 0

    while time.monotonic() <= deadline:
        try:
            stat = os.stat(file_path)
            sig = (stat.st_size, stat.st_mtime_ns)
            if stat.st_size > 0 and sig == last_sig:
                consecutive += 1
                if consecutive >= stable_checks:
                    with open(file_path, "rb"):
                        return True
            else:
                last_sig = sig
                consecutive = 1 if stat.st_size > 0 else 0
        except FileNotFoundError:
            return False
        except OSError:
            last_sig = None
            consecutive = 0

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(poll_interval, remaining))

    return False


def claim_file(file_path: str, run_id: str) -> str | None:
    """Atomically claim a dropzone file by moving it into a sibling .processing dir.

    Prevents reconciliation and live watchdog events from double-processing the
    same file. Returns the claimed path (preserving the original extension) or
    None if another worker already claimed or removed the file.
    """
    abs_path = os.path.abspath(file_path)
    with _CLAIM_LOCK:
        if abs_path in _IN_FLIGHT:
            return None
        _IN_FLIGHT.add(abs_path)

    try:
        parent = os.path.dirname(abs_path) or "."
        processing_dir = os.path.join(parent, ".processing")
        os.makedirs(processing_dir, exist_ok=True)
        claimed_path = os.path.join(processing_dir, f"{run_id}_{os.path.basename(abs_path)}")
        os.replace(abs_path, claimed_path)
        return claimed_path
    except FileNotFoundError:
        return None
    except OSError as exc:
        print(f"[-] Could not claim {os.path.basename(file_path)}: {exc!s}")
        return None
    finally:
        with _CLAIM_LOCK:
            _IN_FLIGHT.discard(abs_path)


def route_deliverables(deliverables):
    """Route extracted output files to downstream folders for Mainak and Senpai."""
    if not deliverables:
        return True

    mainak_folder = "For_Mainak"
    senpai_folder = "For_Senpai"

    try:
        os.makedirs(mainak_folder, exist_ok=True)
        os.makedirs(senpai_folder, exist_ok=True)
        for f in deliverables:
            if os.path.exists(f):
                name = os.path.basename(f)
                shutil.copy(f, os.path.join(mainak_folder, name))
                shutil.move(f, os.path.join(senpai_folder, name))
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[-] ERROR during hand-off routing: {e!s}")
        return False


def archive_original_file(file_path):
    """Move the processed client file into Archive_Processed with a timestamp."""
    archive_folder = "Archive_Processed"
    base_name, ext = os.path.splitext(os.path.basename(file_path))
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    unique_name = f"{base_name}_{timestamp}{ext}"
    archive_path = os.path.join(archive_folder, unique_name)

    try:
        os.makedirs(archive_folder, exist_ok=True)
        shutil.move(file_path, archive_path)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Archive directory failure: {e!s}") from e


def process_file(
    file_path: str,
    *,
    transfer_timeout: float = 60,
    max_transfer_attempts: int = 3,
    retry_delay: float = 2.0,
    stable_checks: int = 3,
    poll_interval: float = 1.0,
) -> bool:
    """Process a single file dropped into the watched directory.

    Retries transfer stabilization on timeout, atomically claims the file before
    processing, and guards ledger I/O so errors never kill the watchdog thread.
    """
    stabilized = False
    for attempt in range(1, max_transfer_attempts + 1):
        if wait_for_file_transfer(
            file_path,
            timeout=transfer_timeout,
            stable_checks=stable_checks,
            poll_interval=poll_interval,
        ):
            stabilized = True
            break
        if not os.path.exists(file_path):
            return False
        print(
            f"[!] Transfer stability timeout for {os.path.basename(file_path)} "
            f"(attempt {attempt}/{max_transfer_attempts})."
        )
        if attempt < max_transfer_attempts:
            time.sleep(retry_delay)

    if not stabilized:
        print(
            f"[-] Skipping {os.path.basename(file_path)} after "
            f"{max_transfer_attempts} failed transfer stability attempts."
        )
        return False

    run_id = uuid.uuid4().hex[:8]
    claimed_path = claim_file(file_path, run_id)
    if claimed_path is None:
        return False

    print("\n[==================================================]")
    print(f"[ALERT] Processing locked client file: {os.path.basename(file_path)}")

    deliverables: list[str] = []
    ledger_exceptions: list[dict[str, str]] = []
    extraction_success = False

    try:
        if claimed_path.lower().endswith((".xlsx", ".xlsm")):
            if is_password_protected(claimed_path):
                ledger_exceptions.append({
                    "code": "E_PASSWORD_PROTECTED",
                    "severity": "warn",
                    "detail": "File is password protected",
                })
            else:
                deliverables.extend(analyze_workbook_structure(claimed_path, run_id))
                deliverables.extend(extract_formulas(claimed_path, run_id))
                deliverables.extend(extract_vba_macros(claimed_path, run_id))
                extraction_success = True
        elif claimed_path.lower().endswith(".accdb"):
            deliverables.extend(extract_access_db(claimed_path, run_id))
            extraction_success = True
    except (ValueError, PermissionError) as e:
        ledger_exceptions.append({"code": "E_VALIDATION_ERROR", "severity": "error", "detail": str(e)})
    except RuntimeError as e:
        ledger_exceptions.append({"code": "E_RUNTIME_FAILURE", "severity": "error", "detail": str(e)})
    except Exception as e:  # noqa: BLE001
        ledger_exceptions.append({"code": "E_FATAL_CRASH", "severity": "error", "detail": str(e)})

    ledger_file = f"exceptions_ledger_{run_id}.json"
    try:
        with open(ledger_file, "w", encoding="utf-8") as lf:
            json.dump(ledger_exceptions, lf, indent=4)
        deliverables.append(ledger_file)
    except OSError as ledger_err:
        print(f"[-] ERROR writing exceptions ledger '{ledger_file}': {ledger_err!s}")

    try:
        if extraction_success or ledger_exceptions:
            if route_deliverables(deliverables):
                archive_original_file(claimed_path)
                status = "[SUCCESS]" if extraction_success else "[PARTIAL/FAILED]"
                print(f"{status} Execution cycle finished for {os.path.basename(file_path)}.")
                return extraction_success
            print(f"[-] Execution cycle FAILED (Routing Error) for {os.path.basename(file_path)}.")
    except RuntimeError as arch_err:
        print(f"[-] CYCLE FAILED (Archive Error): {arch_err!s}")

    print("[*] Waiting for the next file... (Press Ctrl+C to stop)")
    return False


class DropzoneHandler(FileSystemEventHandler):
    """Watchdog event handler that triggers processing on file creation or movement."""

    def __init__(self, callback):
        self.process_callback = callback

    def _safe_dispatch(self, path: str) -> None:
        try:
            self.process_callback(path)
        except Exception as exc:  # noqa: BLE001
            print(f"[-] Unhandled watcher callback error for {path}: {exc!s}")

    def on_created(self, event):
        if not event.is_directory and event.src_path.lower().endswith(SUPPORTED_EXTENSIONS):
            self._safe_dispatch(event.src_path)

    def on_moved(self, event):
        if not event.is_directory and event.dest_path.lower().endswith(SUPPORTED_EXTENSIONS):
            self._safe_dispatch(event.dest_path)


if __name__ == "__main__":
    dropzone_path = "Dropzone"
    os.makedirs(dropzone_path, exist_ok=True)

    observer = Observer()
    observer.schedule(DropzoneHandler(process_file), dropzone_path, recursive=False)
    observer.start()

    print(f"[*] ENTERPRISE WATCHER ACTIVE: '{dropzone_path}' 24/7.")
    print("[*] Reconciling pre-existing files.")

    for filename in os.listdir(dropzone_path):
        filepath = os.path.join(dropzone_path, filename)
        if os.path.isfile(filepath) and filepath.lower().endswith(SUPPORTED_EXTENSIONS):
            print(f"[*] Reconciling existing file found in dropzone: {filename}")
            process_file(filepath)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[*] Shutting down gracefully...")
        observer.stop()
    observer.join()
